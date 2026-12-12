"""First-run setup, login and session endpoints."""

from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.security import hash_password, needs_rehash, verify_password
from app.models import User
from app.schemas import AuthStatus, LoginRequest, SetupRequest, UserOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/status", response_model=AuthStatus)
async def auth_status(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthStatus:
    total = await db.scalar(select(func.count(User.id)))
    user: User | None = None
    if request.session.get("uid"):
        user = await db.get(User, int(request.session["uid"]))
    return AuthStatus(
        initialized=bool(total),
        authenticated=user is not None,
        username=user.username if user else None,
        setup_token_required=not bool(total),
    )


@router.post("/setup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def setup(
    payload: SetupRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    if not payload.setup_token or not secrets.compare_digest(
        payload.setup_token, settings.resolve_setup_token()
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="初始化令牌不正确")

    # Single statement: concurrent setups cannot both pass the "no user" check.
    result = await db.execute(
        text(
            "INSERT INTO user (username, password_hash) "
            "SELECT :username, :password_hash "
            "WHERE NOT EXISTS (SELECT 1 FROM user)"
        ),
        {"username": payload.username, "password_hash": hash_password(payload.password)},
    )
    await db.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="管理员已存在")

    user = await db.scalar(select(User).where(User.username == payload.username))
    if user is None:  # pragma: no cover - defensive
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="初始化失败")

    request.session.clear()
    request.session["uid"] = user.id
    logger.info("管理员账号 %s 初始化完成", user.username)
    return user


@router.post("/login", response_model=UserOut)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    user = await db.scalar(select(User).where(User.username == payload.username.strip()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        await db.commit()

    request.session.clear()
    request.session["uid"] = user.id
    logger.info("用户 %s 登录成功", user.username)
    return user


@router.post("/logout")
async def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"ok": True}


@router.post("/change-password")
async def change_password(
    payload: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    current = str(payload.get("current_password") or "")
    new = str(payload.get("new_password") or "")
    if len(new) < 6 or len(new.encode("utf-8")) > 72:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="新密码需 6 位以上且不超过 72 字节")
    if not verify_password(current, user.password_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="当前密码不正确")
    user.password_hash = hash_password(new)
    await db.commit()
    return {"ok": True}


@router.post("/forgot-password")
async def forgot_password(payload: dict, db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    if not secrets.compare_digest(str(payload.get("setup_token") or ""), settings.resolve_setup_token()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="初始化令牌不正确")
    username = str(payload.get("username") or "").strip()
    new = str(payload.get("new_password") or "")
    if len(new) < 6 or len(new.encode("utf-8")) > 72:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="新密码需 6 位以上且不超过 72 字节")
    user = await db.scalar(select(User).where(User.username == username))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    user.password_hash = hash_password(new)
    await db.commit()
    logger.warning("用户 %s 通过初始化令牌重置了密码", username)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
