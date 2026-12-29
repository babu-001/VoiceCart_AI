"""Shared same-origin and trusted-frontend checks for cookie-authenticated requests."""
from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

from app.config import settings


def validate_request_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    parsed_origin = urlsplit(origin)
    if (
        parsed_origin.scheme not in ("http", "https")
        or parsed_origin.path not in ("", "/")
        or parsed_origin.query
        or parsed_origin.fragment
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin account request rejected.",
        )
    expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
    trusted_origins = {
        configured.strip().rstrip("/").casefold()
        for configured in settings.VOICECART_ALLOWED_ORIGINS.split(",")
        if configured.strip()
    }
    if (
        origin.rstrip("/").casefold() != expected_origin.casefold()
        and origin.rstrip("/").casefold() not in trusted_origins
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-origin account request rejected.",
        )
