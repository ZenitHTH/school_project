"""
tests/test_book_without_isbn.py
Contract tests for books without ISBN: an empty ISBN must insert, update,
search, and lend without error. The DB stores NULL (never a sentinel),
and the adapter JSON exposes it as '' for QML role stability.
"""
import json
import re

import pytest

from data.db import get_connection
from data.migrate import apply_migrations
from core.library.services.catalog_service import CatalogService
from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter


@pytest.fixture
def librarian(tmp_path):
    conn = get_connection(str(tmp_path / 'library.sqlite'), pin='123456')
    apply_migrations(conn)
    adapter = LibrarianAdminAdapter(conn)
    yield adapter, conn
    conn.close()


def test_add_book_empty_isbn_stores_null(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    res = svc.add_book(title='หนังสือไม่มี ISBN', isbn='', copy_count=1)
    assert res.is_ok()
    row = conn.execute(
        'SELECT isbn FROM books WHERE title = ?', ('หนังสือไม่มี ISBN',)
    ).fetchone()
    assert row['isbn'] is None
    book_id = conn.execute(
        'SELECT book_id FROM books WHERE title = ?', ('หนังสือไม่มี ISBN',)
    ).fetchone()[0]
    copies = conn.execute(
        'SELECT barcode FROM book_copies WHERE book_id = ?', (book_id,)
    ).fetchall()
    assert len(copies) == 1
    assert re.fullmatch(r'SMTE-\d{5}-\d{2}', copies[0]['barcode'])


def test_two_null_isbn_books_coexist(librarian):
    adapter, conn = librarian
    svc = CatalogService(conn)
    r1 = svc.add_book(title='A ไม่มี ISBN', isbn=None, copy_count=1)
    r2 = svc.add_book(title='B ไม่มี ISBN', isbn=None, copy_count=1)
    assert r1.is_ok()
    assert r2.is_ok()
    check = json.loads(adapter.checkBookByIsbn(''))
    assert check['ok'] is True
    assert check['exists'] is False


def test_null_isbn_roundtrip_adapter_json(librarian):
    adapter, _ = librarian
    add_res = json.loads(
        adapter.addBook('หนังสือไม่มี ISBN 2', '', '', '', '', '', 'NOISBN-01')
    )
    assert add_res['ok'] is True
    book_id = add_res['data']['book_id']
    book = json.loads(adapter.getBook(book_id))
    assert book['isbn'] == ''
    hits = json.loads(adapter.searchBooks('หนังสือไม่มี ISBN 2'))
    target = next((b for b in hits if b['book_id'] == book_id), None)
    assert target is not None
    assert target['isbn'] == ''


def test_lend_and_return_book_without_isbn(librarian):
    from core.library.services.loan_service import LoanService

    _, conn = librarian
    conn.execute("INSERT INTO students (student_id, full_name, status) VALUES (901, 'นักเรียน ไม่มี ISBN', 'active')")
    conn.commit()

    cat_svc = CatalogService(conn)
    add_res = cat_svc.add_book(title='นิทานไม่มี ISBN', isbn=None, copy_count=1)
    assert add_res.is_ok()
    barcode = add_res.data['barcodes'][0]

    loan_svc = LoanService(conn)
    co = loan_svc.checkout(student_id=901, barcode=barcode)
    assert co.ok is True
    ret = loan_svc.return_book(co.data['loan_id'])
    assert ret.ok is True


def test_update_book_empty_isbn_stays_null(librarian):
    adapter, conn = librarian
    add_res = json.loads(
        adapter.addBook('ISBN เดิม', '9786100000001', '', '', '', '', 'OLD-01')
    )
    assert add_res['ok'] is True
    book_id = add_res['data']['book_id']
    up = json.loads(
        adapter.updateBook(
            book_id=book_id,
            title='ISBN เดิม',
            isbn='',
            author='',
            category_id_str='',
            shelf_location='',
        )
    )
    assert up['ok'] is True
    row = conn.execute(
        'SELECT isbn FROM books WHERE book_id = ?', (book_id,)
    ).fetchone()
    assert row['isbn'] is None


def test_service_hyphen_isbn_normalized_to_null(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    res = svc.add_book(title='หนังสือขีดกลาง', isbn='-', copy_count=1)
    assert res.is_ok()
    book_id = res.data['book_id']
    row = conn.execute('SELECT isbn FROM books WHERE book_id = ?', (book_id,)).fetchone()
    assert row['isbn'] is None

    res2 = svc.add_book(title='หนังสือขีดสาม', isbn=' --- ', copy_count=1)
    assert res2.is_ok()
    row2 = conn.execute('SELECT isbn FROM books WHERE book_id = ?', (res2.data['book_id'],)).fetchone()
    assert row2['isbn'] is None


def test_list_active_books_by_isbn_service(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    r1 = conn.execute(
        "INSERT INTO books (isbn, title, author, total_copies, active) VALUES ('978-616-000999-8', 'Book A', 'A', 0, 1)"
    )
    b1 = r1.lastrowid
    r2 = conn.execute(
        "INSERT INTO books (isbn, title, author, total_copies, active) VALUES ('9786160009998', 'Book B', 'B', 0, 1)"
    )
    b2 = r2.lastrowid
    conn.execute(
        "INSERT INTO books (isbn, title, author, total_copies, active) VALUES ('9786160009998', 'Retired', 'C', 0, 0)"
    )
    conn.commit()
    res = svc.list_active_books_by_isbn('978-616-000999-8')
    assert res.ok is True
    assert [b['book_id'] for b in res.data] == [b2, b1]


def test_update_book_and_copies_atomic_rollback_on_copy_failure(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    add = svc.add_book(title='เดิมสองเล่ม', isbn='9786161110001', copy_count=2)
    assert add.ok
    bid = add.data['book_id']
    conn.execute("UPDATE book_copies SET status = 'on_loan' WHERE book_id = ?", (bid,))
    conn.commit()

    res = svc.update_book_and_copies(
        book_id=bid,
        title='ชื่อใหม่ต้องถูกย้อนกลับ',
        target_total=1,
        isbn='9786161110001',
    )
    assert res.ok is False
    assert 'ไม่สามารถลดเหลือ 1 เล่มได้' in res.error
    row = conn.execute('SELECT title, total_copies FROM books WHERE book_id = ?', (bid,)).fetchone()
    assert row['title'] == 'เดิมสองเล่ม'
    assert conn.execute('SELECT COUNT(*) FROM book_copies WHERE book_id = ?', (bid,)).fetchone()[0] == 2


def test_update_book_and_copies_atomic_rollback_on_duplicate_isbn(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    b1 = svc.add_book(title='หนังสือเดิมหนึ่ง', isbn='9786162220001', copy_count=1)
    b2 = svc.add_book(title='หนังสือเดิมสอง', isbn='9786162220002', copy_count=1)
    assert b1.ok and b2.ok

    res = svc.update_book_and_copies(
        book_id=b2.data['book_id'],
        title='หนังสือเดิมสอง',
        target_total=3,
        isbn='9786162220001',
    )
    assert res.ok is False
    assert 'already exists' in res.error.lower()
    cnt = conn.execute('SELECT COUNT(*) FROM book_copies WHERE book_id = ?', (b2.data['book_id'],)).fetchone()[0]
    assert cnt == 1


def test_update_book_and_copies_rejects_zero_and_negative(librarian):
    _, conn = librarian
    svc = CatalogService(conn)
    b = svc.add_book(title='ทดสอบศูนย์', isbn=None, copy_count=1)
    assert b.ok
    for bad in (0, -1):
        res = svc.update_book_and_copies(
            book_id=b.data['book_id'],
            title='ทดสอบศูนย์',
            target_total=bad,
        )
        assert res.ok is False
        assert res.error == 'จำนวนเล่มต้องมีอย่างน้อย 1 เล่ม'
