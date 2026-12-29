"""Unit and integration tests for VoiceCart AI SQLite electronics store."""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
import base64
from io import BytesIO
from pathlib import Path

import pytest

os.environ["ELECTROMART_BROWSER_AUTOMATION"] = "false"

from fastapi.testclient import TestClient

from app.database import Database
from app.config import settings
import app.main as main_module
from app.main import app
from app.models import DeliveryInfo
from app.services.browser_automation import ElectroMartBrowserController, browser_controller
from app.services.llm_service import contains_sensitive_payment_data, parse_user_utterance
from app.services.session_service import session_manager
from app.services.tts_service import normalize_for_speech

client = TestClient(app, base_url="http://localhost")
TEST_USER_EMAIL = f"pytest-{uuid.uuid4().hex[:12]}@example.test"
TEST_USER_PASSWORD = "voicecart-test-user-password-2026"


@pytest.fixture(autouse=True)
def authenticate_shared_test_client(monkeypatch):
    monkeypatch.setattr(
        settings, "USER_SESSION_SECRET", "test-user-session-secret-0123456789abcdef"
    )
    registration = client.post(
        "/api/user/register",
        json={
            "full_name": "VoiceCart Test User",
            "email": TEST_USER_EMAIL,
            "password": TEST_USER_PASSWORD,
            "confirm_password": TEST_USER_PASSWORD,
        },
    )
    assert registration.status_code in {200, 409}, registration.text
    login = client.post(
        "/api/user/login",
        json={"email": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD},
    )
    assert login.status_code == 200, login.text


def test_voice_turn_isolates_conversation_context_from_cart_session(monkeypatch):
    cart_session_id = f"shared-cart-{uuid.uuid4().hex}"
    old_conversation_id = f"old-conversation-{uuid.uuid4().hex}"
    new_conversation_id = str(uuid.uuid4())
    old_address = "88 Previous Street"
    old_session = session_manager.get(old_conversation_id)
    old_session.checkout.delivery_info = DeliveryInfo(
        full_name="Old Customer",
        mobile="9876543210",
        address=old_address,
        city="Chennai",
        state="Tamil Nadu",
        pin_code="600002",
    )
    old_session.checkout.stage = "details_confirmed"
    old_session.add_turn("user", f"My delivery address is {old_address}")

    observed_context = {}

    def capture_context(text, context, language):
        observed_context.update(context)
        return {"intent": "help", "entities": {}}

    monkeypatch.setattr(main_module, "parse_user_utterance", capture_context)
    response = client.post(
        "/api/voice/turn",
        json={
            "session_id": cart_session_id,
            "conversation_id": new_conversation_id,
            "text": "What is my delivery address?",
            "language": "en-IN",
        },
    )

    assert response.status_code == 200
    assert old_address not in repr(observed_context)
    assert observed_context["delivery_info"] == {
        "full_name": None,
        "mobile": None,
        "address": None,
        "city": None,
        "state": None,
        "pin_code": None,
    }
    assert observed_context["recent_history"] == [
        {"role": "user", "text": "What is my delivery address?"}
    ]
    assert old_address not in response.json()["display_response"]
    assert response.json()["checkout_state"]["session_id"] == cart_session_id
    assert response.json()["checkout_state"]["delivery_info"]["address"] is None
    assert old_session.checkout.delivery_info.address == old_address

    current_address = "27 Current Street"
    current_session = session_manager.get(
        f"{client.get('/api/user/session').json()['id']}:{new_conversation_id}"
    )
    current_session.checkout.delivery_info = DeliveryInfo(
        full_name="Current Customer",
        mobile="9876543210",
        address=current_address,
        city="Chennai",
        state="Tamil Nadu",
        pin_code="600002",
    )
    continued_response = client.post(
        "/api/voice/turn",
        json={
            "session_id": cart_session_id,
            "conversation_id": new_conversation_id,
            "text": "What is my delivery address?",
            "language": "en-IN",
        },
    )
    assert continued_response.status_code == 200
    assert observed_context["delivery_info"]["address"] == current_address
    assert old_address not in repr(observed_context)


def test_health_and_catalog_categories():
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "Smartphones" in data["categories"]
    assert "Laptops" in data["categories"]
    assert "Accessories" in data["categories"]

    prod_resp = client.get("/api/products?category=Laptops&max_price=50000")
    assert prod_resp.status_code == 200
    laptops = prod_resp.json()["products"]
    assert len(laptops) >= 2
    assert all(p["category"] == "Laptops" and p["price"] <= 50000 for p in laptops)


def test_common_user_login_registration_and_session_isolation(monkeypatch):
    from app.config import settings
    from app.user_auth import USER_COOKIE_NAME

    monkeypatch.setattr(
        settings, "USER_SESSION_SECRET", "test-user-session-secret-0123456789abcdef"
    )
    guest = TestClient(app, base_url="http://localhost")
    assert guest.get("/api/user/session").status_code == 401
    assert guest.get("/api/cart/unknown-session").status_code == 401
    assert guest.get("/api/products?limit=1").status_code == 200

    email = f"user-{uuid.uuid4().hex[:12]}@example.test"
    password = "customer-password-2026"
    registration = guest.post(
        "/api/user/register",
        json={
            "full_name": "Test Customer",
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    assert registration.status_code == 200
    user = registration.json()
    assert user["email"] == email
    assert guest.get("/api/user/session").status_code == 401
    assert guest.post("/api/user/login", json={"email": email, "password": password}).status_code == 200
    assert guest.get("/api/user/session").json()["id"] == user["id"]
    assert USER_COOKIE_NAME in guest.cookies

    duplicate = guest.post(
        "/api/user/register",
        json={
            "full_name": "Duplicate Customer",
            "email": email.upper(),
            "password": password,
            "confirm_password": password,
        },
    )
    assert duplicate.status_code == 409
    assert guest.post(
        "/api/user/login", json={"email": email, "password": "incorrect-password"}
    ).status_code == 401

    other_user = TestClient(app, base_url="http://localhost")
    other_email = f"other-{uuid.uuid4().hex[:12]}@example.test"
    second_registration = other_user.post(
        "/api/user/register",
        json={
            "full_name": "Other Customer",
            "email": other_email,
            "password": password,
            "confirm_password": password,
        },
    )
    assert second_registration.status_code == 200
    assert other_user.post(
        "/api/user/login", json={"email": other_email, "password": password}
    ).status_code == 200
    session_id = f"private-{uuid.uuid4().hex}"
    assert guest.get(f"/api/cart/{session_id}").status_code == 200
    assert other_user.get(f"/api/cart/{session_id}").status_code == 403
    saved_cookie = guest.cookies.get(USER_COOKIE_NAME)
    assert guest.post("/api/user/logout").json()["ok"] is True
    assert guest.get("/api/user/session").status_code == 401
    guest.cookies.set(USER_COOKIE_NAME, saved_cookie)
    assert guest.get("/api/user/session").status_code == 401


def test_role_account_registration_login_and_session_revocation(monkeypatch, tmp_path: Path):
    from app.admin_auth import ADMIN_COOKIE_NAME
    from app.config import settings
    from app.user_auth import USER_COOKIE_NAME

    monkeypatch.setattr(
        settings, "USER_SESSION_SECRET", "test-user-session-secret-0123456789abcdef"
    )
    monkeypatch.setattr(
        settings, "ADMIN_SESSION_SECRET", "test-admin-session-secret-0123456789abcdef"
    )
    admin_email = f"admin-{uuid.uuid4().hex[:12]}@example.test"
    admin_password = "administrator-password-2026"
    monkeypatch.setattr(settings, "ADMIN_EMAIL", admin_email)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", admin_password)
    test_database = Database(str(tmp_path / "role-auth.db"))
    monkeypatch.setattr(main_module, "db", test_database)

    user_email = f"customer-{uuid.uuid4().hex[:12]}@example.test"
    user_password = "customer-password-2026"
    user_client = TestClient(app, base_url="http://localhost")
    invalid_user = user_client.post(
        "/api/user/register",
        json={
            "full_name": "Test Customer",
            "email": user_email,
            "password": user_password,
            "confirm_password": "different-password-2026",
        },
    )
    assert invalid_user.status_code == 422
    assert user_password not in invalid_user.text

    user_body = {
        "full_name": "Test Customer",
        "email": user_email,
        "password": user_password,
        "confirm_password": user_password,
    }
    registration = user_client.post("/api/user/register", json=user_body)
    assert registration.status_code == 200
    stored_user = test_database.get_user_by_identity(user_email)
    assert stored_user["password_hash"].startswith("$argon2")
    duplicate_user = user_client.post("/api/user/register", json=user_body)
    assert duplicate_user.status_code == 409
    assert user_client.post(
        "/api/user/login", json={"email": user_email, "password": "wrong-password-2026"}
    ).status_code == 401
    user_login = user_client.post(
        "/api/user/login", json={"email": user_email, "password": user_password}
    )
    assert user_login.status_code == 200
    assert user_client.get("/api/user/session").json()["email"] == user_email
    assert user_client.get("/api/admin/session").status_code == 401
    assert user_client.get("/api/admin/products").status_code == 401

    admin_client = TestClient(app, base_url="http://localhost")
    missing_registration_route = admin_client.post("/api/admin/register", json={})
    assert missing_registration_route.status_code == 404
    stored_admin = test_database.get_admin_by_identity(admin_email)
    assert stored_admin["password_hash"].startswith("$argon2")
    assert ADMIN_COOKIE_NAME not in admin_client.cookies
    assert admin_client.post(
        "/api/admin/login", json={"email": admin_email, "password": "wrong-password-2026"}
    ).status_code == 401
    assert admin_client.post(
        "/api/admin/login", json={"email": "管理员@example.test", "password": admin_password}
    ).status_code == 401
    admin_login = admin_client.post(
        "/api/admin/login", json={"email": admin_email, "password": admin_password}
    )
    assert admin_login.status_code == 200
    assert admin_password not in admin_login.text
    assert settings.ADMIN_SESSION_SECRET not in admin_login.text
    assert admin_login.json()["email"] == admin_email
    assert admin_client.get("/api/admin/session").json()["username"] == admin_email
    assert admin_client.get("/api/user/session").status_code == 401
    assert admin_client.get("/api/admin/products").status_code == 200

    admin_cookie = admin_client.cookies.get(ADMIN_COOKIE_NAME)
    assert admin_client.post("/api/admin/logout").status_code == 200
    assert admin_client.get("/api/admin/session").status_code == 401
    admin_client.cookies.set(ADMIN_COOKIE_NAME, admin_cookie)
    assert admin_client.get("/api/admin/session").status_code == 401

    assert user_client.post("/api/user/logout").json()["ok"] is True
    user_cookie = user_client.cookies.get(USER_COOKIE_NAME)
    assert user_client.get("/api/user/session").status_code == 401
    user_client.cookies.set(USER_COOKIE_NAME, user_cookie)
    assert user_client.get("/api/user/session").status_code == 401


def test_admin_credential_changes_replace_account_and_revoke_sessions(monkeypatch, tmp_path: Path):
    from app.config import settings

    database_path = tmp_path / "configured-admin.db"
    old_email = "first-admin@example.test"
    old_password = "first-admin-password-2026"
    monkeypatch.setattr(settings, "ADMIN_EMAIL", old_email)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", old_password)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-admin-session-secret-0123456789abcdef")
    test_database = Database(str(database_path))
    monkeypatch.setattr(main_module, "db", test_database)
    old_client = TestClient(app, base_url="http://localhost")

    assert old_client.post(
        "/api/admin/login", json={"email": old_email, "password": old_password}
    ).status_code == 200
    old_admin_id = test_database.get_admin_by_identity(old_email)["id"]

    updated_password = "updated-admin-password-2026"
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", updated_password)
    test_database = Database(str(database_path))
    monkeypatch.setattr(main_module, "db", test_database)
    assert old_client.get("/api/admin/session").status_code == 401
    assert old_client.post(
        "/api/admin/login", json={"email": old_email, "password": old_password}
    ).status_code == 401
    assert old_client.post(
        "/api/admin/login", json={"email": old_email, "password": updated_password}
    ).status_code == 200

    updated_email = "second-admin@example.test"
    monkeypatch.setattr(settings, "ADMIN_EMAIL", updated_email)
    test_database = Database(str(database_path))
    monkeypatch.setattr(main_module, "db", test_database)
    assert old_client.get("/api/admin/session").status_code == 401
    assert test_database.get_admin_by_id(old_admin_id) is None
    assert old_client.post(
        "/api/admin/login", json={"email": old_email, "password": updated_password}
    ).status_code == 401
    assert old_client.post(
        "/api/admin/login", json={"email": updated_email, "password": updated_password}
    ).status_code == 200


def test_admin_registration_is_disabled_and_login_is_rate_limited(monkeypatch, tmp_path: Path):
    from app.config import settings

    monkeypatch.setattr(
        settings, "ADMIN_SESSION_SECRET", "test-admin-session-secret-0123456789abcdef"
    )
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "limited-admin@example.test")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "administrator-password-2026")
    test_database = Database(str(tmp_path / "admin-rate-limit.db"))
    monkeypatch.setattr(main_module, "db", test_database)
    client_for_limit = TestClient(app, base_url="http://localhost")
    assert client_for_limit.post("/api/admin/register", json={}).status_code == 404
    assert test_database.get_admin_by_identity("limited-admin@example.test") is not None
    assert test_database.get_admin_by_identity("login-limited") is None

    login_client = TestClient(app, base_url="http://localhost")
    failed_logins = [
        login_client.post(
            "/api/admin/login",
            json={"email": "limited-admin@example.test", "password": "wrong-password-2026"},
        )
        for _ in range(5)
    ]
    assert all(response.status_code == 401 for response in failed_logins)
    assert login_client.post(
        "/api/admin/login",
        json={"email": "limited-admin@example.test", "password": "wrong-password-2026"},
    ).status_code == 429


def test_user_account_schema_migration_preserves_existing_accounts(tmp_path: Path):
    from app.admin_auth import create_password_hash

    database_path = tmp_path / "legacy-users.db"
    password_hash = create_password_hash("legacy-user-password-2026")
    legacy_id = str(uuid.uuid4())
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
            (legacy_id, "legacy-customer", password_hash),
        )

    test_database = Database(str(database_path))
    legacy_account = test_database.get_user_by_identity("legacy-customer")
    assert legacy_account is not None
    assert legacy_account["id"] == legacy_id
    assert legacy_account["full_name"] == ""
    assert legacy_account["email"] is None
    assert legacy_account["password_hash"] == password_hash

    Database(str(database_path))
    test_database.create_user_account(
        "New Customer",
        "new-customer@example.test",
        create_password_hash("new-customer-password-2026"),
    )
    with pytest.raises(ValueError, match="email address already exists"):
        test_database.create_user_account(
            "Duplicate Customer",
            "NEW-CUSTOMER@example.test",
            create_password_hash("duplicate-customer-password-2026"),
        )


def test_tts_inr_and_tamil_normalization():
    assert normalize_for_speech("Priced at ₹17,999.", "en-IN") == "Priced at 17999 rupees."
    assert normalize_for_speech("விலை ₹17,999", "ta-IN") == "விலை 17999 ரூபாய்"


def test_security_blocks_sensitive_payment_data():
    assert contains_sensitive_payment_data("My OTP is 123456") is True
    assert contains_sensitive_payment_data("My UPI PIN is 9988") is True
    resp = client.post(
        "/api/voice/turn",
        json={"session_id": f"sec-test-{uuid.uuid4().hex}", "text": "My CVV is 123", "language": "en-IN"},
    )
    assert resp.status_code == 200
    assert resp.json()["intent"] == "security_warning"


def test_llm_english_and_tanglish_intents():
    s = parse_user_utterance("Show laptops under 50000", {}, "en-IN")
    assert s["intent"] == "search"
    assert s["entities"]["category"] == "Laptops"
    assert s["entities"]["max_price"] == 50000.0

    k = parse_user_utterance("I want to know about the mobile phone model.", {"product_count": 2}, "en-IN")
    assert k["intent"] == "details"

    t = parse_user_utterance("Intha phone details paaru", {"product_count": 2}, "ta-IN")
    assert t["intent"] == "details"

    c = parse_user_utterance("Cancel checkout.", {}, "en-IN")
    assert c["intent"] == "cancel"


def test_checkout_voice_commands_and_delivery_extraction():
    empty_checkout = {
        "stage": "collecting_delivery",
        "delivery_info": {
            "full_name": None,
            "mobile": None,
            "address": None,
            "city": None,
            "state": None,
            "pin_code": None,
        },
    }
    english = parse_user_utterance(
        "My name is Babu Kumar, mobile number 9876543210, address 12 Anna Salai, "
        "city Chennai, state Tamil Nadu, PIN code 600002",
        empty_checkout,
        "en-IN",
    )
    assert english["intent"] == "provide_delivery"
    assert english["entities"]["full_name"] == "Babu Kumar"
    assert english["entities"]["mobile"] == "9876543210"
    assert english["entities"]["address"] == "12 Anna Salai"
    assert english["entities"]["city"] == "Chennai"
    assert english["entities"]["state"] == "Tamil Nadu"
    assert english["entities"]["pin_code"] == "600002"

    tamil = parse_user_utterance(
        "என் பெயர் அருண் குமார், மொபைல் எண் 9876543210, முகவரி 12 அண்ணா சாலை, "
        "நகரம் சென்னை, மாநிலம் தமிழ்நாடு, பின்கோடு 600002",
        empty_checkout,
        "ta-IN",
    )
    assert tamil["intent"] == "provide_delivery"
    assert tamil["entities"]["full_name"] == "அருண் குமார்"
    assert tamil["entities"]["city"] == "சென்னை"
    assert tamil["entities"]["state"] == "தமிழ்நாடு"
    assert tamil["entities"]["pin_code"] == "600002"

    field_by_field = parse_user_utterance("Babu Kumar", empty_checkout, "en-IN")
    assert field_by_field["entities"]["full_name"] == "Babu Kumar"

    mobile_context = {
        **empty_checkout,
        "pending_delivery_field": "mobile",
    }
    spaced_mobile = parse_user_utterance(
        "My mobile number is 987654 3210", mobile_context, "en-IN"
    )
    assert spaced_mobile["entities"]["mobile"] == "9876543210"
    assert "pin_code" not in spaced_mobile["entities"]

    pin_context = {
        **empty_checkout,
        "delivery_info": {**empty_checkout["delivery_info"], "mobile": "9876543210"},
        "pending_delivery_field": "pin_code",
    }
    separate_pin = parse_user_utterance("600002", pin_context, "en-IN")
    assert separate_pin["entities"]["pin_code"] == "600002"
    assert "mobile" not in separate_pin["entities"]
    invalid_pin = parse_user_utterance("12345", pin_context, "en-IN")
    assert invalid_pin["entities"]["pin_code"] == "12345"

    assert parse_user_utterance(
        "Describe Apple MacBook Air M3", {"product_count": 3}, "en-IN"
    )["entities"]["product_name"] == "Apple MacBook Air M3"
    assert parse_user_utterance(
        "What is the description of Apple MacBook Air M3?",
        {"product_count": 3},
        "en-IN",
    )["entities"]["product_name"] == "Apple MacBook Air M3"
    assert "product_name" not in parse_user_utterance(
        "Describe this product", {"product_count": 3}, "en-IN"
    )["entities"]

    assert parse_user_utterance("செக்அவுட்", {}, "ta-IN")["intent"] == "proceed_checkout"
    assert parse_user_utterance("Confirm details", {}, "en-IN")["intent"] == "confirm_details"
    assert parse_user_utterance("விவரங்களை உறுதிப்படுத்து", {}, "ta-IN")["intent"] == "confirm_details"


def test_checkout_and_simulated_order_intents_take_priority():
    checkout_phrases = (
        "Proceed to checkout",
        "Proceed with checkout",
        "Go to checkout",
        "Take me to checkout",
        "Checkout",
        "housing to check out",
    )
    for phrase in checkout_phrases:
        assert parse_user_utterance(phrase, {}, "en-IN")["intent"] == "proceed_checkout"
    assert parse_user_utterance("Confirm order", {}, "en-IN")["intent"] == "proceed_checkout"
    assert parse_user_utterance("checko", {}, "en-IN")["intent"] == "clarify"
    assert parse_user_utterance("செக்அவுட்டுக்கு செல்ல", {}, "ta-IN")["intent"] == "proceed_checkout"

    final_order_phrases = (
        "Place simulated order",
        "Place order",
        "Place the order",
        "Confirm and place order",
        "Complete my order",
        "Simulate order",
    )
    for phrase in final_order_phrases:
        assert parse_user_utterance(phrase, {"stage": "details_confirmed"}, "en-IN")["intent"] == "place_order"
    assert parse_user_utterance("Confirm details", {"stage": "details_confirmed"}, "en-IN")["intent"] == "confirm_details"
    assert parse_user_utterance("Confirm order", {"stage": "details_confirmed"}, "en-IN")["intent"] == "confirm_details"


def test_voice_checkout_confirms_details_without_placing_an_order():
    sid = f"details-only-{uuid.uuid4().hex}"
    product = next(
        p for p in client.get("/api/products?limit=24").json()["products"] if p["stock"] > 0
    )
    add_response = client.post(
        f"/api/cart/{sid}/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    assert add_response.status_code == 200
    expected_total = add_response.json()["total"]

    checkout = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Checkout", "language": "en-IN"},
    ).json()
    assert checkout["intent"] == "proceed_checkout"
    assert checkout["checkout_state"]["stage"] == "collecting_delivery"

    details = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "My name is Babu Kumar, mobile number 123, address 12 Anna Salai, "
            "city Chennai, state Tamil Nadu, PIN code 600002",
            "language": "en-IN",
        },
    ).json()
    assert details["intent"] == "provide_delivery"
    assert "Babu Kumar" in details["display_response"]
    assert "Recognized details:" in details["display_response"]
    assert "Please repeat only your Mobile Number." in details["display_response"]
    assert details["display_response"].count("Please repeat only") == 1

    corrected_mobile = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "9876543210", "language": "en-IN"},
    ).json()
    assert corrected_mobile["intent"] == "provide_delivery"
    assert "9876543210" in corrected_mobile["display_response"]
    assert f"₹{expected_total:,.0f}" in corrected_mobile["display_response"]
    assert corrected_mobile["checkout_state"]["stage"] == "awaiting_final_confirm"

    confirmed = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Confirm details", "language": "en-IN"},
    ).json()
    assert confirmed["intent"] == "confirm_details"
    assert confirmed["checkout_state"]["stage"] == "details_confirmed"
    assert confirmed["checkout_state"]["cart"]["total"] == expected_total
    assert confirmed["checkout_state"]["latest_order"] is None
    assert client.get(f"/api/orders/{sid}").json()["orders"] == []


def test_mobile_voice_input_prompts_for_a_separate_delivery_pin():
    sid = f"separate-pin-{uuid.uuid4().hex}"
    product = next(
        product
        for product in client.get("/api/products?limit=24").json()["products"]
        if product["stock"] > 0
    )
    client.post(
        f"/api/cart/{sid}/items",
        json={"product_id": product["id"], "quantity": 1},
    )
    client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Proceed to checkout", "language": "en-IN"},
    )

    customer_name = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "My name is Arun",
            "language": "en-IN",
        },
    ).json()
    assert customer_name["checkout_state"]["delivery_info"]["full_name"] == "Arun"
    customer_address = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "Address 25 Gandhi Street, city Chennai, state Tamil Nadu",
            "language": "en-IN",
        },
    ).json()
    assert customer_address["checkout_state"]["pending_delivery_field"] == "mobile"

    mobile = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "My mobile number is 987654 3210",
            "language": "en-IN",
        },
    ).json()
    assert mobile["checkout_state"]["delivery_info"]["mobile"] == "9876543210"
    assert mobile["checkout_state"]["delivery_info"]["pin_code"] is None
    assert mobile["checkout_state"]["pending_delivery_field"] == "pin_code"
    assert "Please tell me your 6-digit delivery PIN code." in mobile["display_response"]

    pin = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "600002", "language": "en-IN"},
    ).json()
    assert pin["checkout_state"]["delivery_info"]["mobile"] == "9876543210"
    assert pin["checkout_state"]["delivery_info"]["pin_code"] == "600002"
    assert pin["checkout_state"]["stage"] == "awaiting_final_confirm"


def test_mobile_voice_command_never_uses_an_unlabeled_pin_entity(monkeypatch):
    sid = f"mobile-pin-guard-{uuid.uuid4().hex}"
    product = next(
        product
        for product in client.get("/api/products?limit=24").json()["products"]
        if product["stock"] > 0
    )
    client.post(
        f"/api/cart/{sid}/items",
        json={"product_id": product["id"], "quantity": 1},
    )
    client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Proceed to checkout", "language": "en-IN"},
    )

    def parse_mobile_with_spurious_pin(text, context, language):
        return {
            "intent": "provide_delivery",
            "entities": {"mobile": "9876543210", "pin_code": "987654"},
        }

    monkeypatch.setattr(main_module, "parse_user_utterance", parse_mobile_with_spurious_pin)
    response = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "My mobile number is 987654 3210",
            "language": "en-IN",
        },
    ).json()
    assert response["checkout_state"]["delivery_info"]["mobile"] == "9876543210"
    assert response["checkout_state"]["delivery_info"]["pin_code"] is None
    assert response["checkout_state"]["pending_delivery_field"] == "pin_code"
    assert "Please tell me your 6-digit delivery PIN code." in response["display_response"]


def test_voice_description_uses_the_named_current_catalog_product():
    sid = f"product-description-{uuid.uuid4().hex}"
    search = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Search Apple MacBook", "language": "en-IN"},
    ).json()
    assert len(search["products"]) > 1

    description = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "What is the description of Apple MacBook Air M3?",
            "language": "en-IN",
        },
    ).json()
    product = next(
        product
        for product in search["products"]
        if product["name"] == "Apple MacBook Air M3 (13-inch)"
    )
    assert description["intent"] == "details"
    assert product["description"] in description["display_response"]
    assert product["name"] in description["display_response"]
    assert all(
        other["description"] not in description["display_response"]
        for other in search["products"]
        if other["id"] != product["id"]
    )
    selected_description = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Describe this product", "language": "en-IN"},
    ).json()
    assert product["description"] in selected_description["display_response"]


def test_voice_selection_variants_open_the_ordered_catalog_product(monkeypatch):
    session_id = f"voice-select-{uuid.uuid4().hex}"
    conversation_id = f"voice-select-chat-{uuid.uuid4().hex}"
    catalog_products = main_module.db.search_products(query="Apple MacBook", limit=24)
    assert len(catalog_products) >= 3
    opened_ids = []

    async def open_catalog_product(index, product_id):
        opened_ids.append(product_id)
        product = main_module.db.get_product(product_id)
        assert product is not None
        return {
            "ok": True,
            "product_id": product_id,
            "title": product.name,
            "price": f"₹{product.price}",
        }

    monkeypatch.setattr(main_module, "_browser_enabled", lambda: True)
    monkeypatch.setattr(browser_controller, "select_product", open_catalog_product)

    search = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "Search Apple MacBook",
            "language": "en-IN",
        },
    ).json()
    assert search["intent"] == "search"
    assert len(search["products"]) == 3
    assert [product["id"] for product in search["products"][:3]] == [
        product.id for product in catalog_products[:3]
    ]

    commands = (
        ("Select 1", 1),
        ("Select two", 2),
        ("Choose the third product", 3),
        ("Open product 2", 2),
        ("Open number 3", 3),
        ("I want the second product", 2),
    )
    for utterance, expected_index in commands:
        selected = client.post(
            "/api/voice/turn",
            json={
                "session_id": session_id,
                "conversation_id": conversation_id,
                "text": utterance,
                "language": "en-IN",
            },
        ).json()
        expected = catalog_products[expected_index - 1]
        assert selected["intent"] == "select"
        assert selected["checkout_state"]["selected_product"]["id"] == expected.id
        assert opened_ids[-1] == expected.id
        assert "could not open" not in selected["display_response"].lower()

    described = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "Tell me about this one",
            "language": "en-IN",
        },
    ).json()
    expected = catalog_products[1]
    assert described["intent"] == "details"
    assert expected.description in described["display_response"]
    assert described["checkout_state"]["selected_product"]["id"] == expected.id


@pytest.mark.parametrize(
    (
        "search_text",
        "expected_product_name",
        "details_text",
        "add_text",
        "stock_override",
        "browser_enabled",
    ),
    [
        (
            "Search Samsung mobile",
            None,
            None,
            "Add this product to cart",
            None,
            True,
        ),
        (
            "Search Samsung mobile",
            None,
            "Tell me the specifications",
            "Add this product to cart",
            None,
            True,
        ),
        (
            "Search Apple MacBook Air M2 (13-inch)",
            "Apple MacBook Air M2 (13-inch)",
            "Tell me the specification",
            "Add this to my cart",
            None,
            True,
        ),
        (
            "Search Apple MacBook Pro 14 M3",
            "Apple MacBook Pro 14 M3",
            "Tell me the specification",
            "And this product to cart",
            None,
            True,
        ),
        (
            "Search Apple MacBook Pro 14 M3",
            "Apple MacBook Pro 14 M3",
            "Tell me the specification",
            "And this product to cart",
            0,
            False,
        ),
    ],
)
def test_selected_product_specs_then_add_to_cart_keeps_same_product(
    monkeypatch,
    tmp_path: Path,
    search_text: str,
    expected_product_name: str | None,
    details_text: str | None,
    add_text: str,
    stock_override: int | None,
    browser_enabled: bool,
):
    from app.admin_auth import create_password_hash
    from app.config import settings
    from app.user_auth import USER_COOKIE_NAME, create_user_token

    monkeypatch.setattr(settings, "USER_SESSION_SECRET", "test-user-session-secret-0123456789abcdef")
    test_database = Database(str(tmp_path / "specs-add-flow.db"))
    monkeypatch.setattr(main_module, "db", test_database)
    if stock_override is not None:
        product = test_database.search_products(query=expected_product_name, limit=1)[0]
        test_database.update_product(
            product.id,
            {
                "name": product.name,
                "brand": product.brand,
                "category": product.category,
                "description": product.description,
                "price": product.price,
                "stock": stock_override,
                "image_url": product.image_url,
            },
        )
    test_user = test_database.create_user_account(
        "Voice Flow Customer",
        f"voice-flow-{uuid.uuid4().hex[:12]}@example.test",
        create_password_hash("voice-flow-customer-password-2026"),
    )
    auth_session_id = test_database.create_auth_session(
        test_user["id"], "user", int(time.time()) + 3600
    )
    test_client = TestClient(app, base_url="http://localhost")
    test_client.cookies.set(
        USER_COOKIE_NAME,
        create_user_token(test_user["id"], test_user["username"], auth_session_id),
        domain="localhost.local",
        path="/",
    )
    session_id = f"specs-add-{uuid.uuid4().hex}"
    conversation_id = f"specs-add-chat-{uuid.uuid4().hex}"
    browser_add_calls = []

    async def sync_user_session(token, synced_session_id):
        assert token
        assert synced_session_id == session_id

    async def search(query, category=None):
        return {"ok": True}

    async def select_product(index=1, product_id=None):
        product = test_database.get_product(product_id)
        return {
            "ok": True,
            "product_id": product_id,
            "title": product.name,
            "price": f"₹{product.price}",
        }

    async def add_quantity_to_cart(quantity, product_id):
        browser_add_calls.append((quantity, product_id))
        product = test_database.get_product(product_id)
        if product is not None and product.stock <= 0:
            return {"ok": False, "error": f"{product.name} is out of stock."}
        try:
            cart = test_database.add_to_cart(session_id, product_id, quantity)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "cart_summary": f"{cart.item_count} item(s)"}

    monkeypatch.setattr(main_module, "_browser_enabled", lambda: browser_enabled)
    monkeypatch.setattr(browser_controller, "sync_user_session", sync_user_session)
    monkeypatch.setattr(browser_controller, "search", search)
    monkeypatch.setattr(browser_controller, "select_product", select_product)
    monkeypatch.setattr(browser_controller, "add_quantity_to_cart", add_quantity_to_cart)

    def voice_turn(text):
        response = test_client.post(
            "/api/voice/turn",
            json={
                "session_id": session_id,
                "conversation_id": conversation_id,
                "text": text,
                "language": "en-IN",
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    search_result = voice_turn(search_text)
    if expected_product_name:
        expected = next(
            product
            for product in search_result["products"]
            if product["name"] == expected_product_name
        )
        selected_index = next(
            index
            for index, product in enumerate(search_result["products"], start=1)
            if product["id"] == expected["id"]
        )
    else:
        selected_index = next(
            index
            for index, product in enumerate(search_result["products"], start=1)
            if product["stock"] > 0
        )
    selected = voice_turn(f"Select {selected_index} product")
    selected_product = selected["checkout_state"]["selected_product"]
    assert selected_product is not None
    active_context = session_manager.get(
        f"{test_user['id']}:{conversation_id}"
    ).to_llm_context()
    assert active_context["selected_product_id"] == selected_product["id"]
    assert active_context["selected_product"] == selected_product["name"]

    if details_text:
        details = voice_turn(details_text)
        assert details["intent"] == "details"
        assert "Specifications:" in details["display_response"]
        assert details["checkout_state"]["selected_product"]["id"] == selected_product["id"]
        repeated_details = voice_turn(details_text)
        assert repeated_details["checkout_state"]["selected_product"]["id"] == selected_product["id"]

    added = voice_turn(add_text)
    assert added["intent"] == "add_to_cart"
    if browser_enabled:
        assert browser_add_calls == [(1, selected_product["id"])]
    else:
        assert browser_add_calls == []
    added_to_cart = any(
        item["product"]["id"] == selected_product["id"]
        for item in added["checkout_state"]["cart"]["items"]
    )
    current_product = test_database.get_product(selected_product["id"])
    assert current_product is not None
    assert added_to_cart == (current_product.stock > 0)
    assert added_to_cart == (
        selected_product["id"]
        in {item.product.id for item in test_database.get_cart(session_id).items}
    )
    if current_product.stock == 0:
        assert "out of stock" in added["display_response"].casefold()


def test_follow_up_cart_request_without_selection_asks_user_to_select():
    session_id = f"voice-no-selected-product-{uuid.uuid4().hex}"
    conversation_id = f"voice-no-selected-product-chat-{uuid.uuid4().hex}"
    search = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "Search Samsung mobile",
            "language": "en-IN",
        },
    )
    assert search.status_code == 200
    assert search.json()["checkout_state"]["selected_product"] is None

    response = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "And this product to cart",
            "language": "en-IN",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["intent"] == "add_to_cart"
    assert "select a product" in result["display_response"].casefold()
    assert result["checkout_state"]["cart"]["items"] == []


@pytest.mark.parametrize(
    "utterance",
    [
        "Add this product to cart",
        "And this product to cart",
        "Add it to cart",
        "Add this to my cart",
        "I want this product",
    ],
)
def test_follow_up_cart_phrases_use_selected_product_context(utterance: str):
    from app.services.llm_service import parse_user_utterance

    parsed = parse_user_utterance(
        utterance,
        {
            "stage": "product_selected",
            "selected_product": "Apple MacBook Pro 14 M3",
            "selected_product_id": "LP-22",
            "product_count": 3,
            "cart_item_count": 0,
        },
    )

    assert parsed["intent"] == "add_to_cart"
    assert parsed["entities"]["use_selected_product"] is True


def test_empty_search_does_not_restore_default_products_before_selection():
    session_id = f"voice-empty-search-{uuid.uuid4().hex}"
    conversation_id = f"voice-empty-search-chat-{uuid.uuid4().hex}"
    client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "Search __no_such_catalog_product__",
            "language": "en-IN",
        },
    )
    selected = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": conversation_id,
            "text": "Select 1",
            "language": "en-IN",
        },
    ).json()
    assert selected["intent"] == "select"
    assert selected["checkout_state"]["selected_product"] is None
    assert "valid product" in selected["display_response"].lower()


def test_new_voice_search_replaces_the_product_selection_list(monkeypatch):
    session_id = f"voice-research-{uuid.uuid4().hex}"
    conversation_id = f"voice-research-chat-{uuid.uuid4().hex}"
    opened_ids = []

    async def successful_search(query, category=None):
        return {"ok": True}

    async def open_catalog_product(index, product_id):
        opened_ids.append(product_id)
        product = main_module.db.get_product(product_id)
        return {"ok": True, "product_id": product_id, "title": product.name}

    monkeypatch.setattr(main_module, "_browser_enabled", lambda: True)
    monkeypatch.setattr(browser_controller, "search", successful_search)
    monkeypatch.setattr(browser_controller, "select_product", open_catalog_product)

    def voice_turn(text):
        return client.post(
            "/api/voice/turn",
            json={
                "session_id": session_id,
                "conversation_id": conversation_id,
                "text": text,
                "language": "en-IN",
            },
        ).json()

    first_search = voice_turn("Search Apple MacBook")
    second_search = voice_turn("Search Sony headphones")
    assert first_search["products"]
    assert second_search["products"]
    assert {product["id"] for product in first_search["products"]}.isdisjoint(
        product["id"] for product in second_search["products"]
    )

    selected = voice_turn("Select 1")
    assert selected["checkout_state"]["selected_product"]["id"] == second_search["products"][0]["id"]
    assert opened_ids[-1] == second_search["products"][0]["id"]


def test_voice_selection_never_claims_an_unverified_product_open(monkeypatch):
    session_id = f"voice-select-unverified-{uuid.uuid4().hex}"

    async def successful_search(query, category=None):
        return {"ok": True}

    async def wrong_product_open(index, product_id):
        return {"ok": True, "product_id": "different-id", "title": "Different product"}

    monkeypatch.setattr(main_module, "_browser_enabled", lambda: True)
    monkeypatch.setattr(browser_controller, "search", successful_search)
    monkeypatch.setattr(browser_controller, "select_product", wrong_product_open)
    client.post(
        "/api/voice/turn",
        json={"session_id": session_id, "text": "Search Apple MacBook", "language": "en-IN"},
    )
    selected = client.post(
        "/api/voice/turn",
        json={"session_id": session_id, "text": "Select 1", "language": "en-IN"},
    ).json()
    assert selected["warning"] == "ElectroMart did not verify the requested product details."
    assert "could not open" in selected["display_response"].lower()
    assert "opened " not in selected["display_response"].lower()


def test_voice_product_intents_cover_natural_selection_and_description_phrases():
    context = {"product_count": 3, "selected_product": "Apple MacBook Pro"}
    for phrase, expected_index in (
        ("Select 1", 1),
        ("Select two", 2),
        ("Choose the second product", 2),
        ("Open product 2", 2),
        ("Open number 2", 2),
        ("I want the third product", 3),
    ):
        parsed = parse_user_utterance(phrase, context, "en-IN")
        assert parsed["intent"] == "select"
        assert parsed["entities"]["index"] == expected_index

    about_this_one = parse_user_utterance("Tell me about this one", context, "en-IN")
    assert about_this_one["intent"] == "details"
    assert "index" not in about_this_one["entities"]
    assert "product_name" not in about_this_one["entities"]

    special = parse_user_utterance("What is special about this product?", context, "en-IN")
    assert special["intent"] == "details"
    assert "product_name" not in special["entities"]

    features = parse_user_utterance("What are its features?", context, "en-IN")
    assert features["intent"] == "details"
    assert "product_name" not in features["entities"]

    price = parse_user_utterance("What is the price of Apple MacBook Air M3?", context, "en-IN")
    assert price["intent"] == "details"
    assert price["entities"]["product_name"] == "Apple MacBook Air M3"


def test_invalid_pin_and_empty_cart_do_not_place_orders():
    sid = f"invalid-pin-{uuid.uuid4().hex}"
    product = next(p for p in client.get("/api/products?limit=24").json()["products"] if p["stock"] > 0)
    client.post(f"/api/cart/{sid}/items", json={"product_id": product["id"], "quantity": 1})
    client.post("/api/voice/turn", json={"session_id": sid, "text": "Checkout", "language": "en-IN"})
    invalid = client.post(
        "/api/voice/turn",
        json={
            "session_id": sid,
            "text": "My name is Babu Kumar, mobile number 9876543210, address 12 Anna Salai, "
            "city Chennai, state Tamil Nadu, PIN code 123",
            "language": "en-IN",
        },
    ).json()
    assert invalid["checkout_state"]["stage"] == "collecting_delivery"
    assert "Please tell me your 6-digit delivery PIN code." in invalid["display_response"]
    assert client.get(f"/api/orders/{sid}").json()["orders"] == []

    empty_sid = f"empty-order-{uuid.uuid4().hex}"
    empty = client.post(
        "/api/voice/turn",
        json={"session_id": empty_sid, "text": "Place simulated order", "language": "en-IN"},
    ).json()
    assert empty["intent"] == "place_order"
    assert "cart is empty" in empty["display_response"]
    assert client.get(f"/api/orders/{empty_sid}").json()["orders"] == []


def test_typed_checkout_details_and_browser_failure(monkeypatch):
    sid = f"typed-checkout-{uuid.uuid4().hex}"
    product = next(p for p in client.get("/api/products?limit=24").json()["products"] if p["stock"] > 0)
    client.post(f"/api/cart/{sid}/items", json={"product_id": product["id"], "quantity": 1})

    monkeypatch.setenv("ELECTROMART_BROWSER_AUTOMATION", "true")
    async def open_checkout():
        return {"ok": True}

    async def read_typed_details():
        return {
            "ok": True,
            "delivery_info": {
                "full_name": "Babu Kumar",
                "mobile": "9876543210",
                "address": "12 Anna Salai",
                "city": "Chennai",
                "state": "Tamil Nadu",
                "pin_code": "600002",
            },
        }

    async def validate_details(fields, expected_total):
        assert fields["full_name"] == "Babu Kumar"
        assert expected_total == product["price"]
        return {"ok": True}

    async def show_order_success(order_id):
        return {"ok": True, "order_id": order_id}

    async def continue_to_payment():
        return {"ok": True}

    monkeypatch.setattr(browser_controller, "proceed_checkout", open_checkout)
    monkeypatch.setattr(browser_controller, "read_delivery", read_typed_details)
    monkeypatch.setattr(browser_controller, "validate_delivery", validate_details)
    monkeypatch.setattr(browser_controller, "continue_to_payment", continue_to_payment)
    monkeypatch.setattr(browser_controller, "open_order_success", show_order_success)

    async def select_payment(payment_method):
        return {"ok": True, "payment_method": payment_method}

    monkeypatch.setattr(browser_controller, "select_payment", select_payment)

    client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Proceed to checkout", "language": "en-IN"},
    )
    confirmed = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Confirm details", "language": "en-IN"},
    ).json()
    assert confirmed["checkout_state"]["stage"] == "details_confirmed"
    assert confirmed["checkout_state"]["delivery_info"]["city"] == "Chennai"
    assert client.get(f"/api/orders/{sid}").json()["orders"] == []

    selected_payment = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Cash on Delivery", "language": "en-IN"},
    ).json()
    assert selected_payment["checkout_state"]["payment_method"] == "Cash on Delivery"
    placed = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Place simulated order", "language": "en-IN"},
    ).json()
    assert placed["checkout_state"]["stage"] == "order_placed"
    assert "Order placed successfully" in placed["display_response"]
    assert len(client.get(f"/api/orders/{sid}").json()["orders"]) == 1

    failed_sid = f"browser-fail-{uuid.uuid4().hex}"
    client.post(
        f"/api/cart/{failed_sid}/items",
        json={"product_id": product["id"], "quantity": 1},
    )

    async def fail_checkout():
        return {"ok": False, "error": "browser is unavailable"}

    monkeypatch.setattr(browser_controller, "proceed_checkout", fail_checkout)
    failed = client.post(
        "/api/voice/turn",
        json={"session_id": failed_sid, "text": "Checkout", "language": "en-IN"},
    ).json()
    assert "browser is unavailable" in failed["display_response"]
    assert failed["checkout_state"]["stage"] == "in_cart"


def test_electromart_browser_rejects_non_local_urls(monkeypatch):
    monkeypatch.setenv("ELECTROMART_URL", "https://shop.example.com")
    controller = ElectroMartBrowserController()
    assert controller._is_local_url(controller.store_url) is False
    assert controller._is_local_url("http://127.0.0.1:5174") is True
    assert controller._is_local_url("http://localhost:5174") is True


def test_electromart_page_initializes_voicecart_session_before_load(monkeypatch):
    from unittest.mock import Mock, call

    controller = ElectroMartBrowserController()
    session_id = "voicecart-session-123"
    page = Mock()
    browser = Mock()
    browser.is_connected.return_value = True
    browser.new_page.return_value = page
    controller._playwright = Mock()
    controller._browser = browser
    controller._user_session_token = "test-token"
    controller._user_session_id = session_id
    add_cookie = Mock()
    monkeypatch.setattr(controller, "_add_user_session_cookie", add_cookie)

    assert controller._ensure_page() is page

    page.add_init_script.assert_called_once_with(
        "localStorage.setItem('voicecart-user-session-id', "
        '"voicecart-session-123");'
    )
    add_cookie.assert_called_once_with(page.context, "test-token")
    assert page.mock_calls.index(call.add_init_script(
        "localStorage.setItem('voicecart-user-session-id', "
        '"voicecart-session-123");'
    )) < page.mock_calls.index(call.goto(controller.store_url, wait_until="domcontentloaded", timeout=15000))


def test_electromart_session_sync_updates_open_page_session(monkeypatch):
    from unittest.mock import Mock

    controller = ElectroMartBrowserController()
    page = Mock()
    page.is_closed.return_value = False
    controller._page = page
    controller._user_session_id = "old-session"
    add_cookie = Mock()
    monkeypatch.setattr(controller, "_add_user_session_cookie", add_cookie)

    controller._sync_user_session_sync("test-token", "new-session")

    add_cookie.assert_called_once_with(page.context, "test-token")
    page.evaluate.assert_called_once_with(
        "(sessionId) => localStorage.setItem('voicecart-user-session-id', sessionId)",
        "new-session",
    )
    page.reload.assert_called_once_with(
        wait_until="domcontentloaded", timeout=15000
    )


def test_voice_turn_syncs_authenticated_cart_session_with_electromart(monkeypatch):
    synced = {}

    async def sync_user_session(token, session_id):
        synced["has_token"] = bool(token)
        synced["session_id"] = session_id

    monkeypatch.setattr(main_module, "_browser_enabled", lambda: True)
    monkeypatch.setattr(browser_controller, "sync_user_session", sync_user_session)
    monkeypatch.setattr(
        main_module,
        "parse_user_utterance",
        lambda text, context, language: {"intent": "help", "entities": {}},
    )
    session_id = f"voicecart-session-{uuid.uuid4().hex}"

    response = client.post(
        "/api/voice/turn",
        json={
            "session_id": session_id,
            "conversation_id": str(uuid.uuid4()),
            "text": "help",
            "language": "en-IN",
        },
    )

    assert response.status_code == 200
    assert synced == {"has_token": True, "session_id": session_id}


def test_cart_post_allows_owner_and_rejects_another_user():
    session_id = f"cart-owner-{uuid.uuid4().hex}"
    product = next(
        product
        for product in client.get("/api/products?limit=24").json()["products"]
        if product["stock"] > 0
    )

    added = client.post(
        f"/api/cart/{session_id}/items",
        json={"product_id": product["id"], "quantity": 1},
    )
    assert added.status_code == 200
    assert added.json()["session_id"] == session_id
    assert any(item["product"]["id"] == product["id"] for item in added.json()["items"])

    other_client = TestClient(app, base_url="http://localhost")
    other_email = f"cart-owner-{uuid.uuid4().hex[:12]}@example.test"
    other_password = "another-test-user-password-2026"
    registration = other_client.post(
        "/api/user/register",
        json={
            "full_name": "Another Test User",
            "email": other_email,
            "password": other_password,
            "confirm_password": other_password,
        },
    )
    assert registration.status_code == 200
    login = other_client.post(
        "/api/user/login",
        json={"email": other_email, "password": other_password},
    )
    assert login.status_code == 200

    rejected = other_client.post(
        f"/api/cart/{session_id}/items",
        json={"product_id": product["id"], "quantity": 1},
    )
    assert rejected.status_code == 403
    assert rejected.json()["detail"] == "This shopping session belongs to another user."


@pytest.mark.parametrize(
    ("status", "items", "expected_ok"),
    [
        (200, [{"product": {"id": "test-product"}, "quantity": 2}], True),
        (200, [], False),
        (400, [], False),
    ],
)
def test_electromart_add_to_cart_waits_for_confirmed_cart_item(
    monkeypatch, status, items, expected_ok
):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from unittest.mock import Mock

    product_id = "test-product"
    response = Mock()
    response.request.method = "POST"
    response.url = "http://localhost:5174/api/cart/test-session/items"
    response.status = status
    response.ok = 200 <= status < 300
    response.json.return_value = (
        {"detail": "Only 0 units of Test Product are in stock."}
        if status == 400
        else {"items": items}
    )

    @contextmanager
    def expect_response(predicate, timeout):
        assert timeout == 8000
        assert predicate(response)
        yield SimpleNamespace(value=response)

    add_button = Mock()
    add_button.is_visible.return_value = True
    add_button.is_disabled.return_value = False
    detail = Mock()
    detail.get_attribute.return_value = product_id
    quantity_select = Mock()
    quantity_select.is_visible.return_value = True
    quantity_select.locator.return_value.count.return_value = 2
    total = Mock()
    total.inner_text.return_value = "Subtotal (2 items): ₹200"
    product_response = Mock()
    product_response.status = 200
    product_response.json.return_value = {
        "id": product_id,
        "name": "Test Product",
        "stock": 5,
    }

    page = Mock()
    page.request.get.return_value = product_response
    page.locator.side_effect = {
        "#em-add-to-cart": add_button,
        ".em-detail-page": SimpleNamespace(first=detail),
        "#em-qty-select": quantity_select,
        "#em-cart-total": total,
    }.__getitem__
    page.expect_response.side_effect = expect_response

    controller = ElectroMartBrowserController()
    monkeypatch.setattr(controller, "_ensure_page", lambda: page)

    result = controller._add_to_cart_sync(quantity=2, product_id=product_id)

    assert result["ok"] is expected_ok
    if expected_ok:
        page.wait_for_function.assert_called_once()
        add_button.click.assert_called_once_with(timeout=5000)
        page.request.post.assert_not_called()
        assert page.wait_for_function.call_args.kwargs["arg"] == {
            "productId": product_id,
            "expectedQuantity": 2,
        }
        assert result["cart_summary"] == "Subtotal (2 items): ₹200"
    else:
        page.wait_for_function.assert_not_called()
        if status == 400:
            assert result["error"] == "Only 0 units of Test Product are in stock."


@pytest.mark.parametrize("stock_value", [2, "2", None])
def test_electromart_add_to_cart_uses_api_when_button_is_disabled_but_stock_is_available(
    monkeypatch, stock_value
):
    from unittest.mock import Mock

    product_id = "available-disabled-product"
    session_id = "available-disabled-session"
    cart_items = [{"product": {"id": product_id}, "quantity": 1}]
    add_button = Mock()
    add_button.is_visible.return_value = True
    add_button.is_disabled.return_value = True
    add_button.inner_text.return_value = "Add to Cart"
    detail = Mock()
    detail.get_attribute.return_value = product_id
    quantity_select = Mock()
    quantity_select.is_visible.return_value = True
    quantity_select.locator.return_value.count.return_value = 1
    product_response = Mock()
    product_response.status = 200
    product_data = {"id": product_id, "name": "Available Product"}
    if stock_value is not None:
        product_data["stock"] = stock_value
    product_response.json.return_value = product_data
    cart_response = Mock()
    cart_response.ok = True
    cart_response.status = 200
    cart_response.json.return_value = {"items": cart_items}
    total = Mock()
    total.inner_text.return_value = "Subtotal (1 item): ₹100"
    nav_cart = Mock()

    page = Mock()
    page.request.get.return_value = product_response
    page.request.post.return_value = cart_response
    page.locator.side_effect = {
        "#em-add-to-cart": add_button,
        ".em-detail-page": Mock(first=detail),
        "#em-qty-select": quantity_select,
        "#em-nav-cart": nav_cart,
        "#em-cart-total": total,
    }.__getitem__
    controller = ElectroMartBrowserController()
    controller._user_session_id = session_id
    monkeypatch.setattr(controller, "_ensure_page", lambda: page)

    result = controller._add_to_cart_sync(quantity=1, product_id=product_id)

    assert result["ok"] is True
    add_button.click.assert_not_called()
    page.request.get.assert_called_once_with(
        "http://localhost:5174/api/products/available-disabled-product",
        timeout=8000,
    )
    page.request.post.assert_called_once_with(
        "http://localhost:5174/api/cart/available-disabled-session/items",
        data={"product_id": product_id, "quantity": 1},
        timeout=8000,
    )
    nav_cart.click.assert_called_once_with(timeout=5000)
    page.wait_for_function.assert_called_once()


def test_electromart_add_to_cart_does_not_wait_or_post_for_out_of_stock_product(
    monkeypatch,
):
    from unittest.mock import Mock

    product_id = "out-of-stock-product"
    add_button = Mock()
    add_button.is_visible.return_value = True
    detail = Mock()
    detail.get_attribute.return_value = product_id
    quantity_select = Mock()
    quantity_select.is_visible.return_value = True
    quantity_select.locator.return_value.count.return_value = 1
    product_response = Mock()
    product_response.status = 200
    product_response.json.return_value = {
        "id": product_id,
        "name": "Unavailable Product",
        "stock": 0,
    }
    page = Mock()
    page.request.get.return_value = product_response
    page.locator.side_effect = {
        "#em-add-to-cart": add_button,
        ".em-detail-page": Mock(first=detail),
        "#em-qty-select": quantity_select,
    }.__getitem__
    controller = ElectroMartBrowserController()
    monkeypatch.setattr(controller, "_ensure_page", lambda: page)

    result = controller._add_to_cart_sync(quantity=1, product_id=product_id)

    assert result == {
        "ok": False,
        "error": "Unavailable Product is out of stock.",
    }
    add_button.click.assert_not_called()
    page.request.post.assert_not_called()
    page.wait_for_function.assert_not_called()


def test_sqlite_cart_stock_and_order_lifecycle(tmp_path: Path):
    test_db = Database(str(tmp_path / "store_test.db"))
    phones = test_db.search_products(category="Smartphones", brand="Samsung", max_price=20000)
    assert len(phones) >= 2
    target = phones[0]
    initial_stock = target.stock

    cart = test_db.add_to_cart("u1", target.id, 2)
    assert cart.item_count == 2
    assert cart.total == target.price * 2

    cart = test_db.update_cart_quantity("u1", target.id, 1)
    assert cart.item_count == 1

    info = DeliveryInfo(
        full_name="Babu Kumar",
        mobile="9876543210",
        address="12 Anna Salai",
        city="Chennai",
        state="Tamil Nadu",
        pin_code="600002",
    )
    order = test_db.create_order("u1", info, "Cash on Delivery")
    assert order.order_id.startswith("VC-")
    assert order.status == "Simulated Order Placed"
    assert order.payment_method == "Cash on Delivery"
    assert order.total == target.price

    # Stock decremented and cart cleared
    updated_product = test_db.get_product(target.id)
    assert updated_product is not None
    assert updated_product.stock == initial_stock - 1
    assert test_db.get_cart("u1").item_count == 0
    assert test_db.get_order_by_id(order.order_id) is not None
    reopened_db = Database(str(test_db.db_path))
    reopened_product = reopened_db.get_product(target.id)
    assert reopened_product is not None
    assert reopened_product.stock == updated_product.stock


def test_cart_quantity_can_exceed_twenty_within_stock(tmp_path: Path, monkeypatch):
    from app.admin_auth import create_password_hash

    test_db = Database(str(tmp_path / "large_cart_test.db"))
    product = test_db.get_product("AC-07")
    assert product is not None and product.stock > 21
    monkeypatch.setattr(main_module, "db", test_db)
    test_db.create_user_account(
        "VoiceCart Test User",
        TEST_USER_EMAIL,
        create_password_hash(TEST_USER_PASSWORD),
    )
    login = client.post(
        "/api/user/login",
        json={"email": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD},
    )
    assert login.status_code == 200
    session_id = f"large-cart-{uuid.uuid4().hex}"

    first_add = client.post(
        f"/api/cart/{session_id}/items",
        json={"product_id": product.id, "quantity": 20},
    )
    assert first_add.status_code == 200
    second_add = client.post(
        f"/api/cart/{session_id}/items",
        json={"product_id": product.id, "quantity": 1},
    )
    assert second_add.status_code == 200
    assert len(second_add.json()["items"]) == 1
    assert second_add.json()["items"][0]["quantity"] == 21

    updated = client.patch(
        f"/api/cart/{session_id}/items/{product.id}",
        json={"quantity": 22},
    )
    assert updated.status_code == 200
    assert updated.json()["items"][0]["quantity"] == 22

    exceeds_stock = client.patch(
        f"/api/cart/{session_id}/items/{product.id}",
        json={"quantity": product.stock + 1},
    )
    assert exceeds_stock.status_code == 400
    assert test_db.get_cart(session_id).items[0].quantity == 22
    client.delete(f"/api/cart/{session_id}/items/{product.id}")


def test_end_to_end_voice_shopping_and_order_placement():
    sid = f"e2e-voice-{uuid.uuid4().hex}"

    r1 = client.post("/api/voice/turn", json={"session_id": sid, "text": "Search Samsung mobile", "language": "en-IN"}).json()
    assert r1["intent"] == "search"
    assert r1["products"]
    assert "Samsung" in r1["display_response"]
    available_index = next(
        i for i, product in enumerate(r1["products"], 1) if product["stock"] >= 2
    )

    r2 = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": f"Select {available_index} product", "language": "en-IN"},
    ).json()
    assert r2["intent"] == "select"
    assert r2["checkout_state"]["selected_product"] is not None

    r3 = client.post("/api/voice/turn", json={"session_id": sid, "text": "Add this product to cart", "language": "en-IN"}).json()
    assert r3["intent"] == "add_to_cart"
    assert r3["checkout_state"]["cart"]["item_count"] == 1

    r4 = client.post("/api/voice/turn", json={"session_id": sid, "text": "Increase quantity to two", "language": "en-IN"}).json()
    assert r4["intent"] == "update_quantity"
    assert r4["checkout_state"]["cart"]["item_count"] == 2

    r5 = client.post("/api/voice/turn", json={"session_id": sid, "text": "Show my cart", "language": "en-IN"}).json()
    assert r5["intent"] == "view_cart"

    r6 = client.post("/api/voice/turn", json={"session_id": sid, "text": "Proceed to checkout", "language": "en-IN"}).json()
    assert r6["intent"] == "proceed_checkout"

    # Provide delivery info
    client.post("/api/voice/turn", json={"session_id": sid, "text": "My name is Babu Kumar", "language": "en-IN"})
    client.post("/api/voice/turn", json={"session_id": sid, "text": "9876543210", "language": "en-IN"})
    client.post("/api/voice/turn", json={"session_id": sid, "text": "Address is 12 Anna Salai", "language": "en-IN"})
    client.post("/api/voice/turn", json={"session_id": sid, "text": "City is Chennai", "language": "en-IN"})
    client.post("/api/voice/turn", json={"session_id": sid, "text": "State is Tamil Nadu", "language": "en-IN"})
    r_pin = client.post("/api/voice/turn", json={"session_id": sid, "text": "600002", "language": "en-IN"}).json()
    assert r_pin["requires_confirmation"] is True
    assert r_pin["checkout_state"]["stage"] == "awaiting_final_confirm"

    # Details confirmation validates but does not create an order.
    r_confirm_details = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Confirm details", "language": "en-IN"},
    ).json()
    assert r_confirm_details["intent"] == "confirm_details"
    assert r_confirm_details["checkout_state"]["stage"] == "details_confirmed"
    assert client.get(f"/api/orders/{sid}").json()["orders"] == []

    placed = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Place simulated order", "language": "en-IN"},
    ).json()
    assert "choose a payment method" in placed["display_response"].lower()
    assert client.get(f"/api/orders/{sid}").json()["orders"] == []
    client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Cash on Delivery", "language": "en-IN"},
    )
    placed = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Place simulated order", "language": "en-IN"},
    ).json()
    assert placed["intent"] == "place_order"
    assert placed["checkout_state"]["stage"] == "order_placed"
    order_id = placed["checkout_state"]["latest_order"]["order_id"]
    assert order_id.startswith("VC-")
    assert placed["checkout_state"]["cart"]["item_count"] == 0
    assert len(client.get(f"/api/orders/{sid}").json()["orders"]) == 1
    repeated = client.post(
        "/api/voice/turn",
        json={"session_id": sid, "text": "Place simulated order", "language": "en-IN"},
    ).json()
    assert repeated["checkout_state"]["latest_order"]["order_id"] == order_id
    assert len(client.get(f"/api/orders/{sid}").json()["orders"]) == 1

    # Voice order tracking
    r_track = client.post("/api/voice/turn", json={"session_id": sid, "text": "Track my order", "language": "en-IN"}).json()
    assert r_track["intent"] == "order_status"
    assert order_id in r_track["display_response"]


def test_voice_order_uses_electromart_cart_with_separate_conversation_id():
    cart_session_id = f"electromart-cart-{uuid.uuid4().hex}"
    conversation_id = str(uuid.uuid4())
    product = next(
        p for p in client.get("/api/products?limit=24").json()["products"] if p["stock"] > 0
    )
    added = client.post(
        f"/api/cart/{cart_session_id}/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["session_id"] == cart_session_id
    assert added.json()["item_count"] == 2

    def voice_turn(text):
        response = client.post(
            "/api/voice/turn",
            json={
                "session_id": cart_session_id,
                "conversation_id": conversation_id,
                "text": text,
                "language": "en-IN",
            },
        )
        assert response.status_code == 200
        return response.json()

    checkout = voice_turn("Proceed to checkout")
    assert checkout["checkout_state"]["session_id"] == cart_session_id
    assert checkout["checkout_state"]["cart"]["item_count"] == 2

    details = voice_turn(
        "My name is Babu Kumar, mobile number 9876543210, address 12 Anna Salai, "
        "city Chennai, state Tamil Nadu, PIN code 600002"
    )
    assert details["checkout_state"]["delivery_info"]["full_name"] == "Babu Kumar"
    assert details["checkout_state"]["cart"]["item_count"] == 2

    confirmed = voice_turn("Confirm details")
    assert confirmed["checkout_state"]["stage"] == "details_confirmed"
    assert client.get(f"/api/orders/{cart_session_id}").json()["orders"] == []

    placed = voice_turn("Place simulated order")
    assert "choose a payment method" in placed["display_response"].lower()
    payment = voice_turn("Cash on Delivery")
    assert payment["checkout_state"]["payment_method"] == "Cash on Delivery"
    placed = voice_turn("Place simulated order")
    assert placed["intent"] == "place_order"
    order_id = placed["checkout_state"]["latest_order"]["order_id"]
    assert order_id.startswith("VC-")
    assert placed["checkout_state"]["cart"]["item_count"] == 0

    orders = client.get(f"/api/orders/{cart_session_id}").json()["orders"]
    assert len(orders) == 1
    order = orders[0]
    assert order["order_id"] == order_id
    assert order["status"] == "Simulated Order Placed"
    assert order["items"][0]["product"]["name"] == product["name"]
    assert order["items"][0]["quantity"] == 2
    assert order["total"] == product["price"] * 2
    assert order["created_at"]
    assert client.get(f"/api/orders/{conversation_id}").json()["orders"] == []


def test_large_catalog_idempotent_seeding_pagination_and_sorting(tmp_path: Path):
    from app.models import CATEGORIES

    db_file = tmp_path / "catalog_test.db"
    db1 = Database(str(db_file))
    total_1 = db1.count_products()
    assert total_1 >= 150

    # Re-initializing Database on the same SQLite file must not duplicate products
    db2 = Database(str(db_file))
    total_2 = db2.count_products()
    assert total_2 == total_1

    # Every category must have products
    for cat in CATEGORIES:
        assert db2.count_products(category=cat) > 0, f"Empty category: {cat}"

    # Pagination & sorting via API
    p1 = client.get("/api/products?limit=24&offset=0&sort=price_asc&include_highlights=true").json()
    assert p1["total_count"] >= 150
    assert p1["has_more"] is True
    assert len(p1["products"]) == 24
    assert len(p1["featured"]) > 0
    assert len(p1["bestsellers"]) > 0
    prices = [item["price"] for item in p1["products"]]
    assert prices == sorted(prices)

    # Voice search for Smart TVs under 35000
    tv_resp = client.post("/api/voice/turn", json={"session_id": f"tv-test-{uuid.uuid4().hex}", "text": "Show Smart TVs under 35000", "language": "en-IN"}).json()
    assert tv_resp["intent"] == "search"
    assert tv_resp["products"]
    assert all(product["category"] == "Smart TVs" for product in tv_resp["products"])


def test_catalog_descriptions_and_fuzzy_product_search():
    catalog = client.get("/api/products?limit=200").json()
    products = catalog["products"]
    assert catalog["total_count"] >= 150
    assert len(products) == catalog["total_count"]
    assert all(product["description"].strip() for product in products)
    assert len({product["description"] for product in products}) == len(products)

    exact = client.get("/api/products?q=Apple%20MacBook&limit=20").json()["products"]
    spoken_variation = client.get("/api/products?q=Apple%20Mack%20Book&limit=20").json()["products"]
    assert exact
    assert {product["id"] for product in spoken_variation} == {
        product["id"] for product in exact
    }

    voice = client.post(
        "/api/voice/turn",
        json={
            "session_id": f"fuzzy-search-{uuid.uuid4().hex}",
            "text": "I want to search Apple Mack Book",
            "language": "en-IN",
        },
    ).json()
    assert voice["intent"] == "search"
    assert {product["id"] for product in voice["products"]} == {
        product["id"] for product in exact
    }
    assert all(product["description"] for product in voice["products"])


def test_customer_details_payment_and_persistent_simulated_order():
    session_id = f"manual-checkout-{uuid.uuid4().hex}"
    product = next(
        product
        for product in client.get("/api/products?limit=200").json()["products"]
        if product["stock"] > 0
    )
    added = client.post(
        f"/api/cart/{session_id}/items",
        json={"product_id": product["id"], "quantity": 2},
    )
    assert added.status_code == 200

    details = {
        "full_name": "Arun Kumar",
        "mobile": "9876543210",
        "address": "25 Gandhi Street",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "pin_code": "600002",
    }
    invalid = {**details, "mobile": "123"}
    assert client.post(
        f"/api/checkout/{session_id}/details",
        json={"delivery_info": invalid},
    ).status_code == 400

    saved = client.post(
        f"/api/checkout/{session_id}/details",
        json={"delivery_info": details},
    )
    assert saved.status_code == 200
    payment = client.post(
        f"/api/checkout/{session_id}/payment",
        json={"payment_method": "Cash on Delivery"},
    )
    assert payment.status_code == 200
    assert payment.json()["payment_method"] == "Cash on Delivery"

    placed = client.post(
        f"/api/checkout/{session_id}/place",
        json={
            "delivery_info": details,
            "payment_method": "Cash on Delivery",
            "confirmed": True,
        },
    )
    assert placed.status_code == 200
    order = placed.json()["order"]
    assert order["payment_method"] == "Cash on Delivery"
    assert order["status"] == "Simulated Order Placed"
    assert order["customer_name"] == details["full_name"]
    assert order["phone"] == details["mobile"]
    assert order["delivery_info"]["city"] == details["city"]
    assert order["delivery_info"]["state"] == details["state"]
    assert order["delivery_info"]["pin_code"] == details["pin_code"]
    assert details["address"] in order["delivery_address"]
    assert order["total"] == product["price"] * 2
    assert placed.json()["cart"]["item_count"] == 0

    reloaded_orders = client.get(f"/api/orders/{session_id}").json()["orders"]
    assert [saved_order["order_id"] for saved_order in reloaded_orders] == [order["order_id"]]
    assert reloaded_orders[0]["items"][0]["quantity"] == 2
    assert reloaded_orders[0]["payment_method"] == "Cash on Delivery"


def test_admin_auth_product_management_and_catalog_integration(monkeypatch, tmp_path: Path):
    from app.admin_auth import create_password_hash
    from app.config import settings
    from PIL import Image

    password = "test-admin-password-2026"
    email = "catalog-admin@example.test"
    monkeypatch.setattr(settings, "ADMIN_EMAIL", email)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", password)
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "test-session-secret-with-sufficient-entropy")
    database_path = tmp_path / "admin_catalog.db"
    test_database = Database(str(database_path))
    monkeypatch.setattr(main_module, "db", test_database)
    test_user = test_database.create_user(
        "catalog-voice-user", create_password_hash("catalog-voice-user-password")
    )
    user_session_id = test_database.create_auth_session(
        test_user["id"], "user", int(time.time()) + 3600
    )
    from app.user_auth import create_user_token

    admin_client = TestClient(app, base_url="http://localhost")
    admin_client.cookies.set(
        "voicecart_user",
        create_user_token(
            test_user["id"], test_user["username"], user_session_id
        ),
        domain="localhost.local",
        path="/",
    )

    assert admin_client.get("/api/admin/products").status_code == 401
    assert admin_client.get("/api/user/session").status_code == 200
    assert admin_client.post("/api/admin/logout").status_code == 200
    user_only = TestClient(app, base_url="http://localhost")
    user_only.cookies.set(
        "voicecart_user",
        create_user_token(test_user["id"], test_user["username"], user_session_id),
        domain="localhost.local",
        path="/",
    )
    assert user_only.get("/api/admin/products").status_code == 401
    assert admin_client.post(
        "/api/admin/login", json={"email": email, "password": "wrong"}
    ).status_code == 401

    login = admin_client.post(
        "/api/admin/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    assert "httponly" in login.headers["set-cookie"].lower()
    assert admin_client.get("/api/admin/session").json()["username"] == email
    assert admin_client.get("/api/user/session").status_code == 401

    user_session_id = test_database.create_auth_session(
        test_user["id"], "user", int(time.time()) + 3600
    )
    admin_client.cookies.set(
        "voicecart_user",
        create_user_token(test_user["id"], test_user["username"], user_session_id),
    )
    user_session = admin_client.get("/api/user/session")
    assert user_session.status_code == 200, user_session.text
    cross_origin = admin_client.get(
        "/api/admin/products", headers={"Origin": "https://attacker.example"}
    )
    assert cross_origin.status_code == 403

    form = {
        "name": "VoiceCart Admin Aurora X1",
        "brand": "VoiceCart Labs",
        "category": "Headphones & Earbuds",
        "description": "Portable wireless speaker added through admin catalog management.",
        "price": "5499",
        "stock": "4",
    }
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGMIyPMGAAIbAQpTx6xjAAAAAElFTkSuQmCC"
    )
    created = admin_client.post(
        "/api/admin/products",
        data=form,
        files={"image": ("speaker.png", png, "image/png")},
    )
    assert created.status_code == 200, created.text
    product = created.json()
    assert product["stock"] == 4
    uploaded_image = admin_client.get(product["image_url"])
    with Image.open(BytesIO(uploaded_image.content)) as decoded_image:
        assert decoded_image.size == (1, 1)
    assert admin_client.get(f"/api/products/{product['id']}").json()["name"] == form["name"]

    duplicate = admin_client.post(
        "/api/admin/products",
        data=form,
        files={"image": ("duplicate.png", png, "image/png")},
    )
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"]

    voice = admin_client.post(
        "/api/voice/turn",
        json={
            "session_id": f"admin-catalog-{uuid.uuid4().hex}",
            "text": "Search for VoiceCart Admin Aurora X1",
            "language": "en-IN",
        },
    )
    assert voice.status_code == 200
    assert product["id"] in {item["id"] for item in voice.json()["products"]}

    updated_form = {**form, "name": "VoiceCart Admin Aurora X1 Pro", "stock": "0"}
    updated = admin_client.put(
        f"/api/admin/products/{product['id']}",
        data=updated_form,
        files={"image": ("speaker-updated.png", png, "image/png")},
    )
    assert updated.status_code == 200
    assert updated.json()["stock"] == 0
    assert admin_client.get(f"/api/products/{product['id']}").json()["name"] == updated_form["name"]
    updated_voice = admin_client.post(
        "/api/voice/turn",
        json={
            "session_id": f"admin-updated-{uuid.uuid4().hex}",
            "text": "Search for VoiceCart Admin Aurora X1 Pro",
            "language": "en-IN",
        },
    )
    assert product["id"] in {item["id"] for item in updated_voice.json()["products"]}
    assert admin_client.get(
        "/api/admin/products?q=Aurora&category=Headphones+%26+Earbuds"
    ).json()["total_count"] == 1

    reloaded = Database(str(database_path)).get_product(product["id"])
    assert reloaded is not None
    assert reloaded.name == updated_form["name"]
    assert reloaded.stock == 0

    deleted = admin_client.delete(f"/api/admin/products/{product['id']}")
    assert deleted.status_code == 200
    assert admin_client.get(f"/api/products/{product['id']}").status_code == 404
    assert test_database.get_product(product["id"]) is None

    logout = admin_client.post("/api/admin/logout")
    assert logout.status_code == 200
    assert admin_client.get("/api/admin/products").status_code == 401


def test_admin_auth_requires_credentials_and_rejects_invalid_image(monkeypatch, tmp_path: Path):
    from app.config import settings

    monkeypatch.setattr(settings, "ADMIN_EMAIL", "")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "")
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "")
    admin_client = TestClient(app, base_url="http://localhost")
    unavailable = admin_client.post(
        "/api/admin/login", json={"email": "admin@example.test", "password": "not-configured"}
    )
    assert unavailable.status_code == 503
    assert admin_client.get("/api/admin/products").status_code == 503

    monkeypatch.setattr(settings, "ADMIN_EMAIL", "catalog-admin@example.test")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "test-admin-password")
    monkeypatch.setattr(
        settings, "ADMIN_SESSION_SECRET", "test-session-secret-with-at-least-32-bytes"
    )
    test_database = Database(str(tmp_path / "admin_auth.db"))
    monkeypatch.setattr(main_module, "db", test_database)
    login = admin_client.post(
        "/api/admin/login",
        json={"email": "catalog-admin@example.test", "password": "test-admin-password"},
    )
    assert login.status_code == 200
    invalid_image = admin_client.post(
        "/api/admin/products",
        data={
            "name": "Invalid Image Test",
            "brand": "VoiceCart Labs",
            "category": "Accessories",
            "description": "Image validation test item.",
            "price": "10",
            "stock": "0",
        },
        files={"image": ("invalid.png", b"not an image", "image/png")},
    )
    assert invalid_image.status_code == 400

