"""Timestamped online SQLite backup helper executed prior to destructive imports."""

import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.shared.result import Err, Ok, Result


def _prune_old_backups(backup_dir: Path, stem: str, suffix: str, max_backups: int) -> None:
    """Keep only the newest `max_backups` pre-import backups and their .salt sidecars."""
    backups = sorted(
        (p for p in backup_dir.glob(f"{stem}.pre_import_*{suffix}") if p.is_file() and not p.name.endswith(".salt")),
        key=lambda p: p.name,
        reverse=True,
    )
    for old_file in backups[max_backups:]:
        old_file.unlink(missing_ok=True)
        Path(f"{old_file}.salt").unlink(missing_ok=True)


def create_pre_import_backup(
    conn: sqlite3.Connection, db_path: str, max_backups: Optional[int] = None
) -> Result[str, str]:
    """Create a verified timestamped pre-import backup using SQLite online backup API."""
    if not db_path or db_path == ":memory:":
        return Err("Cannot create file backup for in-memory database")
    dest_path = ""
    try:
        db_p = Path(db_path).resolve()
        backup_dir = db_p.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        dest_path = str(backup_dir / f"{db_p.stem}.pre_import_{ts}{db_p.suffix}")

        dst_conn = sqlite3.connect(dest_path)
        try:
            conn.backup(dst_conn)
        finally:
            dst_conn.close()

        salt_file = Path(f"{db_p}.salt")
        if salt_file.exists():
            shutil.copy2(salt_file, backup_dir / f"{Path(dest_path).name}.salt")
        if max_backups is not None and max_backups > 0:
            _prune_old_backups(backup_dir, db_p.stem, db_p.suffix, max_backups)
        return Ok(dest_path)
    except Exception as exc:
        if dest_path and os.path.exists(dest_path):
            os.remove(dest_path)
        return Err(f"Pre-import backup failed: {exc}")
