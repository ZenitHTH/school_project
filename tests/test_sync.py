import os
import pytest
from data.db import get_connection
from data.migrate import apply_migrations
from data.repositories import student_repo, enrollment_repo, book_repo, loan_repo
from data.sync.export import export_snapshot
from data.sync.diff import diff_snapshot_data, load_snapshot_data
from data.sync.apply import apply_sync


@pytest.fixture
def sync_env(tmp_path):
    student_db_path = str(tmp_path / "student.sqlite")
    library_db_path = str(tmp_path / "library.sqlite")
    snapshot_path = str(tmp_path / "snapshot.sqlite")

    s_conn = get_connection(student_db_path, pin="111111")
    l_conn = get_connection(library_db_path, pin="222222")

    apply_migrations(s_conn)
    apply_migrations(l_conn)

    yield {
        "s_conn": s_conn,
        "l_conn": l_conn,
        "snapshot_path": snapshot_path,
    }
    s_conn.close()
    l_conn.close()


def test_sync_lifecycle_with_id_renumbering_and_loans(sync_env):
    s_conn = sync_env["s_conn"]
    l_conn = sync_env["l_conn"]
    snap_path = sync_env["snapshot_path"]

    # 1. Populate initial student in both databases
    s_conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES "
        "(1001, 'สมชาย สบายดี', 'active'), "
        "(1002, 'สมหญิง จริงใจ', 'active')"
    )
    s_conn.commit()

    l_conn.execute(
        "INSERT INTO students (student_id, full_name, status) VALUES "
        "(1001, 'สมชาย สบายดี', 'active'), "
        "(1002, 'สมหญิง จริงใจ', 'active')"
    )
    l_conn.commit()

    # 2. In library.sqlite, student 1001 takes out a loan on a book
    book_id = book_repo.add_book(l_conn, title="คู่มือวิทยาศาสตร์")
    copy_ids = book_repo.add_copies(l_conn, book_id, barcodes=["SCI-99"])
    loan_id = loan_repo.create_loan(
        l_conn, copy_id=copy_ids[0], student_id=1001,
        borrowed_at="2026-09-01T08:00:00+00:00", due_at="2026-09-15T08:00:00+00:00"
    )

    # 3. In student.sqlite:
    # - Student 1002 transfers out
    student_repo.update_status(s_conn, 1002, "transferred_out", reason="Relocated")
    # - Student 1001 has their ID renumbered 1001 -> 1999
    student_repo.change_student_id(s_conn, old_id=1001, new_id=1999, reason="Registration fix")
    # - Add a brand new student 1003
    s_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (1003, 'มานะ อดทน', 'active')")
    s_conn.commit()

    # 4. Export snapshot from student.sqlite
    res_export = export_snapshot(s_conn, snap_path)
    assert res_export.ok is True
    assert res_export.data["student_count"] == 3

    # 5. Compute diff on library.sqlite using production load_snapshot_data + diff_snapshot_data
    snap_data = load_snapshot_data(snap_path)
    res_diff = diff_snapshot_data(snap_data, l_conn)
    assert res_diff.ok is True
    summary = res_diff.data["summary"]

    assert summary["new_count"] == 1  # 1003
    assert summary["changed_count"] == 1  # 1002 (transferred_out)
    assert summary["status_changes_count"] == 1
    assert summary["id_renumbered_count"] == 1  # 1001 -> 1999

    # 6. Apply sync to library.sqlite
    res_apply = apply_sync(snap_path, l_conn)
    assert res_apply.ok is True

    # 7. Verify local mirror in library.sqlite:
    cur = l_conn.cursor()
    cur.execute("SELECT status FROM students WHERE student_id = 1002")
    assert cur.fetchone()["status"] == "transferred_out"

    cur.execute("SELECT full_name FROM students WHERE student_id = 1003")
    assert cur.fetchone()["full_name"] == "มานะ อดทน"

    cur.execute("SELECT full_name FROM students WHERE student_id = 1999")
    assert cur.fetchone()["full_name"] == "สมชาย สบายดี"

    # Crucial check: verify loan for student 1001 was re-linked to 1999!
    loan_record = loan_repo.get_loan(l_conn, loan_id)
    assert loan_record["student_id"] == 1999

    # Verify sync_state and sync.import activity_log entry
    cur.execute("SELECT value FROM sync_state WHERE key = 'last_synced_at'")
    last_sync_val = cur.fetchone()["value"]
    assert last_sync_val and "T" in last_sync_val
    sync_log = cur.execute("SELECT action FROM activity_log WHERE action = 'sync.import'").fetchone()
    assert sync_log is not None


def test_apply_sync_opens_snapshot_once(sync_env, monkeypatch):
    import sqlite3
    from urllib.parse import unquote
    s_conn = sync_env["s_conn"]
    l_conn = sync_env["l_conn"]
    snap_path = sync_env["snapshot_path"]

    s_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (2001, 'ทดสอบ ซิงค์', 'active')")
    s_conn.commit()
    assert export_snapshot(s_conn, snap_path).ok is True

    connect_calls = []
    real_connect = sqlite3.connect

    def spy_connect(target, *args, **kwargs):
        decoded = unquote(str(target))
        if decoded == snap_path or decoded.startswith(f"file:{os.path.abspath(snap_path)}"):
            connect_calls.append(str(target))
        return real_connect(target, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", spy_connect)
    res = apply_sync(snap_path, l_conn)
    assert res.ok is True
    assert len(connect_calls) == 1


def test_export_snapshot_selects_latest_enrollment_by_term_order(sync_env):
    s_conn = sync_env["s_conn"]
    snap_path = sync_env["snapshot_path"]
    s_conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (3001, 'นายลำดับ เทอม', 'active')")
    s_conn.execute(
        "INSERT INTO enrollments (student_id, academic_year, semester, grade_level, room) VALUES "
        "(3001, 2026, 2, 'ม.3', 4), "
        "(3001, 2026, 1, 'ม.3', 1)"
    )
    s_conn.commit()

    res = export_snapshot(s_conn, snap_path)
    assert res.ok is True
    import sqlite3
    snap = sqlite3.connect(snap_path)
    snap.row_factory = sqlite3.Row
    row = snap.execute("SELECT academic_year, semester, room FROM enrollments WHERE student_id = 3001").fetchone()
    snap.close()
    assert (row["academic_year"], row["semester"], row["room"]) == (2026, 2, 4)


@pytest.mark.xfail(strict=True, reason="Prod bug: data/sync/export.py:123 calls record_activity without committing source conn")
def test_export_snapshot_commits_sync_export_activity_log(tmp_path):
    db_path = str(tmp_path / "student_src.sqlite")
    snap_path = str(tmp_path / "snap_commit.sqlite")
    s_conn = get_connection(db_path, pin="111111")
    apply_migrations(s_conn)
    res = export_snapshot(s_conn, snap_path, actor="Admin")
    assert res.ok is True
    # Close without caller manually calling s_conn.commit()
    s_conn.close()

    verify_conn = get_connection(db_path, pin="111111")
    try:
        row = verify_conn.execute("SELECT action FROM activity_log WHERE action = 'sync.export'").fetchone()
        assert row is not None
    finally:
        verify_conn.close()

