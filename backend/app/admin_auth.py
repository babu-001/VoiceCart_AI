"""Admin password verification and signed session-cookie authentication."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from binascii import Error as Base64Error

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, status

from app.auth_common import validate_request_origin
from app.config import settings

ADMIN_COOKIE_NAME = "voicecart_admin"
ADMIN_SESSION_SECONDS = 8 * 60 * 60
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 64
_PASSWORD_HASHER = PasswordHasher()


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_password_hash(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Passwords must be at least 12 characters.")
    return _PASSWORD_HASHER.hash(password)


def admin_configuration_ready() -> bool:
    return (
        bool(settings.ADMIN_EMAIL.strip())
        and len(settings.ADMIN_EMAIL.strip()) <= 254
        and 12 <= len(settings.ADMIN_PASSWORD) <= 1024
        and len(settings.ADMIN_SESSION_SECRET.encode("utf-8")) >= 32
    )


def verify_password(password: str, password_hash: str) -> bool:
    if len(password) < 12:
        return False
    if password_hash.startswith("$argon2"):
        try:
            return _PASSWORD_HASHER.verify(password_hash, password)
        except (InvalidHashError, VerificationError, VerifyMismatchError, TypeError):
            return False

    try:
        algorithm, encoded_salt, encoded_digest = password_hash.split("$")
        salt = _b64decode(encoded_salt)
        expected = _b64decode(encoded_digest)
        if algorithm != "scrypt" or len(salt) < 16 or len(expected) != SCRYPT_DKLEN:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_DKLEN,
            maxmem=128 * 1024 * 1024,
        )
        return secrets.compare_digest(actual, expected)
    except (ValueError, TypeError, Base64Error):
        return False


def create_admin_token(
    admin_id: str, username: str, session_id: str | None = None
) -> str:
    payload = _b64encode(
        json.dumps(
            {
                "sub": admin_id,
                "username": username,
                "role": "admin",
                "sid": session_id or secrets.token_urlsafe(32),
                "exp": int(time.time()) + ADMIN_SESSION_SECONDS,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signature = hmac.new(
        settings.ADMIN_SESSION_SECRET.encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload}.{_b64encode(signature)}"


def read_admin_session(request: Request) -> dict[str, str]:
    if not admin_configuration_ready():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin authentication is not configured.",
        )

    validate_request_origin(request)

    token = request.cookies.get(ADMIN_COOKIE_NAME, "")
    try:
        payload, encoded_signature = token.split(".", 1)
        expected_signature = hmac.new(
            settings.ADMIN_SESSION_SECRET.encode("utf-8"),
            payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not secrets.compare_digest(_b64decode(encoded_signature), expected_signature):
            raise ValueError("Invalid signature")
        claims = json.loads(_b64decode(payload))
        admin_id = claims["sub"]
        username = claims["username"]
        session_id = claims["sid"]
        if (
            claims["role"] != "admin"
            or not isinstance(admin_id, str)
            or not isinstance(username, str)
            or not isinstance(session_id, str)
            or not isinstance(claims["exp"], int)
            or claims["exp"] <= int(time.time())
        ):
            raise ValueError("Expired or invalid session")
        return {"id": admin_id, "username": username, "session_id": session_id}
    except (ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError, Base64Error):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin authentication required.",
        ) from None


def require_admin(request: Request) -> dict[str, str]:
    return read_admin_session(request)
