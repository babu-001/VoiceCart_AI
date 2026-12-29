"""Compliant Amazon.in search adapter using Playwright/HTTP without bypassing protections."""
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

CAPTCHA_MARKERS = (
    "type the characters you see in this image",
    "enter the characters you see below",
    "robot check",
    "sorry, we just need to make sure you're not a robot",
    "validatecaptcha",
)


def parse_amazon_search_html(
    html: str, max_price: Optional[float] = None, limit: int = 5
) -> list[Product]:
    """Extract real product listings from Amazon.in search result HTML."""
    soup = BeautifulSoup(html, "html.parser")
    results: list[Product] = []

    for card in soup.select('[data-component-type="s-search-result"][data-asin]'):
        asin = (card.get("data-asin") or "").strip()
        if not asin:
            continue

        h2_title_el = card.select_one("h2[aria-label]")
        all_h2 = card.select("h2")
        brand_val: Optional[str] = None
        if h2_title_el:
            raw_title = (h2_title_el.get("aria-label") or h2_title_el.get_text(" ", strip=True)).strip()
            if len(all_h2) >= 2 and all_h2[0] is not h2_title_el:
                brand_val = all_h2[0].get_text(" ", strip=True) or None
        else:
            title_el = (all_h2[-1].select_one("span") or all_h2[-1]) if all_h2 else None
            raw_title = title_el.get_text(" ", strip=True) if title_el else ""
            if len(all_h2) >= 2:
                brand_val = all_h2[0].get_text(" ", strip=True) or None

        title = re.sub(r"^sponsored\s+ad\s*-\s*", "", raw_title, flags=re.I).strip()
        if brand_val and brand_val.lower() not in title.lower():
            title = f"{brand_val} {title}"
        if not title:
            continue

        link_el = card.select_one("h2 a") or card.select_one("a.a-link-normal[href*='/dp/']")
        href = link_el.get("href", "") if link_el else ""
        url = f"https://www.amazon.in{href}" if href.startswith("/") else (href or f"https://www.amazon.in/dp/{asin}")

        price_el = card.select_one(".a-price .a-price-whole")
        price_val: Optional[float] = None
        if price_el:
            digits = re.sub(r"[^\d.]", "", price_el.get_text(strip=True))
            if digits:
                price_val = float(digits)

        if max_price is not None and price_val is not None and price_val > max_price:
            continue

        rating_el = card.select_one(".a-icon-alt")
        rating_val: Optional[float] = None
        if rating_el:
            m = re.search(r"([\d.]+)\s+out of\s+5", rating_el.get_text(strip=True))
            if m:
                rating_val = float(m.group(1))

        img_el = card.select_one("img.s-image")
        image_url = img_el.get("src") if img_el else None

        results.append(
            Product(
                id=asin,
                platform="amazon",
                title=title,
                price=price_val,
                currency="INR",
                brand=brand_val,
                rating=rating_val,
                image_url=image_url,
                availability="Available on Amazon.in" if price_val is not None else "Check product page",
                url=url,
            )
        )
        if len(results) >= limit:
            break

    return results


class AmazonAdapter(ECommercePlatform):
    name = "amazon"

    async def search_products(
        self, query: str, max_price: Optional[float] = None, limit: int = 5
    ) -> SearchStatus:
        search_url = f"https://www.amazon.in/s?k={quote_plus(query)}"
        html = ""
        blocked_msg = None

        if settings.ENABLE_PLAYWRIGHT:
            def _fetch_amazon_sync() -> tuple[str, Optional[str]]:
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
                        if resp and resp.status in (403, 503):
                            local_blocked = f"Amazon returned HTTP {resp.status} and did not permit automated access."
                        content = page.content()
                    finally:
                        browser.close()
                return content, local_blocked

            try:
                html, blocked_msg = await asyncio.to_thread(_fetch_amazon_sync)
            except Exception as exc:
                err_detail = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                logger.exception("Playwright lookup failed for platform=%s exc_type=%s", self.name, type(exc).__name__)
                blocked_msg = f"Browser lookup could not complete: {err_detail}"
        else:
            try:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                    resp = await client.get(search_url, headers=headers)
                    if resp.status_code in (403, 503):
                        blocked_msg = f"Amazon returned HTTP {resp.status_code} and did not permit automated access."
                    html = resp.text
            except Exception as exc:
                blocked_msg = f"Network request failed: {exc}"

        lower = html.lower()
        if any(marker in lower for marker in CAPTCHA_MARKERS):
            return SearchStatus(
                platform="amazon",
                ok=False,
                blocked_reason="captcha_or_bot_check",
                message=(
                    "Amazon is requesting a CAPTCHA or human verification. "
                    "VoiceCart AI never bypasses security checks. Please open Amazon in your browser or try again."
                ),
                products=[],
            )

        if blocked_msg and not html:
            return SearchStatus(
                platform="amazon",
                ok=False,
                blocked_reason="access_restricted",
                message=blocked_msg,
                products=[],
            )

        products = parse_amazon_search_html(html, max_price=max_price, limit=limit)
        if not products:
            return SearchStatus(
                platform="amazon",
                ok=False,
                blocked_reason="no_results_or_blocked",
                message="No matching products could be retrieved from Amazon.in right now.",
                products=[],
            )

        return SearchStatus(
            platform="amazon",
            ok=True,
            message=f"Found {len(products)} products on Amazon.in.",
            products=products,
        )

    def get_cart_url(self) -> str:
        return "https://www.amazon.in/gp/cart/view.html"

    def get_orders_url(self) -> str:
        return "https://www.amazon.in/gp/css/order-history"

    def build_add_to_cart_handoff_url(self, product: Product) -> str:
        return product.url
