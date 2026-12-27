"""
tests/test_isbn_duplicate_and_form_clear.py
Covers:
  - CatalogService.get_active_book_by_isbn (exact, normalized, case-insensitive, retired, missing)
  - LibrarianAdminAdapter.checkBookByIsbn (JSON responses, exists flag, sanitization, case-insensitivity)
Note: QML form-clear behavior is covered in test_ui_isbn_scanning.py and test_ui_librarian.py.
"""
import json
import pytest

from data.db import get_connection
from data.migrate import apply_migrations
from core.library.services.catalog_service import CatalogService
from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter


@pytest.fixture
def catalog_env(tmp_path):
    conn = get_connection(str(tmp_path / "catalog_test.sqlite"), pin="123456")
    apply_migrations(conn)
    svc = CatalogService(conn)
    yield svc, conn
    conn.close()


@pytest.fixture
def adapter_env(tmp_path):
    conn = get_connection(str(tmp_path / "adapter_test.sqlite"), pin="123456")
    apply_migrations(conn)
    adapter = LibrarianAdminAdapter(conn)
    yield adapter, conn
    conn.close()


# ---------------------------------------------------------------------------
# 1. Catalog Service Tests
# ---------------------------------------------------------------------------

def test_catalog_service_lookup_active_book_by_isbn_exact_and_variants(catalog_env):
    svc, _ = catalog_env
    res = svc.add_book(title="วิทยาการคำนวณ", isbn="978-616-00-1234-5", copy_count=2)
    assert res.ok is True

    r1 = svc.get_active_book_by_isbn("978-616-00-1234-5")
    assert r1.ok is True and r1.data is not None and r1.data["title"] == "วิทยาการคำนวณ"

    r2 = svc.get_active_book_by_isbn("9786160012345")
    assert r2.ok is True and r2.data is not None and r2.data["book_id"] == r1.data["book_id"]

    r3 = svc.get_active_book_by_isbn("978 616 00 1234 5")
    assert r3.ok is True and r3.data is not None


def test_catalog_service_lookup_isbn10_case_insensitive(catalog_env):
    svc, _ = catalog_env
    # Add with uppercase 'X'
    res = svc.add_book(title="วรรณคดีไทย", isbn="0-8044-2957-X", copy_count=1)
    assert res.ok is True

    # Search with lowercase 'x' and without hyphens
    rx = svc.get_active_book_by_isbn("080442957x")
    assert rx.ok is True and rx.data is not None
    assert rx.data["title"] == "วรรณคดีไทย"

    # Search with uppercase 'X'
    r_cap = svc.get_active_book_by_isbn("080442957X")
    assert r_cap.ok is True and r_cap.data is not None


def test_catalog_service_lookup_missing_and_empty_isbn(catalog_env):
    svc, _ = catalog_env
    r_missing = svc.get_active_book_by_isbn("9789999999999")
    r_empty = svc.get_active_book_by_isbn("")
    r_blank = svc.get_active_book_by_isbn("   ")
    assert r_missing.ok is True and r_missing.data is None
    assert r_empty.ok is True and r_empty.data is None
    assert r_blank.ok is True and r_blank.data is None


def test_catalog_service_lookup_ignores_retired_book(catalog_env):
    svc, _ = catalog_env
    res = svc.add_book(title="หนังสือเก่า", isbn="978-616-99-9999-9", copy_count=1)
    book_id = res.data["book_id"]
    assert svc.get_active_book_by_isbn("978-616-99-9999-9").data is not None

    svc.retire_book(book_id)
    found_after = svc.get_active_book_by_isbn("978-616-99-9999-9")
    assert found_after.ok is True and found_after.data is None


# ---------------------------------------------------------------------------
# 2. Librarian Admin Adapter Tests
# ---------------------------------------------------------------------------

def test_librarian_adapter_check_book_by_isbn_exists_and_missing(adapter_env):
    adapter, _ = adapter_env
    res = json.loads(adapter.checkBookByIsbn("978-616-12-3456-7"))
    assert res["ok"] is True and res["exists"] is False and res["book"] is None

    added = json.loads(adapter.addBook("เคมีเบื้องต้น", "978-616-12-3456-7", "อ.เคมี"))
    assert added["ok"] is True
    res2 = json.loads(adapter.checkBookByIsbn("978-616-12-3456-7"))
    assert res2["ok"] is True and res2["exists"] is True
    assert res2["book"]["title"] == "เคมีเบื้องต้น"
    assert "total_copies" in res2["book"]


def test_librarian_adapter_check_book_by_isbn10_case_insensitive(adapter_env):
    adapter, _ = adapter_env
    added = json.loads(adapter.addBook("ประวัติศาสตร์", "0-19-852663-x"))
    assert added["ok"] is True
    res = json.loads(adapter.checkBookByIsbn("019852663X"))
    assert res["ok"] is True and res["exists"] is True
    assert res["book"]["title"] == "ประวัติศาสตร์"


# ---------------------------------------------------------------------------
# 3. QML Regression Tests (Stale ISBN, Title Mismatch, Dialog Reset)
# ---------------------------------------------------------------------------

def _make_librarian_ui(tmp_path):
    import os
    import sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    QQuickStyle.setStyle("Fusion")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    conn = get_connection(str(tmp_path / "qml_isbn_reg.sqlite"), pin="123456")
    apply_migrations(conn)
    adapter = LibrarianAdminAdapter(conn)
    adapter.addBook("ฟิสิกส์พื้นฐาน", "978-616-01-0001-1", "ดร.สมชาย", "", "", "", "1")

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("librarianAdmin", adapter)
    engine.addImportPath(os.path.abspath("apps"))
    engine.load(os.path.abspath("apps/librarian_management_app/qml/Main.qml"))
    assert engine.rootObjects()
    window = engine.rootObjects()[0]
    for _ in range(5):
        app.processEvents()
    return app, engine, window, adapter, conn


def _teardown_librarian_ui(app, engine, conn):
    for obj in engine.rootObjects():
        dlg = obj.findChild(object, "firstLaunchDialog")
        if dlg is not None:
            dlg.setProperty("visible", False)
        obj.close()
    engine.deleteLater()
    app.processEvents()
    conn.close()


def test_qml_mismatched_isbn_response_ignored(tmp_path):
    app, engine, window, _adapter, conn = _make_librarian_ui(tmp_path)
    try:
        reg = window.findChild(object, "barcodeGenScreen")
        reg.findChild(object, "genBookIsbn").setProperty("text", "9786160100097")
        reg.findChild(object, "genBookTitle").setProperty("text", "ชื่อปัจจุบัน")
        stale = json.dumps({
            "ok": True,
            "error": None,
            "isbn": "9786160100080",
            "data": {"isbn": "9786160100080", "title": "ชื่อผิดพลาด", "author": "ผู้แต่งผิด"},
        })
        reg._handleIsbnLookupResult(stale)
        app.processEvents()
        assert reg.findChild(object, "genBookTitle").property("text") == "ชื่อปัจจุบัน"

        dialogs = window.findChild(object, "bookDialogs")
        dialogs.findChild(object, "newBookIsbn").setProperty("text", "9786160100097")
        dialogs.findChild(object, "newBookTitle").setProperty("text", "ชื่อในไดอะล็อก")
        dialogs._handleDialogIsbnResult(stale)
        app.processEvents()
        assert dialogs.findChild(object, "newBookTitle").property("text") == "ชื่อในไดอะล็อก"
    finally:
        _teardown_librarian_ui(app, engine, conn)


def test_qml_title_mismatch_blocks_duplicate_copy_add(tmp_path):
    app, engine, window, _adapter, conn = _make_librarian_ui(tmp_path)
    try:
        reg = window.findChild(object, "barcodeGenScreen")
        reg.findChild(object, "genBookIsbn").setProperty("text", "978-616-01-0001-1")
        app.processEvents()
        reg.findChild(object, "genBookTitle").setProperty("text", "หนังสือคนละเรื่อง")
        reg.executeGenerateAndSave()
        app.processEvents()

        status = reg.findChild(object, "genStatusMessage").property("text")
        assert "✗" in status and "ไม่ตรงกับรายการเดิม" in status
        copy_count = conn.execute("SELECT COUNT(*) FROM book_copies").fetchone()[0]
        assert copy_count == 1
    finally:
        _teardown_librarian_ui(app, engine, conn)


def test_qml_add_book_dialog_reset_after_lookup_error_but_preserve_on_save_error(tmp_path):
    app, engine, window, _adapter, conn = _make_librarian_ui(tmp_path)
    try:
        dlg = window.findChild(object, "addBookDialog")
        title_in = window.findChild(object, "newBookTitle")
        isbn_in = window.findChild(object, "newBookIsbn")
        status_txt = window.findChild(object, "addBookStatusText")

        # Lookup error (not save failure): reopening must clear stale fields and error text
        title_in.setProperty("text", "ค้างจากรอบก่อน")
        isbn_in.setProperty("text", "9786160100097")
        status_txt.setProperty("text", "✗ cannot fetch data")
        dlg.open()
        app.processEvents()
        assert title_in.property("text") == ""
        assert isbn_in.property("text") == ""
        assert status_txt.property("text") == ""
        dlg.close()
        app.processEvents()

        # Save error on duplicate ISBN: must preserve fields and error text on reopen
        title_in.setProperty("text", "ฟิสิกส์ซ้ำ")
        isbn_in.setProperty("text", "978-616-01-0001-1")
        dlg.open()
        app.processEvents()
        title_in.setProperty("text", "ฟิสิกส์ซ้ำ")
        isbn_in.setProperty("text", "978-616-01-0001-1")
        dlg.accept()
        app.processEvents()
        assert "✗" in status_txt.property("text")
        assert title_in.property("text") == "ฟิสิกส์ซ้ำ"
        dlg.close()
        app.processEvents()
    finally:
        _teardown_librarian_ui(app, engine, conn)

