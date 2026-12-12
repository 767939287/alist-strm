"""Built-in plugin catalog and global toggles."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Plugin
from app.schemas import PluginSettingIn
from app.services.config_snapshot import snapshot_best_effort

router = APIRouter(
    prefix="/api/plugins",
    tags=["plugins"],
    dependencies=[Depends(get_current_user)],
)

CATALOG: list[dict[str, Any]] = [
    {
        "key": "content_replace",
        "name": "STRM 内容替换",
        "version": "0.1",
        "description": "生成时自动替换 STRM 内的文本内容，例如把内网 OpenList 地址换成公网地址。",
        "scope": "both",
    },
    {
        "key": "custom_name",
        "name": "自定义 STRM 文件名",
        "version": "0.2",
        "description": "可自定义为 xxx.strm 或 xxx.mp4.strm 等格式；自定义后 Emby 同步删除可能失效。",
        "scope": "both",
    },
    {
        "key": "illegal_name",
        "name": "非法文件名修正",
        "version": "0.5",
        "description": "重命名远端非法文件名、去除特殊字符/截断过长名称；有损运行效率，非必要不建议开启。",
        "scope": "both",
    },
    {
        "key": "keyword_filter",
        "name": "文件名关键词过滤",
        "version": "0.2",
        "description": "过滤文件名含特定关键词的文件，作用于每层文件夹、媒体文件与复制文件。",
        "scope": "both",
    },
    {
        "key": "scan_filter",
        "name": "高级扫描过滤设置",
        "version": "0.1",
        "description": "覆盖系统扫描设置，自定义媒体/复制文件后缀与大小范围，可按任务单独配置。",
        "scope": "both",
    },
    {
        "key": "request_delay",
        "name": "任务请求延时",
        "version": "0.1",
        "description": "运行任务时各请求行为后延时指定时间，降低网盘风控几率。",
        "scope": "both",
    },
    {
        "key": "iso_compat",
        "name": "Infuse.ISO 兼容",
        "version": "0.3",
        "description": "遵循 Infuse 规则，以 .iso.strm 为后缀命名生成 ISO 文件，修正签名干扰。",
        "scope": "both",
    },
]


async def _load_plugins(db: AsyncSession) -> dict[str, Plugin]:
    rows = (await db.scalars(select(Plugin))).all()
    return {row.key: row for row in rows}


@router.get("")
async def list_plugins(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    existing = await _load_plugins(db)
    result: list[dict[str, Any]] = []
    for item in CATALOG:
        row = existing.get(item["key"])
        result.append(
            {
                **item,
                "enabled": bool(row.enabled) if row else False,
                "config": (row.config_json or {}) if row else {},
            }
        )
    return result


@router.put("/{key}")
async def update_plugin(
    key: str,
    payload: PluginSettingIn,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if key not in {item["key"] for item in CATALOG}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="插件不存在")

    row = await db.scalar(select(Plugin).where(Plugin.key == key))
    if row is None:
        row = Plugin(key=key, enabled=payload.enabled, config_json=payload.config)
        db.add(row)
    else:
        row.enabled = payload.enabled
        row.config_json = payload.config
    await db.commit()
    await snapshot_best_effort(db)
    return {"key": key, "enabled": payload.enabled, "config": payload.config}
