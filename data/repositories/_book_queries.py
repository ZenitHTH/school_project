"""Read/search queries for active books and barcode listings."""

import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from data.repositories._sql_utils import escape_like as _escape_like


def get_book(conn: sqlite3.Connection, book_id: int) -> Optional[sqlite3.Row]:
    """Retrieve book details joined with category."""
    sql = """
        SELECT b.*, c.name as category_name
        FROM books b
        LEFT JOIN categories c ON c.category_id = b.category_id
        WHERE b.book_id = ?
    """
    return conn.execute(sql, (book_id,)).fetchone()


def _build_book_query_clause(clean_query: str) -> Tuple[str, List[Any]]:
    """Build FTS5/LIKE text, indexed normalized ISBN, and barcode match clause."""
    norm_isbn = clean_query.replace("-", "").replace(" ", "").upper()
    norm_barcode = clean_query.lower().replace("-", "")
    if len(clean_query) < 3:
        like_param = f"%{_escape_like(clean_query)}%"
        cond = (
            "(b.title LIKE ? ESCAPE '\\' OR b.author LIKE ? ESCAPE '\\' OR b.isbn LIKE ? ESCAPE '\\' "
            "OR UPPER(REPLACE(REPLACE(b.isbn, '-', ''), ' ', '')) = ? "
            "OR b.book_id IN (SELECT bc.book_id FROM book_copies bc WHERE REPLACE(LOWER(bc.barcode), '-', '') = ?))"
        )
        return cond, [like_param, like_param, like_param, norm_isbn, norm_barcode]

    escaped = clean_query.replace('"', '""')
    fts_query = f'"{escaped}"*' if " " not in escaped else f'"{escaped}"'
    cond = (
        "b.book_id IN ("
        "SELECT rowid FROM books_fts WHERE books_fts MATCH ? "
        "UNION "
        "SELECT book_id FROM books WHERE UPPER(REPLACE(REPLACE(isbn, '-', ''), ' ', '')) = ? "
        "UNION "
        "SELECT bc.book_id FROM book_copies bc WHERE REPLACE(LOWER(bc.barcode), '-', '') = ?"
        ")"
    )
    return cond, [fts_query, norm_isbn, norm_barcode]


def _build_book_search_where(query: str, category_id: Optional[int]) -> Tuple[str, List[Any]]:
    """Assemble WHERE clause and parameters for active book search."""
    conditions = ["b.active = 1"]
    params: List[Any] = []
    clean_query = query.strip()
    if clean_query:
        query_cond, query_params = _build_book_query_clause(clean_query)
        conditions.append(query_cond)
        params.extend(query_params)
    if category_id is not None:
        conditions.append("b.category_id = ?")
        params.append(category_id)
    return " WHERE " + " AND ".join(conditions), params


def search_books(
    conn: sqlite3.Connection,
    query: str,
    category_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[sqlite3.Row]:
    """Search active books using FTS5, barcode stickers, and dash-less ISBN."""
    where_clause, params = _build_book_search_where(query, category_id)
    sql = (
        "SELECT b.*, c.name as category_name, "
        "(SELECT count(*) FROM book_copies bc "
        "WHERE bc.book_id = b.book_id AND bc.status = 'available') as available_copies "
        "FROM books b LEFT JOIN categories c ON c.category_id = b.category_id "
        f"{where_clause} ORDER BY b.book_id DESC LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    return conn.execute(sql, params).fetchall()


def list_books_with_barcodes(conn: sqlite3.Connection, query: str = "") -> List[Dict[str, Any]]:
    """List active books with their active non-disposed barcodes in a single batched query."""
    books = search_books(conn, query=query, limit=500, offset=0)
    if not books:
        return []
    book_ids = [b["book_id"] for b in books]
    placeholders = ",".join("?" for _ in book_ids)
    sql = f"""
        SELECT book_id, barcode
        FROM book_copies
        WHERE book_id IN ({placeholders}) AND status NOT IN ('retired', 'disposed')
        ORDER BY copy_id ASC
    """
    rows = conn.execute(sql, book_ids).fetchall()
    barcode_map: Dict[int, List[str]] = {}
    for r in rows:
        barcode_map.setdefault(r["book_id"], []).append(r["barcode"])

    result = []
    for b in books:
        item = dict(b)
        item["barcodes"] = barcode_map.get(b["book_id"], [])
        result.append(item)
    return result
