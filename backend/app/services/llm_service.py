"""Configurable LLM intent & entity extraction service (Gemini primary + offline fallback)."""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

from app.config import settings

SENSITIVE_PAYMENT_RE = re.compile(
    r"\b(otp|cvv|upi\s*pin|atm\s*pin|pin\s*number|card\s*number|password)\b",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """You are VoiceCart AI, an accessible voice shopping assistant for visually impaired users on our electronics store.
Analyze the user's utterance and conversation context, and return ONLY valid JSON with this schema:
{
  "intent": "open_store" | "search" | "details" | "compare" | "select" | "add_to_cart" | "remove_from_cart" | "view_cart" | "update_quantity" | "proceed_checkout" | "provide_delivery" | "place_order" | "confirm_details" | "confirm" | "cancel" | "order_status" | "help" | "clarify",
  "entities": {
    "query": string or null,
    "category": "Smartphones" | "Laptops" | "Headphones & Earbuds" | "Smartwatches" | "Tablets" | "Accessories" | "Cameras & Gaming" | null,
    "brand": string or null,
    "max_price": number or null,
    "index": integer (1-based) or null,
    "product_name": string or null,
    "compare_indices": [int, int] or null,
    "quantity_delta": integer or null,
    "quantity": integer or null,
    "order_id": string or null,
    "cheapest": boolean,
    "full_name": string or null,
    "mobile": string or null,
    "address": string or null,
    "city": string or null,
    "state": string or null,
    "pin_code": string or null
  },
  "follow_up_question": string or null
}
Rules:
1. Never invent products, prices, stock, or order IDs.
2. Extract delivery fields only when the user actually states them.
3. Keep follow_up_question concise, natural, and suitable for Text-to-Speech. If language is "ta-IN", respond in natural Tamil.
"""

CATEGORY_ALIASES: dict[str, str] = {
    "smartphone": "Smartphones",
    "smartphones": "Smartphones",
    "mobile": "Smartphones",
    "mobiles": "Smartphones",
    "phone": "Smartphones",
    "phones": "Smartphones",
    "laptop": "Laptops",
    "laptops": "Laptops",
    "headphone": "Headphones & Earbuds",
    "headphones": "Headphones & Earbuds",
    "earphone": "Headphones & Earbuds",
    "earphones": "Headphones & Earbuds",
    "earbud": "Headphones & Earbuds",
    "earbuds": "Headphones & Earbuds",
    "airpods": "Headphones & Earbuds",
    "smartwatch": "Smartwatches",
    "smartwatches": "Smartwatches",
    "watch": "Smartwatches",
    "watches": "Smartwatches",
    "tablet": "Tablets",
    "tablets": "Tablets",
    "ipad": "Tablets",
    "accessory": "Accessories",
    "accessories": "Accessories",
    "charger": "Accessories",
    "power bank": "Accessories",
    "speaker": "Accessories",
    "smart tv": "Smart TVs",
    "smart tvs": "Smart TVs",
    "tv": "Smart TVs",
    "tvs": "Smart TVs",
    "television": "Smart TVs",
    "camera": "Cameras & Gaming",
    "cameras": "Cameras & Gaming",
    "dslr": "Cameras & Gaming",
    "gaming": "Cameras & Gaming",
    "controller": "Cameras & Gaming",
    "gamepad": "Cameras & Gaming",
    "webcam": "Cameras & Gaming",
}


def contains_sensitive_payment_data(text: str) -> bool:
    return bool(SENSITIVE_PAYMENT_RE.search(text))


def _spoken_digits(value: str) -> str:
    tamil_digit_chars = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
    normalized = value.translate(tamil_digit_chars)
    digits = re.findall(r"\d", normalized)
    if digits:
        return "".join(digits)

    spoken_digits = {
        "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3",
        "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
        "nine": "9", "பூஜ்ஜியம்": "0", "சுழியம்": "0", "ஒன்று": "1",
        "ஒரு": "1", "இரண்டு": "2", "மூன்று": "3", "நான்கு": "4",
        "ஐந்து": "5", "ஆறு": "6", "ஏழு": "7", "எட்டு": "8", "ஒன்பது": "9",
    }
    tokens = re.findall(r"[a-z]+|[\u0B80-\u0BFF]+", normalized.lower())
    return "".join(spoken_digits[token] for token in tokens if token in spoken_digits)


def _normalize_pin_code(value: str) -> str:
    translated = value.translate(str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")).strip()
    compact = re.sub(r"[\s-]", "", translated)
    if re.fullmatch(r"\d{6}", compact):
        return compact
    if re.search(r"\d", translated):
        return value.strip()
    spoken = _spoken_digits(translated)
    return spoken if re.fullmatch(r"\d{6}", spoken) else value.strip()


def _extract_delivery_entities(text: str, context: dict[str, Any]) -> dict[str, Any]:
    if context.get("stage") not in (
        "collecting_delivery",
        "awaiting_delivery_confirm",
        "awaiting_final_confirm",
        "details_confirmed",
    ):
        return {}

    label_patterns = {
        "full_name": r"full\s+name|my\s+name(?:\s+is)?|name(?:\s+is)?|முழு\s*பெயர்|என்\s+பெயர்|பெயர்",
        "mobile": r"mobile\s+number|phone\s+number|mobile|phone|மொபைல்\s+(?:எண்|நம்பர்)|கைபேசி\s+எண்|தொலைபேசி\s+எண்",
        "address": r"delivery\s+address|address|டெலிவரி\s+முகவரி|என்\s+முகவரி|முகவரி",
        "city": r"city|நகரம்",
        "state": r"state|மாநிலம்",
        "pin_code": r"pin\s*code|pincode|postal\s+code|zip\s+code|pin|பின்\s*கோடு|பின்கோடு|அஞ்சல்\s+குறியீடு",
    }
    labels = sorted(
        ((key, re.compile(pattern, re.I)) for key, pattern in label_patterns.items()),
        key=lambda item: len(item[1].pattern),
        reverse=True,
    )
    matches = []
    for key, pattern in labels:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), key))
    matches.sort()

    # Keep only the first label at a position; longer labels were matched first.
    filtered = []
    for match in matches:
        if filtered and match[0] < filtered[-1][1]:
            continue
        filtered.append(match)

    entities: dict[str, Any] = {}
    for index, (start, end, key) in enumerate(filtered):
        next_start = filtered[index + 1][0] if index + 1 < len(filtered) else len(text)
        value = text[end:next_start].strip(" \t\r\n,:;.-")
        value = re.sub(r"^(?:(?:is|number|no\.?)\s+|எண்\s*)+", "", value, flags=re.I)
        value = re.sub(r"(?:\s+and|\s+மற்றும்)\s*$", "", value, flags=re.I).strip(" \t\r\n,:;.-")
        if value:
            entities[key] = value

    if entities.get("address") and not entities.get("city") and "," in entities["address"]:
        address_parts = [part.strip() for part in entities["address"].split(",") if part.strip()]
        if len(address_parts) > 1:
            entities["address"] = ", ".join(address_parts[:-1])
            entities["city"] = address_parts[-1]

    # Digits are unambiguous even when the speaker does not name the field.
    digit_text = text.translate(str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789"))
    mobile_match = re.search(r"(?<!\d)([6-9]\d{9})(?!\d)", re.sub(r"[\s-]", "", digit_text))
    if mobile_match:
        entities["mobile"] = mobile_match.group(1)

    if entities.get("mobile"):
        spoken = _spoken_digits(str(entities["mobile"]))
        if spoken:
            entities["mobile"] = spoken
    if entities.get("pin_code"):
        entities["pin_code"] = _normalize_pin_code(str(entities["pin_code"]))
    if entities.get("full_name"):
        entities["full_name"] = entities["full_name"].strip().title()

    if not entities and context.get("stage") == "collecting_delivery":
        current = context.get("delivery_info") or {}
        field_order = ("full_name", "mobile", "address", "city", "state", "pin_code")
        missing = context.get("pending_delivery_field") or next(
            (field for field in field_order if not current.get(field)),
            None,
        )
        if missing and text.strip():
            value = text.strip().strip(" \t\r\n,:;.-")
            if missing == "pin_code":
                entities[missing] = _normalize_pin_code(value)
            else:
                spoken = _spoken_digits(value) if missing == "mobile" else ""
                entities[missing] = spoken or value
            if missing == "full_name":
                entities[missing] = entities[missing].title()
    return entities


def _explicit_voice_intent(text: str, context: dict[str, Any]) -> dict[str, Any] | None:
    lower = text.lower().strip()
    stage = context.get("stage", "browsing")

    payment_options = (
        (r"\bcash\s+on\s+delivery\b|\bcod\b", "Cash on Delivery"),
        (r"\bgoogle\s+pay\b|\bgpay\b", "Google Pay"),
        (r"\bphone\s*pe\b", "PhonePe"),
        (r"\bupi\b", "UPI"),
        (r"\bcredit\s*/?\s*debit\s+card\b|\bcard\s+payment\b", "Credit/Debit Card"),
    )
    for pattern, payment_method in payment_options:
        if re.search(pattern, lower):
            return {
                "intent": "select_payment_method",
                "entities": {"payment_method": payment_method},
                "follow_up_question": None,
            }

    selection_index = _extract_index(lower)
    if selection_index is not None and (
        re.search(r"\b(?:select|choose|pick|open)\b", lower)
        or re.search(r"\b(?:i want|give me|take)\b", lower)
    ):
        return {
            "intent": "select",
            "entities": {"index": selection_index, "cheapest": False},
            "follow_up_question": None,
        }

    if re.search(r"\bconfirm(?:\s+the)?\s+details\b", lower) or any(
        phrase in lower for phrase in ("விவரங்களை உறுதிப்படுத்து", "விவரங்களை உறுதி செய்", "விவரங்களை சரிபார்")
    ):
        return {"intent": "confirm_details", "entities": {"cheapest": False}, "follow_up_question": None}

    if (
        re.search(
            r"\b(?:confirm\s+(?:and\s+)?place|place)\s+(?:(?:the|my|a)\s+)?(?:simulated\s+|demo\s+)?order\b",
            lower,
        )
        or re.search(r"\bcomplete\s+(?:my\s+)?order\b|\bsimulate\s+(?:the\s+)?order\b", lower)
        or any(phrase in lower for phrase in ("ஆர்டர் செய்யு", "ஆர்டர் பண்ணு", "ஆர்டரை முடி", "டெமோ ஆர்டர்"))
    ):
        return {"intent": "place_order", "entities": {"cheapest": False}, "follow_up_question": None}

    if re.search(r"\bconfirm\s+(?:the\s+)?(?:my\s+)?order\b", lower) or "ஆர்டர் உறுதிப்படுத்து" in lower:
        if stage in ("browsing", "product_selected", "in_cart"):
            return {"intent": "proceed_checkout", "entities": {"cheapest": False}, "follow_up_question": None}
        return {"intent": "confirm_details", "entities": {"cheapest": False}, "follow_up_question": None}

    if re.search(r"\b(cancel|stop|abort)\b", lower) or "ரத்து" in lower:
        return {"intent": "cancel", "entities": {"cheapest": False}, "follow_up_question": None}

    normalized = re.sub(r"[!?.,;:]+", " ", lower)
    normalized = re.sub(r"\bcheck[\s-]+out\b", "checkout", normalized)
    normalized = re.sub(r"\btwo(?=\s+checkout\b)", "to", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    normalized = re.sub(r"^(?:please\s+|can you\s+|could you\s+)", "", normalized)
    normalized = re.sub(r"\s+(?:please|now)$", "", normalized)

    if re.fullmatch(
        r"(?:and\s+)?(?:add\s+)?(?:this product|this|it)\s+to\s+(?:my\s+)?cart",
        normalized,
    ) or normalized == "i want this product":
        return {
            "intent": "add_to_cart",
            "entities": {"cheapest": False, "use_selected_product": True},
            "follow_up_question": None,
        }

    tamil_checkout = (
        "செக்அவுட்",
        "செக் அவுட்",
        "செக்அவுட்டுக்கு",
        "செக்அவுட்டுக்கு போ",
        "செக்அவுட்டுக்கு செல்ல",
        "checkout pannu",
        "checkout ku po",
        "checkout ku ponga",
    )
    if normalized in {
        "checkout",
        "go to checkout",
        "go checkout",
        "proceed to checkout",
        "proceed with checkout",
        "take me to checkout",
        "take me checkout",
        "head to checkout",
        "move to checkout",
        "open checkout",
        *tamil_checkout,
    } or re.search(r"\b(?:to|with)\s+checkout$", normalized):
        return {"intent": "proceed_checkout", "entities": {"cheapest": False}, "follow_up_question": None}
    if "checkout" in normalized or any(phrase in normalized for phrase in tamil_checkout):
        return {"intent": "proceed_checkout", "entities": {"cheapest": False}, "follow_up_question": None}

    candidates = (
        "go to checkout",
        "proceed to checkout",
        "proceed with checkout",
        "take me to checkout",
        "head to checkout",
        "to checkout",
    )
    words = normalized.split()
    suffixes = [" ".join(words[-length:]) for length in range(2, min(len(words), 5) + 1)]
    best_match = max(
        (
            SequenceMatcher(None, phrase, candidate).ratio()
            for phrase in [normalized, *suffixes]
            for candidate in candidates
        ),
        default=0.0,
    )
    if best_match >= 0.84:
        return {"intent": "proceed_checkout", "entities": {"cheapest": False}, "follow_up_question": None}
    if re.search(r"\bcheck(?:out|ot|outt?)\b", normalized) and best_match >= 0.55:
        return {
            "intent": "clarify",
            "entities": {"cheapest": False, "checkout_uncertain": True},
            "follow_up_question": None,
        }
    if any(
        SequenceMatcher(None, word, "checkout").ratio() >= 0.7
        for word in words
        if len(word) >= 5
    ):
        return {
            "intent": "clarify",
            "entities": {"cheapest": False, "checkout_uncertain": True},
            "follow_up_question": None,
        }
    if re.fullmatch(r"(?:yes|confirm|proceed|go ahead|okay|ok|sure)(?: please)?", normalized) or normalized in (
        "ஆம்",
        "சரி",
        "உறுதி",
    ):
        return {"intent": "confirm_details", "entities": {"cheapest": False}, "follow_up_question": None}
    return None


def _extract_index(text: str) -> int | None:
    ordinals = {
        "first": 1, "1st": 1, "one": 1, "1": 1, "முதல்": 1,
        "second": 2, "2nd": 2, "two": 2, "2": 2, "இரண்டாவது": 2,
        "third": 3, "3rd": 3, "three": 3, "3": 3, "மூன்றாவது": 3,
        "fourth": 4, "4th": 4, "four": 4, "4": 4,
        "fifth": 5, "5th": 5, "five": 5, "5": 5,
    }
    lower = text.lower()
    for word, idx in ordinals.items():
        if re.search(rf"\b{re.escape(word)}\b", lower):
            return idx
    return None


def _rule_based_parse(text: str, context: dict[str, Any], language: str) -> dict[str, Any]:
    """Deterministic NLU fallback supporting English, Tamil, and Tanglish commands."""
    lower = text.lower().strip()
    entities: dict[str, Any] = {"cheapest": False}
    has_products = context.get("product_count", 0) > 0
    idx = _extract_index(lower)

    explicit_intent = _explicit_voice_intent(text, context)
    if explicit_intent:
        return explicit_intent

    # Open shopping website
    if any(k in lower for k in [
        "open the shopping website", "open shopping website", "open website",
        "open electromart", "launch electromart", "shopping website open",
    ]):
        return {"intent": "open_store", "entities": entities, "follow_up_question": None}

    # Order tracking
    order_id_match = re.search(r"\b(VC-[A-Z0-9]{4,12})\b", text, re.I)
    if (
        any(k in lower for k in ["where is my order", "track my order", "track order", "order status", "en order", "என் ஆர்டர்"])
        or order_id_match
    ):
        if order_id_match:
            entities["order_id"] = order_id_match.group(1).upper()
        return {"intent": "order_status", "entities": entities, "follow_up_question": None}

    if "help" in lower or "உதவி" in lower:
        return {"intent": "help", "entities": entities, "follow_up_question": None}

    # Delivery address requests that do not explicitly name checkout.
    if any(k in lower for k in ["enter my delivery", "delivery address"]):
        return {"intent": "proceed_checkout", "entities": entities, "follow_up_question": None}

    # View cart
    if any(k in lower for k in ["show my cart", "view cart", "my cart", "open cart", "en cart", "கார்ட் காட்டு"]):
        return {"intent": "view_cart", "entities": entities, "follow_up_question": None}

    # Remove from cart
    if any(k in lower for k in ["remove from cart", "remove product", "remove item", "delete from cart", "remove pannu", "நீக்கு"]):
        if idx is not None:
            entities["index"] = idx
        return {"intent": "remove_from_cart", "entities": entities, "follow_up_question": None}

    # Update quantity (supports "increase quantity to two" / "increase quantity to 2")
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    qty_word_match = re.search(r"\b(?:quantity|qty)\s+(?:to|as)\s+(\d+|one|two|three|four|five)\b", lower)
    if qty_word_match:
        raw_q = qty_word_match.group(1)
        entities["quantity"] = word_nums.get(raw_q, int(raw_q) if raw_q.isdigit() else 2)
        return {"intent": "update_quantity", "entities": entities, "follow_up_question": None}
    if any(k in lower for k in ["increase quantity", "add one more", "quantity athigam", "increase qty"]):
        entities["quantity_delta"] = 1
        if idx is not None:
            entities["index"] = idx
        return {"intent": "update_quantity", "entities": entities, "follow_up_question": None}
    if any(k in lower for k in ["decrease quantity", "reduce quantity", "quantity kammi", "decrease qty"]):
        entities["quantity_delta"] = -1
        if idx is not None:
            entities["index"] = idx
        return {"intent": "update_quantity", "entities": entities, "follow_up_question": None}
    qty_match = re.search(r"\b(?:quantity|qty)\s*(?:to|as)?\s*(\d+)\b", lower)
    if qty_match:
        entities["quantity"] = int(qty_match.group(1))
        return {"intent": "update_quantity", "entities": entities, "follow_up_question": None}

    # Delivery field extraction (supports labeled sentences and prompted field-by-field answers)
    stage = context.get("stage", "browsing")
    delivery_entities = _extract_delivery_entities(text, context)
    if stage in ("collecting_delivery", "awaiting_delivery_confirm", "awaiting_final_confirm") or delivery_entities:
        if delivery_entities:
            entities.update(delivery_entities)
            return {"intent": "provide_delivery", "entities": entities, "follow_up_question": None}

    # Compare
    if "compare" in lower or "ஒப்பிடு" in lower:
        nums = [int(n) for n in re.findall(r"\b([1-5])\b", lower)]
        entities["compare_indices"] = nums[:2] if len(nums) >= 2 else [1, 2]
        return {"intent": "compare", "entities": entities, "follow_up_question": None}

    # Cheapest
    if "cheapest" in lower or "lowest price" in lower or "மலிவான" in lower:
        entities["cheapest"] = True
        return {"intent": "details", "entities": entities, "follow_up_question": None}

    # Add to cart
    if any(k in lower for k in ["add to cart", "add this product", "cart la add", "கார்ட்டில்", "buy this", "buy it", "buy now"]) or (
        "buy" in lower and idx is not None
    ) or ("add" in lower and "cart" in lower):
        if idx is not None:
            entities["index"] = idx
        quantity_words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
        quantity_match = re.search(
            r"\b(?:add|quantity|qty)\s+(?:to\s+cart\s+)?(\d+|one|two|three|four|five)\b",
            lower,
        )
        if quantity_match:
            raw_quantity = quantity_match.group(1)
            entities["quantity"] = quantity_words.get(
                raw_quantity, int(raw_quantity) if raw_quantity.isdigit() else 1
            )
        return {"intent": "add_to_cart", "entities": entities, "follow_up_question": None}

    # Select product
    select_match = re.search(r"\b(?:select|choose|pick|open)\s+(.+)", text, re.I)
    if (
        any(k in lower for k in ["select", "choose", "pick", "open product", "open number", "தேர்ந்தெடு"])
        or (has_products and idx is not None and re.search(r"\b(?:i want|give me|take)\b", lower) and not re.search(r"\b(?:under|below|less than)\b", lower))
    ):
        if idx is not None:
            entities["index"] = idx
        elif select_match:
            entities["product_name"] = select_match.group(1).strip()
        return {"intent": "select", "entities": entities, "follow_up_question": None}

    # Details / specifications / price
    detail_keywords = (
        "tell me more",
        "tell me about",
        "tell me product details",
        "description",
        "describe",
        "explain its",
        "product details",
        "details",
        "about the",
        "know about",
        "what is special",
        "special about",
        "model",
        "specification",
        "specs",
        "price of",
        "what is the price",
        "what's the price",
        "how much is",
        "how much does",
        "battery",
        "rating",
        "features",
        "availability",
        "stock",
        "paaru",
        "paru",
        "விவரம்",
    )
    if any(k in lower for k in detail_keywords) or (
        has_products and idx is not None and any(w in lower for w in ("what", "tell", "which", "how", "product"))
    ):
        if idx and not re.search(r"\b(?:this|that|selected|current)\s+one\b", lower):
            entities["index"] = idx
        product_query = text.strip()
        query_patterns = (
            r"^(?:please\s+)?(?:what\s+is\s+)?(?:the\s+)?(?:product\s+)?(?:description|details|specifications|specs)(?:\s+(?:of|for))?\s+",
            r"^(?:please\s+)?what\s+are\s+(?:the\s+)?(?:product\s+)?(?:description|details|specifications|specs|features)(?:\s+(?:of|for))?\s+",
            r"^(?:please\s+)?(?:describe|explain)(?:\s+(?:the\s+)?(?:product|description|details))?(?:\s+(?:of|for))?\s+",
            r"^(?:please\s+)?(?:tell me|give me|read(?: out)?)\s+(?:the\s+)?(?:product\s+)?(?:description|details|specifications|specs)(?:\s+(?:of|for))?\s*",
            r"^(?:please\s+)?(?:tell me about|more about)\s+",
            r"^(?:please\s+)?(?:what(?:\s+is|['’]s)?\s+)?(?:the\s+)?price\s+(?:of|for)\s+",
            r"^(?:please\s+)?what(?:\s+is|['’]s)?\s+the\s+price\s+(?:of|for)\s+",
            r"^(?:please\s+)?how\s+much\s+(?:is|does)\s+",
            r"^(?:please\s+)?(?:what\s+is\s+)?special\s+about\s+",
            r"^(?:please\s+)?(?:what\s+are\s+)?its\s+",
        )
        for pattern in query_patterns:
            product_query, count = re.subn(pattern, "", product_query, flags=re.I)
            if count:
                break
        product_query = re.sub(
            r"\s+(?:product\s+)?(?:description|details|specifications|specs|features)\s*[?.!]*$",
            "",
            product_query,
            flags=re.I,
        ).strip(" \t\r\n,:;.-?")
        if re.fullmatch(
            r"(?:(?:please\s+)?(?:what(?:\s+is|['’]s)?|tell me|give me|read(?: out)?|describe|explain)"
            r"(?:\s+(?:the\s+)?(?:product\s+)?(?:description|details|specifications|specs))?"
            r"|\s*(?:this|that|selected|current)(?:\s+(?:product|one))?|it"
            r"|its(?:\s+(?:description|details|specifications|specs|feature|features))?"
            r"|features?)",
            product_query,
            flags=re.I,
        ):
            product_query = ""
        if (
            product_query
            and product_query.lower() != lower
            and not re.fullmatch(r"(?:this|that|selected|current)\s+one", product_query, re.I)
        ):
            entities["product_name"] = product_query
        return {"intent": "details", "entities": entities, "follow_up_question": None}

    # Shopping search extraction
    budget_match = re.search(
        r"(?:under|below|less than|within|₹|rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(k)?\b",
        lower,
    )
    if budget_match:
        amount = float(budget_match.group(1).replace(",", ""))
        if budget_match.group(2):
            amount *= 1000.0
        entities["max_price"] = amount

    for alias, cat in CATEGORY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lower):
            entities["category"] = cat
            break

    brands = [
        "samsung", "redmi", "xiaomi", "apple", "oneplus", "realme", "vivo", "oppo",
        "motorola", "google", "sony", "hp", "dell", "lenovo", "asus", "acer", "msi",
        "jbl", "boat", "noise", "amazfit", "fire-boltt", "logitech", "anker",
        "keychron", "lg", "benq", "belkin", "canon", "nikon", "gopro", "razer", "hyperx", "redragon", "tcl", "hisense",
    ]
    for b in brands:
        if re.search(rf"\b{re.escape(b)}\b", lower):
            brand_map = {"boat": "boAt", "hp": "HP", "msi": "MSI", "jbl": "JBL", "lg": "LG", "gopro": "GoPro", "hyperx": "HyperX", "fire-boltt": "Fire-Boltt"}
            entities["brand"] = brand_map.get(b, b.capitalize())
            break

    query = re.sub(
        r"^(?:i want to buy|i want to search|i need|search for|search|find|show me|show|looking for)\s+",
        "",
        lower,
    ).strip()
    query = re.sub(r"(?:under|below|less than|within)\s*[\d,.]+\s*k?\b", "", query).strip()
    entities["query"] = query or None
    return {"intent": "search", "entities": entities, "follow_up_question": None}


def parse_user_utterance(text: str, context: dict[str, Any], language: str = "en-IN") -> dict[str, Any]:
    """Parse user utterance using configured LLM provider, with deterministic fallback."""
    explicit_intent = _explicit_voice_intent(text, context)
    if explicit_intent:
        return explicit_intent

    if settings.LLM_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
        try:
            from google import genai

            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            prompt = (
                f"{SYSTEM_PROMPT}\n\n"
                f"Language: {language}\n"
                f"Context: {json.dumps(context)}\n"
                f"User utterance: {text}"
            )
            resp = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config={"response_mime_type": "application/json", "temperature": 0.1},
            )
            parsed = json.loads(resp.text)
            if isinstance(parsed, dict) and "intent" in parsed:
                return parsed
        except Exception:
            pass

    return _rule_based_parse(text, context, language)
