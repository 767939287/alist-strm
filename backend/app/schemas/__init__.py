"""Pydantic request/response models."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TASK_MODES = ("incremental", "sync", "append")
STORAGE_DRIVERS = ("openlist", "webdav", "local")

_INVALID_NAME_CHARS = set('\\/:*?"<>|')
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def normalize_output_dir(value: str) -> str:
    """Normalize a user supplied output directory.

    Absolute paths are kept as-is (``/volume1/strm/movies``, ``D:/strm``),
    relative paths stay relative and are resolved against the STRM root by the
    writer. ``..`` segments and control/invalid characters are still rejected.
    """
    raw = (value or "").strip()
    if not raw:
        return ""
    if _CONTROL_CHARS.search(raw):
        raise ValueError("输出目录包含控制字符")

    prefix = ""
    rest = raw
    drive = re.match(r"^([A-Za-z]:)[\\/]", rest)
    if drive:
        prefix = drive.group(1) + "/"
        rest = rest[drive.end():]
    elif rest.startswith(("//", "\\\\")):
        prefix = "//"
        rest = rest.lstrip("\\/")
    elif rest.startswith(("/", "\\")):
        prefix = "/"
        rest = rest.lstrip("\\/")

    segments = [segment for segment in re.split(r"[\\/]+", rest) if segment]
    if not segments:
        if prefix:
            raise ValueError("输出目录不能是根目录")
        return ""

    for segment in segments:
        if segment in {".", ".."}:
            raise ValueError("输出目录不能包含 . 或 ..")
        if any(ch in _INVALID_NAME_CHARS for ch in segment):
            raise ValueError("输出目录包含非法字符")
        if segment.endswith((".", " ")):
            raise ValueError("输出目录的每一段不能以 . 或空格结尾")
        if len(segment.encode("utf-8")) > 120:
            raise ValueError("输出目录的单个目录名过长")

    normalized = prefix + "/".join(segments)
    if len(normalized.encode("utf-8")) > 255:
        raise ValueError("输出目录过长")
    return normalized


class AuthStatus(BaseModel):
    initialized: bool
    authenticated: bool
    username: str | None = None
    setup_token_required: bool = True


class SetupRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=6, max_length=64)
    setup_token: str = ""

    @field_validator("username")
    @classmethod
    def _check_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("用户名不能为空")
        if _CONTROL_CHARS.search(value):
            raise ValueError("用户名包含控制字符")
        return value

    @field_validator("password")
    @classmethod
    def _check_password_bytes(cls, value: str) -> str:
        # bcrypt only uses the first 72 bytes; reject early instead of 500ing.
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码过长（最多 72 字节）")
        return value


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=64)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    created_at: datetime | None = None


class StorageIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    driver: Literal["openlist", "webdav", "local"] = "openlist"
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class StorageOut(BaseModel):
    id: int
    name: str
    driver: str
    config: dict[str, Any]
    enabled: bool
    created_at: datetime | None = None


class TaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    storage_id: int
    remote_path: str = Field(min_length=1, max_length=1024)
    local_name: str = Field(default="", max_length=255)
    cron: str = Field(default="", max_length=64)
    enabled: bool = True
    mode: Literal["incremental", "sync", "append"] = "incremental"
    mtime_check: bool = False
    keep_nfo: bool = False
    refresh_before_scan: bool = False
    ignore_dirs: str = Field(default="", max_length=1024)
    copy_enabled: bool = True
    delay_min: int = Field(default=0, ge=0, le=600)
    delay_max: int = Field(default=0, ge=0, le=600)
    plugin: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("任务名称不能为空")
        if value in {".", ".."} or any(ch in _INVALID_NAME_CHARS for ch in value):
            raise ValueError("任务名称不能包含 / \\ : * ? \" < > |")
        if _CONTROL_CHARS.search(value):
            raise ValueError("任务名称包含控制字符")
        return value

    @field_validator("remote_path")
    @classmethod
    def _strip_remote(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("扫描路径不能为空")
        return value

    @field_validator("local_name")
    @classmethod
    def _check_local_name(cls, value: str) -> str:
        return normalize_output_dir(value)

    @model_validator(mode="after")
    def _check_delays(self) -> "TaskIn":
        if self.delay_max < self.delay_min:
            raise ValueError("delay_max must be >= delay_min")
        return self


class TaskOut(BaseModel):
    id: int
    name: str
    storage_id: int
    storage_name: str | None = None
    remote_path: str
    local_name: str
    cron: str
    enabled: bool
    mode: str
    mtime_check: bool
    keep_nfo: bool
    refresh_before_scan: bool
    ignore_dirs: str = ""
    copy_enabled: bool = True
    delay_min: int
    delay_max: int
    plugin: dict[str, Any] = Field(default_factory=dict)
    next_run_at: datetime | None = None
    last_run_status: str | None = None
    last_run_at: datetime | None = None
    created_at: datetime | None = None


class PluginSettingIn(BaseModel):
    enabled: bool
    config: dict[str, Any] = Field(default_factory=dict)


class VersionOut(BaseModel):
    version: str
    app: str
