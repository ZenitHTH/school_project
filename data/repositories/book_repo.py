"""Book catalog repository facade (CRUD, retirement, and re-exports)."""

import datetime
import sqlite3
from typing import List, Optional

from core.shared.log_service import record_activity
from data.repositories._book_categories import (
    add_category,
    delete_category,
    get_books_by_category,
    list_categories,
    rename_category,
)
from data.repositories._book_copies import (
    _rewind_catalog_sequences,
    _rewind_sequence,
    add_copies,
    add_copies_in_tx,
    count_copies_ever,
    get_available_copy,
    get_book_copy_breakdown,
    get_copies_for_book,
    get_copy_by_barcode,
    insert_copy,
    mark_copy,
    remove_excess_copies,
    remove_excess_copies_in_tx,
)
from data.repositories._book_queries import (
    get_book,
    list_books_with_barcodes,
    search_books,
)


def _normalize_isbn(isbn: Optional[str]) -> Optional[str]:
    """Strip whitespace and hyphens from ISBN string and uppercase."""
    if not isbn or not str(isbn).strip():
        return None
    cleaned = str(isbn).strip().replace("-", "").replace(" ", "").upper()
    return cleaned or None


def list_active_books_by_isbn(conn: sqlite3.Connection, isbn: Optional[str]) -> List[sqlite3.Row]:
    """Retrieve all active books matching normalized ISBN, sorted by newest book_id first."""
    clean = _normalize_isbn(isbn)
    if not clean:
        return []
    sql = """
        SELECT b.*,
               (SELECT count(*) FROM book_copies bc WHERE bc.book_id = b.book_id AND bc.status = 'available') AS available_copies
        FROM books b
        WHERE b.active = 1
          AND UPPER(REPLACE(REPLACE(b.isbn, '-', ''), ' ', '')) = ?
        ORDER BY b.book_id DESC
    """
    return conn.execute(sql, (clean,)).fetchall()


def get_active_book_by_isbn(conn: sqlite3.Connection, isbn: Optional[str]) -> Optional[sqlite3.Row]:
    """Retrieve active book matching normalized ISBN."""
    rows = list_active_books_by_isbn(conn, isbn)
    return rows[0] if rows else None


def _validate_new_isbn(
    conn: sqlite3.Connection,
    isbn: Optional[str],
    exclude_book_id: Optional[int] = None,
) -> Optional[str]:
    """Ensure ISBN does not collide with an active book (optionally excluding exclude_book_id)."""
    if _normalize_isbn(isbn) is None:
        return None
    clean = str(isbn).strip()
    existing = get_active_book_by_isbn(conn, clean)
    if existing and (exclude_book_id is None or existing["book_id"] != exclude_book_id):
        raise ValueError("Active book with this ISBN already exists")
    return clean


def _resolve_category_name(conn: sqlite3.Connection, category_id: Optional[int]) -> Optional[str]:
    """Return textual category name for category_id to keep legacy books.category synchronized."""
    if category_id is None:
        return None
    row = conn.execute("SELECT name FROM categories WHERE category_id = ?", (category_id,)).fetchone()
    return row[0] if row else None


def _insert_book_row(
    cur: sqlite3.Cursor,
    title: str,
    isbn: Optional[str],
    author: Optional[str],
    publisher: Optional[str],
    category_id: Optional[int],
    shelf_location: Optional[str],
) -> int:
    sql = """
        INSERT INTO books (title, isbn, author, publisher, category_id, shelf_location, total_copies, active)
        VALUES (?, ?, ?, ?, ?, ?, 0, 1)
    """
    cur.execute(sql, (title, isbn, author, publisher, category_id, shelf_location))
    return cur.lastrowid


def add_book(
    conn: sqlite3.Connection,
    title: str,
    isbn: Optional[str] = None,
    author: Optional[str] = None,
    publisher: Optional[str] = None,
    category_id: Optional[int] = None,
    shelf_location: Optional[str] = None,
    actor: Optional[str] = None,
) -> int:
    """Insert a new book record into books table."""
    clean_isbn = _validate_new_isbn(conn, isbn)
    with conn:
        cur = conn.cursor()
        bid = _insert_book_row(cur, title, clean_isbn, author, publisher, category_id, shelf_location)
        record_activity(
            conn,
            action="catalog.add_book",
            entity_type="book",
            entity_id=bid,
            detail=f"Added book: '{title}'",
            actor=actor,
        )
        return bid


def update_book_in_tx(
    conn: sqlite3.Connection,
    book_id: int,
    title: str,
    isbn: Optional[str] = None,
    author: Optional[str] = None,
    publisher: Optional[str] = None,
    category_id: Optional[int] = None,
    shelf_location: Optional[str] = None,
    actor: Optional[str] = None,
) -> None:
    """Update metadata for an existing book inside the caller's active transaction."""
    clean_isbn = _validate_new_isbn(conn, isbn, exclude_book_id=book_id)
    cat_name = _resolve_category_name(conn, category_id)
    conn.execute(
        """
        UPDATE books
        SET title = ?, isbn = ?, author = ?, publisher = ?, category_id = ?, category = ?, shelf_location = ?
        WHERE book_id = ?
        """,
        (title, clean_isbn, author, publisher, category_id, cat_name, shelf_location, book_id),
    )
    record_activity(
        conn,
        action="catalog.update_book",
        entity_type="book",
        entity_id=book_id,
        detail=f"Updated book: '{title}'",
        actor=actor,
    )


def update_book(
    conn: sqlite3.Connection,
    book_id: int,
    title: str,
    isbn: Optional[str] = None,
    author: Optional[str] = None,
    publisher: Optional[str] = None,
    category_id: Optional[int] = None,
    shelf_location: Optional[str] = None,
    actor: Optional[str] = None,
) -> None:
    """Update metadata for an existing book, enforcing active ISBN uniqueness and syncing category text."""
    with conn:
        update_book_in_tx(
            conn,
            book_id=book_id,
            title=title,
            isbn=isbn,
            author=author,
            publisher=publisher,
            category_id=category_id,
            shelf_location=shelf_location,
            actor=actor,
        )


def _book_has_history(conn: sqlite3.Connection, book_id: int) -> bool:
    """Check if the book has loan records or reservations."""
    sql = """
        SELECT 1 FROM loans l
        JOIN book_copies c ON l.copy_id = c.copy_id
        WHERE c.book_id = ?
        UNION ALL
        SELECT 1 FROM reservations WHERE book_id = ?
        LIMIT 1
    """
    return conn.execute(sql, (book_id, book_id)).fetchone() is not None


def _hard_delete_book(conn: sqlite3.Connection, book_id: int, actor: Optional[str] = None) -> None:
    """Purge unloaned book and its copies from database and rewind sequence."""
    conn.execute(
        "DELETE FROM book_copy_status_log WHERE copy_id IN (SELECT copy_id FROM book_copies WHERE book_id = ?)",
        (book_id,),
    )
    conn.execute("DELETE FROM book_copies WHERE book_id = ?", (book_id,))
    conn.execute("DELETE FROM books WHERE book_id = ?", (book_id,))
    _rewind_catalog_sequences(conn)
    record_activity(
        conn,
        action="catalog.retire_book",
        entity_type="book",
        entity_id=book_id,
        detail="Book purged (hard delete, 0 loans)",
        actor=actor,
    )


def _record_copy_retirement_logs(cur: sqlite3.Cursor, copies: List[sqlite3.Row], now_iso: str) -> None:
    """Retire active copies and append transition entries to book_copy_status_log."""
    for c in copies:
        if c["status"] != "retired":
            cur.execute("UPDATE book_copies SET status = 'retired' WHERE copy_id = ?", (c["copy_id"],))
            cur.execute(
                """
                INSERT INTO book_copy_status_log (copy_id, old_status, new_status, reason, changed_at)
                VALUES (?, ?, 'retired', 'Book retired', ?)
                """,
                (c["copy_id"], c["status"], now_iso),
            )


def _soft_delete_book(conn: sqlite3.Connection, book_id: int, actor: Optional[str] = None) -> None:
    """Soft-delete a book (active = 0) and mark its active copies retired."""
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    cur = conn.cursor()
    cur.execute("UPDATE books SET active = 0 WHERE book_id = ?", (book_id,))
    cur.execute("SELECT copy_id, status FROM book_copies WHERE book_id = ?", (book_id,))
    _record_copy_retirement_logs(cur, cur.fetchall(), now_iso)
    record_activity(
        conn,
        action="catalog.retire_book",
        entity_type="book",
        entity_id=book_id,
        detail="Book retired (soft delete)",
        actor=actor,
    )


def retire_book(conn: sqlite3.Connection, book_id: int, actor: Optional[str] = None) -> None:
    """Retire a book: hard-delete if no history, or soft-delete if loans/reservations exist."""
    with conn:
        if _book_has_history(conn, book_id):
            _soft_delete_book(conn, book_id, actor=actor)
        else:
            _hard_delete_book(conn, book_id, actor=actor)


__all__ = [
    "_rewind_catalog_sequences",
    "_rewind_sequence",
    "add_book",
    "add_category",
    "add_copies",
    "add_copies_in_tx",
    "count_copies_ever",
    "delete_category",
    "get_active_book_by_isbn",
    "get_available_copy",
    "get_book",
    "get_book_copy_breakdown",
    "get_books_by_category",
    "get_copies_for_book",
    "get_copy_by_barcode",
    "insert_copy",
    "list_active_books_by_isbn",
    "list_books_with_barcodes",
    "list_categories",
    "mark_copy",
    "remove_excess_copies",
    "remove_excess_copies_in_tx",
    "rename_category",
    "retire_book",
    "search_books",
    "update_book",
    "update_book_in_tx",
]
