"""Abstract base class for modular e-commerce platform integrations."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional
from app.models import SearchStatus, Product


class ECommercePlatform(ABC):
    """Interface that Amazon, Flipkart, and future platform adapters implement."""

    name: str

    @abstractmethod
    async def search_products(
        self, query: str, max_price: Optional[float] = None, limit: int = 5
    ) -> SearchStatus:
        """Search real products on the platform without fabricating data."""

    @abstractmethod
    def get_cart_url(self) -> str:
        """Return the official cart URL for user-controlled checkout."""

    @abstractmethod
    def get_orders_url(self) -> str:
        """Return the official order tracking URL."""

    @abstractmethod
    def build_add_to_cart_handoff_url(self, product: Product) -> str:
        """Return the official product URL for authorized browser checkout handoff."""
