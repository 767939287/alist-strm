#!/usr/bin/env python3
"""Import an old alist-strm v6 SQLite database into the rewritten schema.

Usage:
    python scripts/migrate_v6.py --old-db /config/config.db --data-dir backend/data [--dry-run]

The target database must already have the new schema (start the new app once,
then stop it).  Existing rows with the same names are skipped, so the script is
safe to re-run.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path


def parse_interval(value: str | None) -> tuple[int, int]:
    if not value:
        return 1, 3
    try:
        minimum, maximum = map(int, str(value).replace(",", "-").split("-", 1))
        if minimum < 0 or maximum < 0:
            raise ValueError
        return (minimum, maximum) if minimum <= maximum else (maximum, minimum)
    except (ValueError, TypeError):
        return 1, 3


def col(row: sqlite3.Row, key: str, default=None):
    return row[key] if key in row.keys() else default


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def migrate(old_db: Path, data_dir: Path, dry_run: bool = False) -> dict:
    new_db = data_dir / "config.db"
    if not old_db.exists():
        raise SystemExit(f"旧数据库不存在: {old_db}")
    if not new_db.exists():
        raise SystemExit(f"新数据库不存在，请先启动新应用完成迁移: {new_db}")

    old = sqlite3.connect(f"file:{old_db}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    new = sqlite3.connect(new_db)
    new.row_factory = sqlite3.Row

    report = {"storages": 0, "tasks": 0, "users": 0, "settings": 0, "skipped": 0}

    try:
        if not table_exists(old, "config"):
            raise SystemExit("旧数据库缺少 config 表")

        storage_ids: dict[int, int] = {}
        for row in old.execute("SELECT * FROM config"):
            name = (col(row, "config_name") or f"config-{row['config_id']}").strip()
            existing = new.execute("SELECT id FROM storage WHERE name=?", (name,)).fetchone()
            if existing:
                storage_ids[row["config_id"]] = existing["id"]
                report["skipped"] += 1
                continue
            root = (col(row, "rootpath") or "/").strip()
            if root.startswith("/dav"):
                root = root[4:] or "/"
            if not root.startswith("/"):
                root = "/" + root
            target = (col(row, "target_directory") or "").strip()
            interval = parse_interval(col(row, "download_interval_range"))
            mode = "sync" if (col(row, "update_mode") or "").lower() == "full" else "incremental"
            config = {
                "url": (col(row, "url") or "").rstrip("/"),
                "username": col(row, "username") or "",
                "password": col(row, "password") or "",
            }
            if not dry_run:
                cursor = new.execute(
                    "INSERT INTO storage (name, driver, config_json, enabled) VALUES (?, ?, ?, 1)",
                    (name, "openlist", json.dumps(config, ensure_ascii=False)),
                )
                storage_ids[row["config_id"]] = cursor.lastrowid
                new.execute(
                    """INSERT INTO task
                       (name, storage_id, remote_path, local_name, cron, enabled, mode,
                        mtime_check, keep_nfo, refresh_before_scan, delay_min, delay_max, plugin_json)
                       VALUES (?, ?, ?, ?, '', 1, ?, 0, 0, 0, ?, ?, '{}')""",
                    (name, storage_ids[row["config_id"]], root, target or name, mode, interval[0], interval[1]),
                )
            report["storages"] += 1
            report["tasks"] += 1

        if table_exists(old, "user_config"):
            row = old.execute("SELECT * FROM user_config LIMIT 1").fetchone()
            if row is not None:
                mapping = {
                    "media_extensions": row["video_formats"] if "video_formats" in row.keys() else None,
                    "copy_extensions": None,
                    "size_threshold_mb": row["size_threshold"] if "size_threshold" in row.keys() else None,
                }
                subtitles = row["subtitle_formats"] if "subtitle_formats" in row.keys() else ""
                images = row["image_formats"] if "image_formats" in row.keys() else ""
                metadata = row["metadata_formats"] if "metadata_formats" in row.keys() else ""
                copy_parts = ",".join(
                    part for part in (metadata, images, subtitles) if part
                )
                if copy_parts:
                    mapping["copy_extensions"] = copy_parts
                for key, value in mapping.items():
                    if value is None:
                        continue
                    if new.execute("SELECT 1 FROM setting WHERE key=?", (key,)).fetchone():
                        continue
                    if not dry_run:
                        new.execute(
                            "INSERT INTO setting (key, value) VALUES (?, ?)",
                            (key, json.dumps(value, ensure_ascii=False)),
                        )
                    report["settings"] += 1

                username = row["username"] if "username" in row.keys() else None
                password_hash = row["password"] if "password" in row.keys() else None
                if username and password_hash and not new.execute("SELECT 1 FROM user LIMIT 1").fetchone():
                    if not dry_run:
                        new.execute(
                            "INSERT INTO user (username, password_hash) VALUES (?, ?)",
                            (username, password_hash),
                        )
                    report["users"] += 1

        if not dry_run:
            new.commit()
    finally:
        old.close()
        new.close()

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="把旧版 alist-strm 数据库迁移到重写版")
    parser.add_argument("--old-db", required=True, help="旧版 /config/config.db 路径")
    parser.add_argument("--data-dir", default="backend/data", help="新版 data 目录（含 config.db）")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写库")
    args = parser.parse_args()

    report = migrate(Path(args.old_db), Path(args.data_dir), dry_run=args.dry_run)
    prefix = "[dry-run] " if args.dry_run else ""
    print(f"{prefix}迁移完成: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
