"""Unified Student Sync Service for .xlsx rosters, snapshot.sqlite, and db_transfer bundles."""

import sqlite3
from typing import Any, Dict, List, Optional

from core.shared.db_transfer import create_pre_import_backup
from core.shared.result import Err, Ok, Result
from core.shared.result_guards import catch_result
from core.student.services.student_sync_apply import execute_apply_tx
from core.student.services.student_sync_loader import load_sync_source, main_db_path

_LOCAL_STUDENTS_SQL = """
    SELECT s.*, e.grade_level, e.room, e.track
    FROM students s
    LEFT JOIN enrollments e ON e.id = (
        SELECT e2.id FROM enrollments e2
        WHERE e2.student_id = s.student_id
        ORDER BY e2.academic_year DESC, e2.semester DESC, e2.id DESC
        LIMIT 1
    )
"""


def _validate_options(mode: str, missing_policy: str) -> Optional[str]:
    if mode not in ("merge", "replace"):
        return f"Unsupported sync mode: {mode}"
    if missing_policy not in ("mark_transferred_out", "keep"):
        return f"Unsupported missing policy: {missing_policy}"
    return None


def _check_replace_blockers(conn: sqlite3.Connection) -> Optional[str]:
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    checks = (
        ("loans", "SELECT COUNT(*) FROM loans WHERE status IN ('active', 'overdue')", "active loan(s)"),
        ("fines", "SELECT COUNT(*) FROM fines WHERE paid = 0", "unpaid fine(s)"),
        ("reservations", "SELECT COUNT(*) FROM reservations WHERE status IN ('waiting', 'ready')", "active reservation(s)"),
    )
    for tbl, sql, label in checks:
        if tbl in existing:
            cnt = conn.execute(sql).fetchone()[0]
            if cnt > 0:
                return f"Cannot replace while {cnt} {label} exist"
    return None


def _load_local_students(conn: sqlite3.Connection) -> Dict[int, Dict[str, Any]]:
    return {r["student_id"]: dict(r) for r in conn.execute(_LOCAL_STUDENTS_SQL).fetchall()}


def _collect_id_renumbered(id_changes: List[Dict[str, Any]], local: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "old_id": ic["old_id"], "new_id": ic["new_id"], "reason": ic.get("reason"),
            "changed_at": ic.get("changed_at"), "student_name": local[ic["old_id"]]["full_name"],
        }
        for ic in id_changes if ic["old_id"] in local
    ]


_DIFF_EXACT_FIELDS = ("full_name", "prefix", "first_name", "last_name", "status", "grade_level", "room", "track")
_DIFF_COALESCE_FIELDS = ("national_id", "gender")


def _diff_fields(s_data: Dict[str, Any], l_data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    diffs = {
        f: {"old": l_data.get(f), "new": s_data.get(f)}
        for f in _DIFF_EXACT_FIELDS
        if s_data.get(f) != l_data.get(f)
    }
    for f in _DIFF_COALESCE_FIELDS:
        new_val = s_data.get(f)
        if new_val is not None and new_val != l_data.get(f):
            diffs[f] = {"old": l_data.get(f), "new": new_val}
    return diffs


def _build_summary(
    new_s: List[Any], changed: List[Dict[str, Any]], renum: List[Any], missing: List[Any], enrollments: List[Any]
) -> Dict[str, int]:
    return {
        "new_count": len(new_s),
        "changed_count": len(changed),
        "updated_count": sum(1 for c in changed if any(k != "status" for k in c["changes"])),
        "status_changes_count": sum(1 for c in changed if c["status_changed"]),
        "id_renumbered_count": len(renum),
        "missing_count": len(missing),
        "enrollment_count": len(enrollments),
    }


def _build_missing_items(
    conn: sqlite3.Connection, local: Dict[int, Dict[str, Any]], snap_by_id: Dict[int, Any],
    renum_old: set[int], mode: str, missing_policy: str,
) -> List[Dict[str, Any]]:
    fk_ids: set[int] = set()
    if mode == "replace":
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        for tbl in ("loans", "reservations", "student_name_changes"):
            if tbl in existing:
                fk_ids.update(r[0] for r in conn.execute(f"SELECT DISTINCT student_id FROM {tbl}").fetchall())
    items: List[Dict[str, Any]] = []
    for lid, l in local.items():
        if lid in snap_by_id or lid in renum_old or l.get("status") != "active":
            continue
        if mode == "replace":
            target_status: Optional[str] = "transferred_out" if lid in fk_ids else None
        else:
            target_status = "transferred_out" if missing_policy == "mark_transferred_out" else l["status"]
        items.append({
            "student_id": lid, "full_name": l["full_name"], "status": l["status"],
            "grade_level": l.get("grade_level"), "room": l.get("room"),
            "target_status": target_status,
        })
    return items


def _build_preview_payload(
    conn: sqlite3.Connection, snap: Dict[str, Any], mode: str, missing_policy: str
) -> Dict[str, Any]:
    local, snap_by_id = _load_local_students(conn), snap["students_by_id"]
    renum = _collect_id_renumbered(snap["id_changes"], local)
    renum_new, renum_old = {r["new_id"] for r in renum}, {r["old_id"] for r in renum}
    new_s = [s for sid, s in snap_by_id.items() if sid not in local and sid not in renum_new]
    missing = _build_missing_items(conn, local, snap_by_id, renum_old, mode, missing_policy)
    changed = [
        {"student_id": sid, "student_name": s["full_name"], "status_changed": "status" in diffs, "changes": diffs}
        for sid, s in snap_by_id.items() if sid in local and (diffs := _diff_fields(s, local[sid]))
    ]
    blocker = _check_replace_blockers(conn) if mode == "replace" else None
    return {
        "source_type": snap["source_type"], "detected_year": snap["detected_year"],
        "detected_semester": snap["detected_semester"],
        "summary": _build_summary(new_s, changed, renum, missing, snap["enrollments"]),
        "new": new_s, "changed": changed, "id_renumbered": renum, "missing": missing,
        "warnings": list(snap["warnings"]), "can_apply": blocker is None, "blocked_reason": blocker or "",
    }


@catch_result(logger_name="smte.student.sync", default_error="Failed to compute sync preview")
def preview_student_sync(
    conn: sqlite3.Connection, file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out"
) -> Result[Dict[str, Any], str]:
    """Validate source and preview student sync diff without mutating the database."""
    if opt_err := _validate_options(mode, missing_policy):
        return Err(opt_err)
    loaded = load_sync_source(conn, file_path)
    if loaded.is_err():
        return Err(loaded.error or "Failed to load sync source")
    payload = _build_preview_payload(conn, loaded.unwrap(), mode, missing_policy)
    return Ok(payload, warnings=payload["warnings"])


def _run_backup_if_file_backed(conn: sqlite3.Connection, db_path: str) -> Result[str, str]:
    target_db = db_path or main_db_path(conn)
    if not target_db or target_db == ":memory:":
        return Ok("")
    b_res = create_pre_import_backup(conn, target_db, max_backups=10)
    return Err(b_res.error or "Pre-import backup failed") if b_res.is_err() else Ok(b_res.unwrap())


@catch_result(logger_name="smte.student.sync", default_error="Failed to apply student sync")
def apply_student_sync(
    conn: sqlite3.Connection, file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out", db_path: str = "", actor: str = "LIBRARIAN"
) -> Result[Dict[str, Any], str]:
    """Create rotating pre-import backup (if file-backed) and apply student sync atomically."""
    if opt_err := _validate_options(mode, missing_policy):
        return Err(opt_err)
    loaded = load_sync_source(conn, file_path)
    if loaded.is_err():
        return Err(loaded.error or "Failed to load sync source")
    snap = loaded.unwrap()
    if mode == "replace" and (blocker := _check_replace_blockers(conn)):
        return Err(blocker)
    b_res = _run_backup_if_file_backed(conn, db_path)
    if b_res.is_err():
        return Err(b_res.error or "Pre-import backup failed")
    return _apply_loaded_sync(conn, snap, mode, missing_policy, b_res.unwrap(), actor)


def _apply_loaded_sync(
    conn: sqlite3.Connection, snap: Dict[str, Any], mode: str, missing_policy: str, backup_path: str, actor: str
) -> Result[Dict[str, Any], str]:
    diff_data = _build_preview_payload(conn, snap, mode, missing_policy)
    now_iso = execute_apply_tx(conn, snap, diff_data, mode, missing_policy, backup_path, actor)
    return Ok({
        "applied_at": now_iso, "source_type": snap["source_type"], "backup_path": backup_path,
        "detected_year": diff_data["detected_year"], "detected_semester": diff_data["detected_semester"],
        "summary": diff_data["summary"], "warnings": diff_data["warnings"], "mode": mode, "missing_policy": missing_policy,
    }, warnings=diff_data["warnings"])
