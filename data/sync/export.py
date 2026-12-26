import datetime
import os
import sqlite3
import tempfile
from typing import Optional
from core.shared.result import Result
from core.shared.log_service import record_activity


def _validate_export_path(output_path: str) -> str:
    if not output_path or "\x00" in output_path:
        raise ValueError("Invalid snapshot output path")
    if os.path.islink(output_path) or os.path.isdir(output_path):
        raise ValueError("Snapshot output path cannot be a directory or symlink")
    abs_path = os.path.abspath(output_path)
    parent = os.path.dirname(abs_path)
    if not os.path.isdir(parent):
        raise FileNotFoundError(f"Destination directory does not exist: {parent}")
    return abs_path


def export_snapshot(
    conn: sqlite3.Connection,
    output_path: str,
    actor: Optional[str] = None,
) -> Result:
    """
    Atomically export student snapshot file (students, enrollments with seq_no, id changes)
    from Student Management to be shared via LINE chat.
    """
    out_conn = None
    tmp_path = ""
    try:
        abs_path = _validate_export_path(output_path)
        fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(abs_path), prefix=".tmp_snapshot_", suffix=".sqlite")
        os.close(fd)

        out_conn = sqlite3.connect(tmp_path)
        out_cur = out_conn.cursor()

        # Create destination tables
        out_cur.execute(
            """
            CREATE TABLE students (
                student_id   INTEGER PRIMARY KEY,
                national_id  TEXT,
                prefix       TEXT,
                first_name   TEXT,
                last_name    TEXT,
                full_name    TEXT NOT NULL,
                gender       TEXT,
                status       TEXT NOT NULL
            );
            """
        )
        out_cur.execute(
            """
            CREATE TABLE enrollments (
                id            INTEGER PRIMARY KEY,
                student_id    INTEGER NOT NULL,
                academic_year INTEGER,
                semester      INTEGER,
                grade_level   TEXT NOT NULL,
                room          INTEGER NOT NULL,
                track         TEXT,
                seq_no        INTEGER
            );
            """
        )
        out_cur.execute(
            """
            CREATE TABLE student_id_changes (
                id          INTEGER PRIMARY KEY,
                old_id      INTEGER NOT NULL,
                new_id      INTEGER NOT NULL,
                reason      TEXT,
                changed_at  TEXT NOT NULL
            );
            """
        )
        out_cur.execute(
            """
            CREATE TABLE snapshot_meta (
                exported_at TEXT NOT NULL,
                student_count INTEGER NOT NULL,
                enrollment_count INTEGER NOT NULL
            );
            """
        )

        # Copy students
        src_cur = conn.cursor()
        src_cur.execute(
            "SELECT student_id, national_id, prefix, first_name, last_name, full_name, gender, status FROM students"
        )
        students = src_cur.fetchall()
        out_cur.executemany(
            "INSERT INTO students VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [tuple(s) for s in students],
        )

        # Copy all enrollments (including historical terms and seq_no) ordered newest term first
        src_cur.execute(
            """
            SELECT id, student_id, academic_year, semester, grade_level, room, track, seq_no
            FROM enrollments
            ORDER BY academic_year DESC, semester DESC, id DESC
            """
        )
        enrollments = src_cur.fetchall()
        out_cur.executemany(
            "INSERT INTO enrollments VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [tuple(e) for e in enrollments],
        )

        # Copy id changes
        src_cur.execute("SELECT id, old_id, new_id, reason, changed_at FROM student_id_changes")
        id_changes = src_cur.fetchall()
        out_cur.executemany(
            "INSERT INTO student_id_changes VALUES (?, ?, ?, ?, ?)",
            [tuple(c) for c in id_changes],
        )

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        out_cur.execute(
            "INSERT INTO snapshot_meta VALUES (?, ?, ?)",
            (now_iso, len(students), len(enrollments)),
        )

        out_conn.commit()
        out_conn.close()
        out_conn = None
        os.replace(tmp_path, abs_path)
        tmp_path = ""

        with conn:
            record_activity(
                conn,
                action="sync.export",
                entity_type="system",
                entity_id=0,
                detail=f"Exported student snapshot with {len(students)} students to {os.path.basename(output_path)}",
                actor=actor,
            )

        return Result.success({
            "output_path": output_path,
            "student_count": len(students),
            "enrollment_count": len(enrollments),
            "exported_at": now_iso,
        })
    except Exception as e:
        return Result.fail(f"Snapshot export failed: {e}")
    finally:
        if out_conn:
            out_conn.close()
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
