"""Regression tests for deterministic ISBN lookup in book_repo."""

import sqlite3

from core.library.services.isbn_service import IsbnLookupService
from data.migrate import apply_migrations
from data.repositories import book_repo


def test_get_active_book_by_isbn_returns_highest_book_id_matching_isbn_service():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        apply_migrations(conn)
        # Seed two distinct active books sharing the same normalized ISBN
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, author, publisher, active) "
            "VALUES (22, 'First Edition', '978-616-449-472-5', 'Author A', 'Pub A', 1)"
        )
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, author, publisher, active) "
            "VALUES (23, 'Second Edition', '9786164494725', 'Author B', 'Pub B', 1)"
        )
        # Inactive row with an even higher ID must be ignored by get_active_book_by_isbn
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, author, publisher, active) "
            "VALUES (24, 'Retired Edition', '9786164494725', 'Author C', 'Pub C', 0)"
        )
        conn.commit()

        repo_row = book_repo.get_active_book_by_isbn(conn, "978-616-449-472-5")
        assert repo_row is not None
        assert repo_row["book_id"] == 23
        assert repo_row["title"] == "Second Edition"

        svc = IsbnLookupService(conn)
        svc_row = svc._query_books_table("9786164494725")
        assert svc_row is not None
        assert svc_row["title"] == repo_row["title"]
        assert svc_row["author"] == repo_row["author"]
    finally:
        conn.close()
