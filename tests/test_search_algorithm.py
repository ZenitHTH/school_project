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


def test_like_wildcards_and_fts5_operators_are_safe(conn):
    svc = StudentService(conn)

    # SQL LIKE wildcards must be escaped and must not match unrelated rows
    for wildcard in ["%", "_", "\\", "%%", "__"]:
        s_res = svc.search(wildcard)
        c_res = svc.count(wildcard)
        assert s_res.ok and c_res.ok, f"Failed for wildcard {wildcard!r}"
        assert s_res.data == [] and c_res.data == 0

    # FTS5 boolean/field/prefix operators and unclosed quotes must not throw syntax errors
    for op_q in ["AND", "OR", "NOT", "สมชาย OR NOT", "^test", "full_name:test", "***", '"สมชาย', "'", '"']:
        s_res = svc.search(op_q)
        c_res = svc.count(op_q)
        assert s_res.ok and c_res.ok, f"Failed for operator query {op_q!r}"
        assert len(s_res.data) == c_res.data


def test_like_literal_percent_and_underscore_match_only_literal_row(conn):
    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (6101, 'นายร้อย% จริง', 'ร้อย%', 'จริง', 'active'), "
        "       (6102, 'นางขีด_ กลาง', 'ขีด_', 'กลาง', 'active')"
    )
    conn.commit()
    svc = StudentService(conn)

    pct = svc.search("%")
    assert pct.ok and [r["student_id"] for r in pct.data] == [6101]
    assert svc.count("%").data == 1

    und = svc.search("_")
    assert und.ok and [r["student_id"] for r in und.data] == [6102]
    assert svc.count("_").data == 1


def test_pagination_pages_are_disjoint_and_complete(conn):
    extra = [
        (7001, "นายหนึ่ง ทดสอบ"),
        (7002, "นายสอง ทดสอบ"),
        (7003, "นายสาม ทดสอบ"),
        (7004, "นายสี่ ทดสอบ"),
        (7005, "นายห้า ทดสอบ"),
    ]
    conn.executemany(
        "INSERT INTO students (student_id, full_name, status) VALUES (?, ?, 'active')",
        extra,
    )
    conn.commit()

    svc = StudentService(conn)
    total = svc.count("ทดสอบ")
    assert total.ok and total.data == 5

    p1 = svc.search("ทดสอบ", limit=2, offset=0)
    p2 = svc.search("ทดสอบ", limit=2, offset=2)
    p3 = svc.search("ทดสอบ", limit=2, offset=4)
    assert p1.ok and p2.ok and p3.ok
    ids1 = [r["student_id"] for r in p1.data]
    ids2 = [r["student_id"] for r in p2.data]
    ids3 = [r["student_id"] for r in p3.data]
    assert [len(ids1), len(ids2), len(ids3)] == [2, 2, 1]
    assert set(ids1) | set(ids2) | set(ids3) == {7001, 7002, 7003, 7004, 7005}
    assert len(ids1 + ids2 + ids3) == len(set(ids1 + ids2 + ids3)) == 5


def test_student_without_enrollment_searchable_and_filtered(conn):
    conn.execute(
        "INSERT INTO students (student_id, full_name, first_name, last_name, status) "
        "VALUES (8001, 'เด็กชายไม่มีชั้น เรียน', 'ไม่มีชั้น', 'เรียน', 'active')"
    )
    conn.commit()
    svc = StudentService(conn)

    # Unfiltered search returns the student with null enrollment fields
    unfiltered = svc.search("ไม่มีชั้น")
    assert unfiltered.ok and len(unfiltered.data) == 1
    assert unfiltered.data[0]["student_id"] == 8001
    assert unfiltered.data[0]["grade_level"] is None
    assert svc.count("ไม่มีชั้น").data == 1

    # Grade/room filter excludes students without enrollment cleanly
    filtered = svc.search("ไม่มีชั้น", grade_level="ม.1")
    assert filtered.ok and filtered.data == []
    assert svc.count("ไม่มีชั้น", grade_level="ม.1").data == 0

    # Adapter layer sanitizes null enrollment fields for QML (no None values)
    from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter
    import json

    adapter = StudentAdminAdapter(conn)
    rows = json.loads(adapter.searchStudents("ไม่มีชั้น", 0))
    assert len(rows) == 1
    assert rows[0]["student_id"] == 8001
    assert rows[0]["grade_level"] == ""
    assert adapter.countStudents("ไม่มีชั้น") == 1


def test_prefix_name_and_grade_room_edge_formats(conn):
    svc = StudentService(conn)

    # Both concatenated ("นายสมชาย") and spaced ("นาย สมชาย") prefix+name match
    for q in ["นายสมชาย", "นาย สมชาย", "นางสาวสมหญิง", "นางสาว สมหญิง"]:
        res = svc.search(q)
        assert res.ok, f"Failed for {q!r}"
        assert len(res.data) == 1

    # Grade-only filter works; unsupported variants fail gracefully with 0 rows
    m1 = svc.search("ม.1")
    assert m1.ok and len(m1.data) == 2 and svc.count("ม.1").data == 2
    for unsupported in ["ม.1 2", "(ม.1/2)"]:
        res = svc.search(unsupported)
        assert res.ok and res.data == [] and svc.count(unsupported).data == 0


def test_prefix_digits_do_not_match_suffix_only_id_search(conn):
    svc = StudentService(conn)
    # 54321 and 94321 share suffix "4321", not prefix "543"
    res = svc.search("543")
    assert res.ok and res.data == []
    assert svc.count("543").data == 0





