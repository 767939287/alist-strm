"""M3 tests: STRM validation, cleanup and domain replacement."""

from __future__ import annotations

from pathlib import Path

import httpx
import respx

from app.core.config import settings


def _prepare_task(admin, tmp_path, name: str) -> tuple[dict, Path]:
    source = tmp_path / f"src-{name}"
    source.mkdir()
    storage = admin.post(
        "/api/storages",
        json={"name": f"本地-{name}", "driver": "local", "config": {"root": str(source)}},
    ).json()
    task = admin.post(
        "/api/tasks",
        json={
            "name": name,
            "storage_id": storage["id"],
            "remote_path": "/",
            "local_name": f"validate-{name}",
            "delay_min": 0,
            "delay_max": 0,
        },
    ).json()
    out = Path(settings.strm_root) / f"validate-{name}"
    out.mkdir(parents=True, exist_ok=True)
    return task, out


@respx.mock
def test_validate_cleanup_and_replace(admin, tmp_path):
    task, out = _prepare_task(admin, tmp_path, "check")

    (out / "ok.strm").write_text("http://cdn.local/ok", encoding="utf-8")
    (out / "missing.strm").write_text("http://cdn.local/missing", encoding="utf-8")
    (out / "garbage.strm").write_text("not-a-url", encoding="utf-8")

    respx.head("http://cdn.local/ok").mock(return_value=httpx.Response(200))
    respx.head("http://cdn.local/missing").mock(return_value=httpx.Response(404))

    response = admin.post(f"/api/tasks/{task['id']}/validate", json={"mode": "quick"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 3
    assert payload["valid"] == 1
    reasons = {item["reason"] for item in payload["invalid"]}
    assert "HTTP 404" in reasons
    assert "不是 HTTP 链接" in reasons

    invalid_files = [item["file"] for item in payload["invalid"]]
    cleaned = admin.post(f"/api/tasks/{task['id']}/cleanup", json={"files": invalid_files})
    assert cleaned.status_code == 200, cleaned.text
    assert len(cleaned.json()["deleted"]) == 2
    assert (out / "ok.strm").exists()
    assert not (out / "missing.strm").exists()

    (out / "old.strm").write_text("http://old.local/path", encoding="utf-8")
    replaced = admin.post(
        f"/api/tasks/{task['id']}/replace-domain",
        json={"old": "http://old.local", "new": "https://new.local"},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["changed"] == 1
    assert (out / "old.strm").read_text(encoding="utf-8") == "https://new.local/path"


def test_cleanup_rejects_outside_paths(admin, tmp_path):
    task, out = _prepare_task(admin, tmp_path, "safe")
    outside = tmp_path / "outside.strm"
    outside.write_text("http://cdn.local/ok", encoding="utf-8")
    response = admin.post(
        f"/api/tasks/{task['id']}/cleanup",
        json={"files": [str(outside), str(out / ".." / "escape.strm")]},
    )
    assert response.status_code == 200
    assert response.json()["deleted"] == []
    assert outside.exists()
