"""Compliant Flipkart.com search adapter using Playwright/HTTP without bypassing protections."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.models import Product, SearchStatus
from app.services.platform_base import ECommercePlatform

logger = logging.getLogger(__name__)

BLOCK_MARKERS = ("captcha", "verify you are human", "access denied", "cloudflare")


def parse_flipkart_search_html(
    html: str, max_price: Optional[float] = None, limit: int = 5
) -> list[Product]:
    """Extract real product listings from Flipkart search result HTML."""
    soup = BeautifulSoup(html, "html.parser")
    results: list[Product] = []

    for card in soup.select("[data-id]"):
        pid = (card.get("data-id") or "").strip()
        if not pid:
            continue

        title_el = (
            card.select_one("div.KzDlHZ")
            or card.select_one("a.wjcEIp")
            or card.select_one("a[title]")
        )
        title = title_el.get_text(" ", strip=True) if title_el else ""
        if not title and title_el and title_el.get("title"):
            title = title_el["title"].strip()
        if not title:
            continue

        link_el = card.select_one("a[href]")
        href = link_el.get("href", "") if link_el else ""
        url = f"https://www.flipkart.com{href}" if href.startswith("/") else (href or "https://www.flipkart.com")

        price_el = card.select_one("div.Nx9bqj")
        price_val: Optional[float] = None
        if price_el:
            digits = re.sub(r"[^\d.]", "", price_el.get_text(strip=True))
            if digits:
                price_val = float(digits)

        if max_price is not None and price_val is not None and price_val > max_price:
            continue

        rating_el = card.select_one("div.XQDdHH")
        rating_val: Optional[float] = None
        if rating_el:
            m = re.search(r"([\d.]+)", rating_el.get_text(strip=True))
            if m:
                rating_val = float(m.group(1))

        img_el = card.select_one("img[src]")
        image_url = img_el.get("src") if img_el else None

        results.append(
            Product(
                id=pid,
                platform="flipkart",
                title=title,
                price=price_val,
                currency="INR",
                rating=rating_val,
                image_url=image_url,
                availability="Available on Flipkart" if price_val is not None else "Check product page",
                url=url,
            )
        )
        if len(results) >= limit:
            break

    return results


class FlipkartAdapter(ECommercePlatform):
    name = "flipkart"

    async def search_products(
        self, query: str, max_price: Optional[float] = None, limit: int = 5
    ) -> SearchStatus:
        search_url = f"https://www.flipkart.com/search?q={quote_plus(query)}"
        html = ""
        blocked_msg = None

        if settings.ENABLE_PLAYWRIGHT:
            def _fetch_flipkart_sync() -> tuple[str, Optional[str]]:
                from playwright.sync_api import sync_playwright

                local_blocked = None
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=settings.PLAYWRIGHT_HEADLESS)
                    try:
                        page = browser.new_page(locale="en-IN")
                        resp = page.goto(
                            search_url,
                            timeout=settings.PLAYWRIGHT_TIMEOUT_MS,
                            wait_until="domcontentloaded",
                        )
                        if resp and resp.status in (403, 429, 503):
                            local_blocked = f"Flipkart returned HTTP {resp.status} and did not permit automated access."
                        content = page.content()
                    finally:
                        browser.close()
                return content, local_blocked

            try:
                html, blocked_msg = await asyncio.to_thread(_fetch_flipkart_sync)
            except Exception as exc:
                err_detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                logger.exception("Playwright lookup failed for platform=%s exc_type=%s", self.name, type(exc).__name__)
                blocked_msg = f"Browser lookup could not complete: {err_detail}"
        else:
            try:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                    resp = await client.get(search_url, headers=headers)
                    if resp.status_code in (403, 429, 503):
                        blocked_msg = f"Flipkart returned HTTP {resp.status_code} and did not permit automated access."
                    html = resp.text
            except Exception as exc:
                blocked_msg = f"Network request failed: {exc}"

        lower = html.lower()
        if any(marker in lower for marker in BLOCK_MARKERS):
            return SearchStatus(
                platform="flipkart",
                ok=False,
                blocked_reason="captcha_or_access_control",
                message=(
                    "Flipkart is requesting human verification or blocking automated access. "
                    "VoiceCart AI does not bypass access controls."
                ),
                products=[],
            )

        if blocked_msg and not html:
            return SearchStatus(
                platform="flipkart",
                ok=False,
                blocked_reason="access_restricted",
                message=blocked_msg,
                products=[],
            )

        products = parse_flipkart_search_html(html, max_price=max_price, limit=limit)
        if not products:
            return SearchStatus(
                platform="flipkart",
                ok=False,
                blocked_reason="no_results_or_blocked",
                message="No matching products could be retrieved from Flipkart right now.",
                products=[],
            )

        return SearchStatus(
            platform="flipkart",
            ok=True,
            message=f"Found {len(products)} products on Flipkart.",
            products=products,
        )

    def get_cart_url(self) -> str:
        return "https://www.flipkart.com/viewcart"

    def get_orders_url(self) -> str:
        return "https://www.flipkart.com/account/orders"

    def build_add_to_cart_handoff_url(self, product: Product) -> str:
        return product.url
