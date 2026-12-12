"""Test fixtures: isolated data dir and per-test database reset."""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="alist-strm-test-"))
os.environ.update(
    AS_DATA_DIR=str(_TMP / "data"),
    AS_STRM_ROOT=str(_TMP / "strm"),
    AS_LOG_DIR=str(_TMP / "logs"),
    AS_FRONTEND_DIST=str(_TMP / "no-frontend"),
    AS_SECRET_KEY="test-secret-key",
    AS_SETUP_TOKEN="test-setup-token",
    AS_ADMIN_USERNAME="",
    AS_ADMIN_PASSWORD="",
    AS_ENABLE_SCHEDULER="false",
)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.config_snapshot import SNAPSHOT_PATH  # noqa: E402
from app.main import app, run_migrations  # noqa: E402

run_migrations()

_TABLES = ("task_run", "task", "storage", "plugin", "setting", "user")


def _reset_db() -> None:
    SNAPSHOT_PATH.unlink(missing_ok=True)
    connection = sqlite3.connect(settings.db_path)
    try:
        for table in _TABLES:
            connection.execute(f"DELETE FROM {table}")
        connection.commit()
    finally:
        connection.close()


@pytest.fixture()
def client():
    _reset_db()
    with TestClient(app) as test_client:
        test_client.headers.update({"X-Requested-With": "XMLHttpRequest"})
        yield test_client


@pytest.fixture()
def admin(client):
    response = client.post(
        "/api/auth/setup",
        json={
            "username": "admin",
            "password": "admin123",
            "setup_token": "test-setup-token",
        },
    )
    assert response.status_code == 201, response.text
    return client


@pytest.fixture()
def storage(admin):
    response = admin.post(
        "/api/storages",
        json={
            "name": "我的 OpenList",
            "driver": "openlist",
            "config": {"url": "http://127.0.0.1:5244", "token": "secret-token"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TMP, ignore_errors=True)
