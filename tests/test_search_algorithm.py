import sqlite3
import pytest
from core.student.services.student_service import StudentService
from data.migrate import apply_migrations


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    apply_migrations(c)
    # Seed test records
    c.execute(
        "INSERT INTO students (student_id, national_id, full_name, first_name, last_name, status) "
        "VALUES (54321, '1234567890123', 'นายสมชาย เข็มกลัด', 'สมชาย', 'เข็มกลัด', 'active')"
    )
    c.execute(
        "INSERT INTO students (student_id, national_id, full_name, first_name, last_name, status) "
        "VALUES (94321, '9999999999999', 'นางสาวสมหญิง จริงใจ', 'สมหญิง', 'จริงใจ', 'active')"
    )
    c.execute(
        "INSERT INTO enrollments (id, student_id, academic_year, semester, grade_level, room) "
        "VALUES (1, 54321, 2024, 1, 'ม.1', 2)"
    )
    c.execute(
        "INSERT INTO enrollments (id, student_id, academic_year, semester, grade_level, room) "
        "VALUES (2, 94321, 2024, 1, 'ม.1', 3)"
    )
    c.commit()
    yield c
    c.close()


def test_national_id_excluded(conn):
    svc = StudentService(conn)
    res = svc.search("1234567890123")
    assert res.ok
    assert len(res.data) == 0  # national_id is strictly excluded from search


def test_id_suffix_match(conn):
    svc = StudentService(conn)
    res = svc.search("4321")
    assert res.ok
    assert len(res.data) == 2  # matches 54321 and 94321 suffix


def test_grade_room_queries(conn):
    svc = StudentService(conn)
    for q in ["ม.1/2", "ม1/2", "ม.1.2", "1/2"]:
        res = svc.search(q)
        assert res.ok, f"Failed for query {q}"
        assert len(res.data) == 1
        assert res.data[0]["student_id"] == 54321


def test_thai_middle_substring(conn):
    svc = StudentService(conn)
    res = svc.search("เข็ม")
    assert res.ok
    assert len(res.data) == 1
    assert res.data[0]["student_id"] == 54321


def test_short_query_fallback(conn):
    svc = StudentService(conn)
    res = svc.search("สม")
    assert res.ok
    assert len(res.data) == 2


def test_search_students_ignores_past_enrollment_and_escapes_quotes(conn):
    from data.repositories import student_repo

    conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (4001, 'เด็กชายสม\"ชาย ใจดี', 'active')"
    )
    conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) "
        "VALUES (4001, 2023, 1, 'ม.1', 1), (4001, 2024, 1, 'ม.2', 2)"
    )
    conn.commit()

    # Old grade/room must not match
    assert len(student_repo.search_students(conn, query="", grade_level="ม.1", room=1)) == 0
    assert student_repo.count_students(conn, query="", grade_level="ม.1", room=1) == 0

    # Latest grade/room and embedded quote FTS5 query must match without syntax error
    rows = student_repo.search_students(conn, query='สม"ชาย', grade_level="ม.2", room=2)
    assert len(rows) == 1
    assert rows[0]["student_id"] == 4001
    assert rows[0]["grade_level"] == "ม.2"


def test_search_and_count_match_counts(conn):
    from data.repositories import student_repo

    for q in ["", "4321", "สม", "เข็ม"]:
        rows = student_repo.search_students(conn, query=q, grade_level="ม.1")
        total = student_repo.count_students(conn, query=q, grade_level="ม.1")
        assert len(rows) == total

    svc = StudentService(conn)
    for q in ["", "4321", "สม", "เข็ม", "ม.1/2", "1/3"]:
        s_res = svc.search(q)
        c_res = svc.count(q)
        assert s_res.ok and c_res.ok
        assert len(s_res.data) == c_res.data


def test_book_search_short_query_fallback(conn):
    from data.repositories import book_repo
    book_repo.add_book(conn, title="AI and Machine Learning", author="John Doe", isbn="978-001")
    book_repo.add_book(conn, title="เคมีพื้นฐาน", author="สมศักดิ์", isbn="978-002")

    # Short query < 3 characters
    res_ai = book_repo.search_books(conn, query="AI")
    assert len(res_ai) == 1
    assert res_ai[0]["title"] == "AI and Machine Learning"

    res_chem = book_repo.search_books(conn, query="เค")
    assert len(res_chem) == 1
    assert res_chem[0]["title"] == "เคมีพื้นฐาน"


def test_double_space_full_name_and_multitoken_search(conn):
    from data.repositories import student_repo

    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (6001, 'นายทดสอบ  ใจดี', 'ทดสอบ', 'ใจดี', 'active')"
    )
    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (6002, 'เด็กชายก ขทดสอบ', 'ก', 'ขทดสอบ', 'active')"
    )
    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (6003, 'นางสาวเอ บี', 'เอ', 'บี', 'active')"
    )
    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (6004, 'เด็กชายสม\"เดช ใจ\"ดี', 'สม\"เดช', 'ใจ\"ดี', 'active')"
    )
    conn.commit()

    svc = StudentService(conn)
    # Single-space query and pasted double-space full_name both match double-space row
    for q in ["ทดสอบ ใจดี", "นายทดสอบ  ใจดี"]:
        res = svc.search(q)
        assert res.ok
        assert [r["student_id"] for r in res.data] == [6001]
        assert student_repo.count_students(conn, query=q) == 1

    # Mixed multi-token query with a <3-char token
    rows_mixed = student_repo.search_students(conn, query="ก ขทดสอบ")
    assert [r["student_id"] for r in rows_mixed] == [6002]
    assert student_repo.count_students(conn, query="ก ขทดสอบ") == 1

    # All-<3-char multi-token query
    rows_short = student_repo.search_students(conn, query="เอ บี")
    assert [r["student_id"] for r in rows_short] == [6003]
    assert student_repo.count_students(conn, query="เอ บี") == 1

    # Multi-token query containing quote characters does not trigger FTS5 syntax error
    rows_quote = student_repo.search_students(conn, query='สม"เดช ใจ"ดี')
    assert [r["student_id"] for r in rows_quote] == [6004]




