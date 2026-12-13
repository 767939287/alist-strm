"""Application entrypoint.

Run locally:  uvicorn app.main:app --reload --port 5000
The React/Vue build in ``frontend/dist`` is served from ``/`` when present.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator

import yaml
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from app.api import auth, config as config_api, health, plugins, resolver, settings as settings_api, storages, system as system_api, tasks, webhook
from app.core.config import BACKEND_DIR, settings
from app.core.db import SessionLocal, engine
from app.core.logging import setup_logging
from app.models import Storage, Task, User
from app.services.config_snapshot import SNAPSHOT_PATH, import_data
from app.core.security import hash_password
from app.services.scheduler import refresh_jobs, scheduler
from app.services.task_engine import task_engine

logger = logging.getLogger(__name__)


def run_migrations() -> None:
    """Apply Alembic migrations using a sync connection (safe at startup)."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    # Alembic's fileConfig would otherwise reset our application logging.
    config.attributes["skip_logging"] = True
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{settings.db_path}")
    command.upgrade(config, "head")
    # SQLite creates the file world-readable; it holds password hashes and tokens.
    with contextlib.suppress(OSError):
        os.chmod(settings.db_path, 0o600)


async def bootstrap_admin() -> None:
    if not settings.admin_username or not settings.admin_password:
        return
    if len(settings.admin_password.encode("utf-8")) > 72:
        logger.error("AS_ADMIN_PASSWORD 超过 bcrypt 的 72 字节限制，跳过自动建号")
        return
    async with SessionLocal() as db:
        total = await db.scalar(select(func.count(User.id)))
        if total:
            return
        db.add(
            User(
                username=settings.admin_username,
                password_hash=hash_password(settings.admin_password),
            )
        )
        await db.commit()
        logger.info("已根据环境变量创建管理员 %s", settings.admin_username)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings.ensure_dirs()
    setup_logging()
    await asyncio.to_thread(run_migrations)
    await bootstrap_admin()
    async with SessionLocal() as db:
        total = await db.scalar(select(func.count(User.id)))
    if not total:
        logger.warning("首次初始化令牌: %s", settings.resolve_setup_token())

    if SNAPSHOT_PATH.exists():
        async with SessionLocal() as db:
            try:
                data = yaml.safe_load(SNAPSHOT_PATH.read_text(encoding="utf-8"))
                result = await import_data(db, data, replace=True)
                logger.info("已按 config.yaml 加载配置: %s", result)
            except Exception:  # noqa: BLE001
                logger.exception("加载 config.yaml 失败，继续使用数据库中的配置")

    try:
        from app.api.settings import load_settings
        from app.services.log_cleanup import cleanup_logs

        async with SessionLocal() as db:
            stored = await load_settings(db)
        cleaned = cleanup_logs(
            int(stored.get("log_retention_days", 7)),
            int(stored.get("task_log_max_lines", 1000)),
        )
        logger.info("日志清理完成: 删除 %s 个，截断 %s 行", cleaned["removed"], cleaned["trimmed"])
    except Exception:  # noqa: BLE001 - logging cleanup must not block startup
        logger.exception("日志清理失败，继续启动")

    await task_engine.recover_stale_runs()
    if settings.enable_scheduler and not scheduler.running:
        scheduler.start()
        await refresh_jobs()
        logger.info("任务调度器已启动")

    logger.info("%s %s 启动完成", settings.app_name, settings.version)
    yield

    if scheduler.running:
        scheduler.shutdown(wait=False)
    await task_engine.shutdown()
    await engine.dispose()


def create_app() -> FastAPI:
    settings.ensure_dirs()
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        docs_url="/api/docs" if settings.debug else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.debug else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.resolve_secret_key(),
        session_cookie=settings.session_cookie,
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=settings.cookie_secure,
    )

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # Cookie sessions + JSON APIs: require the XHR header on mutating calls.
        # Element Plus/axios always sends it; plain form cross-site posts cannot.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
            if request.headers.get("x-requested-with") != "XMLHttpRequest":
                return JSONResponse({"detail": "CSRF 校验失败"}, status_code=403)
        return await call_next(request)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(storages.router)
    app.include_router(tasks.router)
    app.include_router(plugins.router)
    app.include_router(settings_api.router)
    app.include_router(resolver.router)
    app.include_router(webhook.router)
    app.include_router(config_api.router)
    app.include_router(system_api.router)

    if settings.frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(settings.frontend_dist), html=True), name="frontend")

    return app


app = create_app()
