"""M5 tests: config.yaml export/import and v6 database migration."""

from __future__ import annotations

import hashlib
import importlib.util
import sqlite3
from pathlib import Path

import yaml

from app.core.config import settings

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "migrate_v6.py"


def _load_migration_module():
    spec = importlib.util.spec_from_file_location("migrate_v6", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _legacy_hash(password: str, salt: str = "salt123") -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 1000).hex()
    return f"pbkdf2:sha256:1000${salt}${digest}"


def test_export_import_yaml_roundtrip(admin, tmp_path):
    storage = admin.post(
        "/api/storages",
        json={"name": "yaml-storage", "driver": "local", "config": {"root": str(tmp_path)}},
    )
    assert storage.status_code == 201
    task = admin.post(
        "/api/tasks",
        json={
            "name": "yaml-task",
            "storage_id": storage.json()["id"],
            "remote_path": "/",
            "local_name": "yaml-out",
            "cron": "0 5 * * *",
        },
    )
    assert task.status_code == 201

    exported = admin.get("/api/config/export")
    assert exported.status_code == 200
    text = exported.text
    data = yaml.safe_load(text)
    assert data["version"] == 1
    assert any(item["name"] == "yaml-storage" for item in data["storages"])
    assert any(item["name"] == "yaml-task" for item in data["tasks"])

    assert admin.delete(f"/api/tasks/{task.json()['id']}").status_code == 200
    assert admin.get("/api/tasks").json() == []

    imported = admin.post("/api/config/import", json={"yaml": text})
    assert imported.status_code == 200, imported.text
    names = {item["name"] for item in admin.get("/api/tasks").json()}
    assert "yaml-task" in names


def test_migrate_old_database(client, tmp_path):
    old_db = tmp_path / "old.db"
    connection = sqlite3.connect(old_db)
    connection.execute(
        """CREATE TABLE config (
            config_id INTEGER PRIMARY KEY AUTOINCREMENT,
            config_name TEXT, url TEXT, username TEXT, password TEXT,
            rootpath TEXT, target_directory TEXT, download_enabled INTEGER,
            update_mode TEXT, download_interval_range TEXT
        )"""
    )
    connection.execute(
        """CREATE TABLE user_config (
            video_formats TEXT, subtitle_formats TEXT, image_formats TEXT,
            metadata_formats TEXT, size_threshold INTEGER,
            username TEXT, password TEXT
        )"""
    )
    connection.execute(
        "INSERT INTO config (config_name, url, username, password, rootpath, target_directory, "
        "download_enabled, update_mode, download_interval_range) VALUES (?,?,?,?,?,?,?,?,?)",
        ("old-tv", "http://192.168.1.10:5244", "u", "p", "/dav/115open/MP4", "/media/strm/old-tv", 1, "incremental", "2-5"),
    )
    connection.execute(
        "INSERT INTO user_config VALUES (?,?,?,?,?,?,?)",
        ("mp4,mkv", "srt,ass", "jpg,png", "nfo", 50, "legacy", _legacy_hash("legacy-pass")),
    )
    connection.commit()
    connection.close()

    module = _load_migration_module()
    report = module.migrate(old_db, settings.data_dir)
    assert report["storages"] == 1
    assert report["tasks"] == 1
    assert report["users"] == 1

    new = sqlite3.connect(settings.db_path)
    new.row_factory = sqlite3.Row
    try:
        storage = new.execute("SELECT * FROM storage WHERE name='old-tv'").fetchone()
        assert storage is not None
        task = new.execute("SELECT * FROM task WHERE name='old-tv'").fetchone()
        assert task["remote_path"] == "/115open/MP4"
        assert task["local_name"] == "/media/strm/old-tv"
        assert task["delay_min"] == 2 and task["delay_max"] == 5
        user = new.execute("SELECT * FROM user WHERE username='legacy'").fetchone()
        assert user is not None
    finally:
        new.close()

    # Legacy Werkzeug hash is accepted once and upgraded to bcrypt.
    login = client.post("/api/auth/login", json={"username": "legacy", "password": "legacy-pass"})
    assert login.status_code == 200, login.text
    new = sqlite3.connect(settings.db_path)
    try:
        upgraded = new.execute("SELECT password_hash FROM user WHERE username='legacy'").fetchone()[0]
    finally:
        new.close()
    assert upgraded.startswith("$2")


def test_system_logs_tail_and_download(admin):
    from app.core.config import settings as app_settings

    path = app_settings.log_dir / "app.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("line-1\nline-2\n", encoding="utf-8")

    first = admin.get("/api/system/logs")
    assert first.status_code == 200
    payload = first.json()
    assert "line-1" in payload["lines"]
    assert payload["offset"] > 0

    with path.open("a", encoding="utf-8") as handle:
        handle.write("line-3\n")
    second = admin.get("/api/system/logs", params={"after": payload["offset"]})
    assert second.status_code == 200
    assert any("line-3" in line for line in second.json()["lines"])

    download = admin.get("/api/system/logs/download")
    assert download.status_code == 200
    assert "line-1" in download.text
