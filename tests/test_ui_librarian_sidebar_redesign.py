"""UI and adapter tests for Librarian collapsible/resizable dropdown sidebar,
wrapped Circulation & Book Status view, split Settings views, and Student Snapshot export.
"""

import json
import os
import sqlite3
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtCore import QMetaObject, QObject, Q_ARG, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter
from data.db import get_connection
from data.migrate import apply_migrations


@pytest.fixture(scope="session")
def qapp():
    return QGuiApplication.instance() or QGuiApplication(sys.argv)


def _flush(app, loops: int = 8):
    for _ in range(loops):
        app.processEvents()


def _wait_for_width(app, item, pred):
    deadline = time.time() + 2.0
    while not pred(item.property("width")) and time.time() < deadline:
        time.sleep(0.005)
        app.processEvents()


def _launch_librarian(qapp, tmp_path):
    db_path = str(tmp_path / "lib_redesign.sqlite")
    conn = get_connection(db_path, pin="123456")
    apply_migrations(conn, db_path=db_path)
    adapter = LibrarianAdminAdapter(conn)
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda ws: warnings.extend([w.toString() for w in ws]))
    engine.addImportPath(os.path.abspath("apps/common_qml"))
    engine.addImportPath(os.path.abspath("apps"))
    engine.rootContext().setContextProperty("librarianAdmin", adapter)
    engine.load(os.path.abspath("apps/librarian_management_app/qml/Main.qml"))
    _flush(qapp)
    assert len(engine.rootObjects()) > 0
    return engine, conn, adapter, engine.rootObjects()[0], warnings


def test_sidebar_groups_navigation_collapse_and_resize(qapp, tmp_path):
    engine, conn, _adapter, win, warnings = _launch_librarian(qapp, tmp_path)
    try:
        sidebar = win.findChild(QObject, "sidebarNavRect")
        stack = win.findChild(QObject, "librarianStack")
        assert sidebar is not None and stack is not None

        # Initial compact expanded width
        assert 196 <= sidebar.property("width") <= 260
        assert sidebar.property("collapsed") is False

        # Verify organized routes across Book Management + Setting dropdowns
        route_checks = [
            ("navBtnCatalog", 0),
            ("navBtnCirculation", 1),
            ("navBtnGenerator", 6),
            ("navBtnCategories", 7),
            ("navBtnSettings", 8),
            ("navBtnLanSettings", 2),
            ("navBtnDbTransfer", 4),
            ("navBtnStudentSync", 3),
            ("navBtnLogs", 5),
        ]
        for btn_name, expected_idx in route_checks:
            btn = win.findChild(QObject, btn_name)
            assert btn is not None, f"Missing nav button {btn_name}"
            btn.clicked.emit()
            _flush(qapp)
            assert stack.property("currentIndex") == expected_idx

        # Toggle dropdown group expanded/collapsed
        book_group = win.findChild(QObject, "groupBookMgmt")
        settings_group = win.findChild(QObject, "groupSettings")
        assert book_group.property("expanded") is True
        assert settings_group.property("expanded") is True
        settings_group.setProperty("expanded", False)
        _flush(qapp)
        assert settings_group.property("expanded") is False

        # Navigating to a child in a collapsed group auto-expands it
        win.findChild(QObject, "navBtnCatalog").clicked.emit()
        _flush(qapp)
        settings_group.setProperty("expanded", False)
        _flush(qapp)
        assert settings_group.property("expanded") is False
        win.findChild(QObject, "navBtnLogs").clicked.emit()
        _flush(qapp)
        assert settings_group.property("expanded") is True

        # Collapse sidebar to slim icon rail & restore
        toggle_btn = win.findChild(QObject, "btnToggleSidebar")
        assert toggle_btn is not None
        toggle_btn.clicked.emit()
        _wait_for_width(qapp, sidebar, lambda w: w <= 80)
        assert sidebar.property("collapsed") is True
        assert sidebar.property("width") <= 80

        toggle_btn.clicked.emit()
        _wait_for_width(qapp, sidebar, lambda w: w >= 196)
        assert sidebar.property("collapsed") is False
        assert sidebar.property("width") >= 196

        # Resize sidebar within configured bounds
        sidebar.setProperty("expandedWidth", 310)
        _wait_for_width(qapp, sidebar, lambda w: w == 310)
        assert sidebar.property("width") == 310

        bad = [w for w in warnings if "ReferenceError" in w or "TypeError" in w]
        assert not bad, f"Unexpected QML errors: {bad}"
    finally:
        engine.deleteLater()
        _flush(qapp)
        conn.close()


def test_wrapped_circulation_view_and_student_snapshot_export(qapp, tmp_path):
    engine, conn, adapter, win, warnings = _launch_librarian(qapp, tmp_path)
    try:
        conn.execute(
            """
            INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, status)
            VALUES (33001, '1100223344556', 'นาย', 'ทดสอบ', 'ระบบ', 'นายทดสอบ ระบบ', 'active')
            """
        )
        conn.commit()
        adapter.addBook("ฟิสิกส์ ม.4", author="อ.เอ", barcodes_csv="1")
        row = conn.execute("SELECT barcode FROM book_copies LIMIT 1").fetchone()
        res_co = json.loads(adapter.checkout(33001, row["barcode"]))
        assert res_co["ok"] is True

        # Open wrapped Circulation & Status page
        win.findChild(QObject, "navBtnCirculation").clicked.emit()
        _flush(qapp)
        circ_view = win.findChild(QObject, "circulationAndStatusView")
        assert circ_view is not None
        assert circ_view.property("currentSubTab") == 0

        # Switch to Active Loans sub-tab on same page
        win.findChild(QObject, "subTabLoans").clicked.emit()
        _flush(qapp)
        assert circ_view.property("currentSubTab") == 1
        assert win.findChild(QObject, "activeLoanModel").property("count") == 1

        # Switch to Fines sub-tab on same page
        win.findChild(QObject, "subTabFines").clicked.emit()
        _flush(qapp)
        assert circ_view.property("currentSubTab") == 2

        # Navigate to Student Sync / Import / Export and export snapshot
        win.findChild(QObject, "navBtnStudentSync").clicked.emit()
        _flush(qapp)
        out_snap = tmp_path / "student_export.sqlite"
        sync_input = win.findChild(QObject, "snapshotPathInput")
        browse_btn = win.findChild(QObject, "btnBrowseSyncFile")
        assert sync_input is not None and browse_btn is not None

        res = json.loads(adapter.exportStudentSnapshot(str(out_snap)))
        assert res["ok"] is True
        assert res["data"]["student_count"] == 1
        assert out_snap.exists()

        snap_conn = sqlite3.connect(str(out_snap))
        cnt = snap_conn.execute("SELECT COUNT(*) FROM students WHERE student_id=33001").fetchone()[0]
        snap_conn.close()
        assert cnt == 1

        # Verify UI result banner formatter & security guard against active DB
        bad_res = json.loads(adapter.exportStudentSnapshot(str(tmp_path / "lib_redesign.sqlite")))
        assert bad_res["ok"] is False

        bad = [w for w in warnings if "ReferenceError" in w or "TypeError" in w]
        assert not bad, f"Unexpected QML errors: {bad}"
    finally:
        engine.deleteLater()
        _flush(qapp)
        conn.close()
