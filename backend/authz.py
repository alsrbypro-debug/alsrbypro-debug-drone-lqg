"""تبسيط فرض الصلاحيات وفق RBAC في ERD v3."""
from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException

from db import get_user_by_username, user_has_permission, write_audit_log


def current_username(x_user_name: Optional[str] = Header(default=None, alias="X-User-Name")) -> Optional[str]:
    return (x_user_name or "").strip() or None


def require_permission(permission_code: str, *, optional_guest_read: bool = False):
    """
    FastAPI dependency factory.
    إذا لم يُرسل X-User-Name: نسمح بالقراءة الخفيفة للتوافق، ونفرض الكتابة.
    """

    def _dep(x_user_name: Optional[str] = Header(default=None, alias="X-User-Name")):
        username = (x_user_name or "").strip()
        # مسارات الكتابة تتطلب مستخدمًا
        write_like = permission_code.endswith(".write") or permission_code.endswith(".run") or permission_code.endswith(".manage")
        if not username:
            if write_like and not optional_guest_read:
                raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول لتنفيذ هذه العملية")
            return None
        user = get_user_by_username(username)
        if not user:
            raise HTTPException(status_code=401, detail="مستخدم غير معروف")
        if not user_has_permission(username, permission_code):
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
