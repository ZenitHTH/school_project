"""
tests/test_sync_edge_cases.py
Covers: diff.py and apply.py edge cases — corrupt snapshot, multi-enrollment diff,
connection leak regression (BLOCKER 1), missing file.
"""
import sqlite3
import pytest

from data.db import get_connection
from data.migrate import apply_migrations
from data.sync.diff import diff_snapshot_data, load_snapshot_data
from data.sync.apply import apply_sync
from data.sync.export import export_snapshot
from data.repositories import enrollment_repo


@pytest.fixture
def two_db_env(tmp_path):
    s_conn = get_connection(str(tmp_path / "student.sqlite"), pin="111111")
    l_conn = get_connection(str(tmp_path / "library.sqlite"), pin="222222")
    apply_migrations(s_conn)
    apply_migrations(l_conn)
    yield {"s": s_conn, "l": l_conn, "tmp": tmp_path}
    s_conn.close()
    l_conn.close()


def test_diff_detects_room_change_after_classroom_transfer(two_db_env):
    """Single enrollment updated in place via change_classroom is detected as room change."""
    s_conn = two_db_env["s"]
    l_conn = two_db_env["l"]
    tmp = two_db_env["tmp"]
    snap_path = str(tmp / "snap.sqlite")

    s_conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (501, 'ทดสอบ ห้อง', 'active')"
    )
    s_conn.commit()
    enrollment_repo.enroll_next_period(s_conn, 501, 2024, 1, "ม.1", 1)
    enrollment_repo.change_classroom(s_conn, 501, new_room=3, reason="Rebalance")

    l_conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (501, 'ทดสอบ ห้อง', 'active')"
    )
    l_conn.commit()
    enrollment_repo.enroll_next_period(l_conn, 501, 2024, 1, "ม.1", 1)

    res_export = export_snapshot(s_conn, snap_path)
    assert res_export.ok is True

    res_diff = diff_snapshot_data(load_snapshot_data(snap_path), l_conn)
    assert res_diff.ok is True

    changed = res_diff.data["changed"]
    assert len(changed) == 1
    assert changed[0]["student_id"] == 501
    assert changed[0]["changes"]["room"] == {"old": 1, "new": 3}


@pytest.mark.xfail(strict=True, reason="Prod bug: data/sync/diff.py orders latest enrollment by max(id) instead of (academic_year DESC, semester DESC, id DESC)")
def test_diff_selects_latest_enrollment_by_term_not_insert_id(two_db_env):
    s_conn = two_db_env["s"]
    l_conn = two_db_env["l"]
    snap_path = str(two_db_env["tmp"] / "term_order_snap.sqlite")

    s_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (502, 'ทดสอบ เทอม', 'active')")
    s_conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES (502, 2026, 2, 'ม.2', 3)"
    )
    s_conn.commit()
    assert export_snapshot(s_conn, snap_path).ok is True

    # Local DB has newer term inserted FIRST (id=1), older backfilled term inserted SECOND (id=2)
    l_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (502, 'ทดสอบ เทอม', 'active')")
    l_conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES "
        "(502, 2026, 2, 'ม.2', 3), "
        "(502, 2025, 1, 'ม.1', 1)"
    )
    l_conn.commit()

    res_diff = diff_snapshot_data(load_snapshot_data(snap_path), l_conn)
    assert res_diff.ok is True
    assert res_diff.data["changed"] == []


def test_diff_corrupt_snapshot_returns_fail(tmp_path):
    """Wrong-schema sqlite raises ValueError in load_snapshot_data without leaking."""
    corrupt = str(tmp_path / "corrupt.sqlite")
    c = sqlite3.connect(corrupt)
    c.execute("CREATE TABLE wrong (id INTEGER)")
    c.commit()
    c.close()

    with pytest.raises(ValueError, match="missing required table"):
        load_snapshot_data(corrupt)


def test_apply_sync_corrupt_snapshot_returns_fail(tmp_path):
    """apply_sync with wrong-schema sqlite -> Result.fail with missing-table reason."""
    corrupt = str(tmp_path / "corrupt2.sqlite")
    c = sqlite3.connect(corrupt)
    c.execute("CREATE TABLE junk (x TEXT)")
    c.commit()
    c.close()

    l_conn = get_connection(str(tmp_path / "lib2.sqlite"), pin="444444")
    try:
        apply_migrations(l_conn)
        res = apply_sync(corrupt, l_conn)
        assert res.ok is False
        assert "missing required table" in res.error.lower()
    finally:
        l_conn.close()


def test_diff_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        load_snapshot_data(str(tmp_path / "ghost.sqlite"))


def test_apply_sync_missing_file_returns_fail(tmp_path):
    l_conn = get_connection(str(tmp_path / "lib4.sqlite"), pin="666666")
    try:
        apply_migrations(l_conn)
        res = apply_sync(str(tmp_path / "phantom.sqlite"), l_conn)
        assert res.ok is False
        assert "not found" in res.error.lower()
    finally:
        l_conn.close()


def test_apply_sync_empty_student_snapshot_clears_enrollments(two_db_env):
    """Snapshot with 0 students wipes all enrollments from mirror."""
    s_conn = two_db_env["s"]
    l_conn = two_db_env["l"]
    tmp = two_db_env["tmp"]
    snap_path = str(tmp / "empty_snap.sqlite")

    l_conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES (9001, 'เก่า ระบบ', 'active')"
    )
    l_conn.commit()
    enrollment_repo.enroll_next_period(l_conn, 9001, 2024, 1, "ม.3", 2)

    # s_conn is empty -> export has 0 students
    res_export = export_snapshot(s_conn, snap_path)
    assert res_export.ok is True
    assert res_export.data["student_count"] == 0

    res_apply = apply_sync(snap_path, l_conn)
    assert res_apply.ok is True

    cur = l_conn.cursor()
    cur.execute("SELECT count(*) FROM enrollments")
    assert cur.fetchone()[0] == 0


@pytest.mark.xfail(strict=True, reason="Prod bug: export_snapshot drops seq_no & historical enrollments, and apply_sync wipes local enrollments")
def test_apply_sync_preserves_historical_enrollments_and_seq_no(two_db_env):
    s_conn = two_db_env["s"]
    l_conn = two_db_env["l"]
    snap_path = str(two_db_env["tmp"] / "history_snap.sqlite")

    s_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (9101, 'นักเรียน ทดสอบ', 'active')")
    s_conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room, seq_no) VALUES "
        "(9101, 2024, 1, 'ม.1', 1, 7), "
        "(9101, 2025, 1, 'ม.2', 2, 12)"
    )
    s_conn.commit()
    assert export_snapshot(s_conn, snap_path).ok is True

    assert apply_sync(snap_path, l_conn).ok is True
    rows = l_conn.execute(
        "SELECT academic_year, seq_no FROM enrollments WHERE student_id = 9101 ORDER BY academic_year"
    ).fetchall()
    assert [(r["academic_year"], r["seq_no"]) for r in rows] == [(2024, 7), (2025, 12)]


def test_apply_sync_chained_id_renumber_preserves_loans(tmp_path):
    from data.repositories import book_repo, loan_repo

    # Setup student DB with chained ID change: 1001 -> 8001 -> 9001
    st_conn = get_connection(str(tmp_path / "st.sqlite"), pin="123456")
    try:
        apply_migrations(st_conn)
        st_conn.execute(
            "INSERT INTO students (student_id, full_name, status) VALUES (9001, 'นายสายฟ้า ไวมาก', 'active')"
        )
        st_conn.execute(
            "INSERT INTO student_id_changes (old_id, new_id, reason, changed_at) VALUES "
            "(1001, 8001, 'step1', '2026-10-01T00:00:00+00:00'), "
            "(8001, 9001, 'step2', '2026-10-02T00:00:00+00:00')"
        )
        st_conn.commit()
        snap_path = str(tmp_path / "chained_snap.sqlite")
        export_snapshot(st_conn, snap_path)
    finally:
        st_conn.close()

    # Setup library DB where student 1001 currently holds an active loan
    lib_conn = get_connection(str(tmp_path / "lib.sqlite"), pin="123456")
    try:
        apply_migrations(lib_conn)
        lib_conn.execute(
            "INSERT INTO students (student_id, full_name, status) VALUES (1001, 'นายสายฟ้า ไวมาก', 'active')"
        )
        b_id = book_repo.add_book(lib_conn, title="ฟิสิกส์อะตอม")
        c_ids = book_repo.add_copies(lib_conn, b_id, ["SMTE-00001-01"])
        loan_id = loan_repo.create_loan(
            lib_conn, copy_id=c_ids[0], student_id=1001,
            borrowed_at="2026-10-01T00:00:00+00:00", due_at="2026-10-15T00:00:00+00:00"
        )

        res = apply_sync(snap_path, lib_conn)
        assert res.ok
        loan_row = lib_conn.execute("SELECT student_id FROM loans WHERE loan_id = ?", (loan_id,)).fetchone()
        assert loan_row["student_id"] == 9001
    finally:
        lib_conn.close()


def test_export_snapshot_closes_connection_on_error(two_db_env, monkeypatch):
    import os
    s_conn = two_db_env["s"]
    tmp = two_db_env["tmp"]
    out_file = str(tmp / "failing_snapshot.sqlite")

    real_connect = sqlite3.connect
    was_closed = []

    class MockConn:
        def __init__(self, real):
            self.real = real

        def cursor(self):
            cur = self.real.cursor()
            class MockCursor:
                def __init__(self, c):
                    self.c = c
                def execute(self, *a, **k):
                    return self.c.execute(*a, **k)
                def executemany(self, *a, **k):
                    raise sqlite3.OperationalError("Simulated mid-export fail")
                def fetchall(self):
                    return self.c.fetchall()
            return MockCursor(cur)

        def close(self):
            was_closed.append(True)
            return self.real.close()

        def __getattr__(self, name):
            return getattr(self.real, name)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: MockConn(real_connect(*a, **k)))

    res = export_snapshot(s_conn, out_file)
    assert res.ok is False
    assert "Simulated mid-export fail" in res.error
    assert len(was_closed) > 0, "out_conn.close() must be called in finally block"




