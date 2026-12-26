import os
import sqlite3
import pytest
from data.db import get_connection
from data.migrate import apply_migrations
from data.repositories import (
    student_repo,
    enrollment_repo,
    book_repo,
    loan_repo,
    reservation_repo,
    fine_repo,
    log_repo,
)
from core.importers.xlsx_validator import validate_sqlite_file, check_live_data_exists


@pytest.fixture
def repo_db(tmp_path):
    db_file = str(tmp_path / "test_repo.sqlite")
    conn = get_connection(db_file, pin="123456")
    apply_migrations(conn)
    yield conn
    conn.close()


def test_student_and_enrollment_repositories(repo_db):
    # Insert students
    repo_db.execute(
        "INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, gender, status) "
        "VALUES (2001, '1100112233445', 'นาย', 'อนันต์', 'สุขใจ', 'นายอนันต์ สุขใจ', 'M', 'active')"
    )
    repo_db.commit()

    # Search
    results = student_repo.search_students(repo_db, "อนันต์")
    assert len(results) == 1
    assert results[0]["student_id"] == 2001

    # Enroll (CE academic_year)
    enr_id = enrollment_repo.enroll_next_period(
        repo_db, student_id=2001, academic_year=2024, semester=1, grade_level="ม.1", room=2
    )
    assert enr_id > 0

    cur_enr = enrollment_repo.get_current_enrollment(repo_db, 2001)
    assert cur_enr["room"] == 2

    # Change classroom mid-year
    enrollment_repo.change_classroom(repo_db, student_id=2001, new_room=4, reason="Rebalance")
    cur_enr2 = enrollment_repo.get_current_enrollment(repo_db, 2001)
    assert cur_enr2["room"] == 4

    # Status transition active -> on_leave
    student_repo.update_status(repo_db, student_id=2001, new_status="on_leave", reason="Family travel")
    s = student_repo.get_student(repo_db, 2001)
    assert s["status"] == "on_leave"

    # Status transition on_leave -> active
    student_repo.update_status(repo_db, student_id=2001, new_status="active", reason="Returned")
    s = student_repo.get_student(repo_db, 2001)
    assert s["status"] == "active"

    # Name update
    student_repo.update_name(repo_db, student_id=2001, prefix="นาย", first_name="อนันตชัย", last_name="สุขใจ", reason="Legal correction")
    s = student_repo.get_student(repo_db, 2001)
    assert s["full_name"] == "นายอนันตชัย สุขใจ"

    # Change student ID with cascade
    student_repo.change_student_id(repo_db, old_id=2001, new_id=3001, reason="Typo correction")
    s_new = student_repo.get_student(repo_db, 3001)
    assert s_new is not None
    s_old = student_repo.get_student(repo_db, 2001)
    assert s_old is None

    enr_cascaded = enrollment_repo.get_current_enrollment(repo_db, 3001)
    assert enr_cascaded["student_id"] == 3001

    # History
    history = student_repo.get_student_history(repo_db, 3001)
    assert len(history["room_changes"]) == 1
    assert len(history["leave_of_absence"]) == 1
    assert len(history["name_changes"]) == 1
    assert len(history["id_changes"]) == 1


def test_library_domain_repositories(repo_db):
    # Setup student
    repo_db.execute(
        "INSERT INTO students (student_id, full_name, gender, status) VALUES (5001, 'กมล ชัยชนะ', 'M', 'active')"
    )
    repo_db.commit()

    # Category and book
    cat_id = book_repo.add_category(repo_db, "วิทยาศาสตร์")
    book_id = book_repo.add_book(
        repo_db,
        title="ฟิสิกส์ ม.ปลาย เล่ม 1",
        isbn="9780123456789",
        author="ศ.ดร. สมปอง",
        category_id=cat_id,
    )
    assert book_id > 0

    # Add copies
    copy_ids = book_repo.add_copies(repo_db, book_id=book_id, barcodes=["SCI-001", "SCI-002"])
    assert len(copy_ids) == 2

    book_info = book_repo.get_book(repo_db, book_id)
    assert book_info["total_copies"] == 2

    # Check available copy
    avail = book_repo.get_available_copy(repo_db, book_id)
    assert avail["barcode"] == "SCI-001"

    # Create loan (UTC ISO timestamps)
    loan_id = loan_repo.create_loan(
        repo_db,
        copy_id=avail["copy_id"],
        student_id=5001,
        borrowed_at="2026-09-01T10:00:00+00:00",
        due_at="2026-09-15T10:00:00+00:00",
    )
    assert loan_id > 0
    assert loan_repo.get_active_loans_count(repo_db, 5001) == 1

    # Second copy mark damaged — verify status & status log
    c2 = book_repo.get_copy_by_barcode(repo_db, "SCI-002")
    book_repo.mark_copy(repo_db, copy_id=c2["copy_id"], new_status="damaged", reason="Cover torn")
    c2_after = book_repo.get_copy_by_barcode(repo_db, "SCI-002")
    assert c2_after["status"] == "damaged"
    status_log = repo_db.execute(
        "SELECT old_status, new_status, reason FROM book_copy_status_log WHERE copy_id = ?",
        (c2["copy_id"],),
    ).fetchone()
    assert tuple(status_log) == ("available", "damaged", "Cover torn")

    # Reservation for third student
    repo_db.execute(
        "INSERT INTO students (student_id, full_name, gender, status) VALUES (5002, 'สมหญิง จริงใจ', 'F', 'active')"
    )
    repo_db.commit()

    res_id = reservation_repo.create_reservation(
        repo_db, book_id=book_id, student_id=5002, reserved_at="2026-09-02T11:00:00+00:00"
    )
    assert res_id > 0
    assert reservation_repo.has_waiting_reservation(repo_db, book_id) is True

    # Return loan
    loan_repo.return_loan(repo_db, loan_id=loan_id, returned_at="2026-09-16T10:00:00+00:00")
    assert loan_repo.get_active_loans_count(repo_db, 5001) == 0

    # Assess fine for 1 day overdue
    fine_id = fine_repo.create_fine(repo_db, loan_id=loan_id, amount=10.0, reason="overdue")
    assert fine_repo.get_unpaid_fines_total(repo_db, 5001) == 10.0

    fine_repo.record_payment(repo_db, fine_id=fine_id, paid_at="2026-09-16T12:00:00+00:00")
    assert fine_repo.get_unpaid_fines_total(repo_db, 5001) == 0.0

    # Promote reservation
    promoted = reservation_repo.promote_next_reservation(repo_db, book_id=book_id)
    assert promoted == res_id

    # Activity log inspection — verify exact actions recorded
    logs = log_repo.get_activity_logs(repo_db, limit=20)
    actions = {r["action"] for r in logs}
    assert {
        "catalog.add_book",
        "catalog.add_copies",
        "loan.checkout",
        "catalog.mark_copy",
        "reservation.create",
        "loan.return",
        "fine.create",
        "fine.pay",
        "reservation.ready",
    }.issubset(actions)


def test_validator_and_live_data_check(repo_db):
    res_val = validate_sqlite_file("", conn=repo_db)
    assert res_val.ok is True

    has_live_initial, _ = check_live_data_exists(repo_db)
    assert has_live_initial is False

    from core.shared.log_service import record_activity
    record_activity(repo_db, action="test", entity_type="test", entity_id=1)
    repo_db.commit()

    has_live, reason = check_live_data_exists(repo_db)
    assert has_live is True
    assert "activity_log" in reason


def test_book_copy_breakdown_and_remove_excess_copies(repo_db):
    book_id = book_repo.add_book(repo_db, title="ชีววิทยา ม.ปลาย")
    book_repo.add_copies(repo_db, book_id=book_id, barcodes=["BIO-01", "BIO-02", "BIO-03", "BIO-04"])

    breakdown = book_repo.get_book_copy_breakdown(repo_db, book_id)
    assert breakdown["total_copies"] == 4
    assert breakdown["available_copies"] == 4
    assert breakdown["on_loan_copies"] == 0
    assert len(breakdown["copies"]) == 4

    removed = book_repo.remove_excess_copies(repo_db, book_id, 2)
    assert len(removed) == 2
    assert "BIO-04" in removed
    assert "BIO-03" in removed

    updated_book = book_repo.get_book(repo_db, book_id)
    assert updated_book["total_copies"] == 2

    # Attempting to remove more than available should raise ValueError
    with pytest.raises(ValueError):
        book_repo.remove_excess_copies(repo_db, book_id, 3)




def test_book_barcode_search(repo_db):
    cat_a = book_repo.add_category(repo_db, "หมวด A")
    cat_b = book_repo.add_category(repo_db, "หมวด B")
    book_a = book_repo.add_book(repo_db, title="ฟิสิกส์", author="จอห์น ดี้", category_id=cat_a)
    book_repo.add_copies(repo_db, book_a, barcodes=["SCI-100", "SCI-101"])
    book_b = book_repo.add_book(repo_db, title="เคมีย์", category_id=cat_b)
    book_repo.add_copies(repo_db, book_b, barcodes=["SCI-102"])
    repo_db.commit()

    # exact barcode
    rows = book_repo.search_books(repo_db, "SCI-100")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    # normalization: lowercase + dash-insensitive
    rows = book_repo.search_books(repo_db, "sci100")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    # barcode + category filter compose (book_a is in cat A; filter cat B -> empty)
    rows = book_repo.search_books(repo_db, "SCI-100", category_id=cat_b)
    assert len(rows) == 0

    # FTS branch regression: normal title search still works
    rows = book_repo.search_books(repo_db, "ฟิสิกส์")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    # row multiplicity: title match on a book with 2 copies appears exactly once
    rows = book_repo.search_books(repo_db, "ฟิสิกส")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a


def test_book_isbn_dashless_search(repo_db):
    book_a = book_repo.add_book(repo_db, title="ฟิสกส", isbn="978-616-01-0001-1")
    book_repo.add_copies(repo_db, book_a, barcodes=["PHYS-01"])
    book_b = book_repo.add_book(repo_db, title="คณิศาสตร", isbn="978-0-13-468599-1")
    book_repo.add_copies(repo_db, book_b, barcodes=["MATH-01"])
    repo_db.commit()

    # dash-less ISBN (scanned / pasted raw digits) finds the book
    rows = book_repo.search_books(repo_db, "9786160100011")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    # dashed ISBN still works (FTS regression)
    rows = book_repo.search_books(repo_db, "978-616-01-0001-1")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    # dash-less prefix
    rows = book_repo.search_books(repo_db, "9780134685991")
    assert len(rows) == 1 and rows[0]["book_id"] == book_b

    # dashed prefix still works
    rows = book_repo.search_books(repo_db, "978-0")
    assert len(rows) == 1 and rows[0]["book_id"] == book_b


def test_search_books_dashless_isbn_when_book_copies_empty(repo_db):
    cat_a = book_repo.add_category(repo_db, "หมวด A")
    cat_b = book_repo.add_category(repo_db, "หมวด B")
    book_a = book_repo.add_book(repo_db, title="Alpha", isbn="978-0-11-000001-1", category_id=cat_a)
    repo_db.commit()

    rows = book_repo.search_books(repo_db, "9780110000011")
    assert len(rows) == 1 and rows[0]["book_id"] == book_a

    assert len(book_repo.search_books(repo_db, "9780110000011", category_id=cat_a)) == 1
    assert book_repo.search_books(repo_db, "9780110000011", category_id=cat_b) == []


def test_search_books_barcode_isbn_precedence_with_category(repo_db):
    cat_a = book_repo.add_category(repo_db, "หมวด A")
    cat_b = book_repo.add_category(repo_db, "หมวด B")
    book_a = book_repo.add_book(repo_db, title="Alpha", isbn="978-0-11-000001-1", category_id=cat_a)
    book_repo.add_copies(repo_db, book_a, barcodes=["BAR-100"])
    book_b = book_repo.add_book(repo_db, title="Beta", isbn="978-0-22-000002-2", category_id=cat_b)
    book_repo.add_copies(repo_db, book_b, barcodes=["BAR-200"])
    repo_db.commit()

    assert book_repo.search_books(repo_db, "9780220000022", category_id=cat_a) == []
    assert book_repo.search_books(repo_db, "BAR-200", category_id=cat_a) == []


def test_rewind_sequence_rejects_unwhitelisted_table(repo_db):
    with pytest.raises(ValueError, match="Unsupported sequence target"):
        book_repo._rewind_sequence(repo_db, "students; DROP TABLE books;--", "student_id")
    with pytest.raises(ValueError, match="Unsupported sequence target"):
        book_repo._rewind_sequence(repo_db, "books", "copy_id")


def test_student_repo_selects_latest_enrollment_by_term_not_insert_id(repo_db):
    repo_db.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (6001, 'นายทดสอบ ลำดับ', 'active')"
    )
    # Insert newer term FIRST (id=1), then older term SECOND (id=2)
    repo_db.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES "
        "(6001, 2026, 2, 'ม.2', 3), "
        "(6001, 2025, 1, 'ม.1', 1)"
    )
    repo_db.commit()

    stu = student_repo.get_student(repo_db, 6001)
    assert stu["academic_year"] == 2026
    assert stu["semester"] == 2
    assert stu["grade_level"] == "ม.2"
    assert stu["room"] == 3

    found = student_repo.search_students(repo_db, query="", grade_level="ม.2", room=3)
    assert [r["student_id"] for r in found] == [6001]
    assert student_repo.search_students(repo_db, query="", grade_level="ม.1", room=1) == []


@pytest.mark.xfail(strict=True, reason="Prod bug: book_repo.update_book skips _validate_new_isbn uniqueness check")
def test_update_book_rejects_duplicate_active_isbn(repo_db):
    book_repo.add_book(repo_db, title="Book A", isbn="978-0-11-000001-1")
    b2 = book_repo.add_book(repo_db, title="Book B", isbn="978-0-22-000002-2")
    with pytest.raises(ValueError, match="ISBN"):
        book_repo.update_book(repo_db, b2, title="Book B", isbn="9780110000011")


@pytest.mark.xfail(strict=True, reason="Prod bug: book_repo.get_copy_by_barcode ISBN fallback omits b.active = 1")
def test_get_copy_by_barcode_isbn_fallback_excludes_retired_book(repo_db):
    bid = book_repo.add_book(repo_db, title="Retired Book", isbn="978-0-33-000003-3")
    cids = book_repo.add_copies(repo_db, bid, ["RET-01"])
    repo_db.execute("INSERT INTO students (student_id, full_name, status) VALUES (7001, 'ส', 'active')")
    repo_db.commit()
    loan_id = loan_repo.create_loan(repo_db, cids[0], 7001, "2026-01-01T00:00:00+00:00", "2026-01-15T00:00:00+00:00")
    loan_repo.return_loan(repo_db, loan_id, "2026-01-02T00:00:00+00:00")
    book_repo.retire_book(repo_db, bid)
    assert book_repo.get_copy_by_barcode(repo_db, "9780330000033") is None


@pytest.mark.xfail(strict=True, reason="Prod bug: student_repo.change_student_id logs phantom audit row for missing old_id")
def test_change_student_id_rejects_nonexistent_old_id(repo_db):
    with pytest.raises(ValueError):
        student_repo.change_student_id(repo_db, old_id=999999, new_id=888888, reason="ghost")
    assert repo_db.execute("SELECT COUNT(*) FROM student_id_changes").fetchone()[0] == 0

