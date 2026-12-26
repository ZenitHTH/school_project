"""Atomic database mutation helpers for unified student sync."""

import datetime
import sqlite3
from typing import Any, Dict, List, Set

from core.shared.log_service import record_activity
from core.student.services.student_sync_loader import normalize_year_ce

_UPSERT_STUDENT_SQL = """
    INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, gender, status)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(student_id) DO UPDATE SET
        national_id = COALESCE(excluded.national_id, students.national_id),
        prefix = excluded.prefix, first_name = excluded.first_name,
        last_name = excluded.last_name, full_name = excluded.full_name,
        gender = COALESCE(excluded.gender, students.gender),
        status = excluded.status
    WHERE students.national_id IS NOT COALESCE(excluded.national_id, students.national_id)
       OR students.prefix IS NOT excluded.prefix OR students.first_name IS NOT excluded.first_name
       OR students.last_name IS NOT excluded.last_name OR students.full_name IS NOT excluded.full_name
       OR students.gender IS NOT COALESCE(excluded.gender, students.gender)
       OR students.status IS NOT excluded.status
"""
_AUX_SPECS = (
    ("room_changes", ("student_id", "old_room", "new_room", "change_date", "note")),
    ("transfers_out", ("student_id", "room_at_transfer", "destination_school", "transfer_date", "note", "source_sheet")),
    ("transfers_in", ("student_id", "old_student_id", "previous_school", "transfer_date", "room", "note")),
    ("leave_of_absence", ("student_id", "grade_room_at_leave", "leave_date", "expected_return_date", "note")),
    ("retentions", ("student_id", "academic_year", "old_class", "new_class", "entry_date", "note")),
)


def _apply_id_changes(cur: sqlite3.Cursor, id_changes: List[Dict[str, Any]]) -> None:
    if not id_changes:
        return
    existing_ids = {r[0] for r in cur.execute("SELECT student_id FROM students").fetchall()}
    # Deduplicate by old_id (keep last) and skip no-ops or missing sources.
    by_old: Dict[int, int] = {}
    for ic in id_changes:
        old_id, new_id = ic["old_id"], ic["new_id"]
        if old_id != new_id and old_id in existing_ids:
            by_old[old_id] = new_id
    if not by_old:
        return
    # Skip targets occupied by unmoved rows or claimed by multiple old_ids.
    target_counts: Dict[int, int] = {}
    for new_id in by_old.values():
        target_counts[new_id] = target_counts.get(new_id, 0) + 1
    moving_old = set(by_old.keys())
    applicable = [
        (old_id, new_id)
        for old_id, new_id in by_old.items()
        if target_counts[new_id] == 1 and (new_id not in existing_ids or new_id in moving_old)
    ]
    if not applicable:
        return
    # Two-phase negative sentinel rewrite handles chains and swaps safely with ON UPDATE CASCADE.
    base = min(0, min(existing_ids)) - 1
    staged = [(old_id, base - idx, new_id) for idx, (old_id, new_id) in enumerate(applicable)]
    for old_id, temp_id, _new_id in staged:
        cur.execute("UPDATE students SET student_id = ? WHERE student_id = ?", (temp_id, old_id))
    for _old_id, temp_id, new_id in staged:
        cur.execute("UPDATE students SET student_id = ? WHERE student_id = ?", (new_id, temp_id))


def _upsert_students(cur: sqlite3.Cursor, students: List[Dict[str, Any]]) -> None:
    rows = [
        (s["student_id"], s.get("national_id"), s.get("prefix"), s.get("first_name"), s.get("last_name"), s["full_name"], s.get("gender"), s.get("status") or "active")
        for s in students
    ]
    cur.executemany(_UPSERT_STUDENT_SQL, rows)


def _upsert_enrollment_row(cur: sqlite3.Cursor, enr: Dict[str, Any]) -> None:
    sid, yr, sem = enr["student_id"], normalize_year_ce(enr.get("academic_year")), enr.get("semester")
    grade, room, track, seq = enr["grade_level"], enr["room"], enr.get("track"), enr.get("seq_no")
    if yr is not None and sem is not None:
        cur.execute("DELETE FROM enrollments WHERE student_id=? AND academic_year=? AND semester=? AND NOT (grade_level=? AND room=?)", (sid, yr, sem, grade, room))
        cur.execute("INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room, track, seq_no) VALUES (?,?,?,?,?,?,?) ON CONFLICT(student_id, academic_year, semester, grade_level, room) DO UPDATE SET track=excluded.track, seq_no=excluded.seq_no", (sid, yr, sem, grade, room, track, seq))
        return
    row = cur.execute("SELECT id FROM enrollments WHERE student_id=? AND academic_year IS ? AND semester IS ? AND grade_level=? AND room=?", (sid, yr, sem, grade, room)).fetchone()
    if row:
        cur.execute("UPDATE enrollments SET track=?, seq_no=? WHERE id=?", (track, seq, row[0]))
    else:
        cur.execute("INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room, track, seq_no) VALUES (?,?,?,?,?,?,?)", (sid, yr, sem, grade, room, track, seq))


def _apply_enrollments(cur: sqlite3.Cursor, enrollments: List[Dict[str, Any]], valid_ids: Set[int], mode: str) -> None:
    if mode == "replace":
        cur.execute("DELETE FROM enrollments")
    for enr in enrollments:
        if enr["student_id"] in valid_ids:
            _upsert_enrollment_row(cur, enr)


def _refresh_aux_tables(cur: sqlite3.Cursor, snap: Dict[str, Any], valid_ids: Set[int]) -> None:
    if snap["source_type"] != "school_xlsx":
        return
    for tbl, cols in _AUX_SPECS:
        cur.execute(f"DELETE FROM {tbl}")
        rows = [tuple(r.get(c) for c in cols) for r in snap["aux"].get(tbl, []) if r.get("student_id") in valid_ids]
        if rows:
            ph = ",".join("?" for _ in cols)
            cur.executemany(f"INSERT INTO {tbl} ({','.join(cols)}) VALUES ({ph})", rows)


def _apply_missing_policy(cur: sqlite3.Cursor, incoming_ids: Set[int], mode: str, missing_policy: str) -> None:
    rows = cur.execute("SELECT student_id, status FROM students").fetchall()
    absent = [(r[0], r[1]) for r in rows if r[0] not in incoming_ids]
    if mode == "replace":
        for sid, _st in absent:
            cur.execute("DELETE FROM enrollments WHERE student_id = ?", (sid,))
            for tbl, _ in _AUX_SPECS:
                cur.execute(f"DELETE FROM {tbl} WHERE student_id = ?", (sid,))
            fk = cur.execute("SELECT 1 FROM loans WHERE student_id=? UNION ALL SELECT 1 FROM reservations WHERE student_id=? UNION ALL SELECT 1 FROM student_name_changes WHERE student_id=? LIMIT 1", (sid, sid, sid)).fetchone()
            cur.execute("UPDATE students SET status='transferred_out' WHERE student_id=?" if fk else "DELETE FROM students WHERE student_id=?", (sid,))
    elif missing_policy == "mark_transferred_out":
        cur.executemany("UPDATE students SET status='transferred_out' WHERE student_id=?", [(sid,) for sid, st in absent if st == "active"])


def _update_sync_state(cur: sqlite3.Cursor, now_iso: str, source_name: str, backup_path: str) -> None:
    sql = "INSERT INTO sync_state (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
    for key, val in (("last_synced_at", now_iso), ("last_sync_source", source_name), ("last_backup_path", backup_path), ("first_launch_done", "1")):
        cur.execute(sql, (key, val, now_iso))


def execute_apply_tx(
    conn: sqlite3.Connection, snap: Dict[str, Any], diff_data: Dict[str, Any], mode: str, missing_policy: str, backup_path: str, actor: str
) -> str:
    """Apply student sync changes inside a single atomic transaction."""
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with conn:
        cur = conn.cursor()
        _apply_id_changes(cur, snap["id_changes"])
        _upsert_students(cur, snap["students"])
        valid_ids = {r[0] for r in cur.execute("SELECT student_id FROM students").fetchall()}
        _apply_enrollments(cur, snap["enrollments"], valid_ids, mode)
        _refresh_aux_tables(cur, snap, valid_ids)
        _apply_missing_policy(cur, set(snap["students_by_id"].keys()), mode, missing_policy)
        _update_sync_state(cur, now_iso, snap["source_name"], backup_path)
        s = diff_data["summary"]
        detail = f"Sync ({snap['source_type']}, {mode}): {s['new_count']} new, {s['changed_count']} changed, {s['missing_count']} missing"
        record_activity(conn, action="sync.import", entity_type="system", entity_id=0, detail=detail, actor=actor)
    return now_iso
