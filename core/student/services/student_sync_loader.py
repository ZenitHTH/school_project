"""Path validation and source loading for unified student sync (.xlsx / .sqlite)."""

import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from core.importers.snapshot_extractor import extract_workbook_snapshot
from core.importers.xlsx_validator import validate_xlsx_structure
from core.shared.db_transfer import read_sqlite_bundle
from core.shared.mock_qt import normalize_file_path
from core.shared.result import Err, Ok, Result
from core.shared.result_guards import catch_result
from data.sync.diff import load_snapshot_data

_ALLOWED_EXTS = (".xlsx", ".sqlite", ".db")
_XLS_ERR = "ไม่รองรับไฟล์ .xls แบบเก่า กรุณาเปิดไฟล์ใน Excel แล้วบันทึกเป็น .xlsx (Excel Workbook) ก่อนนำเข้า"


def normalize_year_ce(year: Optional[int]) -> Optional[int]:
    """Convert Buddhist-era year (> 2400) to Common Era."""
    if year is None:
        return None
    return year - 543 if year > 2400 else year


def main_db_path(conn: sqlite3.Connection) -> str:
    """Return canonical path of main database, or empty string for in-memory DBs."""
    try:
        for _seq, name, db_file in conn.execute("PRAGMA database_list;").fetchall():
            if name == "main" and db_file:
                return os.path.realpath(db_file)
    except Exception:
        pass
    return ""


@catch_result(logger_name="smte.student.sync", default_error="Invalid source path")
def validate_sync_source_path(conn: sqlite3.Connection, file_path: str) -> Result[str, str]:
    """Normalize URI, reject symlinks, legacy .xls, missing files, and active DB."""
    clean = normalize_file_path(file_path)
    if not clean or "\x00" in clean:
        return Err("Invalid file path")
    ext = os.path.splitext(clean)[1].lower()
    if ext == ".xls":
        return Err(_XLS_ERR)
    if ext not in _ALLOWED_EXTS:
        return Err(f"Unsupported file format: expected {', '.join(_ALLOWED_EXTS)}")
    if os.path.islink(clean):
        return Err("Symbolic links are not allowed")
    real_path = os.path.realpath(clean)
    if not os.path.isfile(real_path):
        return Err(f"File not found: {clean}")
    active_db = main_db_path(conn)
    if active_db and real_path == active_db:
        return Err("Refusing to sync from the active application database")
    return Ok(real_path)


def detect_latest_term(enrollments: List[Dict[str, Any]]) -> Tuple[Optional[int], Optional[int]]:
    """Return latest (CE academic_year, semester) present across enrollments."""
    terms = [
        (normalize_year_ce(e.get("academic_year")), e.get("semester") or 1)
        for e in enrollments
        if e.get("academic_year")
    ]
    return max(terms) if terms else (None, None)


def enrich_students_by_id(
    students: List[Dict[str, Any]], enrollments: List[Dict[str, Any]]
) -> Dict[int, Dict[str, Any]]:
    """Build student map enriched with latest enrollment grade/room/track."""
    latest: Dict[int, Tuple[Tuple[int, int, int], Dict[str, Any]]] = {}
    for idx, enr in enumerate(enrollments):
        sid = enr["student_id"]
        rank = (normalize_year_ce(enr.get("academic_year")) or 0, enr.get("semester") or 0, enr.get("id") or idx)
        if sid not in latest or rank > latest[sid][0]:
            latest[sid] = (rank, enr)
    out: Dict[int, Dict[str, Any]] = {}
    for stu in students:
        enr = latest.get(stu["student_id"], (None, {}))[1]
        out[stu["student_id"]] = {
            **stu,
            "grade_level": enr.get("grade_level"),
            "room": enr.get("room"),
            "track": enr.get("track"),
        }
    return out


def _normalize_enrollments(enrollments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {**e, "academic_year": normalize_year_ce(e.get("academic_year"))}
        for e in enrollments
        if e.get("student_id") and e.get("grade_level") and e.get("room") is not None
    ]


def _read_xlsx_raw(real_path: str) -> Result[Tuple[Dict[str, Any], List[str]], str]:
    try:
        import openpyxl
        wb = openpyxl.load_workbook(real_path, read_only=True, data_only=True)
        try:
            return Ok(extract_workbook_snapshot(wb))
        finally:
            wb.close()
    except Exception as exc:
        return Err(f"Failed to read Excel workbook: {exc}")


def _load_xlsx_source(real_path: str) -> Result[Dict[str, Any], str]:
    val_res = validate_xlsx_structure(real_path)
    if val_res.is_err():
        return Err(val_res.error or "Invalid Excel workbook")
    raw_res = _read_xlsx_raw(real_path)
    if raw_res.is_err():
        return Err(raw_res.error or "Failed to read Excel workbook")
    snap, warnings = raw_res.unwrap()
    enrollments, students = _normalize_enrollments(snap["enrollments"]), snap["students"]
    return Ok({
        "source_type": "school_xlsx", "source_name": os.path.basename(real_path),
        "exported_at": "", "detected_year": normalize_year_ce(snap.get("detected_year")),
        "detected_semester": snap.get("detected_semester"),
        "students": students, "enrollments": enrollments, "id_changes": [],
        "students_by_id": enrich_students_by_id(students, enrollments),
        "aux": {k: snap[k] for k in ("room_changes", "transfers_out", "transfers_in", "leave_of_absence", "retentions")},
        "warnings": warnings,
    })


def _has_transfer_manifest(real_path: str) -> Result[bool, str]:
    uri = f"file:{quote(real_path)}?mode=ro"
    conn = None
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA trusted_schema = OFF;")
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transfer_manifest'"
        ).fetchone()
        return Ok(row is not None)
    except Exception as exc:
        return Err(f"Failed to inspect SQLite file: {exc}")
    finally:
        if conn is not None:
            conn.close()


def _load_sqlite_bundle(real_path: str) -> Result[Dict[str, Any], str]:
    res = read_sqlite_bundle(real_path, expected_domain="students", required_tables=["students", "enrollments"])
    if res.is_err():
        return Err(res.error or "Invalid SQLite bundle")
    manifest, tables = res.unwrap()
    students = tables.get("students", [])
    enrollments = _normalize_enrollments(tables.get("enrollments", []))
    det_yr, det_sem = detect_latest_term(enrollments)
    return Ok({
        "source_type": "db_transfer_sqlite", "source_name": os.path.basename(real_path),
        "exported_at": str(manifest.get("created_at") or ""),
        "detected_year": det_yr, "detected_semester": det_sem,
        "students": students, "enrollments": enrollments,
        "id_changes": tables.get("student_id_changes", []),
        "students_by_id": enrich_students_by_id(students, enrollments),
        "aux": {}, "warnings": [],
    })


def _load_snapshot_sqlite(real_path: str) -> Result[Dict[str, Any], str]:
    try:
        snap = load_snapshot_data(real_path)
    except Exception as exc:
        return Err(f"Failed to load snapshot: {exc}")
    enrollments = _normalize_enrollments(snap["enrollments"])
    det_yr, det_sem = detect_latest_term(enrollments)
    return Ok({
        "source_type": "snapshot_sqlite", "source_name": os.path.basename(real_path),
        "exported_at": str(snap.get("exported_at") or ""),
        "detected_year": det_yr, "detected_semester": det_sem,
        "students": snap["students"], "enrollments": enrollments,
        "id_changes": snap["id_changes"],
        "students_by_id": enrich_students_by_id(snap["students"], enrollments),
        "aux": {}, "warnings": [],
    })


@catch_result(logger_name="smte.student.sync", default_error="Failed to load sync source")
def load_sync_source(conn: sqlite3.Connection, file_path: str) -> Result[Dict[str, Any], str]:
    """Validate path and auto-detect/load .xlsx, db_transfer .sqlite, or snapshot.sqlite."""
    path_res = validate_sync_source_path(conn, file_path)
    if path_res.is_err():
        return Err(path_res.error or "Invalid source path")
    real_path = path_res.unwrap()
    if os.path.splitext(real_path)[1].lower() == ".xlsx":
        return _load_xlsx_source(real_path)
    man_res = _has_transfer_manifest(real_path)
    if man_res.is_err():
        return Err(man_res.error or "Invalid SQLite file")
    return _load_sqlite_bundle(real_path) if man_res.unwrap() else _load_snapshot_sqlite(real_path)
