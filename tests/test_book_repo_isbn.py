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


def test_normalize_and_validate_hyphen_sentinel_stores_null():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        apply_migrations(conn)
        assert book_repo._normalize_isbn("-") is None
        assert book_repo._normalize_isbn("---") is None
        assert book_repo._normalize_isbn(" - ") is None

        bid1 = book_repo.add_book(conn, title="No ISBN Book A", isbn="-")
        bid2 = book_repo.add_book(conn, title="No ISBN Book B", isbn=" - ")
        assert book_repo.get_book(conn, bid1)["isbn"] is None
        assert book_repo.get_book(conn, bid2)["isbn"] is None

        book_repo.update_book(conn, bid1, title="No ISBN Book A", isbn="-")
        assert book_repo.get_book(conn, bid1)["isbn"] is None
        book_repo.update_book(conn, bid2, title="No ISBN Book B", isbn=" - ")
        assert book_repo.get_book(conn, bid2)["isbn"] is None
    finally:
        conn.close()


def test_list_active_books_by_isbn_returns_all_active_sorted_desc():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        apply_migrations(conn)
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, active) VALUES (22, 'First', '978-616-449-472-5', 1)"
        )
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, active) VALUES (23, 'Second', '9786164494725', 1)"
        )
        conn.execute(
            "INSERT INTO books (book_id, title, isbn, active) VALUES (24, 'Retired', '9786164494725', 0)"
        )
        book_repo.add_copies(conn, 22, ["SMTE-00022-01"])
        book_repo.add_copies(conn, 23, ["SMTE-00023-01", "SMTE-00023-02"])
        conn.commit()

        rows = book_repo.list_active_books_by_isbn(conn, "978-616-449-472-5")
        assert [r["book_id"] for r in rows] == [23, 22]
        assert [r["available_copies"] for r in rows] == [2, 1]

        top = book_repo.get_active_book_by_isbn(conn, "978-616-449-472-5")
        assert top is not None and top["book_id"] == 23
    finally:
        conn.close()


def test_tx_helpers_rollback_on_copy_error():
    import pytest

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        apply_migrations(conn)
        bid = book_repo.add_book(conn, title="Original Title", isbn="9786160000100")
        book_repo.add_copies(conn, bid, ["SMTE-00001-01"])

        with pytest.raises(ValueError):
            with conn:
                book_repo.update_book_in_tx(conn, bid, title="Mutated Title", isbn="9786160000100")
                book_repo.remove_excess_copies_in_tx(conn, bid, 5)

        after = book_repo.get_book(conn, bid)
        assert after["title"] == "Original Title"
        assert after["total_copies"] == 1
    finally:
        conn.close()

