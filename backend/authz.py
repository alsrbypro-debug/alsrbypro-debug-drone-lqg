"""تبسيط فرض الصلاحيات وفق RBAC في ERD v3."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, Request

from db import get_user_by_username, write_audit_log


SESSION_TTL_SECONDS = 8 * 60 * 60
_SESSION_SECRET = secrets.token_bytes(32)


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def issue_session_token(user: Dict[str, Any]) -> str:
    """Issue a signed, expiring bearer token bound to a verified user."""
    now = int(time.time())
    payload = {
        "sub": user["UserName"],
        "iat": now,
        "exp": now + SESSION_TTL_SECONDS,
        "nonce": secrets.token_urlsafe(12),
    }
    body = _b64encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    )
    signature = hmac.new(_SESSION_SECRET, body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def _verify_session_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        body, encoded_signature = token.split(".", 1)
        expected = hmac.new(
            _SESSION_SECRET, body.encode("ascii"), hashlib.sha256
        ).digest()
        supplied = _b64decode(encoded_signature)
        if not hmac.compare_digest(expected, supplied):
            return None
        payload = json.loads(_b64decode(body).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        if not isinstance(payload.get("sub"), str) or not payload["sub"].strip():
            return None
        expires_at = payload.get("exp")
        if not isinstance(expires_at, int) or expires_at <= int(time.time()):
            return None
        return payload
    except (binascii.Error, ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        return None


def _bearer_token(request: Request) -> Optional[str]:
    authorization = request.headers.get("Authorization", "").strip()
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def require_authenticated_user(request: Request) -> Dict[str, Any]:
    cached = getattr(request.state, "authenticated_user", None)
    if cached is not None:
        return cached

    token = _bearer_token(request)
    payload = _verify_session_token(token) if token else None
    if not payload:
        raise HTTPException(
            status_code=401,
            detail="يلزم تسجيل الدخول لتنفيذ هذه العملية",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = get_user_by_username(payload["sub"])
    if not user or not int(user.get("IsActive") or 0):
        raise HTTPException(
            status_code=401,
            detail="جلسة الدخول غير صالحة",
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.authenticated_user = user
    return user


def current_username(request: Request) -> Optional[str]:
    try:
        return require_authenticated_user(request)["UserName"]
    except HTTPException:
        return None


def require_permission(permission_code: str, *, optional_guest_read: bool = False):
    """FastAPI dependency factory; anonymous access is never permitted."""

    def _dep(user=Depends(require_authenticated_user)):
        username = user["UserName"]
        if permission_code not in (user.get("permissions") or []):
            write_audit_log(
                user_name=username,
                action="auth.denied",
                entity_name="Permission",
                entity_id=permission_code,
                status="denied",
                details=permission_code,
            )
            raise HTTPException(
                status_code=403,
                detail=f"لا تملك صلاحية: {permission_code} (دورك: {user.get('RoleName')})",
            )
        return user

    return _dep
