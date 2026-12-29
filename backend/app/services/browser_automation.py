"""Real Playwright browser controller for ElectroMart (runs on a dedicated thread)."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


class ElectroMartBrowserController:
    """Controls a visible Chromium browser interacting with the separate ElectroMart website."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="electromart-pw")
        self._playwright = None
        self._browser = None
        self._page = None
        self._user_session_token: Optional[str] = None
        self._user_session_id: Optional[str] = None

    @property
    def store_url(self) -> str:
        return os.getenv("ELECTROMART_URL", "http://localhost:5174").rstrip("/")

    @property
    def headless(self) -> bool:
        return os.getenv("ELECTROMART_HEADLESS", "false").strip().lower() == "true"

    def _ensure_page(self):
        from playwright.sync_api import sync_playwright

        if not self._is_local_url(self.store_url):
            raise ValueError("ElectroMart automation is restricted to a local loopback website.")
        if self._page is not None and not self._page.is_closed():
            return self._page
        if self._playwright is None:
            self._playwright = sync_playwright().start()
        if self._browser is None or not self._browser.is_connected():
            self._browser = self._playwright.chromium.launch(headless=self.headless)
        self._page = self._browser.new_page(viewport={"width": 1280, "height": 860})
        if self._user_session_token:
            self._add_user_session_cookie(self._page.context, self._user_session_token)
        if self._user_session_id:
            self._page.add_init_script(
                "localStorage.setItem('voicecart-user-session-id', "
                f"{json.dumps(self._user_session_id)});"
            )
        self._page.route(
            "**/*",
            lambda route: route.continue_()
            if self._is_local_url(route.request.url)
            else route.abort(),
        )
        self._page.goto(self.store_url, wait_until="domcontentloaded", timeout=15000)
        return self._page

    def _add_user_session_cookie(self, context, token: str) -> None:
        parsed = urlsplit(self.store_url)
        context.add_cookies(
            [
                {
                    "name": "voicecart_user",
                    "value": token,
                    "url": self.store_url,
                    "httpOnly": True,
                    "secure": parsed.scheme == "https",
                    "sameSite": "Strict",
                }
            ]
        )

    def _sync_user_session_sync(self, token: str, session_id: str) -> None:
        session_changed = session_id != self._user_session_id
        self._user_session_token = token
        self._user_session_id = session_id
        if self._page is not None and not self._page.is_closed():
            self._add_user_session_cookie(self._page.context, token)
            if session_changed:
                self._page.evaluate(
                    "(sessionId) => localStorage.setItem('voicecart-user-session-id', sessionId)",
                    session_id,
                )
                self._page.reload(wait_until="domcontentloaded", timeout=15000)

    async def sync_user_session(self, token: str, session_id: str) -> None:
        await self._run(self._sync_user_session_sync, token, session_id)

    @staticmethod
    def _is_local_url(url: str) -> bool:
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https", "ws", "wss") or not parsed.hostname:
                return False
            hostname = parsed.hostname.lower()
            return hostname == "localhost" or ipaddress.ip_address(hostname).is_loopback
        except ValueError:
            return False

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, lambda: fn(*args, **kwargs))

    def _open_store_sync(self) -> dict[str, Any]:
        page = self._ensure_page()
        page.goto(self.store_url, wait_until="networkidle", timeout=15000)
        page.bring_to_front()
        return {"ok": True, "url": page.url, "title": page.title()}

    def _search_sync(self, query: str, category: Optional[str] = None) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#electromart-search").is_visible():
            page.click("#em-logo-btn")
        if category:
            cat_btn = page.locator(f".em-cat-btn:has-text('{category}')")
            if cat_btn.count() > 0:
                cat_btn.first.click()
                page.wait_for_timeout(300)
        page.fill("#electromart-search", query)
        page.click("#electromart-search-btn")
        page.wait_for_timeout(700)
        cards = page.locator(".em-product-card")
        count = cards.count()
        titles = [cards.nth(i).locator(".em-product-title").inner_text() for i in range(min(count, 5))]
        return {"ok": True, "count": count, "titles": titles}

    def _select_product_sync(self, index: int = 1, product_id: Optional[str] = None) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if product_id:
            from urllib.parse import quote

            response = page.request.get(
                f"{self.store_url}/api/products/{quote(product_id, safe='')}",
                timeout=8000,
            )
            if response.status != 200:
                return {"ok": False, "error": "The selected product is unavailable in the ElectroMart catalog."}
            product = response.json()
            if product.get("id") != product_id:
                return {"ok": False, "error": "ElectroMart returned a different product than the requested ID."}

            detail_selector = f'.em-detail-page[data-product-id="{product_id}"]'
            detail_page = page.locator(detail_selector)
            if detail_page.count() and detail_page.is_visible():
                title = page.locator("#em-detail-title").inner_text().strip()
                price_text = page.locator("#em-detail-price").inner_text()
                displayed_price = re.search(r"[\d,]+(?:\.\d+)?", price_text)
                if (
                    title.casefold() != str(product["name"]).strip().casefold()
                    or not displayed_price
                    or abs(float(displayed_price.group().replace(",", "")) - float(product["price"])) > 0.01
                ):
                    return {"ok": False, "error": "ElectroMart is showing details that do not match the selected product."}
            else:
                card_selector = f'.em-product-card[data-product-id="{product_id}"]'
                selected = page.locator(card_selector)
                if selected.count() == 0:
                    if page.locator("#electromart-search").is_visible():
                        page.click("#em-logo-btn")
                    else:
                        page.goto(self.store_url, wait_until="domcontentloaded", timeout=15000)
                    page.fill("#electromart-search", str(product["name"]))
                    page.click("#electromart-search-btn")
                    page.wait_for_selector(card_selector, state="visible", timeout=8000)
                    selected = page.locator(card_selector)
                selected.first.locator(".em-view-btn").click()
                page.wait_for_selector(detail_selector, state="visible", timeout=8000)
                title = page.locator("#em-detail-title").inner_text().strip()
                price_text = page.locator("#em-detail-price").inner_text()
                displayed_price = re.search(r"[\d,]+(?:\.\d+)?", price_text)
                if (
                    title.casefold() != str(product["name"]).strip().casefold()
                    or not displayed_price
                    or abs(float(displayed_price.group().replace(",", "")) - float(product["price"])) > 0.01
                ):
                    return {"ok": False, "error": "ElectroMart did not open the requested product details."}
            title = page.locator("#em-detail-title").inner_text().strip()
            price = page.locator("#em-detail-price").inner_text()
            return {"ok": True, "product_id": product_id, "title": title, "price": price}
        else:
            cards = page.locator(".em-product-card")
            count = cards.count()
            if count == 0:
                return {"ok": False, "error": "No products are currently displayed on ElectroMart."}
            idx = max(0, min(index - 1, count - 1))
            cards.nth(idx).locator(".em-view-btn").click()
        page.wait_for_selector("#em-detail-title", timeout=8000)
        title = page.locator("#em-detail-title").inner_text()
        price = page.locator("#em-detail-price").inner_text()
        return {"ok": True, "title": title, "price": price}

    def _add_to_cart_sync(self, quantity: int = 1, product_id: Optional[str] = None) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not isinstance(quantity, int) or quantity < 1:
            return {"ok": False, "error": "Choose a valid quantity before adding the product."}

        detail_add_button = page.locator("#em-add-to-cart")
        quantity_selector = None
        if detail_add_button.is_visible():
            detail = page.locator(".em-detail-page").first
            detail_product_id = detail.get_attribute("data-product-id")
            if not detail_product_id or (product_id and product_id != detail_product_id):
                return {"ok": False, "error": "ElectroMart is not showing the requested product."}
            product_id = detail_product_id
            quantity_selector = page.locator("#em-qty-select")
            add_button = detail_add_button
        else:
            card = (
                page.locator(f'.em-product-card[data-product-id="{product_id}"]')
                if product_id
                else page.locator(".em-product-card").first
            )
            if card.count() == 0:
                return {"ok": False, "error": "No Add to Cart button is visible on ElectroMart."}
            card_product_id = card.get_attribute("data-product-id")
            if not card_product_id or (product_id and product_id != card_product_id):
                return {"ok": False, "error": "ElectroMart is not showing the requested product."}
            product_id = card_product_id
            quantity_selector = card.locator(".em-quick-qty")
            add_button = card.locator(".em-quick-add")

        from urllib.parse import quote

        product_response = page.request.get(
            f"{self.store_url}/api/products/{quote(product_id, safe='')}",
            timeout=8000,
        )
        if product_response.status != 200:
            return {"ok": False, "error": "The selected product is unavailable in the ElectroMart catalog."}
        product = product_response.json()
        if product.get("id") != product_id:
            return {"ok": False, "error": "ElectroMart returned a different product than the requested ID."}
        stock_value = product.get("stock")
        if isinstance(stock_value, int) and not isinstance(stock_value, bool):
            stock = stock_value
        elif isinstance(stock_value, str) and stock_value.strip().isdigit():
            stock = int(stock_value.strip())
        else:
            stock = None
        if stock is None:
            logger.warning(
                "ElectroMart product %s returned no valid stock field; "
                "deferring stock validation to the cart API",
                product_id,
            )
        elif stock < quantity:
            if stock <= 0:
                return {"ok": False, "error": f"{product.get('name', 'This product')} is out of stock."}
            return {"ok": False, "error": f"Only {stock} units are available."}

        if quantity_selector and quantity_selector.is_visible():
            options = quantity_selector.locator("option")
            if options.count() < quantity:
                return {"ok": False, "error": "The requested quantity is not available for this product."}
            quantity_selector.select_option(str(quantity))

        used_cart_api = add_button.is_disabled()
        if used_cart_api:
            if "adding" in add_button.inner_text().casefold():
                return {"ok": False, "error": "ElectroMart is already processing this product. Please try again shortly."}
            if not self._user_session_id:
                return {"ok": False, "error": "The ElectroMart user session is unavailable."}
            cart_response = page.request.post(
                f"{self.store_url}/api/cart/{quote(self._user_session_id, safe='')}/items",
                data={"product_id": product_id, "quantity": quantity},
                timeout=8000,
            )
        else:
            with page.expect_response(
                lambda response: (
                    response.request.method == "POST"
                    and urlsplit(response.url).path.startswith("/api/cart/")
                    and urlsplit(response.url).path.endswith("/items")
                ),
                timeout=8000,
            ) as response_info:
                add_button.click(timeout=5000)
            cart_response = response_info.value

        if not cart_response.ok:
            error_data = cart_response.json()
            error_detail = error_data.get("detail") if isinstance(error_data, dict) else None
            return {
                "ok": False,
                "error": error_detail
                if isinstance(error_detail, str) and error_detail.strip()
                else f"ElectroMart rejected the cart update (HTTP {cart_response.status}).",
            }

        cart_data = cart_response.json()
        cart_items = cart_data.get("items") if isinstance(cart_data, dict) else None
        if not isinstance(cart_items, list):
            return {"ok": False, "error": "ElectroMart did not return an updated cart."}
        added_item = next(
            (
                item
                for item in cart_items
                if isinstance(item, dict)
                and isinstance(item.get("product"), dict)
                and item["product"].get("id") == product_id
            ),
            None,
        )
        added_quantity = added_item.get("quantity") if added_item else None
        if not isinstance(added_quantity, int) or added_quantity < quantity:
            return {"ok": False, "error": "ElectroMart did not confirm the requested product in the cart."}

        if used_cart_api:
            page.locator("#em-nav-cart").click(timeout=5000)

        page.wait_for_function(
            """({productId, expectedQuantity}) => {
                const item = Array.from(document.querySelectorAll(".em-cart-item"))
                    .find((element) => element.dataset.productId === productId);
                const quantityInput = item?.querySelector(".em-qty-input");
                const total = document.querySelector("#em-cart-total");
                return Boolean(
                    item
                    && quantityInput
                    && Number(quantityInput.value) === expectedQuantity
                    && total
                    && total.getClientRects().length > 0
                );
            }""",
            arg={"productId": product_id, "expectedQuantity": added_quantity},
            timeout=8000,
        )
        total_text = page.locator("#em-cart-total").inner_text()
        return {"ok": True, "cart_summary": total_text}

    def _set_quantity_sync(self, quantity: int) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#em-cart-total").is_visible():
            page.click("#em-nav-cart")
            page.wait_for_selector(".em-cart-item", timeout=8000)
        qty_input = page.locator(".em-qty-input").first
        if not qty_input.is_visible():
            return {"ok": False, "error": "Your ElectroMart cart is empty."}
        qty_input.fill(str(quantity))
        qty_input.dispatch_event("change")
        qty_input.blur()
        page.wait_for_timeout(500)
        total_text = page.locator("#em-cart-total").inner_text()
        return {"ok": True, "cart_summary": total_text}

    def _proceed_checkout_sync(self) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#em-proceed-checkout").is_visible():
            page.click("#em-nav-cart")
            page.wait_for_selector("#em-proceed-checkout", timeout=8000)
        page.click("#em-proceed-checkout")
        page.wait_for_selector("#em-continue-payment", timeout=8000)
        return {"ok": True}

    def _fill_delivery_sync(self, fields: dict[str, Optional[str]]) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#em-full_name").is_visible():
            self._proceed_checkout_sync()
        for key in ("full_name", "mobile", "address", "city", "state", "pin_code"):
            val = fields.get(key)
            if val:
                page.fill(f"#em-{key}", str(val))
        return {"ok": True}

    def _validate_delivery_sync(
        self, fields: dict[str, Optional[str]], expected_total: float
    ) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#em-full_name").is_visible():
            return {"ok": False, "error": "ElectroMart checkout form is not open."}

        values = {
            key: page.locator(f"#em-{key}").input_value().strip()
            for key in ("full_name", "mobile", "address", "city", "state", "pin_code")
        }
        expected = {key: str(fields.get(key) or "").strip() for key in values}
        if any(expected[key] and values[key] != expected[key] for key in values):
            return {"ok": False, "error": "ElectroMart checkout details do not match the recognized details."}
        if not page.locator(".em-customer-form").evaluate("(form) => form.checkValidity()"):
            return {"ok": False, "error": "ElectroMart checkout form contains an invalid or missing field."}

        total = page.locator("#em-checkout-total").inner_text()
        total_match = re.search(r"[\d,]+(?:\.\d+)?", total)
        if not total_match or abs(float(total_match.group().replace(",", "")) - expected_total) > 0.01:
            return {"ok": False, "error": "ElectroMart checkout total does not match the VoiceCart cart total."}
        return {"ok": True, "delivery_info": values, "total": total}

    def _continue_to_payment_sync(self) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if page.locator("#em-payment-form").is_visible():
            return {"ok": True}
        if not page.locator("#em-continue-payment").is_visible():
            return {"ok": False, "error": "ElectroMart customer details page is not open."}
        page.click("#em-continue-payment")
        page.wait_for_selector("#em-payment-form", timeout=8000)
        return {"ok": True}

    def _select_payment_sync(self, payment_method: str) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        payment_ids = {
            "Cash on Delivery": "em-payment-cod",
            "UPI": "em-payment-upi",
            "Google Pay": "em-payment-google-pay",
            "PhonePe": "em-payment-phonepe",
            "Credit/Debit Card": "em-payment-card",
        }
        selector = payment_ids.get(payment_method)
        if not selector:
            return {"ok": False, "error": "Unsupported simulated payment method."}
        if not page.locator(f"#{selector}").is_visible():
            continued = self._continue_to_payment_sync()
            if not continued["ok"]:
                return continued
        option = page.locator(f"#{selector}")
        option.click()
        if not option.is_checked():
            return {"ok": False, "error": "The selected payment method could not be checked."}
        return {"ok": True, "payment_method": payment_method}

    def _read_delivery_sync(self) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        if not page.locator("#em-full_name").is_visible():
            return {"ok": False, "error": "Checkout form is not open on ElectroMart."}
        values = {
            key: page.locator(f"#em-{key}").input_value().strip()
            for key in ("full_name", "mobile", "address", "city", "state", "pin_code")
        }
        return {"ok": True, "delivery_info": values}

    def _open_order_success_sync(self, order_id: str) -> dict[str, Any]:
        from urllib.parse import quote

        page = self._ensure_page()
        page.goto(
            f"{self.store_url}/?order_id={quote(order_id, safe='')}",
            wait_until="networkidle",
            timeout=15000,
        )
        page.bring_to_front()
        page.wait_for_selector("#em-order-id", timeout=10000)
        return {"ok": True, "url": page.url, "order_id": page.locator("#em-order-id").inner_text()}

    def _track_order_sync(self, order_id: Optional[str] = None) -> dict[str, Any]:
        page = self._ensure_page()
        page.bring_to_front()
        page.click("#em-nav-orders")
        page.wait_for_selector("#em-track-input", timeout=8000)
        if order_id:
            page.fill("#em-track-input", order_id)
            page.click("#em-track-btn")
            page.wait_for_timeout(600)
        cards = page.locator(".em-order-card")
        if cards.count() == 0:
            return {"ok": False, "error": "No orders found on ElectroMart."}
        return {"ok": True, "summary": cards.first.inner_text()}

    async def open_store(self) -> dict[str, Any]:
        try:
            return await self._run(self._open_store_sync)
        except Exception as exc:
            logger.exception("ElectroMart open_store failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def search(self, query: str, category: Optional[str] = None) -> dict[str, Any]:
        try:
            return await self._run(self._search_sync, query, category)
        except Exception as exc:
            logger.exception("ElectroMart search failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def select_product(self, index: int = 1, product_id: Optional[str] = None) -> dict[str, Any]:
        try:
            return await self._run(self._select_product_sync, index, product_id)
        except Exception as exc:
            logger.exception("ElectroMart select_product failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def add_to_cart(self) -> dict[str, Any]:
        try:
            return await self._run(self._add_to_cart_sync)
        except Exception as exc:
            logger.exception("ElectroMart add_to_cart failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def add_quantity_to_cart(self, quantity: int, product_id: str) -> dict[str, Any]:
        try:
            return await self._run(self._add_to_cart_sync, quantity, product_id)
        except Exception as exc:
            logger.exception("ElectroMart add_to_cart failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def set_quantity(self, quantity: int) -> dict[str, Any]:
        try:
            return await self._run(self._set_quantity_sync, quantity)
        except Exception as exc:
            logger.exception("ElectroMart set_quantity failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def proceed_checkout(self) -> dict[str, Any]:
        try:
            return await self._run(self._proceed_checkout_sync)
        except Exception as exc:
            logger.exception("ElectroMart proceed_checkout failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def fill_delivery(self, fields: dict[str, Optional[str]]) -> dict[str, Any]:
        try:
            return await self._run(self._fill_delivery_sync, fields)
        except Exception as exc:
            logger.exception("ElectroMart fill_delivery failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def validate_delivery(
        self, fields: dict[str, Optional[str]], expected_total: float
    ) -> dict[str, Any]:
        try:
            return await self._run(self._validate_delivery_sync, fields, expected_total)
        except Exception as exc:
            logger.exception("ElectroMart validate_delivery failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def continue_to_payment(self) -> dict[str, Any]:
        try:
            return await self._run(self._continue_to_payment_sync)
        except Exception as exc:
            logger.exception("ElectroMart continue_to_payment failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def select_payment(self, payment_method: str) -> dict[str, Any]:
        try:
            return await self._run(self._select_payment_sync, payment_method)
        except Exception as exc:
            logger.exception("ElectroMart select_payment failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def read_delivery(self) -> dict[str, Any]:
        try:
            return await self._run(self._read_delivery_sync)
        except Exception as exc:
            logger.exception("ElectroMart read_delivery failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def open_order_success(self, order_id: str) -> dict[str, Any]:
        try:
            return await self._run(self._open_order_success_sync, order_id)
        except Exception as exc:
            logger.exception("ElectroMart open_order_success failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def track_order(self, order_id: Optional[str] = None) -> dict[str, Any]:
        try:
            return await self._run(self._track_order_sync, order_id)
        except Exception as exc:
            logger.exception("ElectroMart track_order failed")
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


browser_controller = ElectroMartBrowserController()
