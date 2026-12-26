"""Tests for unified student_sync_service (xlsx, snapshot.sqlite, db_transfer, backup, blockers)."""

import os
import sqlite3
from pathlib import Path

import openpyxl
import pytest

from core.shared.db_transfer import build_manifest, write_sqlite_bundle
from core.shared.result import Err
from core.student.services.student_sync_service import (
    apply_student_sync,
    preview_student_sync,
)
from data.db import get_connection
from data.migrate import apply_migrations
from data.repositories import book_repo, loan_repo, student_repo
from data.sync.export import export_snapshot


@pytest.fixture
def lib_db(tmp_path):
    db_path = tmp_path / "library.sqlite"
    conn = get_connection(str(db_path), pin="123456")
    apply_migrations(conn)
    yield conn, db_path
    conn.close()


def _make_roster_xlsx(
    path: Path,
    year_be: int = 2569,
    sem: int = 2,
    m1_rows=None,
    m2_rows=None,
    transfers_out=None,
    room_changes=None,
    leave_rows=None,
):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ม.1"
    ws.append([f"รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่ 1/1 ห้องเรียนปกติ ม.1/1 ภาคเรียนที่ {sem} ปีการศึกษา {year_be}"])
    ws.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล", "เลขประจำตัวประชาชน"])
    for r in (m1_rows or []):
        ws.append(list(r))

    for g in ("ม.2", "ม.3", "ม.4", "ม.5", "ม.6"):
        gws = wb.create_sheet(g)
        gws.append([f"รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่ {g[2:]}/1 ภาคเรียนที่ {sem} ปีการศึกษา {year_be}"])
        gws.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล", "เลขประจำตัวประชาชน"])
        if g == "ม.2" and m2_rows:
            for r in m2_rows:
                gws.append(list(r))

    if transfers_out is not None:
        tws = wb.create_sheet("ย้ายออก")
        tws.append(["ที่", "รหัส", "ชื่อ", "เลขบัตร", "ห้อง", "โรงเรียน", "วันที่", "หมายเหตุ"])
        for r in transfers_out:
            tws.append(list(r))
    if room_changes is not None:
        rws = wb.create_sheet("ย้ายห้อง")
        for _ in range(4):
            rws.append(["header"])
        for r in room_changes:
            rws.append(list(r))
    if leave_rows is not None:
        lws = wb.create_sheet("รายชื่อพักการเรียน")
        for _ in range(3):
            lws.append(["header"])
        for r in leave_rows:
            lws.append(list(r))

    wb.save(path)
    wb.close()


def _seed_student(conn, sid, name, status="active", nid=None, year=2026, sem=1, grade="ม.1", room=1):
    conn.execute(
        "INSERT INTO students (student_id, national_id, full_name, status) VALUES (?, ?, ?, ?)",
        (sid, nid, name, status),
    )
    conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES (?, ?, ?, ?, ?)",
        (sid, year, sem, grade, room),
    )
    conn.commit()


def test_xlsx_preview_and_apply_merge_preserves_loans_nid_and_marks_missing(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 1001, "เด็กชายสมชาย ใจดี", status="on_leave", nid="1100100100101", year=2026, sem=1, grade="ม.1", room=1)
    _seed_student(conn, 1002, "เด็กหญิงสมหญิง รักเรียน", status="active", nid="1100200200202", year=2026, sem=1, grade="ม.1", room=1)
    _seed_student(conn, 1003, "นายหาย จากไฟล์", status="active", year=2026, sem=1, grade="ม.1", room=1)
    b_id = book_repo.add_book(conn, title="คณิตศาสตร์")
    c_ids = book_repo.add_copies(conn, b_id, ["BK-001"])
    loan_id = loan_repo.create_loan(conn, c_ids[0], 1003, "2026-10-01T00:00:00Z", "2026-10-15T00:00:00Z")

    xlsx_path = tmp_path / "roster.xlsx"
    _make_roster_xlsx(
        xlsx_path,
        year_be=2569,
        sem=2,
        m1_rows=[
            (1, "1001", "เด็กชายสมชาย ใจดี", None),
            (2, 1002, "น.ส.สมหญิง รักเรียน", None),
            (3, "33512", "น.ส.จารุวรรณ อ่องยิ่ง", "1100400400404"),
        ],
        transfers_out=[(1, 36538, "นายซ้ำ สองรอบ", None, "ม.1/1", "รร.อื่น", "2026-09-01", ""), (2, 36538, "นายซ้ำ สองรอบ", None, "ม.1/1", "รร.อื่น", "2026-09-02", "")],
        room_changes=[(1, None, "เด็กชายไม่มีรหัส ย้ายห้อง", "ม.1/1", "ม.1/2", "2026-11-01", "")],
    )

    prev = preview_student_sync(conn, f"file://{xlsx_path}")
    assert prev.ok, prev.error
    d = prev.data
    assert d["source_type"] == "school_xlsx"
    assert d["detected_year"] == 2026
    assert d["detected_semester"] == 2
    assert d["can_apply"] is True
    assert d["summary"]["new_count"] == 2  # 33512 + 36538
    assert d["summary"]["status_changes_count"] == 1  # 1001 on_leave -> active
    assert d["summary"]["missing_count"] == 1  # 1003
    assert any("36538" in w for w in d["warnings"])
    assert any("ย้ายห้อง" in w for w in d["warnings"])

    res = apply_student_sync(conn, str(xlsx_path), db_path=str(db_path), actor="LIB_TEST")
    assert res.ok, res.error
    assert os.path.isfile(res.data["backup_path"])

    # 1001 returnee active, national_id preserved, prior sem=1 enrollment kept alongside sem=2
    s1 = student_repo.get_student(conn, 1001)
    assert s1["status"] == "active"
    assert s1["national_id"] == "1100100100101"
    enrs = conn.execute("SELECT semester FROM enrollments WHERE student_id = 1001 ORDER BY semester").fetchall()
    assert [r["semester"] for r in enrs] == [1, 2]

    # 1002 updated name + gender preserved/set
    s2 = student_repo.get_student(conn, 1002)
    assert s2["full_name"] == "น.ส.สมหญิง รักเรียน"
    assert s2["gender"] == "F"

    # 1003 marked transferred_out, row & loan intact
    s3 = student_repo.get_student(conn, 1003)
    assert s3["status"] == "transferred_out"
    assert loan_repo.get_loan(conn, loan_id)["student_id"] == 1003

    # Aux tables & sync_state & activity_log populated
    assert conn.execute("SELECT COUNT(*) FROM transfers_out WHERE student_id = 36538").fetchone()[0] == 2
    assert conn.execute("SELECT value FROM sync_state WHERE key = 'first_launch_done'").fetchone()[0] == "1"
    assert conn.execute("SELECT value FROM sync_state WHERE key = 'last_backup_path'").fetchone()[0] == res.data["backup_path"]
    log_row = conn.execute("SELECT action, actor FROM activity_log WHERE action = 'sync.import'").fetchone()
    assert log_row is not None and log_row["actor"] == "LIB_TEST"


def test_missing_policy_keep_leaves_absent_student_active(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 2001, "นายคง สถานะ", status="active")
    xlsx_path = tmp_path / "only_new.xlsx"
    _make_roster_xlsx(xlsx_path, m1_rows=[(1, 2002, "เด็กชายมา ใหม่", None)])

    res = apply_student_sync(conn, str(xlsx_path), missing_policy="keep", db_path=str(db_path))
    assert res.ok, res.error
    assert student_repo.get_student_status(conn, 2001) == "active"
    assert student_repo.get_student_status(conn, 2002) == "active"


def test_snapshot_sqlite_cascades_id_changes_and_rejects_views(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 1001, "นายเดิม รหัส", status="active")
    b_id = book_repo.add_book(conn, title="ฟิสิกส์")
    c_ids = book_repo.add_copies(conn, b_id, ["PHY-1"])
    loan_id = loan_repo.create_loan(conn, c_ids[0], 1001, "2026-09-01T00:00:00Z", "2026-09-15T00:00:00Z")

    s_conn = get_connection(str(tmp_path / "student.sqlite"), pin="111111")
    apply_migrations(s_conn)
    _seed_student(s_conn, 1001, "นายเดิม รหัส", status="active")
    student_repo.change_student_id(s_conn, 1001, 1999, reason="Fix ID")
    snap_path = str(tmp_path / "snapshot.sqlite")
    assert export_snapshot(s_conn, snap_path).ok
    s_conn.close()

    prev = preview_student_sync(conn, snap_path)
    assert prev.ok, prev.error
    assert prev.data["source_type"] == "snapshot_sqlite"
    assert prev.data["summary"]["id_renumbered_count"] == 1

    res = apply_student_sync(conn, snap_path, db_path=str(db_path))
    assert res.ok, res.error
    assert loan_repo.get_loan(conn, loan_id)["student_id"] == 1999

    # Reject snapshot containing a SQLite view
    bad_snap = sqlite3.connect(snap_path)
    bad_snap.execute("CREATE VIEW evil AS SELECT 1")
    bad_snap.commit()
    bad_snap.close()
    bad_res = preview_student_sync(conn, snap_path)
    assert not bad_res.ok


def test_db_transfer_sqlite_verifies_manifest_and_rejects_tamper(lib_db, tmp_path):
    conn, db_path = lib_db
    bundle_path = str(tmp_path / "students_bundle.sqlite")
    tables = {
        "students": [(4001, "1100500500505", "นาย", "ทดสอบ", "บันเดิล", "นายทดสอบ บันเดิล", "M", "active")],
        "enrollments": [(1, 4001, 2026, 2, "ม.3", 2, "วิทย์-คณิต", 1)],
    }
    schemas = {
        "students": "CREATE TABLE students (student_id INTEGER PRIMARY KEY, national_id TEXT, prefix TEXT, first_name TEXT, last_name TEXT, full_name TEXT, gender TEXT, status TEXT)",
        "enrollments": "CREATE TABLE enrollments (id INTEGER PRIMARY KEY, student_id INTEGER, academic_year INTEGER, semester INTEGER, grade_level TEXT, room INTEGER, track TEXT, seq_no INTEGER)",
    }
    manifest = build_manifest("students", 11, tables)
    assert write_sqlite_bundle(bundle_path, manifest, schemas, tables).is_ok()

    prev = preview_student_sync(conn, bundle_path)
    assert prev.ok, prev.error
    assert prev.data["source_type"] == "db_transfer_sqlite"
    assert prev.data["summary"]["new_count"] == 1

    res = apply_student_sync(conn, bundle_path, db_path=str(db_path))
    assert res.ok, res.error
    assert student_repo.get_student(conn, 4001)["room"] == 2

    # Tamper with data -> SHA-256 verification fails
    t_conn = sqlite3.connect(bundle_path)
    t_conn.execute("UPDATE students SET full_name = 'ถูกแก้ไข' WHERE student_id = 4001")
    t_conn.commit()
    t_conn.close()
    tampered = preview_student_sync(conn, bundle_path)
    assert not tampered.ok
    assert "checksum" in (tampered.error or "").lower()

    # Wrong domain -> rejected
    wrong_path = str(tmp_path / "wrong_domain.sqlite")
    assert write_sqlite_bundle(wrong_path, build_manifest("books", 11, tables), schemas, tables).is_ok()
    assert not preview_student_sync(conn, wrong_path).ok


def test_backup_rotates_to_10_files_and_fails_closed_on_backup_error(lib_db, tmp_path, monkeypatch):
    conn, db_path = lib_db
    xlsx_path = tmp_path / "rot.xlsx"
    _make_roster_xlsx(xlsx_path, m1_rows=[(1, 5001, "เด็กชายสำรอง ข้อมูล", None)])

    for _ in range(11):
        res = apply_student_sync(conn, str(xlsx_path), db_path=str(db_path))
        assert res.ok, res.error

    backup_dir = tmp_path / "backups"
    kept_dbs = list(backup_dir.glob("library.pre_import_*.sqlite"))
    kept_salts = list(backup_dir.glob("library.pre_import_*.sqlite.salt"))
    assert len(kept_dbs) == 10
    assert len(kept_salts) == 10

    monkeypatch.setattr(
        "core.student.services.student_sync_service.create_pre_import_backup",
        lambda *_args, **_kwargs: Err("disk full"),
    )
    fail_res = apply_student_sync(conn, str(xlsx_path), db_path=str(db_path))
    assert not fail_res.ok
    assert "disk full" in (fail_res.error or "")


def test_replace_mode_blocks_on_active_loan_unpaid_fine_or_active_reservation(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 6001, "นายมี ภาระ", status="active")
    b_id = book_repo.add_book(conn, title="เคมี")
    c_ids = book_repo.add_copies(conn, b_id, ["CHM-1"])
    xlsx_path = tmp_path / "replace.xlsx"
    _make_roster_xlsx(xlsx_path, m1_rows=[(1, 6002, "นายใหม่ แทนที่", None)])

    # 1. Active loan blocks replace
    loan_id = loan_repo.create_loan(conn, c_ids[0], 6001, "2026-10-01T00:00:00Z", "2026-10-15T00:00:00Z")
    p1 = preview_student_sync(conn, str(xlsx_path), mode="replace")
    assert p1.ok and p1.data["can_apply"] is False and "loan" in p1.data["blocked_reason"].lower()
    assert not apply_student_sync(conn, str(xlsx_path), mode="replace", db_path=str(db_path)).ok

    # 2. Returned loan + unpaid fine blocks replace
    conn.execute("UPDATE loans SET status = 'returned', returned_at = '2026-10-10T00:00:00Z' WHERE loan_id = ?", (loan_id,))
    conn.execute("INSERT INTO fines (loan_id, amount, reason, paid) VALUES (?, 20.0, 'late', 0)", (loan_id,))
    conn.commit()
    p2 = preview_student_sync(conn, str(xlsx_path), mode="replace")
    assert p2.ok and p2.data["can_apply"] is False and "fine" in p2.data["blocked_reason"].lower()

    # 3. Paid fine + waiting reservation blocks replace
    conn.execute("UPDATE fines SET paid = 1, paid_at = '2026-10-11T00:00:00Z'")
    conn.execute("INSERT INTO reservations (book_id, student_id, reserved_at, status) VALUES (?, 6001, '2026-10-12T00:00:00Z', 'waiting')", (b_id,))
    conn.commit()
    p3 = preview_student_sync(conn, str(xlsx_path), mode="replace")
    assert p3.ok and p3.data["can_apply"] is False and "reservation" in p3.data["blocked_reason"].lower()

    # 4. Cancelled reservation -> replace succeeds without breaking historical loan FK
    conn.execute("UPDATE reservations SET status = 'cancelled'")
    conn.commit()
    ok_res = apply_student_sync(conn, str(xlsx_path), mode="replace", db_path=str(db_path))
    assert ok_res.ok, ok_res.error
    assert student_repo.get_student_status(conn, 6001) == "transferred_out"
    assert student_repo.get_student_status(conn, 6002) == "active"


def test_path_validation_rejects_xls_symlink_and_active_db(lib_db, tmp_path):
    conn, db_path = lib_db
    xls_file = tmp_path / "legacy.xls"
    xls_file.write_bytes(b"legacy")
    res_xls = preview_student_sync(conn, str(xls_file))
    assert not res_xls.ok
    assert ".xlsx" in (res_xls.error or "")

    target_xlsx = tmp_path / "real.xlsx"
    _make_roster_xlsx(target_xlsx, m1_rows=[(1, 7001, "นายจริง จัง", None)])
    link_xlsx = tmp_path / "link.xlsx"
    os.symlink(target_xlsx, link_xlsx)
    assert not preview_student_sync(conn, str(link_xlsx)).ok

    assert not preview_student_sync(conn, str(db_path)).ok
    assert not apply_student_sync(conn, str(db_path)).ok
    assert not preview_student_sync(conn, str(target_xlsx), mode="bad_mode").ok
    assert not preview_student_sync(conn, str(target_xlsx), missing_policy="bad_policy").ok


def test_same_term_room_change_and_in_memory_db_sync(tmp_path):
    conn = get_connection(":memory:")
    apply_migrations(conn)
    _seed_student(conn, 8001, "เด็กชายย้าย ห้อง", status="active", year=2026, sem=2, grade="ม.1", room=1)

    xlsx_path = tmp_path / "room_move.xlsx"
    _make_roster_xlsx(xlsx_path, year_be=2569, sem=2, m2_rows=[(1, 8001, "เด็กชายย้าย ห้อง", None)])
    # Move to ม.1 room 3 in the same term
    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb["ม.1"]
    ws.cell(row=1, column=1, value="รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่ 1/3 ห้องเรียนปกติ ม.1/3 ภาคเรียนที่ 2 ปีการศึกษา 2569")
    ws.append([1, 8001, "เด็กชายย้าย ห้อง", None])
    wb["ม.2"].delete_rows(3, 1)
    wb.save(xlsx_path)
    wb.close()

    res = apply_student_sync(conn, str(xlsx_path))
    assert res.ok, res.error
    assert res.data["backup_path"] == ""
    stu = student_repo.get_student(conn, 8001)
    assert (stu["grade_level"], stu["room"]) == ("ม.1", 3)
    same_term_rows = conn.execute(
        "SELECT room FROM enrollments WHERE student_id = 8001 AND academic_year = 2026 AND semester = 2"
    ).fetchall()
    assert [r["room"] for r in same_term_rows] == [3]

    # Null-year/semester enrollment path (insert then update track)
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = "ม.1"
    ws2.append(["รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่ 1/1 ห้องเรียนวิทย์ ม.1/1"])
    ws2.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล"])
    ws2.append([1, 8002, "เด็กชายไม่มี ปี"])
    for g in ("ม.2", "ม.3", "ม.4", "ม.5", "ม.6"):
        wb2.create_sheet(g)
    null_xlsx = tmp_path / "null_term.xlsx"
    wb2.save(null_xlsx)
    wb2.close()
    assert apply_student_sync(conn, str(null_xlsx), missing_policy="keep").ok
    assert apply_student_sync(conn, str(null_xlsx), missing_policy="keep").ok
    conn.close()


def test_error_paths_missing_bad_ext_corrupt_xlsx_and_db_failure(lib_db, tmp_path, monkeypatch):
    conn, _ = lib_db
    assert not preview_student_sync(conn, "").ok
    assert not preview_student_sync(conn, str(tmp_path / "notes.txt")).ok
    assert not preview_student_sync(conn, str(tmp_path / "missing.xlsx")).ok
    assert not apply_student_sync(conn, str(tmp_path / "missing.xlsx")).ok

    bad_xlsx = tmp_path / "bad.xlsx"
    bad_xlsx.write_bytes(b"not a zip")
    assert not preview_student_sync(conn, str(bad_xlsx)).ok

    # Force extract_workbook_snapshot failure after validate_xlsx_structure passes
    good_xlsx = tmp_path / "good.xlsx"
    _make_roster_xlsx(good_xlsx, m1_rows=[(1, 9001, "นายปกติ ดี", None)])
    monkeypatch.setattr("core.student.services.student_sync_loader.extract_workbook_snapshot", lambda _wb: (_ for _ in ()).throw(RuntimeError("boom")))
    assert not preview_student_sync(conn, str(good_xlsx)).ok

    # Force preview/apply exception handling
    monkeypatch.undo()
    monkeypatch.setattr("core.student.services.student_sync_service._build_preview_payload", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("err")))
    assert not preview_student_sync(conn, str(good_xlsx)).ok
    assert not apply_student_sync(conn, str(good_xlsx)).ok


@pytest.mark.xfail(strict=True, reason="Prod bug: student_sync_apply._refresh_aux_tables wipes aux tables on SQLite replace")
def test_replace_mode_sqlite_snapshot_preserves_aux_tables(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 1001, "นายเดิม ย้ายห้อง", status="active")
    conn.execute(
        "INSERT INTO room_changes (student_id, old_room, new_room, change_date, note) "
        "VALUES (1001, '1', '2', '2026-06-01', 'rebalance')"
    )
    conn.commit()

    s_conn = get_connection(str(tmp_path / "src_aux.sqlite"), pin="111111")
    apply_migrations(s_conn)
    _seed_student(s_conn, 1001, "นายเดิม ย้ายห้อง", status="active")
    snap_path = str(tmp_path / "aux_snap.sqlite")
    assert export_snapshot(s_conn, snap_path).ok
    s_conn.close()

    res = apply_student_sync(conn, snap_path, mode="replace", db_path=str(db_path))
    assert res.ok, res.error
    aux_count = conn.execute("SELECT COUNT(*) FROM room_changes WHERE student_id = 1001").fetchone()[0]
    assert aux_count == 1


@pytest.mark.xfail(strict=True, reason="Prod bug: preview_student_sync reports target_status='active' for missing_policy='keep' in replace mode even though apply demotes/deletes")
def test_replace_mode_preview_target_status_matches_apply(lib_db, tmp_path):
    conn, db_path = lib_db
    _seed_student(conn, 2001, "นายหาย แทนที่", status="active")
    xlsx_path = tmp_path / "replace_keep.xlsx"
    _make_roster_xlsx(xlsx_path, m1_rows=[(1, 2002, "นายใหม่ แทนที่", None)])

    prev = preview_student_sync(conn, str(xlsx_path), mode="replace", missing_policy="keep")
    assert prev.ok, prev.error
    missing_item = next(m for m in prev.data["missing"] if m["student_id"] == 2001)

    res = apply_student_sync(conn, str(xlsx_path), mode="replace", missing_policy="keep", db_path=str(db_path))
    assert res.ok, res.error
    actual_status = student_repo.get_student_status(conn, 2001)
    assert missing_item["target_status"] == actual_status
