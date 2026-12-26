"""build_db.py — converts raw school-roster xlsx into SQLite tables."""
import os
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

from core.importers.aux_sheet_parser import (
    extract_leave, extract_retentions, extract_room_changes,
    extract_transfers_in, extract_transfers_out,
)
from core.importers.roster_parser import (
    FEMALE_PREFIXES, GRADE_SHEETS, MALE_PREFIXES, PREFIXES, SEM_RE, TITLE_RE, YEAR_RE,
    clean, clean_national_id, iter_grade_rows, normalize_date, split_name, to_int,
)
from core.importers.snapshot_extractor import extract_workbook_snapshot
from core.importers.xlsx_validator import validate_xlsx_structure
from core.shared.result import Result

__all__ = [
    "GRADE_SHEETS", "PREFIXES", "MALE_PREFIXES", "FEMALE_PREFIXES",
    "TITLE_RE", "YEAR_RE", "SEM_RE", "clean", "split_name",
    "normalize_date", "to_int", "upsert_student", "parse_grade_sheet",
    "parse_transfers_out", "parse_transfers_in", "parse_room_changes",
    "parse_leave", "parse_retentions_69", "parse_retentions_68",
    "parse_repeat_room", "extract_workbook_snapshot", "import_roster",
]
_TABLES = ("retentions", "leave_of_absence", "transfers_in", "transfers_out", "room_changes", "enrollments", "students")


def upsert_student(cur, student_id, national_id, raw_name, overwrite_name: bool = True):
    if student_id is None or not raw_name:
        return
    prefix, first, last, full, gender = split_name(raw_name)
    nid = clean_national_id(national_id)
    update_name = ", prefix=excluded.prefix, first_name=excluded.first_name, last_name=excluded.last_name, full_name=excluded.full_name, gender=excluded.gender" if overwrite_name else ""
    cur.execute(
        f"INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, gender) VALUES (?,?,?,?,?,?,?) "
        f"ON CONFLICT(student_id) DO UPDATE SET national_id=COALESCE(excluded.national_id, students.national_id){update_name}",
        (student_id, nid, prefix, first, last, full, gender),
    )


def parse_grade_sheet(ws, cur):
    for r in iter_grade_rows(ws):
        upsert_student(cur, r["student_id"], r["national_id"], r["full_name"])
        if r["student_id"] and r["grade_level"] and r["room"]:
            cur.execute(
                "INSERT OR IGNORE INTO enrollments (student_id, academic_year, semester, grade_level, room, track, seq_no) VALUES (?,?,?,?,?,?,?)",
                (r["student_id"], r["academic_year"], r["semester"], r["grade_level"], r["room"], r["track"], r["seq_no"]),
            )


_PARSE_GRADE_SHEET_ORIG = parse_grade_sheet


def _insert_aux(cur, rows: List[Dict[str, Any]], hints, sql: str, cols: Tuple[str, ...]) -> None:
    for sid, nid, name in hints:
        upsert_student(cur, sid, nid, name, overwrite_name=False)
    cur.executemany(sql, [tuple(r[c] for c in cols) for r in rows])


def parse_transfers_out(ws, cur, source_sheet, header_rows):
    rows, hints = extract_transfers_out(ws, source_sheet, header_rows, set(), {}, [])
    _insert_aux(cur, rows, hints, "INSERT INTO transfers_out (student_id, room_at_transfer, destination_school, transfer_date, note, source_sheet) VALUES (?,?,?,?,?,?)",
                ("student_id", "room_at_transfer", "destination_school", "transfer_date", "note", "source_sheet"))
    cur.executemany("UPDATE students SET status='transferred_out' WHERE student_id=?", [(r["student_id"],) for r in rows])


def parse_transfers_in(ws, cur):
    rows, hints = extract_transfers_in(ws)
    _insert_aux(cur, rows, hints, "INSERT INTO transfers_in (student_id, old_student_id, previous_school, transfer_date, room, note) VALUES (?,?,?,?,?,?)",
                ("student_id", "old_student_id", "previous_school", "transfer_date", "room", "note"))


def parse_room_changes(ws, cur):
    rows, hints = extract_room_changes(ws, [])
    _insert_aux(cur, rows, hints, "INSERT INTO room_changes (student_id, old_room, new_room, change_date, note) VALUES (?,?,?,?,?)",
                ("student_id", "old_room", "new_room", "change_date", "note"))


def parse_leave(ws, cur):
    rows, hints = extract_leave(ws, {}, [])
    _insert_aux(cur, rows, hints, "INSERT INTO leave_of_absence (student_id, grade_room_at_leave, leave_date, expected_return_date, note) VALUES (?,?,?,?,?)",
                ("student_id", "grade_room_at_leave", "leave_date", "expected_return_date", "note"))
    cur.executemany("UPDATE students SET status='on_leave' WHERE student_id=?", [(r["student_id"],) for r in rows])


def parse_retentions_69(ws, cur, year):
    rows, hints = extract_retentions(ws, 2, year, "69")
    _insert_aux(cur, rows, hints, "INSERT INTO retentions (student_id, academic_year, new_class, entry_date, note) VALUES (?,?,?,?,?)",
                ("student_id", "academic_year", "new_class", "entry_date", "note"))


def parse_retentions_68(ws, cur, year):
    rows, hints = extract_retentions(ws, 3, year, "68")
    _insert_aux(cur, rows, hints, "INSERT INTO retentions (student_id, academic_year, old_class, new_class, note) VALUES (?,?,?,?,?)",
                ("student_id", "academic_year", "old_class", "new_class", "note"))


def parse_repeat_room(ws, cur):
    rows, hints = extract_retentions(ws, 2, None, "repeat")
    _insert_aux(cur, rows, hints, "INSERT INTO retentions (student_id, new_class, entry_date, note) VALUES (?,?,?,?)",
                ("student_id", "new_class", "entry_date", "note"))


def _write_snapshot(cur, snap: Dict[str, Any]) -> None:
    specs = [
        ("students", ("student_id", "national_id", "prefix", "first_name", "last_name", "full_name", "gender", "status")),
        ("enrollments", ("student_id", "academic_year", "semester", "grade_level", "room", "track", "seq_no")),
        ("transfers_out", ("student_id", "room_at_transfer", "destination_school", "transfer_date", "note", "source_sheet")),
        ("transfers_in", ("student_id", "old_student_id", "previous_school", "transfer_date", "room", "note")),
        ("room_changes", ("student_id", "old_room", "new_room", "change_date", "note")),
        ("leave_of_absence", ("student_id", "grade_room_at_leave", "leave_date", "expected_return_date", "note")),
        ("retentions", ("student_id", "academic_year", "old_class", "new_class", "entry_date", "note")),
    ]
    for tbl, cols in specs:
        ph = ",".join("?" for _ in cols)
        cur.executemany(f"INSERT INTO {tbl} ({','.join(cols)}) VALUES ({ph})", [tuple(r[c] for c in cols) for r in snap[tbl]])


def _apply_snapshot_to_db(wb, cur) -> List[str]:
    for t in _TABLES:
        cur.execute(f"DELETE FROM {t};")
    if parse_grade_sheet is not _PARSE_GRADE_SHEET_ORIG:
        for name in GRADE_SHEETS:
            if name in wb.sheetnames:
                parse_grade_sheet(wb[name], cur)
    snap, warnings = extract_workbook_snapshot(wb)
    _write_snapshot(cur, snap)
    return warnings


def _has_external_student_refs(cur: sqlite3.Cursor) -> List[str]:
    existing = {
        r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    blockers: List[str] = []
    for tbl in ("loans", "reservations", "student_name_changes"):
        if tbl in existing:
            cnt = cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            if cnt > 0:
                blockers.append(f"{cnt} row(s) in {tbl}")
    return blockers


def _run_import_transaction(wb, conn) -> Result:
    cur = conn.cursor()
    blockers = _has_external_student_refs(cur)
    if blockers:
        return Result.fail(
            f"Cannot replace roster while student history exists ({', '.join(blockers)}). "
            "Use diff or sync import instead."
        )
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        with conn:
            warnings = _apply_snapshot_to_db(wb, cur)
        res = Result.success({t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in reversed(_TABLES)})
        for w in warnings:
            res.with_warning(w)
        return res
    except Exception as e:
        return Result.fail(f"Failed to import roster: {e}")
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def import_roster(xlsx_path: str, conn: Optional[sqlite3.Connection] = None, db_path: Optional[str] = None) -> Result:
    """Import roster data from xlsx into open connection or db_path."""
    try:
        import openpyxl
    except ImportError:
        return Result.fail("openpyxl library is required for importing xlsx rosters")
    if conn is None and not db_path:
        return Result.fail("Must provide either an active database connection or db_path")
    if not xlsx_path or not os.path.exists(xlsx_path):
        return Result.fail(f"File not found: {xlsx_path}")
    if os.path.islink(xlsx_path):
        return Result.fail("Symbolic links are not allowed")
    if os.path.splitext(xlsx_path)[1].lower() == ".xls":
        return Result.fail("Legacy .xls files are not supported; please save as .xlsx")
    close_after = conn is None
    active_conn = sqlite3.connect(db_path) if close_after else conn
    try:
        blockers = _has_external_student_refs(active_conn.cursor())
        if blockers:
            return Result.fail(
                f"Cannot replace roster while student history exists ({', '.join(blockers)}). "
                "Use diff or sync import instead."
            )
        wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
        try:
            val_res = validate_xlsx_structure(
                xlsx_path,
                require_grade_sheets=False,
                wb_sheet_names=list(wb.sheetnames),
            )
            if not val_res.ok:
                return val_res
            return _run_import_transaction(wb, active_conn)
        finally:
            wb.close()
    finally:
        if close_after:
            active_conn.close()


if __name__ == "__main__":
    x_path = sys.argv[1] if len(sys.argv) > 1 else "default.profraw.xlsx"
    d_path = sys.argv[2] if len(sys.argv) > 2 else "school.sqlite"
    res = import_roster(x_path, db_path=d_path)
    print("Import successful:" if res.ok else f"Import failed: {res.error}")
    if res.ok:
        for tbl, count in res.data.items():
            print(f"  {tbl}: {count} rows")
