"""Physical book copy CRUD, barcode lookup, status transitions, and sequence helpers."""

import datetime
import sqlite3
from typing import Any, Dict, List, Optional

from core.shared.log_service import record_activity

_ALLOWED_SEQUENCE_TARGETS = {"books": "book_id", "book_copies": "copy_id"}


def _rewind_sequence(conn: sqlite3.Connection, table_name: str, pk_col: str) -> None:
    """Rewind sqlite_sequence for table if seq exceeds current maximum PK."""
    if _ALLOWED_SEQUENCE_TARGETS.get(table_name) != pk_col:
        raise ValueError(f"Unsupported sequence target: {table_name}.{pk_col}")
    sql = f"""
        UPDATE sqlite_sequence
        SET seq = (SELECT COALESCE(MAX({pk_col}), 0) FROM {table_name})
        WHERE name = ?
          AND seq > (SELECT COALESCE(MAX({pk_col}), 0) FROM {table_name})
    """
    conn.execute(sql, (table_name,))


def _rewind_catalog_sequences(conn: sqlite3.Connection) -> None:
    """Rewind sqlite_sequence for books and book_copies."""
    _rewind_sequence(conn, "books", "book_id")
    _rewind_sequence(conn, "book_copies", "copy_id")


def add_copies_in_tx(
    conn: sqlite3.Connection,
    book_id: int,
    barcodes: List[str],
    actor: Optional[str] = None,
) -> List[int]:
    """Add new copies with unique barcodes inside the caller's active transaction."""
    inserted_ids = []
    cur = conn.cursor()
    for b in barcodes:
        cur.execute(
            "INSERT INTO book_copies (book_id, barcode, status) VALUES (?, ?, 'available')",
            (book_id, b.strip()),
        )
        inserted_ids.append(cur.lastrowid)

    cur.execute(
        "UPDATE books SET total_copies = (SELECT count(*) FROM book_copies WHERE book_id = ?) WHERE book_id = ?",
        (book_id, book_id),
    )

    record_activity(
        conn,
        action="catalog.add_copies",
        entity_type="book",
        entity_id=book_id,
        detail=f"Added {len(barcodes)} cop(ies)",
        actor=actor,
    )
    return inserted_ids


def add_copies(
    conn: sqlite3.Connection,
    book_id: int,
    barcodes: List[str],
    actor: Optional[str] = None,
) -> List[int]:
    """Add new copies with unique barcodes for a book."""
    with conn:
        return add_copies_in_tx(conn, book_id, barcodes, actor=actor)


def _extract_copy_item(row: Any) -> Dict[str, Any]:
    """Map a query row (sqlite3.Row, dict, or tuple) to a copy breakdown dict."""
    if hasattr(row, "keys"):
        copy_id = row["copy_id"]
        barcode = row["barcode"]
        status = row["status"]
        loan_count = row["loan_count"]
    else:
        copy_id, barcode, status, loan_count = row[0], row[1], row[2], row[3]

    return {
        "copy_id": copy_id,
        "barcode": barcode,
        "status": status,
        "loan_count": loan_count,
        "can_remove": (status == "available" and loan_count == 0),
    }


def get_book_copy_breakdown(conn: sqlite3.Connection, book_id: int) -> Dict[str, Any]:
    """Return count breakdown and copy details for a book."""
    sql = """
        SELECT c.copy_id, c.barcode, c.status,
               (SELECT count(*) FROM loans l WHERE l.copy_id = c.copy_id) AS loan_count
        FROM book_copies c
        WHERE c.book_id = ?
        ORDER BY c.copy_id ASC
    """
    rows = conn.execute(sql, (book_id,)).fetchall()
    copies = [_extract_copy_item(r) for r in rows]
    available = sum(1 for c in copies if c["status"] == "available")
    on_loan = sum(1 for c in copies if c["status"] == "on_loan")
    return {
        "book_id": book_id,
        "total_copies": len(copies),
        "available_copies": available,
        "on_loan_copies": on_loan,
        "other_copies": len(copies) - available - on_loan,
        "copies": copies,
    }


def _find_removable_copies(conn: sqlite3.Connection, book_id: int, count: int) -> List[sqlite3.Row]:
    """Find unloaned available copies suitable for removal."""
    sql = """
        SELECT c.copy_id, c.barcode
        FROM book_copies c
        WHERE c.book_id = ? AND c.status = 'available'
          AND NOT EXISTS (SELECT 1 FROM loans l WHERE l.copy_id = c.copy_id)
        ORDER BY c.copy_id DESC
        LIMIT ?
    """
    return conn.execute(sql, (book_id, count)).fetchall()


def _delete_candidate_copies(conn: sqlite3.Connection, candidates: List[sqlite3.Row]) -> List[str]:
    """Delete candidate copy records and status logs, returning removed barcodes."""
    if not candidates:
        return []
    copy_ids = [row["copy_id"] for row in candidates]
    placeholders = ",".join("?" for _ in copy_ids)
    conn.execute(f"DELETE FROM book_copy_status_log WHERE copy_id IN ({placeholders})", copy_ids)
    conn.execute(f"DELETE FROM book_copies WHERE copy_id IN ({placeholders})", copy_ids)
    return [row["barcode"] for row in candidates]


def _sync_book_total_copies_and_log(
    conn: sqlite3.Connection,
    book_id: int,
    removed: List[str],
    actor: Optional[str],
) -> None:
    conn.execute(
        "UPDATE books SET total_copies = (SELECT count(*) FROM book_copies WHERE book_id = ?) WHERE book_id = ?",
        (book_id, book_id),
    )
    _rewind_sequence(conn, "book_copies", "copy_id")
    record_activity(
        conn,
        action="catalog.remove_copies",
        entity_type="book",
        entity_id=book_id,
        detail=f"Removed {len(removed)} cop(ies): {', '.join(removed)}",
        actor=actor,
    )


def remove_excess_copies_in_tx(
    conn: sqlite3.Connection,
    book_id: int,
    count_to_remove: int,
    actor: Optional[str] = None,
) -> List[str]:
    """Safely remove unloaned available copies inside the caller's active transaction."""
    if count_to_remove <= 0:
        return []
    candidates = _find_removable_copies(conn, book_id, count_to_remove)
    if len(candidates) < count_to_remove:
        raise ValueError(
            f"Cannot remove {count_to_remove} copies; only {len(candidates)} unloaned available copies found."
        )
    removed = _delete_candidate_copies(conn, candidates)
    _sync_book_total_copies_and_log(conn, book_id, removed, actor)
    return removed


def remove_excess_copies(
    conn: sqlite3.Connection,
    book_id: int,
    count_to_remove: int,
    actor: Optional[str] = None,
) -> List[str]:
    """Safely remove unloaned available copies for a book (e.g. entered by mistake)."""
    if count_to_remove <= 0:
        return []
    with conn:
        return remove_excess_copies_in_tx(conn, book_id, count_to_remove, actor=actor)


def mark_copy(
    conn: sqlite3.Connection,
    copy_id: int,
    new_status: str,
    reason: Optional[str] = None,
    actor: Optional[str] = None,
) -> None:
    """Change status of a copy (available, on_loan, lost, damaged, retired, disposed) and log to book_copy_status_log."""
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with conn:
        cur = conn.cursor()
        cur.execute("SELECT status, book_id FROM book_copies WHERE copy_id = ?", (copy_id,))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"Copy {copy_id} not found")
        old_status = row["status"]

        cur.execute("UPDATE book_copies SET status = ? WHERE copy_id = ?", (new_status, copy_id))

        cur.execute(
            """
            INSERT INTO book_copy_status_log (copy_id, old_status, new_status, reason, changed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (copy_id, old_status, new_status, reason, now_iso),
        )

        record_activity(
            conn,
            action="catalog.mark_copy",
            entity_type="copy",
            entity_id=copy_id,
            detail=f"Copy status: {old_status} -> {new_status}" + (f" ({reason})" if reason else ""),
            actor=actor,
        )


def get_available_copy(conn: sqlite3.Connection, book_id: int) -> Optional[sqlite3.Row]:
    """Find first available copy for a book."""
    sql = "SELECT * FROM book_copies WHERE book_id = ? AND status = 'available' LIMIT 1"
    return conn.execute(sql, (book_id,)).fetchone()


def get_copy_by_barcode(conn: sqlite3.Connection, barcode: str) -> Optional[sqlite3.Row]:
    """Lookup copy and parent book by barcode (case/dash-insensitive + ISBN fallback)."""
    clean = barcode.strip()
    if not clean:
        return None

    # 1. Exact match
    sql_exact = """
        SELECT bc.*, b.title, b.author, b.isbn, b.active
        FROM book_copies bc
        JOIN books b ON b.book_id = bc.book_id
        WHERE bc.barcode = ?
    """
    row = conn.execute(sql_exact, (clean,)).fetchone()
    if row:
        return row

    norm = clean.lower().replace("-", "")
    # 2. Case and dash-insensitive barcode match
    sql_norm = """
        SELECT bc.*, b.title, b.author, b.isbn, b.active
        FROM book_copies bc
        JOIN books b ON b.book_id = bc.book_id
        WHERE REPLACE(LOWER(bc.barcode), '-', '') = ?
        LIMIT 1
    """
    row = conn.execute(sql_norm, (norm,)).fetchone()
    if row:
        return row

    # 3. ISBN fallback (active books only; prefer available copy first)
    norm_isbn = clean.replace("-", "").replace(" ", "").upper()
    sql_isbn = """
        SELECT bc.*, b.title, b.author, b.isbn, b.active
        FROM book_copies bc
        JOIN books b ON b.book_id = bc.book_id
        WHERE b.active = 1
          AND UPPER(REPLACE(REPLACE(b.isbn, '-', ''), ' ', '')) = ?
        ORDER BY CASE WHEN bc.status = 'available' THEN 0 ELSE 1 END, bc.copy_id ASC
        LIMIT 1
    """
    return conn.execute(sql_isbn, (norm_isbn,)).fetchone()


def get_copies_for_book(conn: sqlite3.Connection, book_id: int) -> List[sqlite3.Row]:
    """List all physical copies for a book."""
    return conn.execute("SELECT * FROM book_copies WHERE book_id = ? ORDER BY copy_id ASC", (book_id,)).fetchall()


def count_copies_ever(conn: sqlite3.Connection, book_id: int) -> int:
    """Return highest sequence index or total count ever registered for this book."""
    rows = conn.execute("SELECT barcode FROM book_copies WHERE book_id = ?", (book_id,)).fetchall()
    max_seq = len(rows)
    for r in rows:
        bc = r["barcode"] or ""
        if "-" in bc:
            suffix = bc.rsplit("-", 1)[-1]
            if suffix.isdigit():
                max_seq = max(max_seq, int(suffix))
    return max_seq


def insert_copy(conn: sqlite3.Connection, book_id: int, barcode: str, status: str = "available") -> int:
    """Insert a single copy and update book total_copies."""
    with conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO book_copies (book_id, barcode, status) VALUES (?, ?, ?)",
            (book_id, barcode.strip(), status),
        )
        copy_id = cur.lastrowid
        cur.execute(
            "UPDATE books SET total_copies = (SELECT count(*) FROM book_copies WHERE book_id = ?) WHERE book_id = ?",
            (book_id, book_id),
        )
        return copy_id
