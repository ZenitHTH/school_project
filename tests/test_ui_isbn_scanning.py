"""
tests/test_ui_isbn_scanning.py
Covers:
  - BarcodeGeneratorView duplicate ISBN warning and copy routing
  - BarcodeGeneratorView auto form clearing and focus retention
  - BarcodeGeneratorView candidate strictness (same title, different ISBN)
  - BarcodeGeneratorView duplicate warning preservation against auto-fetch
  - BookActionDialogs duplicate warning, auto-fetch guard, and error display
"""
import os
import sys
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from core.library.services import isbn_service
from data.db import get_connection
from data.migrate import apply_migrations
from data.repositories import book_repo
from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter


@pytest.fixture(scope="session")
def qapp():
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication(sys.argv)
    return app


@pytest.fixture
def lib_ui(qapp, tmp_path):
    conn = get_connection(str(tmp_path / "ui_library.sqlite"), pin="123456")
    apply_migrations(conn)
    b_id = book_repo.add_book(conn, title="ฟิสิกส์พื้นฐาน", author="ดร.สมชาย", isbn="978-616-01-0001-1")
    book_repo.add_copies(conn, b_id, barcodes=["PHYS-01", "PHYS-02"])
    adapter = LibrarianAdminAdapter(conn)

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("librarianAdmin", adapter)
    engine.addImportPath(os.path.abspath("apps"))
    engine.load("apps/librarian_management_app/qml/Main.qml")
    window = engine.rootObjects()[0]

    yield {"app": qapp, "engine": engine, "window": window, "adapter": adapter, "conn": conn}
    qapp.processEvents()
    engine.deleteLater()
    qapp.processEvents()
    conn.close()


def find_child(root, name):
    return root.findChild(object, name)


def process_events(app):
    for _ in range(5):
        app.processEvents()


# ---------------------------------------------------------------------------
# 1. Barcode Generator View Tests
# ---------------------------------------------------------------------------

def test_ui_barcode_generator_duplicate_detected_and_form_cleared(lib_ui):
    window = lib_ui["window"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    find_child(window, "genBookIsbn").setProperty("text", "978-616-01-0001-1")
    process_events(lib_ui["app"])

    status = find_child(window, "genStatusMessage").property("text")
    assert "⚠️ พบหนังสือเดิมในระบบ" in status and "ฟิสิกส์พื้นฐาน" in status

    find_child(window, "genCopyCountInput").setProperty("text", "2")
    find_child(window, "btnExecuteGenerate").clicked.emit()
    process_events(lib_ui["app"])

    assert find_child(window, "genBookTitle").property("text") == ""
    assert find_child(window, "genBookIsbn").property("text") == ""
    assert find_child(window, "genBookAuthor").property("text") == ""
    assert find_child(window, "genCopyCountInput").property("text") == "1"
    assert "✓ เพิ่มเล่มหนังสือเดิม 'ฟิสิกส์พื้นฐาน' สำเร็จ" in find_child(window, "genStatusMessage").property("text")


def test_ui_barcode_generator_new_book_clears_form(lib_ui):
    window = lib_ui["window"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    find_child(window, "genBookTitle").setProperty("text", "ชีววิทยา ม.ปลาย")
    find_child(window, "genBookAuthor").setProperty("text", "อ.วิทย์")
    find_child(window, "genBookIsbn").setProperty("text", "978-616-02-0002-2")
    find_child(window, "genCopyCountInput").setProperty("text", "2")
    find_child(window, "btnExecuteGenerate").clicked.emit()
    process_events(lib_ui["app"])

    assert find_child(window, "genBookTitle").property("text") == ""
    assert find_child(window, "genBookIsbn").property("text") == ""
    assert find_child(window, "genBookAuthor").property("text") == ""
    assert find_child(window, "genCopyCountInput").property("text") == "1"
    assert "✓ บันทึกหนังสือ 'ชีววิทยา ม.ปลาย'" in find_child(window, "genStatusMessage").property("text")


def test_ui_barcode_generator_duplicate_preserves_warning_over_autofill(lib_ui, monkeypatch):
    def _fail_remote(*_a, **_k):
        raise AssertionError("remote ISBN fetch must not run for duplicate ISBN")

    monkeypatch.setattr(isbn_service, "fetch_remote_providers", _fail_remote)
    window = lib_ui["window"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    isbn_input = find_child(window, "genBookIsbn")
    isbn_input.setProperty("text", "9786160100011")
    isbn_input.accepted.emit()
    process_events(lib_ui["app"])

    # Warning must NOT be overwritten by auto-fetch
    status = find_child(window, "genStatusMessage").property("text")
    assert "⚠️ พบหนังสือเดิมในระบบ" in status
    assert "กำลังค้นหา..." not in status
    assert "✓ ดึงข้อมูลสำเร็จ" not in status


def test_ui_barcode_generator_different_isbn_same_title_not_hijacked(lib_ui):
    window = lib_ui["window"]
    conn = lib_ui["conn"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    # Enter book with SAME title ("ฟิสิกส์พื้นฐาน") but DIFFERENT ISBN
    find_child(window, "genBookTitle").setProperty("text", "ฟิสิกส์พื้นฐาน")
    find_child(window, "genBookIsbn").setProperty("text", "978-616-99-8877-6")
    find_child(window, "genCopyCountInput").setProperty("text", "1")
    find_child(window, "btnExecuteGenerate").clicked.emit()
    process_events(lib_ui["app"])

    # Must be added as a NEW book, NOT hijacked as copies of the existing one
    status = find_child(window, "genStatusMessage").property("text")
    assert "✓ บันทึกหนังสือ 'ฟิสิกส์พื้นฐาน' และสร้างบาร์โค้ดสำเร็จ" in status
    active_count = conn.execute(
        "SELECT COUNT(*) FROM books WHERE active = 1 AND title = ?",
        ("ฟิสิกส์พื้นฐาน",),
    ).fetchone()[0]
    assert active_count == 2


# ---------------------------------------------------------------------------
# 2. Book Action Dialogs Tests
# ---------------------------------------------------------------------------

def test_ui_dialog_duplicate_warning_and_reset(lib_ui):
    window = lib_ui["window"]
    assert find_child(window, "addBookDialog") is not None
    isbn_input = find_child(window, "newBookIsbn")
    status_text = find_child(window, "addBookStatusText")

    isbn_input.setProperty("text", "978-616-01-0001-1")
    process_events(lib_ui["app"])
    assert "⚠️ หนังสือนี้มีอยู่ในระบบแล้ว" in status_text.property("text")

    isbn_input.setProperty("text", "")
    process_events(lib_ui["app"])
    assert status_text.property("text") == ""


def test_ui_dialog_duplicate_preserves_warning_over_autofill(lib_ui, monkeypatch):
    def _fail_remote(*_a, **_k):
        raise AssertionError("remote ISBN fetch must not run for duplicate ISBN")

    monkeypatch.setattr(isbn_service, "fetch_remote_providers", _fail_remote)
    window = lib_ui["window"]
    isbn_input = find_child(window, "newBookIsbn")
    status_text = find_child(window, "addBookStatusText")

    isbn_input.setProperty("text", "978-616-01-0001-1")
    isbn_input.accepted.emit()
    process_events(lib_ui["app"])

    assert "⚠️ หนังสือนี้มีอยู่ในระบบแล้ว" in status_text.property("text")
    assert "✓ ดึงข้อมูลสำเร็จ" not in status_text.property("text")


def test_ui_dialog_add_book_error_surfaced(lib_ui):
    window = lib_ui["window"]
    dialog = find_child(window, "addBookDialog")
    status_text = find_child(window, "addBookStatusText")

    # Trying to add duplicate ISBN via dialog
    find_child(window, "newBookTitle").setProperty("text", "ฟิสิกส์ซ้ำ")
    find_child(window, "newBookIsbn").setProperty("text", "978-616-01-0001-1")
    dialog.accept()
    process_events(lib_ui["app"])

    # Error must be surfaced in dialog status text
    assert "✗" in status_text.property("text")
    assert "Active book with this ISBN already exists" in status_text.property("text")

def test_ui_inventory_search_by_dashless_isbn(lib_ui):
    window = lib_ui["window"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    # type the raw (dash-less) ISBN into the right-pane inventory search bar;
    # onTextChanged drives loadInventoryGrid(input.text)
    find_child(window, "inventorySearchInput").setProperty("text", "9786160100011")
    process_events(lib_ui["app"])

    model = find_child(window, "inventoryBooksModel")
    assert model.property("count") == 1


def test_ui_isbn_views_use_async_lookup():
    from pathlib import Path

    for rel in (
        "apps/librarian_management_app/qml/views/BookRegistrationView.qml",
        "apps/librarian_management_app/qml/dialogs/BookActionDialogs.qml",
    ):
        src = Path(rel).read_text(encoding="utf-8")
        assert "fetchIsbnMetadataAsync(" in src, f"{rel} does not call fetchIsbnMetadataAsync"
        assert "fetchIsbnMetadata(" not in src, f"{rel} still calls blocking fetchIsbnMetadata"


def test_async_isbn_drops_stale_response_and_emits_latest_with_isbn(lib_ui, monkeypatch):
    import json
    import threading
    import time

    adapter = lib_ui["adapter"]
    app = lib_ui["app"]
    emitted = []
    adapter.isbnLookupCompleted.connect(lambda payload: emitted.append(json.loads(payload)))

    isbn_a = "9786160100028"
    isbn_b = "9786160100035"
    a_started = threading.Event()
    release_a = threading.Event()

    def _fake_remote(target_isbn, timeout=5.0):
        if target_isbn == isbn_a:
            a_started.set()
            release_a.wait(timeout=2.0)
            return {"isbn": isbn_a, "title": "หนังสือเก่า A", "author": "ผู้แต่ง A"}
        return {"isbn": isbn_b, "title": "หนังสือใหม่ B", "author": "ผู้แต่ง B"}

    monkeypatch.setattr(isbn_service, "fetch_remote_providers", _fake_remote)

    adapter.fetchIsbnMetadataAsync(isbn_a)
    assert a_started.wait(timeout=2.0), "worker A did not start"

    adapter.fetchIsbnMetadataAsync(isbn_b)
    deadline = time.time() + 2.0
    while len(emitted) == 0 and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)

    release_a.set()
    deadline = time.time() + 2.0
    while adapter._isbn_workers and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    process_events(app)

    assert len(emitted) == 1, f"Expected only B to emit, got: {emitted}"
    assert emitted[0]["ok"] is True
    assert emitted[0]["isbn"] == isbn_b
    assert emitted[0]["data"]["title"] == "หนังสือใหม่ B"


def test_add_book_dialog_duplicate_same_title_adds_copies_and_opens_barcode_confirm(lib_ui):
    window = lib_ui["window"]
    conn = lib_ui["conn"]
    dialog = find_child(window, "addBookDialog")
    confirm_dlg = find_child(window, "barcodeConfirmDialog")

    dialog.open()
    process_events(lib_ui["app"])
    find_child(window, "newBookIsbn").setProperty("text", "978-616-01-0001-1")
    process_events(lib_ui["app"])
    find_child(window, "newBookTitle").setProperty("text", "ฟิสิกส์พื้นฐาน")
    find_child(window, "newBookBarcodes").setProperty("text", "2")
    dialog.accept()
    process_events(lib_ui["app"])

    assert confirm_dlg.property("visible") is True
    last_bcs = window.property("lastGeneratedBarcodes")
    last_bcs = last_bcs.toVariant() if hasattr(last_bcs, "toVariant") else last_bcs
    assert len(last_bcs) == 2
    assert conn.execute("SELECT COUNT(*) FROM book_copies").fetchone()[0] == 4
    confirm_dlg.close()
    process_events(lib_ui["app"])


def test_add_book_dialog_category_and_shelf_saved(lib_ui):
    window = lib_ui["window"]
    conn = lib_ui["conn"]
    conn.execute("INSERT INTO categories (name) VALUES ('วิทยาศาสตร์')")
    conn.commit()
    cat_id = conn.execute("SELECT category_id FROM categories WHERE name = 'วิทยาศาสตร์'").fetchone()[0]

    dialog = find_child(window, "addBookDialog")
    dialog.open()
    process_events(lib_ui["app"])
    cat_combo = find_child(window, "newBookCategoryCombo")
    cat_combo.setProperty("currentIndex", 1)
    find_child(window, "newBookTitle").setProperty("text", "ดาราศาสตร์เบื้องต้น")
    find_child(window, "newBookShelfLocation").setProperty("text", "A-1")
    find_child(window, "newBookBarcodes").setProperty("text", "1")
    dialog.accept()
    process_events(lib_ui["app"])

    row = conn.execute(
        "SELECT category_id, shelf_location FROM books WHERE title = 'ดาราศาสตร์เบื้องต้น'"
    ).fetchone()
    assert row is not None and row[0] == cat_id and row[1] == "A-1"


def test_chk_no_isbn_clears_stale_duplicate_book_state(lib_ui):
    window = lib_ui["window"]
    conn = lib_ui["conn"]

    # 1. BookRegistrationView
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])
    find_child(window, "genBookIsbn").setProperty("text", "978-616-01-0001-1")
    process_events(lib_ui["app"])
    assert "⚠️ พบหนังสือเดิมในระบบ" in find_child(window, "genStatusMessage").property("text")

    find_child(window, "chkNoIsbnGen").setProperty("checked", True)
    process_events(lib_ui["app"])
    assert "⚠️" not in find_child(window, "genStatusMessage").property("text")
    find_child(window, "genBookTitle").setProperty("text", "คู่มือไม่มีISBN")
    find_child(window, "btnExecuteGenerate").clicked.emit()
    process_events(lib_ui["app"])
    row = conn.execute("SELECT isbn FROM books WHERE title = 'คู่มือไม่มีISBN'").fetchone()
    assert row is not None and row[0] is None

    # 2. addBookDialog
    dlg = find_child(window, "addBookDialog")
    dlg.open()
    process_events(lib_ui["app"])
    find_child(window, "newBookIsbn").setProperty("text", "978-616-01-0001-1")
    process_events(lib_ui["app"])
    assert "⚠️" in find_child(window, "addBookStatusText").property("text")

    find_child(window, "chkNoIsbnAdd").setProperty("checked", True)
    process_events(lib_ui["app"])
    assert "⚠️" not in find_child(window, "addBookStatusText").property("text")
    find_child(window, "newBookTitle").setProperty("text", "สมุดไม่มีISBN")
    dlg.accept()
    process_events(lib_ui["app"])
    row2 = conn.execute("SELECT isbn FROM books WHERE title = 'สมุดไม่มีISBN'").fetchone()
    assert row2 is not None and row2[0] is None


def test_no_isbn_same_title_different_author_does_not_merge(lib_ui):
    window = lib_ui["window"]
    conn = lib_ui["conn"]
    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])

    for author in ("อ.สมชาย", "อ.สมหญิง"):
        find_child(window, "chkNoIsbnGen").setProperty("checked", True)
        find_child(window, "genBookTitle").setProperty("text", "รวมโจทย์คณิต")
        find_child(window, "genBookAuthor").setProperty("text", author)
        find_child(window, "genCopyCountInput").setProperty("text", "1")
        find_child(window, "btnExecuteGenerate").clicked.emit()
        process_events(lib_ui["app"])

    count = conn.execute("SELECT COUNT(*) FROM books WHERE title = 'รวมโจทย์คณิต'").fetchone()[0]
    assert count == 2


def test_legacy_duplicate_active_isbn_warns_and_blocks_blind_merge(lib_ui):
    import json

    window = lib_ui["window"]
    conn = lib_ui["conn"]
    adapter = lib_ui["adapter"]
    isbn = "9786160009998"
    conn.execute("INSERT INTO books (title, author, isbn, active) VALUES ('เล่มแรก', 'อ.ก', ?, 1)", (isbn,))
    conn.execute("INSERT INTO books (title, author, isbn, active) VALUES ('เล่มสอง', 'อ.ข', ?, 1)", (isbn,))
    conn.commit()

    check = json.loads(adapter.checkBookByIsbn(isbn))
    assert check["ok"] is True and check["exists"] is True
    assert check["duplicate_count"] == 2
    assert len(check["matches"]) == 2

    find_child(window, "navBtnGenerator").clicked.emit()
    process_events(lib_ui["app"])
    find_child(window, "genBookIsbn").setProperty("text", isbn)
    process_events(lib_ui["app"])
    assert "ซ้ำในระบบ 2 รายการ" in find_child(window, "genStatusMessage").property("text")

    find_child(window, "genBookTitle").setProperty("text", "เล่มสอง")
    find_child(window, "btnExecuteGenerate").clicked.emit()
    process_events(lib_ui["app"])
    assert "✗" in find_child(window, "genStatusMessage").property("text")
    assert "ซ้ำในระบบ 2 รายการ" in find_child(window, "genStatusMessage").property("text")



