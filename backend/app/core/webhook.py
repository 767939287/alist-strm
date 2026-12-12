"""Webhook token management."""

from __future__ import annotations

import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Setting

WEBHOOK_SETTING = "webhook_token"


async def get_webhook_token(db: AsyncSession) -> str:
    row = await db.get(Setting, WEBHOOK_SETTING)
    if row is not None and row.value:
        return row.value
    return await reset_webhook_token(db)


async def reset_webhook_token(db: AsyncSession) -> str:
    value = secrets.token_urlsafe(24)
    row = await db.get(Setting, WEBHOOK_SETTING)
    if row is None:
        db.add(Setting(key=WEBHOOK_SETTING, value=value))
    else:
        row.value = value
    await db.commit()
    return value
