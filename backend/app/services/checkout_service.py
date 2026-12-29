"""Delivery validation and readback helpers for local VoiceCart AI checkout."""
from __future__ import annotations

import re

from app.models import CartSummary, DeliveryInfo

REQUIRED_DELIVERY_FIELDS = ("full_name", "mobile", "address", "city", "state", "pin_code")
DELIVERY_FIELD_LABELS = {
    "full_name": ("Full Name", "முழுப் பெயர்"),
    "mobile": ("Mobile Number", "மொபைல் எண்"),
    "address": ("Delivery Address", "டெலிவரி முகவரி"),
    "city": ("City", "நகரம்"),
    "state": ("State", "மாநிலம்"),
    "pin_code": ("PIN Code", "பின்கோடு"),
}


def missing_delivery_fields(info: DeliveryInfo) -> list[str]:
    data = info.model_dump()
    return [f for f in REQUIRED_DELIVERY_FIELDS if not data.get(f)]


def delivery_field_issue(info: DeliveryInfo) -> str | None:
    missing = missing_delivery_fields(info)
    if missing:
        return missing[0]
    if not info.mobile or not re.fullmatch(r"[6-9]\d{9}", info.mobile):
        return "mobile"
    if not info.pin_code or not re.fullmatch(r"\d{6}", info.pin_code):
        return "pin_code"
    return None


def format_recognized_details(info: DeliveryInfo, language: str = "en-IN") -> str:
    pairs = []
    for field in REQUIRED_DELIVERY_FIELDS:
        value = getattr(info, field)
        if value:
            label = DELIVERY_FIELD_LABELS[field][1 if language == "ta-IN" else 0]
            pairs.append(f"{label}: {value}")
    if language == "ta-IN":
        return "அடையாளம் கண்ட விவரங்கள்: " + "; ".join(pairs)
    return "Recognized details: " + "; ".join(pairs)


def _format_money(amount: float) -> str:
    return f"{amount:,.0f}" if amount.is_integer() else f"{amount:,.2f}"


def format_cart_price_breakdown(cart: CartSummary, language: str = "en-IN") -> str:
    subtotal = _format_money(cart.subtotal)
    tax = _format_money(cart.tax)
    shipping = _format_money(cart.shipping)
    total = _format_money(cart.total)
    if language == "ta-IN":
        return (
            f"பொருட்களின் இடைமொத்தம் ₹{subtotal}; வரி ₹{tax}; அனுப்பும் கட்டணம் ₹{shipping}; "
            f"இறுதி மொத்தம் ₹{total}. வரி மற்றும் அனுப்பும் கட்டணம் எதுவும் அமைக்கப்படவில்லை."
        )
    return (
        f"Product subtotal ₹{subtotal}; tax ₹{tax}; shipping ₹{shipping}; final total ₹{total}. "
        "No tax or shipping charge is configured."
    )


def format_delivery_readback(
    info: DeliveryInfo, cart: CartSummary, language: str = "en-IN"
) -> str:
    price_breakdown = format_cart_price_breakdown(cart, language)
    if language == "ta-IN":
        return (
            f"உங்கள் டெலிவரி விவரங்கள்: பெயர் {info.full_name}, மொபைல் {info.mobile}, "
            f"முகவரி {info.address}, {info.city}, {info.state}, பின்கோடு {info.pin_code}. "
            f"{price_breakdown} விவரங்களை மட்டும் சரிபார்க்க 'விவரங்களை உறுதிப்படுத்து' எனக் கூறவும். "
            "இது டெமோ; ஆர்டர் அல்லது கட்டணம் எதுவும் செய்யப்படாது."
        )
    return (
        f"Please review your details: {info.full_name}, mobile {info.mobile}, "
        f"{info.address}, {info.city}, {info.state}, PIN {info.pin_code}. "
        f"{price_breakdown} Say 'Confirm details' to validate the form. "
        "This demo will not place an order or make a payment."
    )
