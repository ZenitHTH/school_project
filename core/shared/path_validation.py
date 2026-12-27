"""Shared filesystem path validation helpers for QML adapters."""

from __future__ import annotations

import logging
import os
import sqlite3
from typing import Optional, Tuple

from core.shared.mock_qt import normalize_file_path

logger = logging.getLogger("smte.path_validation")

LEGACY_XLS_ERROR = (
    "ไม่รองรับไฟล์ .xls แบบเก่า กรุณาเปิดไฟล์ใน Excel แล้วบันทึกเป็น .xlsx "
    "(Excel Workbook) ก่อนนำเข้า"
)


def active_db_realpath(conn: sqlite3.Connection) -> Optional[str]:
    """Return canonical path of the main file-backed SQLite database, or None if in-memory."""
    try:
        for _seq, name, db_file in conn.execute("PRAGMA database_list;").fetchall():
            if name == "main" and db_file:
                return os.path.realpath(db_file)
    except Exception as exc:
        logger.debug("Failed to resolve active DB realpath: %s", exc)
    return None


def validate_input_path(
    raw_path: str,
    allowed_exts: Tuple[str, ...],
    conn: sqlite3.Connection,
    unsupported_msg: Optional[str] = None,
    active_db_msg: str = "Refusing to open the active application database.",
) -> Tuple[Optional[str], Optional[str]]:
    """Normalize and validate an input file path (regular file, allowed extension, not active DB)."""
    clean = normalize_file_path(raw_path)
    if not clean or "\x00" in clean:
        return None, "Invalid file path."
    ext = os.path.splitext(clean)[1].lower()
    if ext == ".xls" and ".xls" not in allowed_exts:
        return None, LEGACY_XLS_ERROR
    if ext not in allowed_exts:
        msg = unsupported_msg or f"Unsupported file format. Allowed: {', '.join(allowed_exts)}"
        return None, msg
    if os.path.islink(clean):
        return None, "Symbolic links are not allowed."
    real_path = os.path.realpath(clean)
    real_ext = os.path.splitext(real_path)[1].lower()
    if real_ext == ".xls" and ".xls" not in allowed_exts:
        return None, LEGACY_XLS_ERROR
    if real_ext not in allowed_exts:
        return None, f"Unsupported target file format. Allowed: {', '.join(allowed_exts)}"
    if not os.path.isfile(real_path):
        return None, f"File not found: {clean}"
    active_db = active_db_realpath(conn)
    if active_db and real_path == active_db:
        return None, active_db_msg
    return real_path, None


def validate_output_path(
    raw_path: str,
    allowed_exts: Tuple[str, ...],
    conn: sqlite3.Connection,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Normalize and validate an output path. Returns (normalized_path, real_path, error)."""
    clean = normalize_file_path(raw_path)
    if not clean or "\x00" in clean:
        return None, None, "Invalid output file path."
    if not os.path.islink(clean) and not os.path.isdir(clean) and not os.path.splitext(clean)[1] and allowed_exts:
        clean = f"{clean}{allowed_exts[0]}"
    if os.path.splitext(clean)[1].lower() not in allowed_exts:
        return None, None, f"Unsupported output extension. Expected: {', '.join(allowed_exts)}"
    if os.path.islink(clean):
        return None, None, "Refusing to write to a symbolic link."
    real_path = os.path.realpath(clean)
    if os.path.splitext(real_path)[1].lower() not in allowed_exts:
        return None, None, "Invalid resolved output extension."
    if os.path.isdir(real_path):
        return None, None, "Output path refers to a directory."
    parent_dir = os.path.dirname(real_path)
    if not parent_dir or not os.path.isdir(parent_dir):
        return None, None, f"Output directory does not exist: {os.path.dirname(clean)}"
    active_db = active_db_realpath(conn)
    if active_db and real_path == active_db:
        return None, None, "Refusing to overwrite the active application database."
    return clean, real_path, None
