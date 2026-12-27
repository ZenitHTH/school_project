import sqlite3
from unittest.mock import patch
import pytest
from core.importers.xlsx_diff_importer import apply_xlsx_diff, calculate_xlsx_diff
from data.migrate import apply_migrations


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    apply_migrations(c)
    try:
        yield c
    finally:
        c.close()


def test_xlsx_diff_categorization_and_atomic_apply(conn):
    # Seed initial student 101 and existing enrollment in CE 2023 (BE 2566)
    conn.execute(
        "INSERT INTO students (student_id, national_id, full_name, first_name, last_name, status) "
        "VALUES (101, '111', 'นายเดิม แท้', 'เดิม', 'แท้', 'active')"
    )
    conn.execute(
        "INSERT INTO enrollments (id, student_id, academic_year, semester, grade_level, room) "
        "VALUES (1, 101, 2023, 2, 'ม.1', 1)"
    )
    conn.commit()

    # Mocked parsed rows matching roster_parser.split_name output ("M" / "F")
    parsed_rows = [
        # Student 101 promoted from ม.1 room 1 to ม.2 room 1
        {
            "student_id": 101,
            "national_id": "111",
            "prefix": "นาย",
            "first_name": "เดิม",
            "last_name": "แท้",
            "full_name": "นายเดิม แท้",
            "gender": "M",
            "grade_level": "ม.2",
            "room": 1,
            "track": "วิทย์-คณิต",
        },
        # Student 102 newly entering school
        {
            "student_id": 102,
            "national_id": "222",
            "prefix": "เด็กหญิง",
            "first_name": "ใหม่",
            "last_name": "สุข",
            "full_name": "เด็กหญิงใหม่ สุข",
            "gender": "F",
            "grade_level": "ม.1",
            "room": 1,
            "track": None,
        },
    ]

    with patch("core.importers.xlsx_diff_importer.parse_roster_sheets", return_value=parsed_rows):
        res = calculate_xlsx_diff(conn, "dummy.xlsx", academic_year=2567, semester=1)
        assert res.ok
        diff = res.data

        # Verify categorization per design doc §6a
        assert len(diff["new_students"]) == 1
        assert diff["new_students"][0]["student_id"] == 102

        assert len(diff["grade_room_changes"]) == 1
        change = diff["grade_room_changes"][0]
        assert change["student_id"] == 101
        assert change["old_grade"] == "ม.1"
        assert change["new_grade"] == "ม.2"

        # Apply diff atomically
        apply_res = apply_xlsx_diff(conn, diff, academic_year=2567, semester=1, actor="registrar")
        assert apply_res.ok

        # Verify new student inserted
        s102 = conn.execute("SELECT * FROM students WHERE student_id = 102").fetchone()
        assert s102 is not None
        assert s102["full_name"] == "เด็กหญิงใหม่ สุข"

        # Verify student 101 new enrollment period added without clobbering history
        e101 = conn.execute(
            "SELECT * FROM enrollments WHERE student_id = 101 AND academic_year = 2024"
        ).fetchone()
        assert e101 is not None
        assert e101["grade_level"] == "ม.2"

        # Previous enrollment still preserved
        all_e = conn.execute("SELECT * FROM enrollments WHERE student_id = 101").fetchall()
        assert len(all_e) == 2


def test_student_diff_import_and_promotion_real_file(conn, tmp_path):
    """End-to-end real xlsx diff calculation and promotion without mocks."""
    import openpyxl

    # Insert existing student 1001 in ม.1/1
    conn.execute(
        "INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, status) "
        "VALUES (1001, '1100100200300', 'นาย', 'สมชาย', 'มั่นคง', 'นายสมชาย มั่นคง', 'active')"
    )
    conn.execute(
        "INSERT INTO enrollments (id, student_id, academic_year, semester, grade_level, room) "
        "VALUES (1, 1001, 2024, 1, 'ม.1', 1)"
    )
    conn.commit()

    # Create real multi-sheet roster workbook
    wb = openpyxl.Workbook()
    try:
        for g in ["ม.1", "ม.2", "ม.3", "ม.4", "ม.5", "ม.6"]:
            if g not in wb.sheetnames:
                wb.create_sheet(title=g)

        # On sheet ม.2: student 1001 promoted to ม.2/1
        ws_m2 = wb["ม.2"]
        ws_m2.cell(row=1, column=1, value="ชั้นมัธยมศึกษาปีที่ 2/1 ภาคเรียนที่ 1 ปีการศึกษา 2568")
        ws_m2.cell(row=2, column=1, value="ที่")
        ws_m2.cell(row=2, column=2, value="รหัสนักเรียน")
        ws_m2.cell(row=2, column=3, value="ชื่อ - สกุล")
        ws_m2.cell(row=2, column=4, value="เลขประจำตัวประชาชน")
        ws_m2.cell(row=3, column=1, value=1)
        ws_m2.cell(row=3, column=2, value=1001)
        ws_m2.cell(row=3, column=3, value="นายสมชาย มั่นคง")
        ws_m2.cell(row=3, column=4, value="1100100200300")

        # On sheet ม.1: new student 2002 entering ม.1/1
        ws_m1 = wb["ม.1"]
        ws_m1.cell(row=1, column=1, value="ชั้นมัธยมศึกษาปีที่ 1/1 ภาคเรียนที่ 1 ปีการศึกษา 2568")
        ws_m1.cell(row=2, column=1, value="ที่")
        ws_m1.cell(row=2, column=2, value="รหัสนักเรียน")
        ws_m1.cell(row=2, column=3, value="ชื่อ - สกุล")
        ws_m1.cell(row=2, column=4, value="เลขประจำตัวประชาชน")
        ws_m1.cell(row=3, column=1, value=1)
        ws_m1.cell(row=3, column=2, value=2002)
        ws_m1.cell(row=3, column=3, value="เด็กหญิงปราณี สดใส")
        ws_m1.cell(row=3, column=4, value="1100100200999")

        xlsx_path = str(tmp_path / "roster_promotion_2568.xlsx")
        wb.save(xlsx_path)
    finally:
        wb.close()

    # Calculate diff
    diff_res = calculate_xlsx_diff(conn, xlsx_path)
    assert diff_res.ok
    diff = diff_res.data
    assert len(diff["new_students"]) == 1
    assert diff["new_students"][0]["student_id"] == 2002
    assert len(diff["grade_room_changes"]) == 1
    assert diff["grade_room_changes"][0]["student_id"] == 1001
    assert diff["grade_room_changes"][0]["new_grade"] == "ม.2"

    # Apply diff
    apply_res = apply_xlsx_diff(conn, diff, academic_year=2568, semester=1, actor="Admin")
    assert apply_res.ok
    assert apply_res.data["new_added"] == 1
    assert apply_res.data["promoted"] == 1

    # Verify history preserved in CE years
    enrs = conn.execute("SELECT * FROM enrollments WHERE student_id = 1001 ORDER BY academic_year ASC").fetchall()
    assert len(enrs) == 2
    assert enrs[0]["grade_level"] == "ม.1"
    assert enrs[0]["academic_year"] == 2024
    assert enrs[1]["grade_level"] == "ม.2"
    assert enrs[1]["academic_year"] == 2025

    # Verify new student active
    s2002 = conn.execute("SELECT * FROM students WHERE student_id = 2002").fetchone()
    assert s2002 is not None
    assert s2002["status"] == "active"


def test_xlsx_diff_warnings_on_conflict_and_missing(conn):
    """Verify Result warnings are populated when conflicts or missing students exist."""
    # Student 1: National ID conflict
    conn.execute(
        "INSERT INTO students (student_id, national_id, full_name, first_name, last_name, status) "
        "VALUES (101, '111', 'นายเก่า แท้', 'เก่า', 'แท้', 'active')"
    )
    # Student 2: Active in DB but missing from file
    conn.execute(
        "INSERT INTO students (student_id, national_id, full_name, first_name, last_name, status) "
        "VALUES (102, '222', 'นายหาย ไป', 'หาย', 'ไป', 'active')"
    )
    conn.commit()

    # Parsed row with student_id 101 but different name 'นายใหม่ แท้'
    parsed_rows = [
        {
            "student_id": 101,
            "national_id": "111",
            "prefix": "นาย",
            "first_name": "ใหม่",
            "last_name": "แท้",
            "full_name": "นายใหม่ แท้",
            "gender": "M",
            "grade_level": "ม.1",
            "room": 1,
            "track": None,
        }
    ]

    with patch("core.importers.xlsx_diff_importer.parse_roster_sheets", return_value=parsed_rows):
        res = calculate_xlsx_diff(conn, "dummy.xlsx")
        assert res.is_ok()
        assert res.has_warnings()
        assert any("ข้อขัดแย้ง" in w for w in res.warnings)
        assert any("ไม่พบข้อมูลนักเรียน" in w for w in res.warnings)


def test_xlsx_diff_rollover_same_room_ce_year_and_prefix_update(conn):
    conn.execute(
        "INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, gender, status) "
        "VALUES (301, '111333', 'เด็กชาย', 'กิตติ', 'สุขใจ', 'เด็กชายกิตติ สุขใจ', 'M', 'active')"
    )
    conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) "
        "VALUES (301, 2026, 1, 'ม.3', 2)"
    )
    conn.commit()

    parsed_rows = [
        {
            "student_id": 301,
            "national_id": "111333",
            "prefix": "นาย",
            "first_name": "กิตติ",
            "last_name": "สุขใจ",
            "full_name": "นายกิตติ สุขใจ",
            "gender": "M",
            "grade_level": "ม.3",
            "room": 2,
            "track": "วิทย์-คณิต",
            "seq_no": 5,
            "academic_year": 2026,
            "semester": 2,
        }
    ]
    with patch("core.importers.xlsx_diff_importer.parse_roster_sheets", return_value=parsed_rows):
        diff_res = calculate_xlsx_diff(conn, "dummy.xlsx")
        assert diff_res.is_ok()
        diff = diff_res.data
        assert len(diff["grade_room_changes"]) == 1
        assert len(diff["identity_conflicts"]) == 1
        apply_res = apply_xlsx_diff(conn, diff, academic_year=2569, semester=2, actor="Admin")
        assert apply_res.is_ok()

    enrs = conn.execute(
        "SELECT academic_year, semester, grade_level, room FROM enrollments WHERE student_id = 301 ORDER BY semester ASC"
    ).fetchall()
    assert [(r["academic_year"], r["semester"], r["grade_level"], r["room"]) for r in enrs] == [
        (2026, 1, "ม.3", 2),
        (2026, 2, "ม.3", 2),
    ]
    stu = conn.execute("SELECT prefix, first_name, last_name, full_name FROM students WHERE student_id = 301").fetchone()
    assert stu["prefix"] == "นาย"
    assert stu["full_name"] == "นายกิตติ สุขใจ"


def test_xlsx_diff_deduplicates_duplicate_student_ids(conn):
    dup_row = {
        "student_id": 888, "national_id": "111", "prefix": "นาย",
        "first_name": "ซ้ำ", "last_name": "สองรอบ", "full_name": "นายซ้ำ สองรอบ",
        "gender": "M", "grade_level": "ม.1", "room": 1, "track": None,
    }
    with patch("core.importers.xlsx_diff_importer.parse_roster_sheets", return_value=[dup_row, dict(dup_row)]):
        res = calculate_xlsx_diff(conn, "dummy.xlsx", academic_year=2025, semester=1)
    assert res.ok
    assert len(res.data["new_students"]) == 1


def test_apply_xlsx_diff_logs_student_name_changes(conn):
    conn.execute(
        "INSERT INTO students (student_id, prefix, first_name, last_name, full_name, gender, status) "
        "VALUES (302, 'เด็กชาย', 'เดิม', 'ชื่อ', 'เด็กชายเดิม ชื่อ', 'M', 'active')"
    )
    conn.commit()
    diff = {
        "new_students": [],
        "grade_room_changes": [],
        "identity_conflicts": [{
            "student_id": 302, "db_name": "เด็กชายเดิม ชื่อ", "file_name": "นายใหม่ ชื่อ",
            "prefix": "นาย", "first_name": "ใหม่", "last_name": "ชื่อ", "gender": "M",
        }],
    }
    res = apply_xlsx_diff(conn, diff, academic_year=2025, semester=1, actor="Admin")
    assert res.ok
    cnt = conn.execute("SELECT COUNT(*) FROM student_name_changes WHERE student_id = 302").fetchone()[0]
    assert cnt == 1


def test_trailing_space_sheet_names_supported(conn, tmp_path):
    import openpyxl
    from core.importers.build_db import import_roster
    from core.importers.roster_parser import parse_grade_workbook
    from core.importers.snapshot_extractor import extract_workbook_snapshot
    from core.importers.xlsx_validator import validate_xlsx_structure

    wb = openpyxl.Workbook()
    try:
        ws_m1 = wb.active
        ws_m1.title = "ม.1 "
        ws_m1.append(["ชั้นมัธยมศึกษาปีที่ 1/1 ภาคเรียนที่ 1 ปีการศึกษา 2569"])
        ws_m1.append(["ที่", "เลขประจำตัว", "ชื่อ - สกุล", "เลขประจำตัวประชาชน"])
        ws_m1.append([1, 5001, "เด็กชาย  สมชาย   ใจดี", "1100100105001"])

        for g in ("ม.2 ", "ม.3 ", "ม.4 ", "ม.5 ", "ม.6 "):
            wb.create_sheet(title=g)

        ws_out = wb.create_sheet(title="ย้ายออก ")
        ws_out.append(["ที่", "รหัส", "ชื่อ", "เลขปชช", "ห้อง", "ปลายทาง", "วันที่", "หมายเหตุ"])
        ws_out.append([1, 5002, "นายทดสอบ  ย้ายออก", "1100100105002", "1/1", "รร.อื่น", "01/06/2569", "ย้าย"])

        xlsx_path = str(tmp_path / "trailing_spaces.xlsx")
        wb.save(xlsx_path)

        val = validate_xlsx_structure(xlsx_path)
        assert val.ok, val.error
        assert "ม.1 " in val.data["sheets"]

        parsed = parse_grade_workbook(xlsx_path)
        assert len(parsed) == 1
        assert parsed[0]["student_id"] == 5001
        assert parsed[0]["full_name"] == "เด็กชาย สมชาย ใจดี"

        loaded = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
        try:
            snap, _warnings = extract_workbook_snapshot(loaded)
        finally:
            loaded.close()
        assert 5001 in snap["students_by_id"]
        assert snap["students_by_id"][5001]["full_name"] == "เด็กชาย สมชาย ใจดี"
        assert len(snap["transfers_out"]) == 1
        assert snap["transfers_out"][0]["student_id"] == 5002
        assert snap["students_by_id"][5002]["status"] == "transferred_out"

        imp = import_roster(xlsx_path, conn=conn)
        assert imp.ok, imp.error
        assert imp.data["students"] == 2
        assert imp.data["transfers_out"] == 1
        row = conn.execute("SELECT full_name FROM students WHERE student_id = 5001").fetchone()
        assert row["full_name"] == "เด็กชาย สมชาย ใจดี"
    finally:
        wb.close()


def test_split_name_collapses_internal_whitespace():
    from core.importers.roster_parser import split_name

    assert split_name("เด็กชาย  สมชาย   ใจดี") == ("เด็กชาย", "สมชาย", "ใจดี", "เด็กชาย สมชาย ใจดี", "M")
    assert split_name("น.ส.จารุวรรณ  อ่องยิ่ง") == ("น.ส.", "จารุวรรณ", "อ่องยิ่ง", "น.ส.จารุวรรณ อ่องยิ่ง", "F")
    assert split_name("เด้กหญิงอรริชา\t\tมานุช") == ("เด็กหญิง", "อรริชา", "มานุช", "เด็กหญิงอรริชา มานุช", "F")


