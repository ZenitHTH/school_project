"""
tests/test_importers.py
Covers: xlsx_validator, build_db import_roster (FK safety, success path, live-data check)
"""
import sqlite3
import pytest

from data.db import get_connection
from data.migrate import apply_migrations
from core.importers.xlsx_validator import (
    validate_xlsx_structure,
    validate_sqlite_file,
    check_live_data_exists,
)
from core.importers.build_db import import_roster


@pytest.fixture
def migrated_db(tmp_path):
    db_file = str(tmp_path / "school.sqlite")
    conn = get_connection(db_file, pin="123456")
    apply_migrations(conn)
    yield conn
    conn.close()


def _make_minimal_xlsx(path: str, sheet_names: list) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    try:
        wb.active.title = sheet_names[0] if sheet_names else "Sheet1"
        for name in sheet_names[1:]:
            wb.create_sheet(name)
        wb.save(path)
    finally:
        wb.close()


# --- xlsx_validator ---

def test_xlsx_validate_missing_file(tmp_path):
    res = validate_xlsx_structure(str(tmp_path / "nonexistent.xlsx"))
    assert res.ok is False
    assert "not found" in res.error.lower()


def test_xlsx_validate_non_excel_file(tmp_path):
    bad = str(tmp_path / "bad.xlsx")
    with open(bad, "w") as f:
        f.write("not a zip")
    res = validate_xlsx_structure(bad)
    assert res.ok is False


def test_xlsx_validate_missing_grade_sheets(tmp_path):
    path = str(tmp_path / "partial.xlsx")
    _make_minimal_xlsx(path, ["ม.1", "ม.2"])
    res = validate_xlsx_structure(path)
    assert res.ok is False


def test_xlsx_validate_all_grade_sheets_ok(tmp_path):
    path = str(tmp_path / "full.xlsx")
    _make_minimal_xlsx(path, ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"])
    res = validate_xlsx_structure(path)
    assert res.ok is True


def test_validate_sqlite_accepts_migrated_db(migrated_db):
    res = validate_sqlite_file("", conn=migrated_db)
    assert res.ok is True


def test_validate_sqlite_rejects_empty_db(tmp_path):
    empty = str(tmp_path / "empty.sqlite")
    sqlite3.connect(empty).close()
    res = validate_sqlite_file(empty)
    assert res.ok is False


def test_validate_sqlite_rejects_nonexistent(tmp_path):
    res = validate_sqlite_file(str(tmp_path / "no.sqlite"))
    assert res.ok is False


# --- check_live_data_exists ---

def test_live_data_false_on_fresh_db(migrated_db):
    has_live, _ = check_live_data_exists(migrated_db)
    assert has_live is False


def test_live_data_true_when_loans_exist(migrated_db):
    from data.repositories import book_repo, loan_repo
    migrated_db.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (1, 'ทดสอบ', 'active')"
    )
    migrated_db.commit()
    book_id = book_repo.add_book(migrated_db, title="Test Book")
    copy_ids = book_repo.add_copies(migrated_db, book_id, barcodes=["TEST-01"])
    loan_repo.create_loan(
        migrated_db, copy_id=copy_ids[0], student_id=1,
        borrowed_at="2026-09-01T08:00:00", due_at="2026-09-15T08:00:00"
    )
    has_live, reason = check_live_data_exists(migrated_db)
    assert has_live is True  # either activity_log or loans triggers live-data


# --- import_roster FK safety (BLOCKER 2 regression) ---

def test_import_roster_fk_restored_after_failure(migrated_db, tmp_path, monkeypatch):
    """
    Simulate a failure INSIDE the with conn: block (after PRAGMA FK=OFF).
    FK enforcement must be restored to ON even on exception.
    """
    import openpyxl

    # Build a valid xlsx so load_workbook succeeds
    valid_xlsx = str(tmp_path / "valid.xlsx")
    _make_minimal_xlsx(valid_xlsx, ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"])

    # Patch parse_grade_sheet to raise AFTER FK=OFF so the finally block is exercised
    from core.importers import build_db
    call_count = [0]
    def boom(ws, cur):
        call_count[0] += 1
        raise RuntimeError("Simulated parse failure after FK=OFF")
    monkeypatch.setattr(build_db, "parse_grade_sheet", boom)

    res = import_roster(valid_xlsx, conn=migrated_db)
    assert res.ok is False
    assert call_count[0] >= 1  # confirm the bomb actually fired

    # FK must be restored to ON
    cur = migrated_db.cursor()
    cur.execute("SELECT * FROM pragma_foreign_keys")
    fk_on = cur.fetchone()[0]
    assert fk_on == 1, "FK enforcement not restored after failed import!"


def test_import_roster_success_with_valid_xlsx(tmp_path, migrated_db):
    import openpyxl
    path = str(tmp_path / "roster.xlsx")
    wb = openpyxl.Workbook()
    grade_sheets = ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"]
    wb.active.title = grade_sheets[0]
    for name in grade_sheets[1:]:
        wb.create_sheet(name)
    ws = wb[grade_sheets[0]]
    ws["A1"] = "ชั้นมัธยมศึกษาปีที่ 1/1 ปีการศึกษา 2567 ภาคเรียนที่ 1"
    ws["A3"] = "ที่"
    ws["B3"] = "เลขประจำตัว"
    ws["C3"] = "ชื่อ-สกุล"
    ws["A4"] = 1
    ws["B4"] = 10001
    ws["C4"] = "เด็กชายสมชาย ดีมาก"
    ws["A5"] = 2
    ws["B5"] = 10002
    ws["C5"] = "เด็กหญิงสมหญิง ใจดี"
    wb.save(path)
    wb.close()

    res = import_roster(path, conn=migrated_db)
    assert res.ok is True
    assert res.data["students"] >= 2
    assert res.data["enrollments"] >= 2

    cur = migrated_db.cursor()
    cur.execute("SELECT * FROM pragma_foreign_keys")
    fk_on = cur.fetchone()[0]
    assert fk_on == 1, "FK enforcement not ON after successful import!"


def test_import_roster_uses_read_only_streaming_and_closes_workbook(tmp_path, migrated_db, monkeypatch):
    import openpyxl

    path = str(tmp_path / "stream.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ม.1"
    ws.append(["ชั้นมัธยมศึกษาปีที่ 1 / 1 วิทย์-คณิต ปีการศึกษา 2568 ภาคเรียนที่ 1"])
    ws.append(["ที่", "รหัส", "ชื่อ-สกุล", "เลขประชาชน"])
    ws.append([1, 10001, "เด็กชายสมชาย ใจดี", "1100100100101"])
    ws.append([None, None, None, None])
    for g in ("ม.2", "ม.3", "ม.4", "ม.5", "ม.6"):
        wb.create_sheet(g)
    wb.save(path)
    wb.close()

    seen = {}
    closed = []
    orig_load = openpyxl.load_workbook

    def spy_load(p, *args, **kwargs):
        seen["read_only"] = kwargs.get("read_only")
        seen["data_only"] = kwargs.get("data_only")
        loaded = orig_load(p, *args, **kwargs)
        orig_close = loaded.close

        def spy_close():
            closed.append(True)
            return orig_close()

        monkeypatch.setattr(loaded, "close", spy_close)
        return loaded

    monkeypatch.setattr(openpyxl, "load_workbook", spy_load)
    res = import_roster(path, conn=migrated_db)
    assert res.ok is True
    assert seen == {"read_only": True, "data_only": True}
    assert closed == [True]
    row = migrated_db.execute("SELECT full_name FROM students WHERE student_id = 10001").fetchone()
    assert row["full_name"] == "เด็กชายสมชาย ใจดี"


def test_import_roster_streams_auxiliary_sheets(tmp_path, migrated_db):
    import openpyxl

    path = str(tmp_path / "aux.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ย้ายออก"
    ws.append(["ที่", "รหัส", "ชื่อ", "เลขปชช", "ห้อง", "ปลายทาง", "วันที่", "หมายเหตุ"])
    ws.append([1, 101, "นายก ข", "123", "1/1", "รร.อื่น", "15/05/2568", "ย้าย"])
    ws.append([None])

    wb.create_sheet("ย้ายเข้า").append(["hdr"])
    for _ in range(2):
        wb["ย้ายเข้า"].append([])
    wb["ย้ายเข้า"].append([1, 99, 102, "นางสาวค ง", "รร.เก่า", "01/06/2568", "2/1", "เข้า"])

    wb.create_sheet("ย้ายห้อง").append(["hdr"])
    for _ in range(3):
        wb["ย้ายห้อง"].append([])
    wb["ย้ายห้อง"].append([1, 103, "นายจ ฉ", "1/1", "1/2", "02/06/2568", "เปลี่ยน"])

    wb.create_sheet("รายชื่อพักการเรียน").append(["hdr"])
    for _ in range(2):
        wb["รายชื่อพักการเรียน"].append([])
    wb["รายชื่อพักการเรียน"].append([1, 104, "นายช ซ", "456", "3/1", "03/06/2568", "ลา", "03/06/2569"])

    wb.create_sheet("รายชื่อไม่ได้เลื่อนชั้นปี69").append(["hdr"])
    wb["รายชื่อไม่ได้เลื่อนชั้นปี69"].append([1, 105, "นายญ ฎ", "ม.2/1", "04/06/2568", "ซ้ำ"])

    wb.create_sheet("รายชื่อไม่ได้เลื่อนชั้นปี68").append(["hdr"])
    wb["รายชื่อไม่ได้เลื่อนชั้นปี68"].append([])
    wb["รายชื่อไม่ได้เลื่อนชั้นปี68"].append([1, 106, "นายฏ ฐ", None, "ม.1/1", "ม.1/2", "เดิม"])

    wb.create_sheet("นักเรียนม.3ชั้น").append(["hdr"])
    wb["นักเรียนม.3ชั้น"].append([1, 107, "นายฑ ฒ", "05/06/2568", "ม.3/1", "ซ้ำม.3"])

    wb.save(path)
    wb.close()

    res = import_roster(path, conn=migrated_db)
    assert res.ok is True
    assert res.data["transfers_out"] == 1
    assert res.data["transfers_in"] == 1
    assert res.data["room_changes"] == 1
    assert res.data["leave_of_absence"] == 1
    assert res.data["retentions"] == 3
    assert migrated_db.execute("SELECT status FROM students WHERE student_id = 101").fetchone()["status"] == "transferred_out"
    assert migrated_db.execute("SELECT status FROM students WHERE student_id = 104").fetchone()["status"] == "on_leave"


def test_roster_parser_handles_string_ids_prefixes_tracks_and_be_serial_dates():
    import openpyxl
    from core.importers.roster_parser import normalize_date, split_name, iter_grade_rows, to_int

    assert to_int("33512") == 33512
    assert to_int(33512.0) == 33512
    assert to_int(True) is None
    assert split_name("น.ส.จารุวรรณ  อ่องยิ่ง") == ("น.ส.", "จารุวรรณ", "อ่องยิ่ง", "น.ส.จารุวรรณ  อ่องยิ่ง", "F")
    assert split_name("เด้กหญิงอรริชา  มานุช") == ("เด็กหญิง", "อรริชา", "มานุช", "เด็กหญิงอรริชา  มานุช", "F")
    assert split_name("เด้กชายสมชาย  ใจดี")[4] == "M"
    assert normalize_date(244284.0) == "2025-10-27"
    assert normalize_date(244426.0) == "2026-03-18"
    assert normalize_date(45957) == "2025-10-27"
    assert normalize_date("16/5/2567") == "2024-05-16"
    assert normalize_date("ตรวจสอบวันที่ 5มิย68") == "ตรวจสอบวันที่ 5มิย68"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่  1/8 ห้องเรียนโครงการฯวิทย์ คณิต -ญี่ปุ่น (IJP) ม.1/8 ภาคเรียนที่ 2 ปีการศึกษา 2569"])
    ws.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล"])
    ws.append([1, "33512", "นายอังครากร  บุญตา"])
    ws.append([2, 33660.0, "น.ส.จารุวรรณ  อ่องยิ่ง"])
    rows = list(iter_grade_rows(ws))
    assert len(rows) == 2
    assert rows[0]["student_id"] == 33512
    assert rows[1]["student_id"] == 33660
    assert rows[1]["gender"] == "F"
    assert rows[0]["academic_year"] == 2026
    assert rows[0]["semester"] == 2
    assert "รายชื่อนักเรียน" not in (rows[0]["track"] or "")
    assert "ม.1/8" not in (rows[0]["track"] or "")


def test_extract_workbook_snapshot_status_precedence_and_name_protection(tmp_path, migrated_db):
    import openpyxl
    from core.importers.build_db import extract_workbook_snapshot

    wb = openpyxl.Workbook()
    ws_m2 = wb.active
    ws_m2.title = "ม.2"
    ws_m2.append(["ชั้นมัธยมศึกษาปีที่ 2/1 ปีการศึกษา 2569 ภาคเรียนที่ 1"])
    ws_m2.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล", "เลขประชาชน"])
    ws_m2.append([1, 2001, "นายสมชาย ใหม่ล่าสุด", "1100100102001"])
    ws_m2.append([2, 2003, "นางสาวมานี ย้ายกลางเทอม", "1100100102003"])
    ws_m2.append([3, 2004, "เด็กหญิงเอ ใหม่", "1100100102004"])

    ws_out = wb.create_sheet("ย้ายออก")
    ws_out.append(["ที่", "รหัส", "ชื่อ", "เลขปชช", "ห้อง", "ปลายทาง", "วันที่", "หมายเหตุ"])
    ws_out.append([1, 2002, "นายวีระ ย้ายออก", "1100100102002", "2/1", "รร.อื่น", "01/09/2568", "ย้าย"])
    ws_out.append([2, 2003, "นางสาวมานี ย้ายกลางเทอม", None, "2/1", "รร.อื่น", "01/07/2569", "ย้ายกลางเทอม"])

    ws_leave = wb.create_sheet("รายชื่อพักการเรียน")
    ws_leave.append(["hdr"])
    ws_leave.append([])
    ws_leave.append([])
    ws_leave.append([1, 2001, "เด็กชายสมชาย ชื่อเก่า", None, "1/1", "03/06/2568", "พัก", "01/05/2569"])
    ws_leave.append([2, 2002, "นายวีระ พักก่อนย้าย", None, "2/1", "03/06/2568", "พัก", "01/05/2569"])

    ws_room = wb.create_sheet("ย้ายห้อง")
    ws_room.append(["hdr"])
    for _ in range(3):
        ws_room.append([])
    ws_room.append([1, 2004, "เด็กหญิงเอ ชื่อเก่า", "2/1", "2/2", "02/06/2569", "ย้ายห้อง"])

    snapshot, warnings = extract_workbook_snapshot(wb)
    by_id = snapshot["students_by_id"]

    assert by_id[2001]["status"] == "active"
    assert by_id[2001]["full_name"] == "นายสมชาย ใหม่ล่าสุด"
    assert by_id[2001]["national_id"] == "1100100102001"
    assert by_id[2002]["status"] == "transferred_out"
    assert by_id[2003]["status"] == "transferred_out"
    assert by_id[2003]["national_id"] == "1100100102003"
    assert by_id[2004]["full_name"] == "เด็กหญิงเอ ใหม่"
    assert by_id[2004]["national_id"] == "1100100102004"

    xlsx_path = str(tmp_path / "precedence.xlsx")
    wb.save(xlsx_path)
    wb.close()

    res = import_roster(xlsx_path, conn=migrated_db)
    assert res.ok is True
    assert migrated_db.execute("SELECT status FROM students WHERE student_id = 2001").fetchone()["status"] == "active"
    assert migrated_db.execute("SELECT status FROM students WHERE student_id = 2002").fetchone()["status"] == "transferred_out"
    assert migrated_db.execute("SELECT full_name FROM students WHERE student_id = 2004").fetchone()["full_name"] == "เด็กหญิงเอ ใหม่"


def test_extract_workbook_snapshot_anomaly_warnings():
    import openpyxl
    from core.importers.build_db import extract_workbook_snapshot

    wb = openpyxl.Workbook()
    ws_m1 = wb.active
    ws_m1.title = "ม.1"
    ws_m1.append(["ชั้นมัธยมศึกษาปีที่ 1/1 ปีการศึกษา 2569 ภาคเรียนที่ 1"])
    ws_m1.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล", "เลขประชาชน"])
    ws_m1.append([1, 30001, "เด็กชายหนึ่ง ทดสอบ", "1100100100001"])

    ws_out = wb.create_sheet("ย้ายออก")
    ws_out.append(["ที่", "รหัส", "ชื่อ", "เลขปชช", "ห้อง", "ปลายทาง", "วันที่", "หมายเหตุ"])
    ws_out.append([1, 36538, "นายซ้ำ หนึ่ง", "1100100136538", "3/1", "รร.อื่น", "01/05/2569", "ย้าย"])
    ws_out.append([2, 36538, "นายซ้ำ สอง", "1100100136538", "3/1", "รร.อื่น", "02/05/2569", "ย้าย"])

    ws_out2 = wb.create_sheet("ย้ายออกส่งเขต1")
    for _ in range(3):
        ws_out2.append(["hdr"])
    ws_out2.append([1, 36539, "นายคอลัมน์ เลื่อน", "3/2", "รร.ปลายทาง", None, "01/05/2569", "เลื่อน"])
    ws_out2.append([2, 36540, "นายเลขซ้ำ เอ", "1100100100001", "3/2", "รร.ปลายทาง", "01/05/2569", "ซ้ำ"])

    ws_room = wb.create_sheet("ย้ายห้อง")
    for _ in range(4):
        ws_room.append(["hdr"])
    ws_room.append([1, None, "เด็กชายไม่มี รหัส", "1/1", "1/2", "01/06/2569", "ย้าย"])
    ws_room.append([2, "", "เด็กหญิงว่าง รหัส", "1/1", "1/3", "01/06/2569", "ย้าย"])

    _, warnings = extract_workbook_snapshot(wb)
    wb.close()

    assert any("36538" in w for w in warnings)
    assert any("ย้ายห้อง" in w and "2" in w for w in warnings)
    assert any("เลขประจำตัวประชาชน" in w for w in warnings)


@pytest.mark.xfail(strict=True, reason="Prod bug: build_db.import_roster wipes students with FK=OFF, orphaning active loans")
def test_import_roster_does_not_orphan_active_loans(tmp_path, migrated_db):
    from data.repositories import book_repo, loan_repo

    migrated_db.execute("INSERT INTO students (student_id, full_name, status) VALUES (9001, 'นายมีหนังสือ ยืม', 'active')")
    migrated_db.commit()
    book_id = book_repo.add_book(migrated_db, title="Orphan Guard Book")
    copy_ids = book_repo.add_copies(migrated_db, book_id, barcodes=["ORPH-01"])
    loan_repo.create_loan(
        migrated_db, copy_id=copy_ids[0], student_id=9001,
        borrowed_at="2026-09-01T08:00:00", due_at="2026-09-15T08:00:00",
    )

    path = str(tmp_path / "new_roster.xlsx")
    _make_minimal_xlsx(path, ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"])
    res = import_roster(path, conn=migrated_db)
    orphaned = migrated_db.execute(
        "SELECT COUNT(*) FROM loans l LEFT JOIN students s ON s.student_id = l.student_id WHERE s.student_id IS NULL"
    ).fetchone()[0]
    assert (not res.ok) or (orphaned == 0)
