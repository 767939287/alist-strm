"""M0 API tests: health, setup, session auth, storage/task CRUD, settings."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_setup_requires_token_and_is_atomic(client):
    status_response = client.get("/api/auth/status")
    assert status_response.status_code == 200
    payload = status_response.json()
    assert payload["initialized"] is False
    assert payload["setup_token_required"] is True

    missing = client.post("/api/auth/setup", json={"username": "admin", "password": "admin123"})
    assert missing.status_code == 403

    wrong = client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "admin123", "setup_token": "nope"},
    )
    assert wrong.status_code == 403

    blank = client.post(
        "/api/auth/setup",
        json={"username": "   ", "password": "admin123", "setup_token": "test-setup-token"},
    )
    assert blank.status_code == 422

    long_password = client.post(
        "/api/auth/setup",
        json={
            "username": "admin",
            "password": "密" * 30,  # 90 bytes > bcrypt's 72
            "setup_token": "test-setup-token",
        },
    )
    assert long_password.status_code == 422

    ok = client.post(
        "/api/auth/setup",
        json={"username": "admin", "password": "admin123", "setup_token": "test-setup-token"},
    )
    assert ok.status_code == 201
    assert ok.json()["username"] == "admin"
    assert client.get("/api/auth/me").status_code == 200

    # A second setup must not overwrite the administrator.
    again = client.post(
        "/api/auth/setup",
        json={"username": "evil", "password": "evil123", "setup_token": "test-setup-token"},
    )
    assert again.status_code == 409


def test_anonymous_is_rejected():
    with TestClient(app) as anonymous:
        anonymous.headers.update({"X-Requested-With": "XMLHttpRequest"})
        assert anonymous.get("/api/storages").status_code == 401
        assert anonymous.get("/api/tasks").status_code == 401


def test_login_logout(admin):
    assert admin.post("/api/auth/logout").status_code == 200

    bad = admin.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401

    good = admin.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert good.status_code == 200
    assert admin.get("/api/auth/me").status_code == 200


def test_csrf_header_required(admin):
    admin.headers.pop("X-Requested-With")
    try:
        response = admin.post("/api/storages", json={"name": "x", "driver": "openlist"})
    finally:
        admin.headers["X-Requested-With"] = "XMLHttpRequest"
    assert response.status_code == 403


def test_storage_crud_and_masking(storage, admin):
    assert storage["config"]["token"] == "***"
    assert storage["config"]["url"] == "http://127.0.0.1:5244"

    duplicate = admin.post(
        "/api/storages",
        json={"name": storage["name"], "driver": "openlist", "config": {}},
    )
    assert duplicate.status_code == 409

    updated = admin.put(
        f"/api/storages/{storage['id']}",
        json={
            "name": storage["name"],
            "driver": "openlist",
            "config": {"url": "http://127.0.0.1:5245", "token": "***"},
        },
    )
    assert updated.status_code == 200
    assert updated.json()["config"]["url"] == "http://127.0.0.1:5245"

    listed = admin.get("/api/storages")
    assert listed.status_code == 200
    assert any(item["id"] == storage["id"] for item in listed.json())


def test_task_crud(storage, admin):
    created = admin.post(
        "/api/tasks",
        json={
            "name": "tv",
            "storage_id": storage["id"],
            "remote_path": "/115open/MP4",
            "cron": "0 3 * * *",
            "refresh_before_scan": True,
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["storage_name"] == "我的 OpenList"
    assert task["refresh_before_scan"] is True
    assert task["local_name"] == "tv"  # empty output dir falls back to the name

    updated = admin.put(
        f"/api/tasks/{task['id']}",
        json={
            "name": "tv",
            "storage_id": storage["id"],
            "remote_path": "/115open/MP4-2026",
            "mode": "sync",
            "keep_nfo": True,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["remote_path"] == "/115open/MP4-2026"
    assert updated.json()["mode"] == "sync"

    started = admin.post(f"/api/tasks/{task['id']}/run")
    assert started.status_code == 202
    canceled = admin.post(f"/api/tasks/{task['id']}/cancel")
    assert canceled.status_code in (200, 409)
    assert admin.delete(f"/api/tasks/{task['id']}").status_code == 200


def test_task_custom_output_dir(storage, admin):
    first = admin.post(
        "/api/tasks",
        json={
            "name": "anime",
            "storage_id": storage["id"],
            "remote_path": "/115open/Anime",
            "local_name": "剧集/动漫",
        },
    )
    assert first.status_code == 201, first.text
    assert first.json()["local_name"] == "剧集/动漫"

    duplicate_dir = admin.post(
        "/api/tasks",
        json={
            "name": "anime-2",
            "storage_id": storage["id"],
            "remote_path": "/115open/Anime",
            "local_name": "剧集/动漫",
        },
    )
    assert duplicate_dir.status_code == 409

    case_task = admin.post(
        "/api/tasks",
        json={
            "name": "movies",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "Movies/HD",
        },
    )
    assert case_task.status_code == 201

    case_duplicate = admin.post(
        "/api/tasks",
        json={
            "name": "movies-2",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "movies/hd",
        },
    )
    assert case_duplicate.status_code == 409

    nested = admin.post(
        "/api/tasks",
        json={
            "name": "anime-4",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "剧集/动漫/第二季",
        },
    )
    assert nested.status_code == 201

    absolute = admin.post(
        "/api/tasks",
        json={
            "name": "absolute",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "/volume1/media/strm/电影",
        },
    )
    assert absolute.status_code == 201
    assert absolute.json()["local_name"] == "/volume1/media/strm/电影"

    windows = admin.post(
        "/api/tasks",
        json={
            "name": "windows",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "D:/strm/电影",
        },
    )
    assert windows.status_code == 201
    assert windows.json()["local_name"] == "D:/strm/电影"

    for task_id in (nested.json()["id"], absolute.json()["id"], windows.json()["id"]):
        assert admin.delete(f"/api/tasks/{task_id}").status_code == 200

    for bad in ("../escape", "..", "a\x00b", "a<b", "/", "C:/"):
        response = admin.post(
            "/api/tasks",
            json={
                "name": f"bad-{abs(hash(bad)) % 10000}",
                "storage_id": storage["id"],
                "remote_path": "/x",
                "local_name": bad,
            },
        )
        assert response.status_code == 422, (bad, response.text)

    bad_name = admin.post(
        "/api/tasks",
        json={
            "name": "../../evil",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "local_name": "",
        },
    )
    assert bad_name.status_code == 422

    bad_delay = admin.post(
        "/api/tasks",
        json={
            "name": "bad-delay",
            "storage_id": storage["id"],
            "remote_path": "/x",
            "delay_min": 50,
        },
    )
    assert bad_delay.status_code == 422

    assert admin.delete(f"/api/tasks/{first.json()['id']}").status_code == 200


def test_plugins_and_settings(admin):
    plugins = admin.get("/api/plugins")
    assert plugins.status_code == 200
    keys = {item["key"] for item in plugins.json()}
    assert "keyword_filter" in keys

    toggled = admin.put("/api/plugins/keyword_filter", json={"enabled": True, "config": {}})
    assert toggled.status_code == 200

    settings = admin.get("/api/settings")
    assert settings.status_code == 200
    assert settings.json()["size_threshold_mb"] == 2

    saved = admin.put("/api/settings", json={"size_threshold_mb": 10, "url_encode": False})
    assert saved.status_code == 200
    assert saved.json()["size_threshold_mb"] == 10
    assert saved.json()["url_encode"] is False

    assert admin.put("/api/settings", json={"unknown_key": 1}).status_code == 400
    assert admin.put("/api/settings", json={"strm_root": "/etc"}).status_code == 400
    assert admin.put("/api/settings", json={"size_threshold_mb": True}).status_code == 400
