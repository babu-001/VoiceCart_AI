"""In-memory session context for multi-turn voice shopping conversations."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models import CartSummary, CheckoutState, Product


@dataclass
class ShoppingSession:
    session_id: str
    last_products: list[Product] = field(default_factory=list)
    history: list[dict[str, str]] = field(default_factory=list)
    checkout: CheckoutState = field(init=False)

    def __post_init__(self) -> None:
        self.checkout = CheckoutState(
            session_id=self.session_id,
            cart=CartSummary(session_id=self.session_id),
        )

    def add_turn(self, role: str, text: str) -> None:
        self.history.append({"role": role, "text": text})
        if len(self.history) > 20:
            self.history = self.history[-20:]

    def to_llm_context(self) -> dict[str, Any]:
        selected_product = self.checkout.selected_product
        return {
            "stage": self.checkout.stage,
            "selected_product": selected_product.name if selected_product else None,
            "selected_product_id": selected_product.id if selected_product else None,
            "product_count": len(self.last_products),
            "cart_item_count": self.checkout.cart.item_count,
            "delivery_info": self.checkout.delivery_info.model_dump(),
            "pending_delivery_field": self.checkout.pending_delivery_field,
            "recent_history": self.history[-6:],
        }


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, ShoppingSession] = {}

    def get(self, session_id: str) -> ShoppingSession:
        if session_id not in self._sessions:
            self._sessions[session_id] = ShoppingSession(session_id=session_id)
        return self._sessions[session_id]

    def for_cart_session(self, session_id: str) -> list[ShoppingSession]:
        return [
            session
            for session in self._sessions.values()
            if session.checkout.session_id == session_id
        ]


session_manager = SessionManager()
