"""SQLite-backed user registration and signed user-session authentication."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from binascii import Error as Base64Error

from fastapi import HTTPException, Request, status

from app.auth_common import validate_request_origin
from app.config import settings

USER_COOKIE_NAME = "voicecart_user"
USER_SESSION_SECONDS = 30 * 24 * 60 * 60


def _encode_payload(value: dict[str, str | int]) -> str:
    return base64.urlsafe_b64encode(
        json.dumps(value, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")


def create_user_token(
    user_id: str,
    username: str,
    session_id: str | None = None,
    full_name: str = "",
    email: str = "",
) -> str:
    payload = _encode_payload(
        {
            "sub": user_id,
            "username": username,
            "full_name": full_name,
            "email": email,
            "role": "user",
            "sid": session_id or secrets.token_urlsafe(32),
            "exp": int(time.time()) + USER_SESSION_SECONDS,
        }
    )
    signature = hmac.new(
        settings.USER_SESSION_SECRET.encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{signature}"


def read_user_session(request: Request) -> dict[str, str]:
    secret = settings.USER_SESSION_SECRET.encode("utf-8")
    if len(secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="User authentication is not configured.",
        )
    validate_request_origin(request)

    try:
        payload, signature = request.cookies.get(USER_COOKIE_NAME, "").split(".", 1)
        expected = hmac.new(secret, payload.encode("ascii"), hashlib.sha256).hexdigest()
        if not secrets.compare_digest(signature, expected):
            raise ValueError("Invalid signature")
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        user_id = claims["sub"]
        username = claims["username"]
        session_id = claims["sid"]
        if (
            claims["role"] != "user"
            or not isinstance(user_id, str)
            or not isinstance(username, str)
            or not isinstance(session_id, str)
            or not isinstance(claims["exp"], int)
            or claims["exp"] <= int(time.time())
        ):
            raise ValueError("Invalid session")
        return {
            "id": user_id,
            "username": username,
            "full_name": str(claims.get("full_name", "")),
            "email": str(claims.get("email", "")),
            "session_id": session_id,
        }
    except (
        ValueError,
        TypeError,
        KeyError,
        UnicodeError,
        json.JSONDecodeError,
        Base64Error,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User authentication required.",
        ) from None


def require_user(request: Request) -> dict[str, str]:
    return read_user_session(request)
