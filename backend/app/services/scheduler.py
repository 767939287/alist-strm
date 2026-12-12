"""Cron scheduling for tasks (APScheduler, in-process)."""

from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Task
from app.services.task_engine import TaskBusyError, task_engine

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone=settings.tz)


def validate_cron(expression: str) -> CronTrigger | None:
    expression = (expression or "").strip()
    if not expression:
        return None
    try:
        return CronTrigger.from_crontab(expression, timezone=settings.tz)
    except ValueError as exc:
        raise ValueError(f"Crontab 表达式无效: {exc}") from exc


async def _run_job(task_id: int) -> None:
    try:
        run_id = await task_engine.start_run(task_id, trigger="cron")
        logger.info("定时任务 %s 已启动，run=%s", task_id, run_id)
    except TaskBusyError:
        logger.warning("定时任务 %s 正在运行，跳过本次触发", task_id)
    except Exception:  # noqa: BLE001
        logger.exception("定时任务 %s 启动失败", task_id)


async def refresh_jobs() -> None:
    if not settings.enable_scheduler or not scheduler.running:
        return
    async with SessionLocal() as db:
        tasks = (await db.scalars(select(Task))).all()

    desired: dict[str, CronTrigger] = {}
    for task in tasks:
        if not task.enabled or not task.cron.strip():
            continue
        try:
            trigger = validate_cron(task.cron)
        except ValueError as exc:
            logger.warning("任务 %s 的 %s", task.id, exc)
            continue
        if trigger is not None:
            desired[f"task:{task.id}"] = trigger

    existing = {job.id for job in scheduler.get_jobs() if job.id.startswith("task:")}
    for job_id, trigger in desired.items():
        if scheduler.get_job(job_id) is not None:
            scheduler.reschedule_job(job_id, trigger=trigger)
        else:
            scheduler.add_job(
                _run_job,
                trigger,
                args=[int(job_id.split(":", 1)[1])],
                id=job_id,
                replace_existing=True,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=60,
            )
    for job_id in existing - desired.keys():
        try:
            scheduler.remove_job(job_id)
        except Exception:  # noqa: BLE001 - job may already be gone
            pass


def get_next_run(task_id: int) -> datetime | None:
    if not scheduler.running:
        return None
    job = scheduler.get_job(f"task:{task_id}")
    if job is None:
        return None
    try:
        return job.next_run_time
    except AttributeError:  # tentative job before scheduler start
        return None
