"""M4 tests: webhook trigger, token validation and Emby delete cleanup."""

from __future__ import annotations

import time
from pathlib import Path

from app.core.config import settings


def _wait(client, task_id: int, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        runs = client.get(f"/api/tasks/{task_id}/runs").json()
        if runs and runs[0]["status"] in {"success", "failed", "canceled"}:
            return runs[0]
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_webhook_triggers_task_and_cleans_deleted_file(admin, tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "movie.mp4").write_bytes(b"0" * (3 * 1024 * 1024))
    storage = admin.post(
        "/api/storages",
        json={"name": "本地-webhook", "driver": "local", "config": {"root": str(source)}},
    ).json()
    task = admin.post(
        "/api/tasks",
        json={
            "name": "hook-task",
            "storage_id": storage["id"],
            "remote_path": "/",
            "local_name": "hook-out",
            "delay_min": 0,
            "delay_max": 0,
        },
    ).json()

    info = admin.get("/api/webhook/info")
    assert info.status_code == 200
    token = info.json()["token"]

    bad = admin.post("/webhook/wrong-token", json={"task": "hook-task"})
    assert bad.status_code == 403

    triggered = admin.post(f"/webhook/{token}", json={"task": "hook-task"})
    assert triggered.status_code == 200, triggered.text
    assert triggered.json()["started"][0]["task"] == "hook-task"
    run = _wait(admin, task["id"])
    assert run["status"] == "success"

    out = Path(settings.strm_root) / "hook-out"
    target = out / "movie.strm"
    assert target.exists()
    deleted = admin.post(
        f"/webhook/{token}",
        json={"event": "library.deleted", "path": str(target)},
    )
    assert deleted.status_code == 200, deleted.text
    assert str(target) in deleted.json()["cleaned"]
    assert not target.exists()

    reset = admin.post("/api/webhook/reset")
    new_token = reset.json()["token"]
    assert new_token != token
    assert admin.post(f"/webhook/{token}", json={"task": "hook-task"}).status_code == 403
    assert admin.post(f"/webhook/{new_token}", json={"task": "hook-task"}).status_code == 200
