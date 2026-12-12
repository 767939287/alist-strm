"""HMAC signing for resolver URLs."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Setting

SIGN_SETTING = "sign_secret"


def canonical_path(path: str) -> str:
    return "/" + (path or "").strip("/")


async def get_sign_secret(db: AsyncSession) -> str:
    row = await db.get(Setting, SIGN_SETTING)
    if row is not None and row.value:
        return row.value
    value = secrets.token_urlsafe(32)
    if row is None:
        db.add(Setting(key=SIGN_SETTING, value=value))
    else:
        row.value = value
    await db.commit()
    return value


async def reset_sign_secret(db: AsyncSession) -> str:
    value = secrets.token_urlsafe(32)
    row = await db.get(Setting, SIGN_SETTING)
    if row is None:
        db.add(Setting(key=SIGN_SETTING, value=value))
    else:
        row.value = value
    await db.commit()
    return value


def sign_path(secret: str, storage_id: int, path: str) -> str:
    message = f"{storage_id}:{canonical_path(path)}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_sign(secret: str, storage_id: int, path: str, signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(sign_path(secret, storage_id, path), signature)
