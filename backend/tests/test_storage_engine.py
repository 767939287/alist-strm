"""M1 tests: storage adapters, task engine and signed resolver."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
import respx

from app.core.config import settings
from app.core.signing import sign_path
from app.storages import OpenListAdapter

OL = "http://ol.local"


def _wait_for_run(client, task_id: int, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        runs = client.get(f"/api/tasks/{task_id}/runs").json()
        if runs and runs[0]["status"] in {"success", "failed", "canceled"}:
            return runs[0]
        time.sleep(0.1)
    raise AssertionError("run did not finish in time")


def _create_local_storage(admin, root: Path) -> dict:
    response = admin.post(
        "/api/storages",
        json={"name": f"本地-{root.name}", "driver": "local", "config": {"root": str(root)}},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_task(admin, storage_id: int, local_name: str, **overrides) -> dict:
    payload = {
        "name": overrides.pop("name", "local-task"),
        "storage_id": storage_id,
        "remote_path": "/",
        "local_name": local_name,
        "mode": "incremental",
        "delay_min": 0,
        "delay_max": 0,
        **overrides,
    }
    response = admin.post("/api/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


@respx.mock
def test_openlist_adapter_contract():
    list_route = respx.post(f"{OL}/api/fs/list").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "code": 200,
                    "data": {
                        "content": [
                            {"name": "movies", "is_dir": True, "size": 0, "modified": "2026-12-01T10:00:00Z"},
                            {"name": "movie.mp4", "is_dir": False, "size": 1024, "sign": "abc"},
                        ],
                        "total": 2,
                        "has_more": False,
                    },
                },
            )
        ]
    )
    get_route = respx.post(f"{OL}/api/fs/get").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "data": {"raw_url": "https://cdn.example/movie.mp4", "sign": "xyz"}},
        )
    )

    async def run():
        adapter = OpenListAdapter({"url": OL, "token": "secret-token"})
        try:
            entries = await adapter.list("/", refresh=True)
            assert [entry.name for entry in entries] == ["movies", "movie.mp4"]
            assert entries[0].is_dir is True
            assert entries[1].sign == "abc"
            assert entries[1].path == "/movie.mp4"
            direct = adapter.direct_url("/movie.mp4", "abc")
            assert direct == f"{OL}/d/movie.mp4?sign=abc"
            resolved = await adapter.resolve("/movie.mp4")
            assert resolved == f"{OL}/d/movie.mp4?sign=xyz"
        finally:
            await adapter.aclose()

        request = list_route.calls[0].request
        assert request.headers["authorization"] == "secret-token"  # no Bearer prefix
        assert b'"refresh":true' in request.content.replace(b" ", b"")
        assert get_route.called

    asyncio.run(run())


@respx.mock
def test_openlist_pagination():
    respx.post(f"{OL}/api/fs/list").mock(
        side_effect=[
            httpx.Response(200, json={"code": 200, "data": {"content": [{"name": "a.mp4", "is_dir": False, "size": 1}], "has_more": True}}),
            httpx.Response(200, json={"code": 200, "data": {"content": [{"name": "b.mp4", "is_dir": False, "size": 2}], "has_more": False}}),
        ]
    )

    async def run():
        adapter = OpenListAdapter({"url": OL, "token": "t"})
        try:
            entries = await adapter.list("/")
            assert [entry.name for entry in entries] == ["a.mp4", "b.mp4"]
        finally:
            await adapter.aclose()

    asyncio.run(run())


@respx.mock
def test_storage_test_and_browse(admin, storage):
    respx.post(f"{OL}/api/fs/list").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "data": {
                    "content": [
                        {"name": "dir", "is_dir": True, "size": 0},
                        {"name": "video.mkv", "is_dir": False, "size": 4096, "modified": "2026-12-01T00:00:00Z"},
                    ],
                    "total": 2,
                    "has_more": False,
                },
            },
        )
    )
    # The fixture storage points at 127.0.0.1; update it to the mocked host.
    updated = admin.put(
        f"/api/storages/{storage['id']}",
        json={"name": storage["name"], "driver": "openlist", "config": {"url": OL, "token": "t"}},
    )
    assert updated.status_code == 200
    tested = admin.post(f"/api/storages/{storage['id']}/test")
    assert tested.status_code == 200, tested.text
    assert tested.json()["ok"] is True
    browsed = admin.get(f"/api/storages/{storage['id']}/browse", params={"path": "/"})
    assert browsed.status_code == 200, browsed.text
    assert browsed.json()["count"] == 2
    assert browsed.json()["entries"][1]["name"] == "video.mkv"


def test_engine_local_generation_and_sync(admin, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    video = source / "movie.mp4"
    video.write_bytes(b"0" * (3 * 1024 * 1024))
    poster = source / "poster.jpg"
    poster.write_bytes(b"poster")
    nested = source / "S01"
    nested.mkdir()
    (nested / "ep1.mkv").write_bytes(b"1" * (3 * 1024 * 1024))

    storage = _create_local_storage(admin, source)
    task = _create_task(admin, storage["id"], "local-out", name="local-task")

    started = admin.post(f"/api/tasks/{task['id']}/run")
    assert started.status_code == 202, started.text
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run
    assert run["stats"]["strm_created"] == 2

    out = Path(settings.strm_root) / "local-out"
    movie_strm = out / "movie.strm"
    episode_strm = out / "S01" / "ep1.strm"
    assert movie_strm.exists() and episode_strm.exists()
    assert movie_strm.read_text(encoding="utf-8") == str(video)
    assert (out / "poster.jpg").read_bytes() == b"poster"

    again = admin.post(f"/api/tasks/{task['id']}/run")
    assert again.status_code == 202
    second = _wait_for_run(admin, task["id"])
    assert second["status"] == "success"
    assert second["stats"]["strm_created"] == 0
    assert second["stats"]["strm_unchanged"] == 2

    moved = admin.put(
        f"/api/tasks/{task['id']}",
        json={
            "name": task["name"],
            "storage_id": storage["id"],
            "remote_path": "/",
            "local_name": "local-out",
            "mode": "sync",
        },
    )
    assert moved.status_code == 200
    video.unlink()
    (nested / "ep1.mkv").unlink()
    third = admin.post(f"/api/tasks/{task['id']}/run")
    assert third.status_code == 202
    result = _wait_for_run(admin, task["id"])
    assert result["status"] == "success"
    assert result["stats"]["deleted"] == 2
    assert not movie_strm.exists()
    assert not episode_strm.exists()


def test_resolver_signed_redirect(admin, storage):
    updated = admin.put(
        f"/api/storages/{storage['id']}",
        json={"name": storage["name"], "driver": "openlist", "config": {"url": OL, "token": "t"}},
    )
    assert updated.status_code == 200
    saved = admin.put(
        "/api/settings",
        json={"base_url": "http://testserver", "sign_enabled": True},
    )
    assert saved.status_code == 200

    anonymous = admin  # same client, but the resolver itself does not require a session
    denied = anonymous.get(f"/s/{storage['id']}/movie.mp4")
    assert denied.status_code == 403

    connection = sqlite3.connect(settings.db_path)
    try:
        row = connection.execute("SELECT value FROM setting WHERE key='sign_secret'").fetchone()
    finally:
        connection.close()
    assert row is not None
    signature = sign_path(row[0], storage["id"], "/movie.mp4")

    with respx.mock:
        respx.post(f"{OL}/api/fs/get").mock(
            return_value=httpx.Response(
                200,
                json={"code": 200, "data": {"raw_url": "https://cdn.example/movie.mp4", "sign": ""}},
            )
        )
        response = admin.get(
            f"/s/{storage['id']}/movie.mp4",
            params={"sign": signature},
            follow_redirects=False,
        )
    assert response.status_code == 302, response.text
    assert response.headers["location"].startswith(f"{OL}/d/movie.mp4")


@pytest.mark.parametrize("cron", ["not-a-cron", "61 * * * *"])
def test_invalid_cron_rejected(admin, storage, cron):
    response = admin.post(
        "/api/tasks",
        json={
            "name": f"bad-{cron[:3]}",
            "storage_id": storage["id"],
            "remote_path": "/",
            "local_name": f"bad-{abs(hash(cron)) % 1000}",
            "cron": cron,
        },
    )
    assert response.status_code == 422


def test_engine_plugins(admin, tmp_path):
    source = tmp_path / "plugin-src"
    source.mkdir()
    (source / "movie.mp4").write_bytes(b"0" * (3 * 1024 * 1024))
    (source / "广告.mp4").write_bytes(b"1" * (3 * 1024 * 1024))
    (source / "poster.jpg").write_bytes(b"poster")

    storage = _create_local_storage(admin, source)
    admin.put(
        "/api/plugins/keyword_filter",
        json={"enabled": True, "config": {"keywords": "广告", "mode": "exclude"}},
    )
    admin.put(
        "/api/plugins/content_replace",
        json={"enabled": True, "config": {"find": "plugin-src", "replace": "replaced"}},
    )
    admin.put(
        "/api/plugins/custom_name",
        json={"enabled": True, "config": {"template": "{name}.mp4.strm"}},
    )

    task = _create_task(admin, storage["id"], "plugin-out", name="plugin-task")
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run

    out = Path(settings.strm_root) / "plugin-out"
    assert (out / "movie.mp4.strm").exists()
    assert not (out / "广告.mp4.strm").exists()
    assert "replaced" in (out / "movie.mp4.strm").read_text(encoding="utf-8")
    assert (out / "poster.jpg").exists()


def test_sync_keep_nfo_controls_sidecars(admin, tmp_path):
    source = tmp_path / "keep-src"
    source.mkdir()
    video = source / "movie.mp4"
    video.write_bytes(b"0" * (3 * 1024 * 1024))
    sidecar = source / "movie.nfo"
    sidecar.write_text("<movie/>", encoding="utf-8")

    storage = _create_local_storage(admin, source)
    task = _create_task(admin, storage["id"], "keep-off", name="keep-off", mode="sync", keep_nfo=False)
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run

    out = Path(settings.strm_root) / "keep-off"
    assert (out / "movie.strm").exists()
    assert (out / "movie.nfo").exists()

    video.unlink()
    sidecar.unlink()
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run
    assert run["stats"]["sidecars_deleted"] == 1
    assert not (out / "movie.strm").exists()
    assert not (out / "movie.nfo").exists()

    # keep_nfo=True keeps the scraped metadata file.
    source2 = tmp_path / "keep-src2"
    source2.mkdir()
    (source2 / "ep.mp4").write_bytes(b"0" * (3 * 1024 * 1024))
    (source2 / "ep.nfo").write_text("<movie/>", encoding="utf-8")
    storage2 = _create_local_storage(admin, source2)
    task2 = _create_task(admin, storage2["id"], "keep-on", name="keep-on", mode="sync", keep_nfo=True)
    assert admin.post(f"/api/tasks/{task2['id']}/run").status_code == 202
    assert _wait_for_run(admin, task2["id"])["status"] == "success"

    (source2 / "ep.mp4").unlink()
    (source2 / "ep.nfo").unlink()
    assert admin.post(f"/api/tasks/{task2['id']}/run").status_code == 202
    run2 = _wait_for_run(admin, task2["id"])
    assert run2["status"] == "success", run2
    out2 = Path(settings.strm_root) / "keep-on"
    assert not (out2 / "ep.strm").exists()
    assert (out2 / "ep.nfo").exists()


def test_iso_and_illegal_name_plugins(admin, tmp_path):
    source = tmp_path / "plugin2-src"
    source.mkdir()
    (source / "movie.iso").write_bytes(b"0" * (3 * 1024 * 1024))
    (source / "bad:name?.mp4").write_bytes(b"0" * (3 * 1024 * 1024))

    admin.put("/api/plugins/iso_compat", json={"enabled": True, "config": {}})
    admin.put(
        "/api/plugins/illegal_name",
        json={"enabled": True, "config": {"truncate": 60}},
    )
    storage = _create_local_storage(admin, source)
    task = _create_task(admin, storage["id"], "plugin2-out", name="plugin2-task")
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run

    out = Path(settings.strm_root) / "plugin2-out"
    assert (out / "movie.iso.strm").exists()
    assert (out / "bad_name_.strm").exists()


def test_scan_filter_plugin_overrides_formats(admin, tmp_path):
    source = tmp_path / "plugin3-src"
    source.mkdir()
    (source / "a.mp4").write_bytes(b"0" * (3 * 1024 * 1024))
    (source / "b.mkv").write_bytes(b"0" * (3 * 1024 * 1024))

    admin.put(
        "/api/plugins/scan_filter",
        json={
            "enabled": True,
            "config": {"media_extensions": "mp4", "copy_extensions": "nfo", "size_threshold_mb": 0},
        },
    )
    storage = _create_local_storage(admin, source)
    task = _create_task(admin, storage["id"], "plugin3-out", name="plugin3-task")
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    run = _wait_for_run(admin, task["id"])
    assert run["status"] == "success", run

    out = Path(settings.strm_root) / "plugin3-out"
    assert (out / "a.strm").exists()
    assert not (out / "b.strm").exists()


def test_preserve_remote_mtime(admin, tmp_path):
    import os

    source = tmp_path / "mtime-src"
    source.mkdir()
    video = source / "movie.mp4"
    video.write_bytes(b"0" * (3 * 1024 * 1024))
    sidecar = source / "movie.nfo"
    sidecar.write_text("<movie/>", encoding="utf-8")
    remote_time = 1_600_000_000
    os.utime(video, (remote_time, remote_time))
    os.utime(sidecar, (remote_time, remote_time))

    storage = _create_local_storage(admin, source)
    task = _create_task(admin, storage["id"], "mtime-out", name="mtime-task")
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    assert _wait_for_run(admin, task["id"])["status"] == "success"

    out = Path(settings.strm_root) / "mtime-out"
    assert abs((out / "movie.strm").stat().st_mtime - remote_time) < 2
    assert abs((out / "movie.nfo").stat().st_mtime - remote_time) < 2

    disabled = admin.put("/api/settings", json={"preserve_mtime": False})
    assert disabled.status_code == 200

    source2 = tmp_path / "mtime-src2"
    source2.mkdir()
    video2 = source2 / "ep.mp4"
    video2.write_bytes(b"0" * (3 * 1024 * 1024))
    os.utime(video2, (remote_time, remote_time))
    storage2 = _create_local_storage(admin, source2)
    task2 = _create_task(admin, storage2["id"], "mtime-out2", name="mtime-task2")
    assert admin.post(f"/api/tasks/{task2['id']}/run").status_code == 202
    assert _wait_for_run(admin, task2["id"])["status"] == "success"
    out2 = Path(settings.strm_root) / "mtime-out2"
    assert abs((out2 / "ep.strm").stat().st_mtime - remote_time) > 60


def test_append_mode_keeps_existing_files(admin, tmp_path):
    source = tmp_path / "append-src"
    source.mkdir()
    for name in ("a.mp4", "b.mp4"):
        (source / name).write_bytes(b"0" * (3 * 1024 * 1024))
    (source / "a.nfo").write_text("<movie/>", encoding="utf-8")

    storage = _create_local_storage(admin, source)
    out = Path(settings.strm_root) / "append-out"
    out.mkdir(parents=True)
    (out / "a.strm").write_text("OLD-STRM", encoding="utf-8")
    (out / "a.nfo").write_text("OLD-NFO", encoding="utf-8")

    task = _create_task(
        admin,
        storage["id"],
        "append-out",
        name="append-task",
        mode="append",
        copy_enabled=True,
    )
    assert admin.post(f"/api/tasks/{task['id']}/run").status_code == 202
    assert _wait_for_run(admin, task["id"])["status"] == "success"

    assert (out / "a.strm").read_text(encoding="utf-8") == "OLD-STRM"
    assert (out / "a.nfo").read_text(encoding="utf-8") == "OLD-NFO"
    assert (out / "b.strm").exists()
