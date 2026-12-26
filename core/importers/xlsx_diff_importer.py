import datetime
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from core.importers.roster_parser import parse_grade_workbook, split_name
from core.shared.log_service import record_activity
from core.shared.result import Result
from core.student.services.student_sync_loader import normalize_year_ce


def parse_roster_sheets(file_path: str) -> List[Dict[str, Any]]:
    """Parse roster workbook sheets into structured row dictionaries with fast read-only streaming."""
    return parse_grade_workbook(file_path)


def _normalize_gender(raw_g: Optional[str]) -> Optional[str]:
    if raw_g in ("M", "ชาย"):
        return "M"
    if raw_g in ("F", "หญิง"):
        return "F"
    return None


def _fetch_db_students(conn: sqlite3.Connection) -> Dict[int, sqlite3.Row]:
    rows = conn.execute("""
        SELECT s.student_id, s.national_id, s.full_name, s.status,
               e.grade_level, e.room, e.academic_year, e.semester
        FROM students s
        LEFT JOIN enrollments e ON e.id = (
            SELECT e2.id FROM enrollments e2
            WHERE e2.student_id = s.student_id
            ORDER BY e2.academic_year DESC, e2.semester DESC, e2.id DESC
            LIMIT 1
        )
    """).fetchall()
    return {row["student_id"]: row for row in rows}


def _detect_term(parsed_rows: List[Dict[str, Any]], academic_year: Optional[int], semester: Optional[int]) -> Tuple[Optional[int], Optional[int]]:
    for r in parsed_rows:
        if r.get("academic_year"):
            return normalize_year_ce(r["academic_year"]), r.get("semester") or 1
    return normalize_year_ce(academic_year), semester


def _compare_student_row(
    f_row: Dict[str, Any], db_s: sqlite3.Row, target_year: Optional[int], target_sem: Optional[int],
    identity_conflicts: List[Dict[str, Any]], grade_room_changes: List[Dict[str, Any]],
) -> None:
    sid = f_row["student_id"]
    if f_row.get("full_name") and db_s["full_name"] and f_row["full_name"] != db_s["full_name"]:
        identity_conflicts.append({
            "student_id": sid, "db_name": db_s["full_name"], "file_name": f_row["full_name"],
            "prefix": f_row.get("prefix"), "first_name": f_row.get("first_name"),
            "last_name": f_row.get("last_name"), "gender": f_row.get("gender"),
        })
    f_grade, f_room = f_row.get("grade_level"), f_row.get("room")
    f_year, f_sem = normalize_year_ce(f_row.get("academic_year")) or target_year, f_row.get("semester") or target_sem
    room_changed = (f_grade and f_grade != db_s["grade_level"]) or (f_room is not None and f_room != db_s["room"])
    term_changed = (f_year is not None and f_year != normalize_year_ce(db_s["academic_year"])) or (f_sem is not None and f_sem != db_s["semester"])
    if (room_changed or term_changed) and f_grade and f_room is not None:
        grade_room_changes.append({"student_id": sid, "old_grade": db_s["grade_level"], "old_room": db_s["room"], "new_grade": f_grade, "new_room": f_room, "track": f_row.get("track"), "seq_no": f_row.get("seq_no")})


def _build_diff_result(parsed_rows: List[Dict[str, Any]], db_students: Dict[int, sqlite3.Row], new_s, changes, conflicts, det_yr, det_sem) -> Result:
    file_ids = {row["student_id"] for row in parsed_rows}
    missing = [
        {"student_id": sid, "full_name": s["full_name"], "grade_level": s["grade_level"], "room": s["room"]}
        for sid, s in db_students.items() if sid not in file_ids and s["status"] == "active"
    ]
    res = Result.success({
        "new_students": new_s, "grade_room_changes": changes, "missing_students": missing,
        "identity_conflicts": conflicts, "total_in_file": len(parsed_rows),
        "detected_year": det_yr, "detected_semester": det_sem,
    })
    if conflicts:
        res.with_warning(f"พบข้อขัดแย้งข้อมูลประจำตัวนักเรียน {len(conflicts)} รายการ")
    if missing:
        res.with_warning(f"ไม่พบข้อมูลนักเรียนสถานะปกติในไฟล์ {len(missing)} รายการ")
    return res


def calculate_xlsx_diff(
    conn: sqlite3.Connection, file_path: str, academic_year: Optional[int] = None, semester: Optional[int] = None,
) -> Result:
    """Diff parsed xlsx roster against current database, detecting promotions and term rollovers."""
    try:
        parsed_rows = parse_roster_sheets(file_path)
    except Exception as e:
        return Result.fail(f"Failed to read roster file: {e}")
    db_students = _fetch_db_students(conn)
    det_yr, det_sem = _detect_term(parsed_rows, academic_year, semester)
    target_year, target_sem = normalize_year_ce(academic_year) or det_yr, semester or det_sem
    new_s, changes, conflicts = [], [], []
    seen_ids: set[int] = set()
    dup_count = 0
    for f_row in parsed_rows:
        sid = f_row["student_id"]
        if sid in seen_ids:
            dup_count += 1
            continue
        seen_ids.add(sid)
        if sid not in db_students:
            new_s.append(f_row)
        else:
            _compare_student_row(f_row, db_students[sid], target_year, target_sem, conflicts, changes)
    res = _build_diff_result(parsed_rows, db_students, new_s, changes, conflicts, det_yr, det_sem)
    if dup_count:
        res.with_warning(f"พบรหัสนักเรียนซ้ำในไฟล์ {dup_count} รายการ")
    return res


def _upsert_enrollment(conn: sqlite3.Connection, sid: int, year: int, sem: int, grade: str, room: int, track: Optional[str], seq_no: Optional[int]) -> None:
    conn.execute(
        """INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room, track, seq_no)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(student_id, academic_year, semester, grade_level, room)
           DO UPDATE SET track = excluded.track, seq_no = excluded.seq_no""",
        (sid, year, sem, grade, room, track, seq_no),
    )


def _upsert_new_student(conn: sqlite3.Connection, s: Dict[str, Any], year: int, sem: int) -> None:
    gender = _normalize_gender(s.get("gender"))
    conn.execute(
        """INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, gender, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
           ON CONFLICT(student_id) DO UPDATE SET
               national_id = COALESCE(excluded.national_id, students.national_id),
               prefix = excluded.prefix, first_name = excluded.first_name,
               last_name = excluded.last_name, full_name = excluded.full_name,
               gender = COALESCE(excluded.gender, students.gender)""",
        (s["student_id"], s.get("national_id"), s.get("prefix"), s.get("first_name"), s.get("last_name"), s["full_name"], gender),
    )
    if s.get("grade_level") and s.get("room") is not None:
        _upsert_enrollment(conn, s["student_id"], year, sem, s["grade_level"], s["room"], s.get("track"), s.get("seq_no"))


def _apply_name_updates(conn: sqlite3.Connection, conflicts: List[Dict[str, Any]]) -> None:
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for c in conflicts:
        full_name = c.get("file_name")
        if not full_name:
            continue
        sid = c["student_id"]
        row = conn.execute("SELECT full_name FROM students WHERE student_id=?", (sid,)).fetchone()
        if not row:
            continue
        old_full_name = row["full_name"] if isinstance(row, sqlite3.Row) else row[0]
        prefix, first, last = c.get("prefix"), c.get("first_name"), c.get("last_name")
        gender = _normalize_gender(c.get("gender"))
        if first is None and last is None:
            prefix, first, last, full_name, parsed_g = split_name(full_name)
            gender = gender or parsed_g
        conn.execute(
            "UPDATE students SET prefix=?, first_name=?, last_name=?, full_name=?, gender=COALESCE(?, gender) WHERE student_id=?",
            (prefix, first, last, full_name, gender, sid),
        )
        if old_full_name != full_name:
            conn.execute(
                "INSERT INTO student_name_changes (student_id, old_full_name, new_full_name, reason, changed_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (sid, old_full_name, full_name, "xlsx_diff_import", now_iso),
            )


def apply_xlsx_diff(
    conn: sqlite3.Connection, diff: Dict[str, Any], academic_year: int, semester: int, actor: Optional[str] = None,
) -> Result:
    """Apply diff changes atomically with CE academic_year normalization and name/prefix updates."""
    ce_year = normalize_year_ce(academic_year) or academic_year
    try:
        with conn:
            for s in diff.get("new_students", []):
                _upsert_new_student(conn, s, ce_year, semester)
            for c in diff.get("grade_room_changes", []):
                _upsert_enrollment(conn, c["student_id"], ce_year, semester, c["new_grade"], c["new_room"], c.get("track"), c.get("seq_no"))
            _apply_name_updates(conn, diff.get("identity_conflicts", []))
            summary = f"Applied xlsx promotion import: {len(diff.get('new_students', []))} added, {len(diff.get('grade_room_changes', []))} promoted for Year {ce_year} Sem {semester}"
            record_activity(conn, action="xlsx_diff_import", entity_type="enrollment", entity_id="bulk", detail=summary, actor=actor)
        return Result.success({"new_added": len(diff.get("new_students", [])), "promoted": len(diff.get("grade_room_changes", []))})
    except Exception as e:
        return Result.fail(f"Failed to apply xlsx diff: {e}")
