"""VoiceCart AI FastAPI backend + ElectroMart Playwright automation bridge."""
from __future__ import annotations

import os
import re
import logging
import hashlib
import hmac
import secrets
import time
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from PIL import Image, ImageOps, UnidentifiedImageError

from app.admin_auth import (
    ADMIN_COOKIE_NAME,
    ADMIN_SESSION_SECONDS,
    admin_configuration_ready,
    create_password_hash,
    create_admin_token,
    require_admin,
    verify_password,
)
from app.config import settings
from app.database import Database
from app.models import (
    CATEGORIES,
    AdminLoginRequest,
    AdminProductInput,
    UserLoginRequest,
    UserRegistrationRequest,
    CartAddRequest,
    CartQuantityRequest,
    CheckoutDetailsRequest,
    CheckoutPlaceRequest,
    DeliveryInfo,
    DeliverySaveRequest,
    PaymentSelectionRequest,
    PreferencesUpdate,
    Product,
    VoiceTurnRequest,
    VoiceTurnResponse,
)
from app.services.browser_automation import browser_controller
from app.services.checkout_service import (
    DELIVERY_FIELD_LABELS,
    delivery_field_issue,
    format_cart_price_breakdown,
    format_delivery_readback,
    format_recognized_details,
)
from app.services.llm_service import contains_sensitive_payment_data, parse_user_utterance
from app.services.session_service import ShoppingSession, session_manager
from app.services.tts_service import normalize_for_speech
from app.user_auth import (
    USER_COOKIE_NAME,
    USER_SESSION_SECONDS,
    create_user_token,
    read_user_session,
    require_user,
)
from app.auth_common import validate_request_origin

app = FastAPI(title="VoiceCart AI & ElectroMart API", version="3.0.0")
logger = logging.getLogger(__name__)
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
MAX_PRODUCT_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PRODUCT_IMAGE_PIXELS = 25_000_000
IMAGE_TYPES = {
    "image/jpeg": (".jpg", "JPEG", lambda data: data.startswith(b"\xff\xd8\xff")),
    "image/png": (".png", "PNG", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": (
        ".webp",
        "WEBP",
        lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    ),
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

db = Database()


@app.exception_handler(RequestValidationError)
async def sanitize_auth_validation_errors(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    if request.url.path in {
        "/api/user/register",
        "/api/user/login",
        "/api/admin/login",
    }:
        errors = [
            {key: value for key, value in error.items() if key != "input"}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content=jsonable_encoder({"detail": errors}))
    from fastapi.exception_handlers import request_validation_exception_handler

    return await request_validation_exception_handler(request, exc)


def _is_local_request(request: Request) -> bool:
    return (request.url.hostname or "").lower() in {"localhost", "127.0.0.1", "::1"}


def _set_admin_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        ADMIN_COOKIE_NAME,
        token,
        max_age=ADMIN_SESSION_SECONDS,
        httponly=True,
        secure=not _is_local_request(request),
        samesite="strict",
        path="/",
    )


def _set_user_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        USER_COOKIE_NAME,
        token,
        max_age=USER_SESSION_SECONDS,
        httponly=True,
        secure=not _is_local_request(request),
        samesite="strict",
        path="/",
    )


def _delete_auth_cookie(response: Response, request: Request, cookie_name: str) -> None:
    response.delete_cookie(
        cookie_name,
        path="/",
        secure=not _is_local_request(request),
        httponly=True,
        samesite="strict",
    )


def _authenticated_user(request: Request) -> dict[str, str]:
    user = require_user(request)
    if not db.auth_session_is_active(user["session_id"], user["id"], "user"):
        raise HTTPException(status_code=401, detail="User authentication required.")
    user.pop("session_id")
    return user


def _authenticated_admin(request: Request) -> dict[str, str]:
    admin = require_admin(request)
    if (
        not db.auth_session_is_active(admin["session_id"], admin["id"], "admin")
        or not db.get_admin_by_id(admin["id"])
    ):
        raise HTTPException(status_code=401, detail="Admin authentication required.")
    admin.pop("session_id")
    return admin


def _auth_client_key(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    return hashlib.sha256(host.encode("utf-8")).hexdigest()


def _check_admin_rate_limit(action: str, client_key: str) -> None:
    retry_after = db.auth_rate_limit_remaining(action, client_key)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def _record_admin_failure(action: str, client_key: str) -> None:
    db.record_auth_failure(action, client_key, max_attempts=5, window_seconds=15 * 60)


def _revoke_presented_sessions(request: Request) -> None:
    for read_session in (read_user_session,):
        try:
            session = read_session(request)
        except HTTPException:
            continue
        db.revoke_auth_session(session["session_id"])
    try:
        session = require_admin(request)
    except HTTPException:
        return
    db.revoke_auth_session(session["session_id"])


def _clear_auth_cookies(request: Request, response: Response) -> None:
    _revoke_presented_sessions(request)
    _delete_auth_cookie(response, request, USER_COOKIE_NAME)
    _delete_auth_cookie(response, request, ADMIN_COOKIE_NAME)


def _authorize_user_session(session_id: str, user: dict[str, str]) -> None:
    if not session_id or len(session_id) > 128:
        raise HTTPException(status_code=400, detail="Invalid user session.")
    if not db.claim_user_session(session_id, user["id"]):
        raise HTTPException(status_code=403, detail="This shopping session belongs to another user.")


def _remove_uploaded_image(image_url: str) -> None:
    match = re.fullmatch(r"/uploads/([a-f0-9]{32})\.(jpg|png|webp)", image_url)
    if not match:
        return
    image_path = UPLOAD_DIR / f"{match.group(1)}.{match.group(2)}"
    try:
        image_path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove managed product image %s", image_path)


async def _store_product_image(image: UploadFile) -> str:
    image_type = IMAGE_TYPES.get(image.content_type or "")
    if not image_type:
        raise HTTPException(status_code=400, detail="Upload a JPEG, PNG, or WebP product image.")
    content = await image.read(MAX_PRODUCT_IMAGE_BYTES + 1)
    if len(content) > MAX_PRODUCT_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Product images must be 5 MB or smaller.")
    extension, image_format, has_valid_signature = image_type
    if not has_valid_signature(content):
        raise HTTPException(status_code=400, detail="The uploaded file is not a valid supported image.")
    try:
        with Image.open(BytesIO(content)) as decoded:
            if decoded.format != image_format or decoded.width * decoded.height > MAX_PRODUCT_IMAGE_PIXELS:
                raise HTTPException(status_code=400, detail="The uploaded image format or dimensions are invalid.")
            if getattr(decoded, "is_animated", False):
                raise HTTPException(status_code=400, detail="Animated product images are not supported.")
            decoded.verify()
        with Image.open(BytesIO(content)) as decoded:
            decoded.load()
            normalized = ImageOps.exif_transpose(decoded)
            mode = "RGB" if image_format == "JPEG" else "RGBA"
            normalized = normalized.convert(mode)
            normalized_bytes = BytesIO()
            save_options = {"quality": 90, "optimize": True} if image_format == "JPEG" else {}
            if image_format == "WEBP":
                save_options = {"quality": 90}
            normalized.save(normalized_bytes, format=image_format, **save_options)
            content = normalized_bytes.getvalue()
    except HTTPException:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise HTTPException(status_code=400, detail="The uploaded file is not a valid supported image.") from exc
    filename = f"{uuid.uuid4().hex}{extension}"
    image_path = UPLOAD_DIR / filename
    try:
        image_path.write_bytes(content)
    except OSError as exc:
        logger.exception("Could not save uploaded product image")
        raise HTTPException(status_code=500, detail="Could not save the product image.") from exc
    return f"/uploads/{filename}"


def _validate_admin_product(
    name: str, brand: str, category: str, description: str, price: float, stock: int
) -> dict:
    try:
        return AdminProductInput.model_validate(
            {
                "name": name,
                "brand": brand,
                "category": category,
                "description": description,
                "price": price,
                "stock": stock,
            }
        ).model_dump()
    except ValidationError as exc:
        messages = "; ".join(error["msg"] for error in exc.errors())
        raise HTTPException(status_code=422, detail=messages) from exc


@app.post("/api/user/register")
def register_user(
    body: UserRegistrationRequest, request: Request, response: Response
) -> dict:
    validate_request_origin(request)
    if len(settings.USER_SESSION_SECRET.encode("utf-8")) < 32:
        raise HTTPException(
            status_code=503,
            detail="User authentication is not configured. Set USER_SESSION_SECRET to a random secret of at least 32 bytes.",
        )
    try:
        user = db.create_user_account(
            body.full_name, body.email, create_password_hash(body.password)
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _clear_auth_cookies(request, response)
    return user


@app.post("/api/user/login")
def user_login(body: UserLoginRequest, request: Request, response: Response) -> dict:
    validate_request_origin(request)
    if len(settings.USER_SESSION_SECRET.encode("utf-8")) < 32:
        raise HTTPException(
            status_code=503,
            detail="User authentication is not configured.",
        )
    user = db.get_user_by_identity(body.email or body.username or "")
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user["password_hash"].startswith("$argon2"):
        db.update_user_password_hash(user["id"], create_password_hash(body.password))
    _clear_auth_cookies(request, response)
    session_id = db.create_auth_session(
        user["id"], "user", int(time.time()) + USER_SESSION_SECONDS
    )
    _set_user_cookie(
        response,
        request,
        create_user_token(
            user["id"],
            user["username"],
            session_id,
            user.get("full_name") or "",
            user.get("email") or "",
        ),
    )
    return {
        "id": user["id"],
        "username": user["username"],
        "full_name": user.get("full_name") or "",
        "email": user.get("email") or "",
    }


@app.post("/api/user/logout")
def user_logout(request: Request, response: Response) -> dict:
    validate_request_origin(request)
    try:
        session = read_user_session(request)
        db.revoke_auth_session(session["session_id"])
    except HTTPException:
        pass
    _delete_auth_cookie(response, request, USER_COOKIE_NAME)
    return {"ok": True}


@app.get("/api/user/session")
def get_user_session(user: dict[str, str] = Depends(_authenticated_user)) -> dict[str, str]:
    return user


@app.post("/api/admin/login")
def admin_login(body: AdminLoginRequest, request: Request, response: Response) -> dict:
    validate_request_origin(request)
    if not admin_configuration_ready():
        raise HTTPException(
            status_code=503,
            detail="Set ADMIN_EMAIL, ADMIN_PASSWORD, and ADMIN_SESSION_SECRET to configure admin authentication.",
        )
    client_key = _auth_client_key(request)
    _check_admin_rate_limit("admin_login", client_key)
    configured_email = settings.ADMIN_EMAIL.strip().lower()
    identity = body.email.strip().lower()
    admin = db.get_admin_by_identity(configured_email)
    if (
        not hmac.compare_digest(
            identity.encode("utf-8"), configured_email.encode("utf-8")
        )
        or not admin
        or not verify_password(body.password, admin["password_hash"])
    ):
        _record_admin_failure("admin_login", client_key)
        raise HTTPException(status_code=401, detail="Invalid admin credentials.")
    db.clear_auth_rate_limit("admin_login", client_key)
    _clear_auth_cookies(request, response)
    session_id = db.create_auth_session(
        admin["id"], "admin", int(time.time()) + ADMIN_SESSION_SECONDS
    )
    _set_admin_cookie(
        response,
        request,
        create_admin_token(admin["id"], admin["username"], session_id),
    )
    return {
        "id": admin["id"],
        "full_name": admin["full_name"],
        "email": admin.get("email") or "",
    }


@app.post("/api/admin/logout")
def admin_logout(request: Request, response: Response) -> dict:
    validate_request_origin(request)
    try:
        session = require_admin(request)
        db.revoke_auth_session(session["session_id"])
    except HTTPException:
        pass
    _delete_auth_cookie(response, request, ADMIN_COOKIE_NAME)
    return {"ok": True}


@app.get("/api/admin/session")
def get_admin_session(admin: dict[str, str] = Depends(_authenticated_admin)) -> dict:
    return admin


@app.get("/api/admin/products")
def list_admin_products(
    q: Optional[str] = None,
    category: Optional[str] = None,
    admin: dict[str, str] = Depends(_authenticated_admin),
) -> dict:
    total_count = db.count_products(query=q, category=category)
    products = db.search_products(
        query=q, category=category, sort="popularity", limit=1000, offset=0
    )
    return {
        "categories": list(CATEGORIES),
        "total_count": total_count,
        "products": [product.model_dump() for product in products],
    }


@app.post("/api/admin/products")
async def create_admin_product(
    name: str = Form(...),
    brand: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    price: float = Form(...),
    stock: int = Form(...),
    image: Optional[UploadFile] = File(default=None),
    admin: dict[str, str] = Depends(_authenticated_admin),
) -> dict:
    product_data = _validate_admin_product(name, brand, category, description, price, stock)
    if image is None:
        raise HTTPException(status_code=400, detail="Upload a product image.")
    image_url = await _store_product_image(image)
    product_data["image_url"] = image_url
    try:
        return db.add_product(product_data).model_dump()
    except ValueError as exc:
        _remove_uploaded_image(image_url)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:
        _remove_uploaded_image(image_url)
        logger.exception("Could not create admin product")
        raise


@app.put("/api/admin/products/{product_id}")
async def update_admin_product(
    product_id: str,
    name: str = Form(...),
    brand: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    price: float = Form(...),
    stock: int = Form(...),
    image: Optional[UploadFile] = File(default=None),
    admin: dict[str, str] = Depends(_authenticated_admin),
) -> dict:
    product_data = _validate_admin_product(name, brand, category, description, price, stock)
    existing = db.get_product(product_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Product not found.")
    uploaded_image = await _store_product_image(image) if image else None
    product_data["image_url"] = uploaded_image or existing.image_url
    try:
        updated = db.update_product(product_id, product_data)
    except KeyError as exc:
        if uploaded_image:
            _remove_uploaded_image(uploaded_image)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        if uploaded_image:
            _remove_uploaded_image(uploaded_image)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:
        if uploaded_image:
            _remove_uploaded_image(uploaded_image)
        logger.exception("Could not update admin product %s", product_id)
        raise
    if uploaded_image:
        _remove_uploaded_image(existing.image_url)
    return updated.model_dump()


@app.delete("/api/admin/products/{product_id}")
def delete_admin_product(
    product_id: str, admin: dict[str, str] = Depends(_authenticated_admin)
) -> dict:
    product = db.delete_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    _remove_uploaded_image(product.image_url)
    return {"deleted": product_id}


def _browser_enabled() -> bool:
    return os.getenv("ELECTROMART_BROWSER_AUTOMATION", "true").strip().lower() == "true"


def _msg(en: str, ta: str, language: str) -> str:
    return ta if language == "ta-IN" else en


def _invalidate_delivery_confirmation(session: ShoppingSession) -> None:
    checkout = session.checkout
    checkout.delivery_confirmed = False
    checkout.order_confirmed = False
    checkout.pending_delivery_field = None
    if checkout.stage in (
        "collecting_delivery",
        "awaiting_delivery_confirm",
        "awaiting_final_confirm",
        "details_confirmed",
        "payment_selected",
    ):
        checkout.stage = "in_cart"
    checkout.payment_method = None


def _find_product_by_name(products: list[Product], name: str) -> Optional[Product]:
    if not name.strip():
        return None
    available = {product.id: product for product in products}
    for product in db.search_products(query=name, limit=24):
        if product.id in available:
            return available[product.id]
    return None


def _find_products_in_current_results(
    products: list[Product], name: str
) -> list[Product]:
    result_ids = {
        product.id
        for product in db.search_products(query=name, limit=24)
    }
    return [product for product in products if product.id in result_ids]


def _format_product_summary(products: list[Product], language: str) -> str:
    if not products:
        return _msg("No matching products were found on ElectroMart.", "பொருத்தமான பொருட்கள் எதுவும் கிடைக்கவில்லை.", language)
    parts = []
    for i, p in enumerate(products, start=1):
        if language == "ta-IN":
            parts.append(f"பொருள் {i}: {p.name}, விலை ₹{int(p.price)}")
        else:
            parts.append(f"Product {i} is {p.name}, priced at ₹{int(p.price)}")
    if language == "ta-IN":
        return f"மொத்தம் {len(products)} பொருட்கள் கிடைத்தன. " + ". ".join(parts) + ". எதைத் தேர்ந்தெடுக்க விரும்புகிறீர்கள்?"
    return f"I found {len(products)} products on ElectroMart. " + ". ".join(parts) + ". Would you like details or to select one?"


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "store": "ElectroMart",
        "electromart_url": browser_controller.store_url,
        "categories": list(CATEGORIES),
        "llm_provider": settings.LLM_PROVIDER,
        "gemini_configured": bool(settings.GEMINI_API_KEY),
    }


@app.get("/api/preferences")
def get_preferences() -> dict:
    return db.get_preferences()


@app.post("/api/preferences")
def update_preferences(body: PreferencesUpdate) -> dict:
    return db.update_preferences(language=body.language, speech_rate=body.speech_rate)


@app.get("/api/products")
def list_products(
    category: Optional[str] = None,
    q: Optional[str] = None,
    brand: Optional[str] = None,
    max_price: Optional[float] = None,
    sort: str = "popularity",
    limit: int = 24,
    offset: int = 0,
    include_highlights: bool = False,
) -> dict:
    total_count = db.count_products(query=q, category=category, brand=brand, max_price=max_price)
    products = db.search_products(
        query=q,
        category=category,
        brand=brand,
        max_price=max_price,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    payload = {
        "categories": list(CATEGORIES),
        "brands": db.get_brands(category),
        "total_count": total_count,
        "has_more": (offset + len(products)) < total_count,
        "products": [p.model_dump() for p in products],
    }
    if include_highlights:
        payload["featured"] = [p.model_dump() for p in db.get_featured_products(limit=6)]
        payload["bestsellers"] = [p.model_dump() for p in db.get_bestseller_products(limit=6)]
    return payload


@app.get("/api/products/{product_id}")
def get_product_detail(product_id: str) -> dict:
    product = db.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    return product.model_dump()


@app.get("/api/cart/{session_id}")
def get_cart(session_id: str, user: dict[str, str] = Depends(_authenticated_user)) -> dict:
    _authorize_user_session(session_id, user)
    return db.get_cart(session_id).model_dump()


@app.post("/api/cart/{session_id}/items")
def add_cart_item(
    session_id: str, body: CartAddRequest, user: dict[str, str] = Depends(_authenticated_user)
) -> dict:
    _authorize_user_session(session_id, user)
    try:
        cart = db.add_to_cart(session_id, body.product_id, body.quantity)
        session = session_manager.get(session_id)
        session.checkout.cart = cart
        _invalidate_delivery_confirmation(session)
        if session.checkout.stage in ("browsing", "product_selected", "order_placed"):
            session.checkout.stage = "in_cart"
        return cart.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/cart/{session_id}/items/{product_id}")
def update_cart_item(
    session_id: str,
    product_id: str,
    body: CartQuantityRequest,
    user: dict[str, str] = Depends(_authenticated_user),
) -> dict:
    _authorize_user_session(session_id, user)
    try:
        cart = db.update_cart_quantity(session_id, product_id, body.quantity)
        session = session_manager.get(session_id)
        session.checkout.cart = cart
        _invalidate_delivery_confirmation(session)
        return cart.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/cart/{session_id}/items/{product_id}")
def delete_cart_item(
    session_id: str, product_id: str, user: dict[str, str] = Depends(_authenticated_user)
) -> dict:
    _authorize_user_session(session_id, user)
    cart = db.remove_from_cart(session_id, product_id)
    session = session_manager.get(session_id)
    session.checkout.cart = cart
    _invalidate_delivery_confirmation(session)
    return cart.model_dump()


@app.get("/api/delivery/{profile_id}")
def get_saved_delivery(
    profile_id: str, user: dict[str, str] = Depends(_authenticated_user)
) -> dict:
    _authorize_user_session(profile_id, user)
    info = db.load_delivery_profile(profile_id)
    return {"found": info is not None, "delivery_info": info.model_dump() if info else None}


@app.post("/api/delivery/save")
def save_delivery(
    body: DeliverySaveRequest, user: dict[str, str] = Depends(_authenticated_user)
) -> dict:
    _authorize_user_session(body.session_id, user)
    if not body.consent_to_save:
        raise HTTPException(status_code=400, detail="User consent is required to save delivery details.")
    db.save_delivery_profile(body.session_id, body.delivery_info)
    return {"saved": True, "profile_id": body.session_id}


@app.post("/api/checkout/{session_id}/details")
def save_checkout_details(
    session_id: str,
    body: CheckoutDetailsRequest,
    user: dict[str, str] = Depends(_authenticated_user),
) -> dict:
    _authorize_user_session(session_id, user)
    issue = delivery_field_issue(body.delivery_info)
    if issue:
        raise HTTPException(
            status_code=400,
            detail=f"Valid {issue.replace('_', ' ')} is required before continuing.",
        )
    cart = db.get_cart(session_id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")
    sessions = session_manager.for_cart_session(session_id)
    if not sessions:
        sessions = [session_manager.get(session_id)]
    for session in sessions:
        session.checkout.delivery_info = body.delivery_info
        session.checkout.delivery_confirmed = True
        session.checkout.pending_delivery_field = None
        session.checkout.stage = "details_confirmed"
    return {"delivery_info": body.delivery_info.model_dump(), "stage": "details_confirmed"}


@app.post("/api/checkout/{session_id}/payment")
def select_checkout_payment(
    session_id: str,
    body: PaymentSelectionRequest,
    user: dict[str, str] = Depends(_authenticated_user),
) -> dict:
    _authorize_user_session(session_id, user)
    cart = db.get_cart(session_id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")
    sessions = session_manager.for_cart_session(session_id)
    if not sessions:
        sessions = [session_manager.get(session_id)]
    ready_sessions = [
        session
        for session in sessions
        if session.checkout.delivery_confirmed
        and not delivery_field_issue(session.checkout.delivery_info)
    ]
    if not ready_sessions:
        raise HTTPException(
            status_code=400,
            detail="Complete and confirm valid customer details before choosing a payment method.",
        )
    for session in ready_sessions:
        session.checkout.payment_method = body.payment_method
        session.checkout.stage = "payment_selected"
    return {"payment_method": body.payment_method, "stage": "payment_selected"}


@app.get("/api/orders/{session_id}")
def list_orders(
    session_id: str, user: dict[str, str] = Depends(_authenticated_user)
) -> dict:
    _authorize_user_session(session_id, user)
    orders = db.get_orders(session_id)
    return {"orders": [o.model_dump() for o in orders]}


@app.get("/api/orders/track/{order_id}")
def track_order(order_id: str, user: dict[str, str] = Depends(_authenticated_user)) -> dict:
    order = db.get_order_by_id(order_id)
    if not order or not db.user_owns_session(order.session_id, user["id"]):
        raise HTTPException(status_code=404, detail="Order not found.")
    return order.model_dump()


@app.post("/api/checkout/{session_id}/place")
def place_order_endpoint(
    session_id: str,
    body: CheckoutPlaceRequest,
    user: dict[str, str] = Depends(_authenticated_user),
) -> dict:
    _authorize_user_session(session_id, user)
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Explicit user confirmation is required before placing an order.")
    issue = delivery_field_issue(body.delivery_info)
    if issue:
        raise HTTPException(
            status_code=400,
            detail=f"Valid {issue.replace('_', ' ')} is required before placing an order.",
        )
    try:
        order = db.create_order(session_id, body.delivery_info, body.payment_method)
        sessions = session_manager.for_cart_session(session_id)
        if not sessions:
            sessions = [session_manager.get(session_id)]
        updated_cart = db.get_cart(session_id)
        for session in sessions:
            session.checkout.delivery_info = body.delivery_info
            session.checkout.payment_method = body.payment_method
            session.checkout.delivery_confirmed = True
            session.checkout.order_confirmed = True
            session.checkout.latest_order = order
            session.checkout.cart = updated_cart
            session.checkout.stage = "order_placed"
        return {"order": order.model_dump(), "cart": updated_cart.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/voice/turn", response_model=VoiceTurnResponse)
async def voice_turn(
    req: VoiceTurnRequest,
    request: Request,
    user: dict[str, str] = Depends(_authenticated_user),
) -> VoiceTurnResponse:
    _authorize_user_session(req.session_id, user)
    if _browser_enabled():
        await browser_controller.sync_user_session(
            request.cookies.get(USER_COOKIE_NAME, ""), req.session_id
        )
    conversation_id = (
        f"{user['id']}:{req.conversation_id}" if req.conversation_id else req.session_id
    )
    session = session_manager.get(conversation_id)
    session.checkout.session_id = req.session_id
    session.checkout.cart = db.get_cart(req.session_id)
    lang = req.language

    if contains_sensitive_payment_data(req.text):
        reply = _msg(
            "For your security, never share OTP, CVV, UPI PIN, or payment passwords. VoiceCart AI never processes real payments.",
            "உங்கள் பாதுகாப்பிற்காக OTP, CVV, UPI PIN அல்லது கடவுச்சொல்லைப் பகிர வேண்டாம்.",
            lang,
        )
        return VoiceTurnResponse(
            session_id=req.session_id,
            intent="security_warning",
            spoken_response=normalize_for_speech(reply, lang),
            display_response=reply,
            language=lang,
            products=[],
            checkout_state=session.checkout,
            orders=[],
        )

    session.add_turn("user", req.text)
    parsed = parse_user_utterance(req.text, session.to_llm_context(), language=lang)
    intent = parsed.get("intent", "clarify")
    entities = parsed.get("entities") or {}
    mentions_mobile = re.search(
        r"\b(?:mobile|phone)(?:\s+number)?\b|மொபைல்|கைபேசி|தொலைபேசி",
        req.text,
        re.IGNORECASE,
    )
    mentions_pin = re.search(
        r"\b(?:pin\s*code|pincode|postal\s+code|zip\s+code|pin)\b|பின்\s*கோடு|பின்கோடு|அஞ்சல்\s+குறியீடு",
        req.text,
        re.IGNORECASE,
    )
    if mentions_mobile and not mentions_pin:
        entities.pop("pin_code", None)
    warning = None
    requires_confirmation = False
    browser_action = None
    response_products: list[Product] = []

    if intent == "help":
        reply = _msg(
            "You can say: Open the shopping website, Search for Samsung mobile phones, Select the first Samsung mobile, Add this product to cart, Proceed to checkout, Confirm details, Place order, or Track my order.",
            "நீங்கள் 'ஷாப்பிங் இணையதளத்தைத் திற', 'சாம்சங் மொபைல் தேடு', 'முதல் பொருளைத் தேர்ந்தெடு', 'கார்ட்டில் சேர்', 'செக்அவுட்டுக்கு செல்ல', 'விவரங்களை உறுதிப்படுத்து', அல்லது 'Place order' எனக் கூறலாம்.",
            lang,
        )

    elif intent == "open_store":
        browser_action = "open_store"
        if _browser_enabled():
            res = await browser_controller.open_store()
            if not res.get("ok"):
                warning = res.get("error", "Could not open ElectroMart in browser.")
                reply = _msg(f"Could not open ElectroMart: {warning}", f"ElectroMart திறக்க முடியவில்லை: {warning}", lang)
            else:
                reply = _msg("Opened ElectroMart in a separate browser window.", "ElectroMart தனி உலாவி சாளரத்தில் திறக்கப்பட்டது.", lang)
        else:
            reply = _msg("ElectroMart store is ready.", "ElectroMart தயாராக உள்ளது.", lang)

    elif intent == "search":
        browser_action = "search"
        query_term = entities.get("query") or entities.get("brand") or entities.get("category") or req.text
        results = db.search_products(
            query=entities.get("query") or query_term,
            category=entities.get("category"),
            brand=entities.get("brand"),
            max_price=entities.get("max_price"),
            limit=24,
        )
        session.last_products = results
        response_products = results
        if len(results) == 1:
            session.checkout.selected_product = results[0]
            session.checkout.stage = "product_selected"
        else:
            session.checkout.selected_product = None
        if _browser_enabled():
            search_str = entities.get("query") or entities.get("brand") or ""
            res = await browser_controller.search(str(search_str), category=entities.get("category"))
            if not res.get("ok"):
                warning = res.get("error")
        if len(results) == 1:
            product = results[0]
            reply = _msg(
                f"Here is {product.name}, a {product.category} product priced at ₹{product.price:,.0f}. "
                f"{product.description} Would you like to add it to your cart?",
                f"{product.name}, {product.category}, விலை ₹{product.price:,.0f}. "
                f"{product.description} இதை கார்ட்டில் சேர்க்க விரும்புகிறீர்களா?",
                lang,
            )
        elif results:
            reply = _format_product_summary(results, lang)
        else:
            reply = _msg(
                "I could not find a relevant product. Please repeat the product name or try a different spelling.",
                "பொருத்தமான பொருள் கிடைக்கவில்லை. பொருளின் பெயரை மீண்டும் அல்லது வேறு எழுத்தில் கூறவும்.",
                lang,
            )

    elif intent == "details":
        if not session.last_products:
            reply = _msg("Please search for a product first.", "முதலில் ஒரு பொருளைத் தேடுங்கள்.", lang)
        elif entities.get("cheapest"):
            cheapest = min(session.last_products, key=lambda p: p.price)
            reply = _msg(
                f"The cheapest option is {cheapest.name} at ₹{int(cheapest.price)} ({cheapest.stock} in stock).",
                f"மிகக் குறைந்த விலை பொருள் {cheapest.name}, விலை ₹{int(cheapest.price)}.",
                lang,
            )
        else:
            p = None
            requested_index = entities.get("index")
            requested_name = entities.get("product_name")
            if requested_name and re.fullmatch(
                r"(?:this|that|selected|current)(?:\s+(?:product|one))?|it",
                str(requested_name).strip(),
                re.IGNORECASE,
            ):
                requested_name = None
            if requested_index is not None:
                idx = requested_index - 1
                if 0 <= idx < len(session.last_products):
                    p = session.last_products[idx]
            elif requested_name:
                matches = _find_products_in_current_results(
                    session.last_products, str(requested_name)
                )
                if len(matches) == 1:
                    p = matches[0]
                elif len(matches) > 1:
                    response_products = matches
                    reply = _format_product_summary(matches, lang)
                else:
                    reply = _msg(
                        "I couldn't match that product to your current search. Please search for it or choose a product from the results.",
                        "அந்தப் பொருள் தற்போதைய தேடலில் இல்லை. மீண்டும் தேடவும் அல்லது பட்டியலிலிருந்து தேர்ந்தெடுக்கவும்.",
                        lang,
                    )
            elif session.checkout.selected_product:
                p = session.checkout.selected_product
            elif len(session.last_products) == 1:
                p = session.last_products[0]

            if p is not None:
                session.checkout.selected_product = p
                specs_txt = ", ".join(f"{k}: {v}" for k, v in p.specs.items()) if p.specs else "No extra specs listed"
                reply = _msg(
                    f"{p.name} in {p.category}, priced at ₹{int(p.price)}, {p.stock} in stock. {p.description} Specifications: {specs_txt}.",
                    f"{p.name}, விலை ₹{int(p.price)}, கையிருப்பு {p.stock}. {p.description}",
                    lang,
                )
            elif requested_index is not None:
                reply = _msg(
                    "That product number is not in the current list.",
                    "அந்த எண் பட்டியலில் இல்லை.",
                    lang,
                )
            elif not requested_name and not session.checkout.selected_product:
                if len(session.last_products) > 1:
                    response_products = session.last_products
                    reply = _format_product_summary(session.last_products, lang)
                else:
                    reply = _msg(
                        "Please search for a product or select one before asking for its description.",
                        "விவரத்தைக் கேட்பதற்கு முன் ஒரு பொருளைத் தேடவும் அல்லது தேர்ந்தெடுக்கவும்.",
                        lang,
                    )

    elif intent == "compare":
        indices = entities.get("compare_indices") or [1, 2]
        i1, i2 = indices[0] - 1, indices[1] - 1
        if 0 <= i1 < len(session.last_products) and 0 <= i2 < len(session.last_products):
            p1, p2 = session.last_products[i1], session.last_products[i2]
            reply = _msg(
                f"Comparing {p1.name} at ₹{int(p1.price)} versus {p2.name} at ₹{int(p2.price)}.",
                f"{p1.name} (₹{int(p1.price)}) மற்றும் {p2.name} (₹{int(p2.price)}) ஒப்பிடப்படுகின்றன.",
                lang,
            )
        else:
            reply = _msg("I need at least two products to compare.", "ஒப்பிட குறைந்தது இரண்டு பொருட்கள் தேவை.", lang)

    elif intent == "select":
        browser_action = "select_product"
        chosen = None
        sel_index = entities.get("index") or 1
        if entities.get("index") is not None:
            idx = entities["index"] - 1
            if 0 <= idx < len(session.last_products):
                chosen = session.last_products[idx]
        elif entities.get("product_name"):
            chosen = _find_product_by_name(session.last_products, entities["product_name"])
        elif session.last_products:
            chosen = session.last_products[0]

        if chosen:
            session.checkout.selected_product = chosen
            session.checkout.stage = "product_selected"
            response_products = [chosen]
            if _browser_enabled():
                res = await browser_controller.select_product(sel_index, chosen.id)
                if not res.get("ok"):
                    warning = res.get("error")
                elif (
                    res.get("product_id") != chosen.id
                    or str(res.get("title", "")).strip().casefold() != chosen.name.casefold()
                ):
                    warning = "ElectroMart did not verify the requested product details."
            else:
                warning = "ElectroMart browser automation is disabled."
            if warning:
                reply = _msg(
                    f"Selected {chosen.name} in VoiceCart, but could not open it on ElectroMart: {warning}",
                    f"VoiceCart-இல் {chosen.name} தேர்ந்தெடுக்கப்பட்டது; ஆனால் ElectroMart-இல் திறக்க முடியவில்லை: {warning}",
                    lang,
                )
            else:
                reply = _msg(
                    f"Opened {chosen.name} at ₹{int(chosen.price)} on ElectroMart. Say add this product to cart.",
                    f"ElectroMart-இல் {chosen.name} (₹{int(chosen.price)}) திறக்கப்பட்டது. கார்ட்டில் சேர்க்க 'Add to cart' எனக் கூறவும்.",
                    lang,
                )
        else:
            reply = _msg("Please choose a valid product from the list.", "சரியான பொருளைத் தேர்ந்தெடுக்கவும்.", lang)

    elif intent == "add_to_cart":
        browser_action = "add_to_cart"
        idx = entities.get("index")
        use_selected_product = bool(entities.get("use_selected_product"))
        if not use_selected_product and idx is not None and 0 <= idx - 1 < len(session.last_products):
            session.checkout.selected_product = session.last_products[idx - 1]
        target = session.checkout.selected_product
        if target is None and not use_selected_product and session.last_products:
            target = session.last_products[0]
        if not target:
            reply = _msg("Please select a product before adding it to your cart.", "கார்ட்டில் சேர்ப்பதற்கு முன் ஒரு பொருளைத் தேர்ந்தெடுக்கவும்.", lang)
        else:
            try:
                quantity = entities.get("quantity") or 1
                if _browser_enabled():
                    res = await browser_controller.add_quantity_to_cart(quantity, target.id)
                    if not res.get("ok"):
                        warning = res.get("error")
                else:
                    db.add_to_cart(req.session_id, target.id, quantity)
                cart = db.get_cart(req.session_id)
                if cart.item_count == 0 and not warning:
                    cart = db.add_to_cart(req.session_id, target.id, quantity)
                added_item = next(
                    (item for item in cart.items if item.product.id == target.id),
                    None,
                )
                if not warning and not added_item:
                    warning = "ElectroMart did not confirm the selected product in the cart."
                session.checkout.selected_product = target
                session.checkout.cart = cart
                _invalidate_delivery_confirmation(session)
                session.checkout.stage = "in_cart" if cart.items else "product_selected"
                if warning:
                    reply = _msg(
                        f"Could not add {target.name} to the ElectroMart cart: {warning}",
                        f"{target.name} பொருளை ElectroMart கார்ட்டில் சேர்க்க முடியவில்லை: {warning}",
                        lang,
                    )
                else:
                    reply = _msg(
                        f"Added {target.name} to your ElectroMart cart. {format_cart_price_breakdown(cart, lang)}",
                        f"{target.name} கார்ட்டில் சேர்க்கப்பட்டது. {format_cart_price_breakdown(cart, lang)}",
                        lang,
                    )
            except ValueError as exc:
                current_product = db.get_product(target.id)
                warning = (
                    f"{current_product.name} is out of stock."
                    if current_product and current_product.stock <= 0
                    else str(exc)
                )
                reply = warning

    elif intent == "remove_from_cart":
        browser_action = "remove_from_cart"
        cart = session.checkout.cart
        if not cart.items:
            reply = _msg("Your cart is already empty.", "உங்கள் கார்ட் காலியாக உள்ளது.", lang)
        else:
            idx = (entities.get("index") or 1) - 1
            item = cart.items[idx] if 0 <= idx < len(cart.items) else cart.items[0]
            new_cart = db.remove_from_cart(req.session_id, item.product.id)
            session.checkout.cart = new_cart
            _invalidate_delivery_confirmation(session)
            reply = _msg(
                f"Removed {item.product.name} from your cart. {format_cart_price_breakdown(new_cart, lang)}",
                f"{item.product.name} கார்ட்டில் இருந்து நீக்கப்பட்டது. {format_cart_price_breakdown(new_cart, lang)}",
                lang,
            )

    elif intent == "update_quantity":
        browser_action = "update_quantity"
        cart = session.checkout.cart
        if not cart.items:
            reply = _msg("Your cart is empty. Add a product first.", "உங்கள் கார்ட் காலியாக உள்ளது.", lang)
        else:
            idx = (entities.get("index") or 1) - 1
            item = cart.items[idx] if 0 <= idx < len(cart.items) else cart.items[0]
            new_qty = entities.get("quantity")
            if new_qty is None:
                delta = entities.get("quantity_delta") or 1
                new_qty = item.quantity + delta
            try:
                if _browser_enabled():
                    res = await browser_controller.set_quantity(new_qty)
                    if not res.get("ok"):
                        warning = res.get("error")
                    new_cart = db.get_cart(req.session_id)
                else:
                    new_cart = db.update_cart_quantity(req.session_id, item.product.id, new_qty)
                session.checkout.cart = new_cart
                _invalidate_delivery_confirmation(session)
                if warning:
                    reply = _msg(
                        f"Could not update the ElectroMart quantity: {warning}",
                        f"ElectroMart எண்ணிக்கையை மாற்ற முடியவில்லை: {warning}",
                        lang,
                    )
                else:
                    reply = _msg(
                        f"Updated {item.product.name} quantity to {max(0, new_qty)} on ElectroMart. {format_cart_price_breakdown(new_cart, lang)}",
                        f"{item.product.name} எண்ணிக்கை {max(0, new_qty)} ஆக மாற்றப்பட்டது. {format_cart_price_breakdown(new_cart, lang)}",
                        lang,
                    )
            except ValueError as exc:
                warning = str(exc)
                reply = warning

    elif intent == "view_cart":
        cart = session.checkout.cart
        if not cart.items:
            reply = _msg("Your ElectroMart cart is empty.", "உங்கள் கார்ட் காலியாக உள்ளது.", lang)
        else:
            summary = ", ".join(f"{i.quantity}x {i.product.name} (₹{int(i.line_total)})" for i in cart.items)
            reply = _msg(
                f"Your cart has {cart.item_count} item(s): {summary}. {format_cart_price_breakdown(cart, lang)}",
                f"உங்கள் கார்ட்டில் {cart.item_count} பொருட்கள் உள்ளன: {summary}. {format_cart_price_breakdown(cart, lang)}",
                lang,
            )

    elif intent == "proceed_checkout":
        browser_action = "proceed_checkout"
        cart = session.checkout.cart
        if not cart.items:
            reply = _msg("Your cart is empty. Please add a product before checkout.", "கார்ட் காலியாக உள்ளது. முதலில் ஒரு பொருளைச் சேர்க்கவும்.", lang)
        else:
            if _browser_enabled():
                res = await browser_controller.proceed_checkout()
                if not res.get("ok"):
                    warning = res.get("error")
            if warning:
                reply = _msg(
                    f"Could not open ElectroMart checkout: {warning}",
                    f"ElectroMart செக்அவுட்டைத் திறக்க முடியவில்லை: {warning}",
                    lang,
                )
            else:
                issue = delivery_field_issue(session.checkout.delivery_info)
                if issue:
                    session.checkout.stage = "collecting_delivery"
                    session.checkout.pending_delivery_field = issue
                    next_field = DELIVERY_FIELD_LABELS[issue][1 if lang == "ta-IN" else 0]
                    reply = _msg(
                        f"Opened ElectroMart checkout. {format_cart_price_breakdown(cart, lang)} Please tell me your {next_field}.",
                        f"ElectroMart செக்அவுட் பக்கம் திறக்கப்பட்டது. {format_cart_price_breakdown(cart, lang)} உங்கள் {next_field} விவரத்தைக் கூறவும்.",
                        lang,
                    )
                else:
                    session.checkout.stage = "awaiting_final_confirm"
                    session.checkout.pending_delivery_field = None
                    requires_confirmation = True
                    reply = format_delivery_readback(session.checkout.delivery_info, cart, lang)

    elif intent == "provide_delivery":
        browser_action = "fill_delivery"
        current = session.checkout.delivery_info.model_dump()
        for field in ("full_name", "mobile", "address", "city", "state", "pin_code"):
            if entities.get(field):
                current[field] = entities[field]
        if _browser_enabled():
            res = await browser_controller.fill_delivery(current)
            if not res.get("ok"):
                warning = res.get("error")
        if warning:
            reply = _msg(
                f"Recognized your details, but could not fill ElectroMart checkout: {warning}",
                f"விவரங்களை அடையாளம் கண்டேன்; ElectroMart செக்அவுட்டில் நிரப்ப முடியவில்லை: {warning}",
                lang,
            )
        else:
            session.checkout.delivery_info = DeliveryInfo(**current)
            session.checkout.delivery_confirmed = False
            session.checkout.order_confirmed = False
            issue = delivery_field_issue(session.checkout.delivery_info)
            mobile = session.checkout.delivery_info.mobile or ""
            if (
                entities.get("mobile")
                and re.fullmatch(r"[6-9]\d{9}", mobile)
                and not session.checkout.delivery_info.pin_code
            ):
                session.checkout.stage = "collecting_delivery"
                session.checkout.pending_delivery_field = "pin_code"
                reply = _msg(
                    "Please tell me your 6-digit delivery PIN code.",
                    "உங்கள் 6 இலக்க டெலிவரி பின்கோடைச் சொல்லுங்கள்.",
                    lang,
                )
            elif issue:
                session.checkout.stage = "collecting_delivery"
                session.checkout.pending_delivery_field = issue
                next_field = DELIVERY_FIELD_LABELS[issue][1 if lang == "ta-IN" else 0]
                recognized = format_recognized_details(session.checkout.delivery_info, lang)
                if issue == "pin_code":
                    reply = _msg(
                        "Please tell me your 6-digit delivery PIN code.",
                        "உங்கள் 6 இலக்க டெலிவரி பின்கோடைச் சொல்லுங்கள்.",
                        lang,
                    )
                else:
                    reply = _msg(
                        f"{recognized}. Please repeat only your {next_field}.",
                        f"{recognized}. உங்கள் {next_field} விவரத்தை மட்டும் மீண்டும் கூறவும்.",
                        lang,
                    )
            else:
                session.checkout.stage = "awaiting_final_confirm"
                session.checkout.pending_delivery_field = None
                requires_confirmation = True
                reply = format_delivery_readback(session.checkout.delivery_info, session.checkout.cart, lang)

    elif intent == "select_payment_method":
        payment_method = entities.get("payment_method")
        if session.checkout.stage not in ("details_confirmed", "payment_selected"):
            reply = _msg(
                "Please complete and confirm your customer details before choosing a payment method.",
                "கட்டண முறையைத் தேர்வு செய்வதற்கு முன் வாடிக்கையாளர் விவரங்களை நிரப்பி உறுதிப்படுத்தவும்.",
                lang,
            )
        else:
            browser_action = "select_payment_method"
            session.checkout.payment_method = payment_method
            session.checkout.stage = "payment_selected"
            if _browser_enabled():
                result = await browser_controller.select_payment(payment_method)
                if not result.get("ok"):
                    warning = result.get("error")
            reply = _msg(
                f"{payment_method} has been selected. Say 'Place order' when you are ready. No payment will be processed.",
                f"{payment_method} தேர்ந்தெடுக்கப்பட்டது. தயாரானதும் 'Place order' எனக் கூறவும். உண்மையான கட்டணம் எதுவும் செய்யப்படாது.",
                lang,
            )

    elif intent == "place_order":
        cart = session.checkout.cart
        if session.checkout.stage == "order_placed" and session.checkout.latest_order:
            order = session.checkout.latest_order
            reply = _msg(
                f"This demo order was already placed. Order ID: {order.order_id}. No duplicate order was created.",
                f"இந்த டெமோ ஆர்டர் ஏற்கனவே உருவாக்கப்பட்டது. ஆர்டர் எண்: {order.order_id}. நகல் ஆர்டர் உருவாக்கப்படவில்லை.",
                lang,
            )
        elif not cart.items:
            reply = _msg("Your cart is empty.", "உங்கள் கார்ட் காலியாக உள்ளது.", lang)
        else:
            issue = delivery_field_issue(session.checkout.delivery_info)
            if issue:
                session.checkout.stage = "collecting_delivery"
                session.checkout.pending_delivery_field = issue
                reply = _msg(
                    f"Before placing your order, please provide your {DELIVERY_FIELD_LABELS[issue][0]}.",
                    f"டெமோ ஆர்டருக்கு முன் உங்கள் {DELIVERY_FIELD_LABELS[issue][1]} விவரத்தைக் கூறவும்.",
                    lang,
                )
            elif session.checkout.stage not in ("details_confirmed", "payment_selected") or not session.checkout.delivery_confirmed:
                session.checkout.stage = "awaiting_final_confirm"
                session.checkout.pending_delivery_field = None
                requires_confirmation = True
                reply = _msg(
                    "Your details are complete, but have not been confirmed. Say 'Confirm details' to validate them before placing the order.",
                    "விவரங்கள் உள்ளன, ஆனால் இன்னும் சரிபார்க்கப்படவில்லை. டெமோ ஆர்டருக்கு முன் 'விவரங்களை உறுதிப்படுத்து' எனக் கூறவும்.",
                    lang,
                )
            elif not session.checkout.payment_method:
                session.checkout.stage = "details_confirmed"
                reply = _msg(
                    "Please choose a payment method before placing your order. Cash on Delivery, UPI, Google Pay, PhonePe, and Credit/Debit Card are available.",
                    "டெமோ ஆர்டரை வைப்பதற்கு முன் கட்டண முறையைத் தேர்வு செய்யவும். Cash on Delivery, UPI, Google Pay, PhonePe, அல்லது Credit/Debit Card தேர்வு செய்யலாம்.",
                    lang,
                )
            else:
                try:
                    order = db.create_order(
                        req.session_id,
                        session.checkout.delivery_info,
                        session.checkout.payment_method,
                    )
                    session.checkout.latest_order = order
                    session.checkout.delivery_confirmed = True
                    session.checkout.order_confirmed = True
                    session.checkout.cart = db.get_cart(req.session_id)
                    session.checkout.stage = "order_placed"
                    if _browser_enabled():
                        browser_action = "open_order_success"
                        res = await browser_controller.open_order_success(order.order_id)
                        if not res.get("ok"):
                            warning = res.get("error", "Could not open the ElectroMart order-success page.")
                    reply = _msg(
                        f"Order placed successfully. Order ID: {order.order_id}. Total: ₹{order.total:,.2f}. This is a demo order only; no real payment or shipment will occur.",
                        f"டெமோ ஆர்டர் வெற்றிகரமாக உருவாக்கப்பட்டது. ஆர்டர் எண்: {order.order_id}. மொத்தம் ₹{order.total:,.2f}. இது ஒரு மாதிரி மட்டுமே; உண்மையான கட்டணம் அல்லது அனுப்புதல் இல்லை.",
                        lang,
                    )
                    if warning:
                        reply += _msg(
                            f" The order was saved, but the ElectroMart success page could not be opened: {warning}",
                            f" ஆர்டர் சேமிக்கப்பட்டது; ஆனால் ElectroMart வெற்றி பக்கத்தைத் திறக்க முடியவில்லை: {warning}",
                            lang,
                        )
                except ValueError as exc:
                    warning = str(exc)
                    reply = warning

    elif intent == "confirm_details":
        if not session.checkout.cart.items:
            reply = _msg("Your cart is empty. Add a product before confirming checkout details.", "உங்கள் கார்ட் காலியாக உள்ளது. செக்அவுட் விவரங்களை உறுதிப்படுத்த முதலில் பொருள் சேர்க்கவும்.", lang)
        else:
            browser_action = "validate_delivery"
            if _browser_enabled():
                res = await browser_controller.read_delivery()
                if not res.get("ok"):
                    warning = res.get("error")
                else:
                    current = session.checkout.delivery_info.model_dump()
                    browser_fields = res.get("delivery_info") or {}
                    for field in ("full_name", "mobile", "address", "city", "state", "pin_code"):
                        if browser_fields.get(field):
                            current[field] = browser_fields[field]
                    session.checkout.delivery_info = DeliveryInfo(**current)
            issue = delivery_field_issue(session.checkout.delivery_info)
            if warning:
                reply = _msg(
                    f"Could not validate the ElectroMart checkout form: {warning}",
                    f"ElectroMart செக்அவுட் படிவத்தைச் சரிபார்க்க முடியவில்லை: {warning}",
                    lang,
                )
            elif issue:
                session.checkout.stage = "collecting_delivery"
                session.checkout.pending_delivery_field = issue
                field_label = DELIVERY_FIELD_LABELS[issue][1 if lang == "ta-IN" else 0]
                reply = _msg(
                    f"Please repeat only your {field_label}.",
                    f"உங்கள் {field_label} விவரத்தை மட்டும் மீண்டும் கூறவும்.",
                    lang,
                )
            else:
                if _browser_enabled():
                    res = await browser_controller.validate_delivery(
                        session.checkout.delivery_info.model_dump(),
                        session.checkout.cart.total,
                    )
                    if not res.get("ok"):
                        warning = res.get("error")
                if warning:
                    reply = _msg(
                        f"Could not validate the ElectroMart checkout form: {warning}",
                        f"ElectroMart செக்அவுட் படிவத்தைச் சரிபார்க்க முடியவில்லை: {warning}",
                        lang,
                    )
                else:
                    if _browser_enabled():
                        result = await browser_controller.continue_to_payment()
                        if not result.get("ok"):
                            warning = result.get("error")
                    if warning:
                        reply = _msg(
                            f"Your details are valid, but the ElectroMart payment page could not be opened: {warning}",
                            f"உங்கள் விவரங்கள் சரியானவை, ஆனால் ElectroMart கட்டணப் பக்கத்தைத் திறக்க முடியவில்லை: {warning}",
                            lang,
                        )
                        session.checkout.stage = "awaiting_final_confirm"
                    else:
                        session.checkout.delivery_confirmed = True
                        session.checkout.stage = "details_confirmed"
                        session.checkout.pending_delivery_field = None
                        reply = _msg(
                            "Your customer details are valid. Choose a payment method on the payment page, then say 'Place order' when ready. No order has been placed yet.",
                            "வாடிக்கையாளர் விவரங்கள் சரிபார்க்கப்பட்டன. கட்டணப் பக்கத்தில் கட்டண முறையைத் தேர்ந்தெடுத்து, தயாரானதும் 'Place order' எனக் கூறவும். இன்னும் ஆர்டர் செய்யப்படவில்லை.",
                            lang,
                        )

    elif intent == "confirm":
        if session.checkout.stage == "order_placed" and session.checkout.latest_order:
            order = session.checkout.latest_order
            reply = _msg(
                f"The demo order {order.order_id} is already placed.",
                f"டெமோ ஆர்டர் {order.order_id} ஏற்கனவே உருவாக்கப்பட்டது.",
                lang,
            )
        elif session.checkout.stage == "details_confirmed":
            reply = _msg(
                "Details are confirmed, but no order was placed. Say 'Place order' to create the demo order.",
                "விவரங்கள் சரிபார்க்கப்பட்டன; ஆர்டர் உருவாக்கப்படவில்லை. டெமோ ஆர்டரை உருவாக்க 'Place order' எனக் கூறவும்.",
                lang,
            )
        else:
            reply = _msg(
                "No order was placed. Say 'Confirm details' to validate the form, or 'Place order' only after validation.",
                "ஆர்டர் உருவாக்கப்படவில்லை. படிவத்தைச் சரிபார்க்க 'விவரங்களை உறுதிப்படுத்து' எனக் கூறவும்.",
                lang,
            )

    elif intent == "cancel":
        session.checkout.stage = "browsing"
        session.checkout.delivery_confirmed = False
        session.checkout.order_confirmed = False
        reply = _msg("Cancelled the current checkout step.", "தற்போதைய செயல்பாடு ரத்து செய்யப்பட்டது.", lang)

    elif intent == "order_status":
        browser_action = "track_order"
        oid = entities.get("order_id")
        if _browser_enabled():
            res = await browser_controller.track_order(oid)
            if not res.get("ok"):
                warning = res.get("error")
        if oid:
            order = db.get_order_by_id(oid)
            if order:
                reply = _msg(
                    f"Order {order.order_id} for ₹{int(order.total)} is currently {order.status}.",
                    f"ஆர்டர் {order.order_id} (₹{int(order.total)}) தற்போது {order.status} நிலையில் உள்ளது.",
                    lang,
                )
            else:
                reply = _msg(f"No order found with ID {oid}.", f"{oid} என்ற ஆர்டர் கிடைக்கவில்லை.", lang)
        else:
            orders = db.get_orders(req.session_id)
            if orders:
                latest = orders[0]
                reply = _msg(
                    f"Your latest order {latest.order_id} for ₹{int(latest.total)} is currently {latest.status}.",
                    f"உங்கள் சமீபத்திய ஆர்டர் {latest.order_id} (₹{int(latest.total)}) தற்போது {latest.status} நிலையில் உள்ளது.",
                    lang,
                )
            else:
                reply = _msg("You have not placed any orders yet.", "நீங்கள் இன்னும் எந்த ஆர்டரும் செய்யவில்லை.", lang)

    elif intent == "clarify" and entities.get("checkout_uncertain"):
        reply = _msg(
            "I heard something close to checkout. Did you mean 'Proceed to checkout'?",
            "செக்அவுட் எனக் கேட்டது போல உள்ளது. 'செக்அவுட்டுக்கு செல்ல' என்று சொல்கிறீர்களா?",
            lang,
        )

    else:
        issue = delivery_field_issue(session.checkout.delivery_info)
        if session.checkout.stage == "collecting_delivery" and issue:
            field_label = DELIVERY_FIELD_LABELS[issue][1 if lang == "ta-IN" else 0]
            reply = _msg(
                f"I didn't catch your {field_label}. Please repeat only that field.",
                f"உங்கள் {field_label} புரியவில்லை. அந்த விவரத்தை மட்டும் மீண்டும் கூறவும்.",
                lang,
            )
        else:
            reply = _msg(
                "I didn't catch that. Try saying: Open the shopping website, or Search for Samsung mobile phones.",
                "புரியவில்லை. 'ஷாப்பிங் இணையதளத்தைத் திற' அல்லது 'சாம்சங் மொபைல் தேடு' எனக் கூறவும்.",
                lang,
            )

    session.add_turn("assistant", reply)
    return VoiceTurnResponse(
        session_id=req.session_id,
        intent=intent,
        spoken_response=normalize_for_speech(reply, lang),
        display_response=reply,
        language=lang,
        products=response_products,
        checkout_state=session.checkout,
        orders=[],
        extracted_entities=entities,
        requires_confirmation=requires_confirmation,
        warning=warning,
        browser_action=browser_action,
    )
