import os
import sqlite3
import pytest
from data.db import SQLCIPHER_AVAILABLE, get_connection, record_failed_attempt, reset_lockout
from data.migrate import apply_migrations, get_current_version
from core.shared.log_service import record_activity


@pytest.fixture
def temp_db(tmp_path):
    db_file = str(tmp_path / "test_school.sqlite")
    yield db_file
    for ext in ["", ".salt", ".lockout", ".pin_hash"]:
        f = db_file + ext
        if os.path.exists(f):
            try:
                os.remove(f)
            except OSError:
                pass


def test_migrations_full_lifecycle(temp_db):
    conn = get_connection(temp_db, pin="123456")
    try:
        assert get_current_version(conn) == 0

        applied = apply_migrations(conn)
        assert applied == 11
        assert get_current_version(conn) == 11

        # Verify tables
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {row[0] for row in cur.fetchall()}

        expected_tables = {
            "students", "enrollments", "room_changes", "transfers_out",
            "transfers_in", "leave_of_absence", "retentions",
            "books", "book_copies", "loans", "reservations", "fines",
            "student_id_changes", "student_name_changes", "books_fts", "students_fts",
            "categories", "book_copy_status_log", "activity_log", "sync_state"
        }
        for t in expected_tables:
            assert t in tables, f"Missing table: {t}"

        # Verify view
        cur.execute("SELECT name FROM sqlite_master WHERE type='view';")
        views = {row[0] for row in cur.fetchall()}
        assert "v_class_statistics" in views

        # Test student insert and FTS trigger
        cur.execute(
            "INSERT INTO students (student_id, national_id, full_name, gender, status) VALUES (?, ?, ?, ?, ?)",
            (1001, "1234567890123", "สมชาย เข็มกลัด", "M", "active")
        )
        conn.commit()

        cur.execute("SELECT * FROM students_fts WHERE students_fts MATCH 'สมชาย'")
        fts_row = cur.fetchone()
        assert fts_row is not None
        assert fts_row[0] == "สมชาย เข็มกลัด"

        # Test ON UPDATE CASCADE (CE academic_year)
        cur.execute(
            "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES (?, ?, ?, ?, ?)",
            (1001, 2024, 1, "ม.1", 1)
        )
        conn.commit()

        cur.execute("UPDATE students SET student_id = 9999 WHERE student_id = 1001")
        conn.commit()

        cur.execute("SELECT student_id FROM enrollments WHERE id = 1")
        updated_enr = cur.fetchone()
        assert updated_enr[0] == 9999, "Cascade update failed!"

        # Test activity_log
        record_activity(conn, action="student.update_id", entity_type="student", entity_id=9999, detail="1001 -> 9999")
        conn.commit()

        cur.execute("SELECT action, entity_id, detail FROM activity_log WHERE entity_id = '9999'")
        log_row = cur.fetchone()
        assert log_row is not None
        assert log_row[0] == "student.update_id"
    finally:
        conn.close()


def test_pin_verification_and_lockout(temp_db):
    # Setup initial db with PIN 654321
    conn = get_connection(temp_db, pin="654321")
    conn.close()

    # Successful reconnect
    conn2 = get_connection(temp_db, pin="654321")
    conn2.close()

    # Wrong PIN fails (3 attempts trigger lockout)
    for _ in range(3):
        with pytest.raises(sqlite3.DatabaseError):
            get_connection(temp_db, pin="000000")

    # 4th time hits lockout even with valid PIN
    with pytest.raises(PermissionError):
        get_connection(temp_db, pin="654321")

    # Explicit reset clears lockout so valid PIN works again
    reset_lockout(temp_db)
    conn3 = get_connection(temp_db, pin="654321")
    conn3.close()

    # Direct record_failed_attempt 3x also triggers lockout
    for _ in range(3):
        record_failed_attempt(temp_db)
    with pytest.raises(PermissionError):
        get_connection(temp_db, pin="654321")


@pytest.mark.skipif(SQLCIPHER_AVAILABLE, reason="Stdlib sqlite3 .pin_hash fallback only")
@pytest.mark.xfail(strict=True, reason="Prod bug: data/db.py:127 silently re-mints .pin_hash on existing DB if sidecar deleted")
def test_stdlib_fallback_rejects_deleted_pin_hash_sidecar(temp_db):
    conn = get_connection(temp_db, pin="654321")
    conn.execute("CREATE TABLE sentinel (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()

    pin_hash = f"{temp_db}.pin_hash"
    assert os.path.exists(pin_hash)
    os.remove(pin_hash)

    with pytest.raises(sqlite3.DatabaseError):
        get_connection(temp_db, pin="000000")


def test_active_class_stats_view_excludes_inactive_students(temp_db):
    conn = get_connection(temp_db, pin="123456")
    try:
        apply_migrations(conn)
        conn.execute(
            "INSERT INTO students (student_id, full_name, gender, status) VALUES "
            "(1, 'ก Active', 'M', 'active'), "
            "(2, 'ข Left', 'F', 'transferred_out'), "
            "(3, 'ค Leave', 'M', 'on_leave')"
        )
        conn.execute(
            "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room, track) VALUES "
            "(1, 2026, 1, 'ม.1', 1, 'วิทย์'), "
            "(2, 2026, 1, 'ม.1', 1, 'วิทย์'), "
            "(3, 2026, 1, 'ม.1', 1, 'วิทย์')"
        )
        conn.commit()
        rows = conn.execute("SELECT male_count, female_count, total FROM v_class_statistics").fetchall()
        assert len(rows) == 1
        assert tuple(rows[0]) == (1, 0, 1)
    finally:
        conn.close()
