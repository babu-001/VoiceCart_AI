"""Pydantic models for VoiceCart AI electronics store, cart, delivery, and orders."""
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


LanguageCode = Literal["en-IN", "ta-IN"]
PaymentMethod = Literal["Cash on Delivery", "UPI", "Google Pay", "PhonePe", "Credit/Debit Card"]

CATEGORIES = (
    "Smartphones",
    "Laptops",
    "Headphones & Earbuds",
    "Smart TVs",
    "Smartwatches",
    "Tablets",
    "Accessories",
    "Cameras & Gaming",
)


class VoiceTurnRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=64)
    conversation_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    text: str = Field(..., min_length=1, max_length=2000)
    language: LanguageCode = "en-IN"


class Product(BaseModel):
    id: str
    name: str
    category: str
    brand: str
    description: str
    price: float
    currency: str = "INR"
    stock: int = 0
    rating: float = 4.3
    review_count: int = 0
    is_featured: bool = False
    is_bestseller: bool = False
    image_url: str
    specs: dict[str, str] = Field(default_factory=dict)


class AdminLoginRequest(BaseModel):
    email: str = Field(..., min_length=1, max_length=254)
    password: str = Field(..., min_length=1, max_length=1024)


class UserLoginRequest(BaseModel):
    email: Optional[str] = Field(default=None, min_length=1, max_length=254)
    username: Optional[str] = Field(default=None, min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=1024)

    @model_validator(mode="after")
    def require_identity(self) -> "UserLoginRequest":
        if not self.email and not self.username:
            raise ValueError("Enter your email address.")
        return self


class UserRegistrationRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=150)
    email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=12, max_length=1024)
    confirm_password: str = Field(..., min_length=12, max_length=1024)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter your full name.")
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def passwords_match(self) -> "UserRegistrationRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class AdminProductInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    brand: str = Field(..., min_length=1, max_length=100)
    category: str = Field(..., min_length=1, max_length=80)
    description: str = Field(..., min_length=1, max_length=5000)
    price: float = Field(..., gt=0, le=100_000_000, allow_inf_nan=False)
    stock: int = Field(..., ge=0, le=1_000_000)

    @field_validator("name", "brand", "category", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        if value not in CATEGORIES:
            raise ValueError("Choose a supported product category.")
        return value


class DeliveryInfo(BaseModel):
    full_name: Optional[str] = None
    mobile: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pin_code: Optional[str] = None


class CartItem(BaseModel):
    product: Product
    quantity: int = Field(default=1, ge=1)
    line_total: float = 0.0


class CartSummary(BaseModel):
    session_id: str
    items: list[CartItem] = Field(default_factory=list)
    subtotal: float = 0.0
    tax: float = 0.0
    shipping: float = 0.0
    total: float = 0.0
    item_count: int = 0


class OrderRecord(BaseModel):
    order_id: str
    session_id: str
    customer_name: str
    phone: str
    delivery_address: str
    delivery_info: DeliveryInfo = Field(default_factory=DeliveryInfo)
    items: list[CartItem] = Field(default_factory=list)
    subtotal: float
    total: float
    payment_method: str = "Not recorded"
    status: str = "Simulated Order Placed"
    created_at: str


class CheckoutState(BaseModel):
    session_id: str
    selected_product: Optional[Product] = None
    cart: CartSummary
    delivery_info: DeliveryInfo = Field(default_factory=DeliveryInfo)
    payment_method: Optional[PaymentMethod] = None
    pending_delivery_field: Optional[str] = None
    delivery_confirmed: bool = False
    order_confirmed: bool = False
    latest_order: Optional[OrderRecord] = None
    stage: Literal[
        "browsing",
        "product_selected",
        "in_cart",
        "collecting_delivery",
        "awaiting_delivery_confirm",
        "awaiting_final_confirm",
        "details_confirmed",
        "payment_selected",
        "order_placed",
    ] = "browsing"


class VoiceTurnResponse(BaseModel):
    session_id: str
    intent: str
    spoken_response: str
    display_response: str
    language: LanguageCode
    products: list[Product] = Field(default_factory=list)
    checkout_state: CheckoutState
    orders: list[OrderRecord] = Field(default_factory=list)
    extracted_entities: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool = False
    warning: Optional[str] = None
    browser_action: Optional[str] = None


class PreferencesUpdate(BaseModel):
    language: Optional[LanguageCode] = None
    speech_rate: Optional[float] = Field(default=None, ge=0.6, le=2.0)


class DeliverySaveRequest(BaseModel):
    session_id: str = "default"
    delivery_info: DeliveryInfo
    consent_to_save: bool = False


class CartAddRequest(BaseModel):
    product_id: str
    quantity: int = Field(default=1, ge=1)


class CartQuantityRequest(BaseModel):
    quantity: int = Field(..., ge=0)


class CheckoutDetailsRequest(BaseModel):
    delivery_info: DeliveryInfo


class PaymentSelectionRequest(BaseModel):
    payment_method: PaymentMethod


class CheckoutPlaceRequest(BaseModel):
    delivery_info: DeliveryInfo
    payment_method: PaymentMethod
    confirmed: bool = False
