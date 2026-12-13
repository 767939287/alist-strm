"""Tests for the feature-gap batch: toggles, clone, storage ops, system info."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.config import settings


def _storage(admin, root: Path, name: str = "ops") -> dict:
    response = admin.post(
        "/api/storages",
        json={"name": f"本地-{name}", "driver": "local", "config": {"root": str(root)}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _task(admin, storage_id: int, name: str = "ops-task") -> dict:
    response = admin.post(
        "/api/tasks",
        json={
            "name": name,
            "storage_id": storage_id,
            "remote_path": "/",
            "local_name": f"{name}-out",
            "delay_min": 0,
            "delay_max": 0,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_task_enable_and_clone(admin, tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    storage = _storage(admin, source)
    task = _task(admin, storage["id"])

    disabled = admin.post(f"/api/tasks/{task['id']}/enabled", json={"enabled": False})
    assert disabled.status_code == 200
    assert admin.get("/api/tasks").json()[0]["enabled"] is False

    clone = admin.post(f"/api/tasks/{task['id']}/clone")
    assert clone.status_code == 201, clone.text
    cloned = clone.json()
    assert "副本" in cloned["name"]
    assert cloned["local_name"].endswith("-copy")
    assert cloned["id"] != task["id"]


def test_storage_mutations_and_link(admin, tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    storage = _storage(admin, root, "mutate")
    base = f"/api/storages/{storage['id']}"

    assert admin.post(f"{base}/mkdir", json={"path": "/dir"}).status_code == 200
    assert (root / "dir").is_dir()

    assert admin.post(f"{base}/rename", json={"path": "/dir", "new_name": "renamed"}).status_code == 200
    assert (root / "renamed").is_dir()

    assert admin.post(f"{base}/mkdir", json={"path": "/dest"}).status_code == 200
    assert admin.post(f"{base}/move", json={"path": "/renamed", "destination": "/dest"}).status_code == 200
    assert (root / "dest" / "renamed").is_dir()

    (root / "dest" / "renamed" / "a.txt").write_text("x", encoding="utf-8")
    link = admin.get(f"{base}/link", params={"path": "/dest/renamed/a.txt"})
    assert link.status_code == 200
    assert link.json()["url"].endswith("a.txt")

    assert admin.post(f"{base}/remove", json={"path": "/dest/renamed"}).status_code == 200
    assert not (root / "dest" / "renamed").exists()


def test_sign_rotate_and_password_change(admin):
    assert admin.post("/api/settings/sign-secret/rotate").status_code == 200

    changed = admin.post(
        "/api/auth/change-password",
        json={"current_password": "admin123", "new_password": "newpass123"},
    )
    assert changed.status_code == 200, changed.text
    assert admin.post("/api/auth/logout").status_code == 200
    assert admin.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401
    assert admin.post("/api/auth/login", json={"username": "admin", "password": "newpass123"}).status_code == 200


def test_system_info_and_log_files(admin, tmp_path):
    info = admin.get("/api/system/info")
    assert info.status_code == 200
    payload = info.json()
    for key in ("version", "uptime_seconds", "database_bytes", "tasks", "timezone"):
        assert key in payload

    path = settings.log_dir / "app.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("hello\n", encoding="utf-8")
    files = admin.get("/api/system/log-files")
    assert files.status_code == 200
    assert any(item["name"] == "app.log" for item in files.json())

    rotated = settings.log_dir / "app.log.1"
    rotated.write_text("old\n", encoding="utf-8")
    assert admin.delete("/api/system/log-files/app.log.1").status_code == 200
    assert not rotated.exists()


def test_webhook_events_recorded(admin, tmp_path):
    source = tmp_path / "hook-src"
    source.mkdir()
    storage = _storage(admin, source, "hook")
    task = _task(admin, storage["id"], "hook-task2")
    token = admin.get("/api/webhook/info").json()["token"]
    response = admin.post(f"/webhook/{token}", json={"task": task["name"]})
    assert response.status_code == 200
    events = admin.get("/api/webhook/events")
    assert events.status_code == 200
    assert events.json()
    assert "hook-task2" in events.json()[0]["payload"]


def test_batch_rename_and_update_check(admin, tmp_path):
    root = tmp_path / "rename"
    root.mkdir()
    (root / "EP01.mp4").write_text("a", encoding="utf-8")
    (root / "EP02.mp4").write_text("b", encoding="utf-8")
    storage = _storage(admin, root, "rename")
    base = f"/api/storages/{storage['id']}"

    renamed = admin.post(
        f"{base}/batch-rename",
        json={
            "paths": ["/EP01.mp4", "/EP02.mp4"],
            "mode": "regex",
            "pattern": r"EP(\d+)",
            "replacement": r"E\1",
        },
    )
    assert renamed.status_code == 200, renamed.text
    assert len(renamed.json()["renamed"]) == 2
    assert (root / "E01.mp4").exists() and (root / "E02.mp4").exists()

    sequenced = admin.post(
        f"{base}/batch-rename",
        json={
            "paths": ["/E01.mp4", "/E02.mp4"],
            "mode": "sequence",
            "prefix": "S01E",
            "start": 1,
            "padding": 2,
            "suffix": ".mkv",
        },
    )
    assert sequenced.status_code == 200, sequenced.text
    assert (root / "S01E01.mkv").exists()

    update = admin.get("/api/system/update-check")
    assert update.status_code == 200
    assert update.json()["configured"] is False


def test_settings_accept_unchanged_strm_root(admin):
    current = admin.get("/api/settings").json()["strm_root"]
    response = admin.put(
        "/api/settings",
        json={"strm_root": current, "size_threshold_mb": 4},
    )
    assert response.status_code == 200, response.text
    assert response.json()["size_threshold_mb"] == 4

    rejected = admin.put("/api/settings", json={"strm_root": "/etc/strm"})
    assert rejected.status_code == 400


def test_bcrypt_rounds_and_rehash():
    from app.core.config import settings
    from app.core.security import hash_password, needs_rehash

    current = hash_password("test-password")
    assert f"$2b${settings.bcrypt_rounds}$" in current
    assert needs_rehash(current) is False
    assert needs_rehash("$2b$12$abcdefghijklmnopqrstuv") is True
    assert needs_rehash("scrypt:32768:8:1$salt$deadbeef") is True


def test_task_list_reports_last_run_status(admin, tmp_path):
    source = tmp_path / "status-src"
    source.mkdir()
    (source / "a.mp4").write_bytes(b"0" * (3 * 1024 * 1024))
    storage = _storage(admin, source, "status")
    task = _task(admin, storage["id"], "status-task")

    import time

    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    deadline = time.time() + 10
    status = None
    while time.time() < deadline:
        rows = admin.get("/api/tasks").json()
        row = next(item for item in rows if item["id"] == task["id"])
        status = row["last_run_status"]
        if status in {"success", "failed", "canceled"}:
            break
        time.sleep(0.1)
    assert status == "success"
    assert row["last_run_at"] is not None


def test_log_trim_and_cleanup(tmp_path, monkeypatch):
    import os
    import time
    from types import SimpleNamespace

    from app.services import log_cleanup

    monkeypatch.setattr(log_cleanup, "settings", SimpleNamespace(log_dir=tmp_path))
    task_dir = tmp_path / "task_1"
    task_dir.mkdir()

    current = task_dir / "1.log"
    current.write_text("\n".join(str(i) for i in range(10)) + "\n", encoding="utf-8")
    assert log_cleanup.trim_log_file(current, 3) == 7
    assert current.read_text(encoding="utf-8").splitlines() == ["7", "8", "9"]

    old_task = task_dir / "2.log"
    old_task.write_text("old\n", encoding="utf-8")
    old_backup = tmp_path / "app.log.1"
    old_backup.write_text("old\n", encoding="utf-8")
    old_time = time.time() - 10 * 86400
    os.utime(old_task, (old_time, old_time))
    os.utime(old_backup, (old_time, old_time))

    result = log_cleanup.cleanup_logs(retention_days=7, task_max_lines=3)
    assert not old_task.exists()
    assert not old_backup.exists()
    assert current.exists()
    assert result["removed"] == 2


def test_log_settings_roundtrip(admin):
    response = admin.put(
        "/api/settings",
        json={"task_log_max_lines": 50, "log_retention_days": 3},
    )
    assert response.status_code == 200, response.text
    data = admin.get("/api/settings").json()
    assert data["task_log_max_lines"] == 50
    assert data["log_retention_days"] == 3

    bad = admin.put("/api/settings", json={"task_log_max_lines": -1})
    assert bad.status_code == 400


def test_log_stream_offsets(tmp_path):
    from app.api.tasks import _read_log_items

    path = tmp_path / "1.log"
    path.write_text("one\ntwo\nthree\n", encoding="utf-8")

    first = _read_log_items(path, 0, 2)
    assert [line for line, _ in first["items"]] == ["one", "two"]
    second = _read_log_items(path, first["offset"], 10)
    assert [line for line, _ in second["items"]] == ["three"]
    assert _read_log_items(path, second["offset"], 10)["items"] == []
