"""
tests/test_ui_adversarial_scaling.py
Adversarial QA test suite verifying extreme Typography scaling,
delegate instantiation under active scaling, memory leak / NaN safety,
and layout resiliency under extreme-length Thai strings.
"""
import os
import sys
import json
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlContext, QQmlExpression
from PySide6.QtCore import Q_ARG, QMetaObject, Qt, QUrl
from core.shared.mock_qt import apply_qt_app_font
from core.shared.settings_service import SettingsService
from data.db import get_connection
from data.migrate import apply_migrations
from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter
from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter


@pytest.fixture(scope="session")
def qapp():
    return QGuiApplication.instance() or QGuiApplication(sys.argv)


def _pump_events(app, count=6):
    for _ in range(count):
        app.processEvents()


def _create_librarian_window(tmp_path, db_name="lib_adv.sqlite"):
    conn = get_connection(str(tmp_path / db_name), pin="123456")
    apply_migrations(conn)
    settings_svc = SettingsService(str(tmp_path / "lib_settings.json"))
    adapter = LibrarianAdminAdapter(conn, settings_service=settings_svc)
    engine = QQmlApplicationEngine()
    engine._adapter = adapter
    engine.rootContext().setContextProperty("librarianAdmin", adapter)
    engine.addImportPath(os.path.abspath("apps/common_qml"))
    engine.addImportPath(os.path.abspath("apps"))
    engine.load(os.path.abspath("apps/librarian_management_app/qml/Main.qml"))
    win = engine.rootObjects()[0]
    win.show()
    return engine, conn, adapter, win


def _create_student_window(tmp_path, db_name="stu_adv.sqlite"):
    conn = get_connection(str(tmp_path / db_name), pin="123456")
    apply_migrations(conn)
    settings_svc = SettingsService(str(tmp_path / "stu_settings.json"))
    adapter = StudentAdminAdapter(conn, settings_service=settings_svc)
    engine = QQmlApplicationEngine()
    engine._adapter = adapter
    engine.rootContext().setContextProperty("studentAdmin", adapter)
    engine.rootContext().setContextProperty("searchStudents", adapter.searchStudents)
    engine.addImportPath(os.path.abspath("apps/common_qml"))
    engine.addImportPath(os.path.abspath("apps"))
    engine.load(os.path.abspath("apps/student_management_app/qml/Main.qml"))
    win = engine.rootObjects()[0]
    win.show()
    return engine, conn, adapter, win


def _cleanup_window(app, engine, conn, win):
    apply_qt_app_font("", 14)
    win.close()
    engine.deleteLater()
    _pump_events(app, 3)
    conn.close()


def _select_student_nav(engine, stack, label_substr: str):
    """Select a Student sidebar view by label text rather than hardcoded index."""
    repeater = engine.rootObjects()[0].findChild(object, "sidebarNavRepeater")
    assert repeater is not None, "sidebarNavRepeater not found"
    val = QQmlExpression(engine.rootContext(), repeater, "model").evaluate()[0]
    model = val.toVariant() if hasattr(val, "toVariant") else val
    target = next((item["index"] for item in model if label_substr in item["text"]), None)
    assert target is not None, f"Nav item matching {label_substr!r} not found in {model}"
    stack.setProperty("currentIndex", target)


# ---------------------------------------------------------------------------
# Test 1: Extreme Typography Scaling & Churn
# ---------------------------------------------------------------------------

def test_extreme_typography_scaling_and_churn(qapp, tmp_path):
    """Verify fontScale boundary conditions (0.357x - 2.571x) without NaN or crash."""
    engine, conn, _, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)

        settings = win.findChild(object, "settingsView")
        font_slider = settings.findChild(object, "fontSizeSlider")
        scale_slider = settings.findChild(object, "scaleSlider")

        # 1. Extreme minimum: 10px, 50% scale
        font_slider.setProperty("value", 10)
        scale_slider.setProperty("value", 50)
        _pump_events(qapp)
        min_scale = win.property("fontScale")
        assert 0.35 <= min_scale <= 0.37
        assert not (min_scale != min_scale), "fontScale is NaN"

        # 2. Extreme maximum: 24px, 150% scale
        font_slider.setProperty("value", 24)
        scale_slider.setProperty("value", 150)
        _pump_events(qapp)
        max_scale = win.property("fontScale")
        assert 2.50 <= max_scale <= 2.60
        assert not (max_scale != max_scale), "fontScale is NaN"

        # 3. Churn 10 cycles rapidly
        cycle_pairs = [(10, 50), (14, 100), (20, 125), (24, 150), (11, 75)]
        for _ in range(2):
            for f_val, s_val in cycle_pairs:
                font_slider.setProperty("value", f_val)
                scale_slider.setProperty("value", s_val)
                _pump_events(qapp, 2)

        # 4. Reset to defaults
        settings.findChild(object, "btnResetSettings").clicked.emit()
        _pump_events(qapp)
        assert win.property("fontScale") == 1.0
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 2: Delegate Instantiation Under Active Scale & Restoration
# ---------------------------------------------------------------------------

def test_delegate_instantiation_under_active_scale(qapp, tmp_path):
    """Verify delegates instantiated while scaled grow taller than 1.0x and stay NaN-free."""
    engine, conn, _, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)
        settings = win.findChild(object, "settingsView")

        def _nav_and_measure(nav_steps, list_name, view_name):
            for btn_name in nav_steps:
                btn = win.findChild(object, btn_name)
                assert btn is not None, f"Missing nav button {btn_name}"
                btn.clicked.emit()
                _pump_events(qapp)
            view = win.findChild(object, view_name)
            assert view is not None and view.property("visible") is True, f"{view_name} not visible"
            list_obj = win.findChild(object, list_name)
            assert list_obj is not None, f"{list_name} not found"
            comp = list_obj.property("delegate")
            item = comp.create(engine.rootContext())
            assert item is not None
            h = item.property("implicitHeight")
            assert not (h != h), f"{list_name} delegate height is NaN"
            item.deleteLater()
            return h

        targets = [
            (["navBtnCirculation", "subTabLoans"], "activeLoanList", "activeLoansView"),
            (["navBtnCirculation", "subTabFines"], "fineList", "finesView"),
            (["navBtnCategories"], "genBarcodesList", "categoryScreen"),
            (["navBtnLogs"], "logList", "logList"),
        ]
        # Measure baseline at 1.0x
        baselines = {
            list_name: _nav_and_measure(steps, list_name, view_name)
            for steps, list_name, view_name in targets
        }

        # Scale up to 24px / 150% (~2.57x)
        settings.findChild(object, "fontSizeSlider").setProperty("value", 24)
        settings.findChild(object, "scaleSlider").setProperty("value", 150)
        _pump_events(qapp)
        assert win.property("fontScale") > 2.5

        for steps, list_name, view_name in targets:
            h_scaled = _nav_and_measure(steps, list_name, view_name)
            assert h_scaled >= baselines[list_name], (
                f"{list_name} shrank under scaling: {h_scaled} < {baselines[list_name]}"
            )

        # Reset back to 1.0x
        settings.findChild(object, "btnResetSettings").clicked.emit()
        _pump_events(qapp)
        assert win.property("fontScale") == 1.0
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 3: Extreme Long Thai Strings Resiliency (Active Loans & Fines)
# ---------------------------------------------------------------------------

def test_extreme_thai_strings_librarian_views(qapp, tmp_path):
    """Verify extreme long Thai strings in book title, borrower name, and fine reason."""
    engine, conn, adapter, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)

        long_title = "วรรณคดีและวรรณกรรมไทยประวัติศาสตร์ฉบับพิเศษ" * 6  # ~250 chars
        long_author = "ศาสตราจารย์เกียรติคุณ ดร. นายแพทย์ผู้เชี่ยวชาญพิเศษ" * 3
        long_reason = "ทำหนังสือชำรุดเสียหายหนักมากจนปกฉีกขาดเป็นสองท่อน" * 4

        assert json.loads(adapter.addBook(long_title, author=long_author, barcodes_csv="1"))["ok"] is True
        conn.execute("""
            INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, status)
            VALUES (88888, '1112223334445', 'นาย', 'ปราบดาพิชัยสงครามมหาโยธิน', 'รัตนโกสินทร์ศิริวัฒนากุล', 'นายปราบดาพิชัยสงครามมหาโยธิน รัตนโกสินทร์ศิริวัฒนากุล', 'active')
        """)
        conn.commit()

        row = conn.execute("SELECT barcode FROM book_copies LIMIT 1").fetchone()
        co_res = json.loads(adapter.checkout(88888, row["barcode"]))
        assert co_res["ok"] is True
        loan_id = co_res["data"]["loan_id"]
        conn.execute(
            "INSERT INTO fines (loan_id, amount, reason, paid) VALUES (?, 120.0, ?, 0)",
            (loan_id, long_reason),
        )
        conn.commit()

        # Navigate to Circulation -> Active Loans
        win.findChild(object, "navBtnCirculation").clicked.emit()
        _pump_events(qapp)
        win.findChild(object, "subTabLoans").clicked.emit()
        _pump_events(qapp)
        assert win.findChild(object, "activeLoansView").property("visible") is True
        active_list = win.findChild(object, "activeLoanList")
        assert active_list.property("count") == 1

        # Navigate to Fines tab
        win.findChild(object, "subTabFines").clicked.emit()
        _pump_events(qapp)
        assert win.findChild(object, "finesView").property("visible") is True
        fine_list = win.findChild(object, "fineList")
        assert fine_list.property("count") == 1

        # Churn scales with long strings loaded and verify fontScale updates + resets cleanly
        settings = win.findChild(object, "settingsView")
        settings.findChild(object, "fontSizeSlider").setProperty("value", 22)
        settings.findChild(object, "scaleSlider").setProperty("value", 125)
        _pump_events(qapp)
        assert win.property("fontScale") > 1.8

        settings.findChild(object, "btnResetSettings").clicked.emit()
        _pump_events(qapp)
        assert win.property("fontScale") == 1.0
        assert fine_list.property("count") == 1
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 4: Extreme Long Thai Strings in Student Management Search
# ---------------------------------------------------------------------------

def test_extreme_thai_strings_student_search(qapp, tmp_path):
    """Verify StudentSearchView with long student name and extreme search query."""
    engine, conn, _, win = _create_student_window(tmp_path)
    try:
        _pump_events(qapp)

        ultra_name = "เด็กชายปราบดาพิชัยสงครามมหาโยธินณรงค์ฤทธิ์ รัตนโกสินทร์ศิริวัฒนากุลพานิชวิเศษสถิตย์"
        conn.execute("""
            INSERT INTO students (student_id, national_id, prefix, first_name, last_name, full_name, status)
            VALUES (99999, '9999999999999', 'เด็กชาย', 'ปราบดาพิชัยสงครามมหาโยธินณรงค์ฤทธิ์', 'รัตนโกสินทร์ศิริวัฒนากุลพานิชวิเศษสถิตย์', ?, 'active')
        """, (ultra_name,))
        conn.commit()

        search_input = win.findChild(object, "searchInput")
        search_input.setProperty("text", "ปราบดา")
        QMetaObject.invokeMethod(win, "doSearch")
        _pump_events(qapp)

        student_list = win.findChild(object, "studentList")
        assert student_list.property("count") == 1

        # Test extreme search query with Thai unicode characters and symbols
        search_input.setProperty("text", "๛ทดสอบค้นหาภาษาไทยสัญลักษณ์พิเศษ๑๒๓๔๕๖๗๘๙๐!@#$%^&*()_+-=[]{}|;':,.<>?/")
        QMetaObject.invokeMethod(win, "doSearch")
        _pump_events(qapp)
        assert student_list.property("count") == 0
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 5: CirculationDeskView Extreme Input & Status Wrapping
# ---------------------------------------------------------------------------

def test_circulation_desk_view_long_barcode_and_status(qapp, tmp_path):
    """Verify CirculationDeskView actually rejects an overlong unknown barcode after student lookup."""
    engine, conn, _, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)
        conn.execute(
            "INSERT INTO students (student_id, full_name, status) VALUES (55001, 'นักเรียนทดสอบ ยาว', 'active')"
        )
        conn.commit()

        win.findChild(object, "navBtnCirculation").clicked.emit()
        _pump_events(qapp)
        win.findChild(object, "subTabDesk").clicked.emit()
        _pump_events(qapp)
        assert win.findChild(object, "deskView").property("visible") is True

        # Identify student so checkout actually exercises barcode validation
        win.findChild(object, "studentLookupInput").setProperty("text", "55001")
        win.findChild(object, "btnLookupStudent").clicked.emit()
        _pump_events(qapp)
        assert win.property("currentCheckoutStudent") is not None

        barcode_input = win.findChild(object, "barcodeInput")
        long_barcode = "BARCODE-OVERFLOW-" * 10
        barcode_input.setProperty("text", long_barcode)

        win.findChild(object, "btnCheckout").clicked.emit()
        _pump_events(qapp)

        desk_status = win.findChild(object, "deskStatusText")
        status_text = desk_status.property("text")
        assert "ไม่สามารถยืมได้" in status_text
        assert "กรุณาเลือกนักเรียน" not in status_text
        assert desk_status.property("implicitHeight") > 0
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 6: Typography JS Pure Unit Edge Cases (NaN, Null, Zero)
# ---------------------------------------------------------------------------

def test_typography_js_edge_cases(qapp):
    """Directly test Typography.js boundary functions via QML component."""
    engine = QQmlApplicationEngine()
    try:
        engine.addImportPath(os.path.abspath("apps"))
        engine.addImportPath(os.path.abspath("apps/common_qml"))

        qml_snippet = """
        import QtQuick 2.15
        import "Typography.js" as Typography

        Item {
            id: harness
            function runScale(val) {
                return Typography.scale(val);
            }
            function runExtractBaseline(pixelSize, factor) {
                return Typography.extractBaselineSize({ font: { pixelSize: pixelSize } }, factor);
            }
        }
        """
        comp = QQmlComponent(engine)
        qml_url = QUrl.fromLocalFile(os.path.abspath("apps/common_qml/test_harness.qml"))
        comp.setData(qml_snippet.encode("utf-8"), qml_url)
        harness = comp.create()
        assert harness is not None

        s_normal = harness.runScale(14)
        assert s_normal >= 14
        assert harness.runScale(0) == 8
        assert harness.runScale(-10) == 8

        base_high = harness.runExtractBaseline(36, 2.57)
        assert 13 <= base_high <= 15
        base_low = harness.runExtractBaseline(10, 0.5)
        assert 19 <= base_low <= 21
        assert harness.runExtractBaseline(14, 0) == 14
    finally:
        engine.deleteLater()
        _pump_events(qapp, 3)


# ---------------------------------------------------------------------------
# Test 7: AuditLogView Extreme Strings & Scaling
# ---------------------------------------------------------------------------

def test_audit_log_view_extreme_strings_and_scaling(qapp, tmp_path):
    """Verify AuditLogView with ultra-long action and detail logs under typography scaling."""
    engine, conn, _, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)

        long_action = "นำเข้าข้อมูลและปรับปรุงสถานะนักเรียนจำนวนมากเป็นกรณีพิเศษ" * 2
        long_detail = "รายละเอียดการปรับปรุงข้อมูลประวัติการยืม-คืนและแก้ไขยอดค่าปรับค้างชำระของนักเรียนกลุ่มเป้าหมาย" * 4

        from datetime import datetime, timezone
        now_str = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO activity_log (logged_at, actor, action, entity_type, entity_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
            (now_str, "AdminQA", long_action, "Student", 99999, long_detail),
        )
        conn.commit()

        win.findChild(object, "navBtnLogs").clicked.emit()
        _pump_events(qapp)
        log_list = win.findChild(object, "logList")
        assert log_list.property("visible") is True
        assert log_list.property("count") >= 1

        settings = win.findChild(object, "settingsView")
        settings.findChild(object, "fontSizeSlider").setProperty("value", 20)
        settings.findChild(object, "scaleSlider").setProperty("value", 125)
        _pump_events(qapp)
        assert win.property("fontScale") > 1.7

        settings.findChild(object, "btnResetSettings").clicked.emit()
        _pump_events(qapp)
        assert win.property("fontScale") == 1.0
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 8: ExcelImportView Diff & BarcodeConfirm Dialog Delegates
# ---------------------------------------------------------------------------

def test_excel_import_diff_and_barcode_dialogs(qapp, tmp_path):
    """Verify diff delegate in ExcelImportView and barcode confirm delegate in BookActionDialogs."""
    s_engine, s_conn, _, s_win = _create_student_window(tmp_path, db_name="stu_diff.sqlite")
    try:
        _pump_events(qapp)
        stack = s_win.findChild(object, "mainStack")
        _select_student_nav(s_engine, stack, "นำเข้าไฟล์ Excel")
        _pump_events(qapp)

        diff_list = s_win.findChild(object, "diffListView")
        assert diff_list is not None
        assert diff_list.property("visible") is True
        diff_comp = diff_list.property("delegate")
        assert diff_comp is not None

        diff_item = diff_comp.create(s_engine.rootContext())
        assert diff_item is not None
        assert diff_item.property("implicitHeight") >= 36
        diff_item.deleteLater()
    finally:
        _cleanup_window(qapp, s_engine, s_conn, s_win)

    l_engine, l_conn, _, l_win = _create_librarian_window(tmp_path, db_name="lib_bc.sqlite")
    try:
        _pump_events(qapp)
        book_dialogs = l_win.findChild(object, "bookDialogs")
        assert book_dialogs is not None
        bc_dlg = l_win.findChild(object, "barcodeConfirmDialog")
        assert bc_dlg is not None
        bc_comp, _err = QQmlExpression(
            l_engine.rootContext(), book_dialogs, "barcodeConfirmList.delegate"
        ).evaluate()
        assert bc_comp is not None
        bc_item = bc_comp.create(l_engine.rootContext())
        assert bc_item is not None
        assert bc_item.property("implicitHeight") >= 24
        bc_item.deleteLater()
    finally:
        _cleanup_window(qapp, l_engine, l_conn, l_win)


# ---------------------------------------------------------------------------
# Test 9: EditBookDialog Long Strings & Category Updates (through UI dialog)
# ---------------------------------------------------------------------------

def test_edit_book_dialog_long_strings_resiliency(qapp, tmp_path):
    """Verify EditBookDialog UI accepts and persists extreme strings and category assignment."""
    engine, conn, adapter, win = _create_librarian_window(tmp_path)
    try:
        _pump_events(qapp)

        adapter.addCategory("หมวดหมู่วรรณกรรมและปรัชญาประวัติศาสตร์โบราณคดีศึกษา")
        adapter.addBook("ชื่อเรื่องสั้นเดิม", author="ผู้แต่งเดิม", shelf_location="A1", barcodes_csv="1")

        QMetaObject.invokeMethod(
            win,
            "openEditBookDialog",
            Qt.DirectConnection,
            Q_ARG("QVariant", 1),
            Q_ARG("QVariant", "ชื่อเรื่องสั้นเดิม"),
            Q_ARG("QVariant", "ผู้แต่งเดิม"),
            Q_ARG("QVariant", "978-616-00-9999-9"),
            Q_ARG("QVariant", 1),
            Q_ARG("QVariant", "A1"),
            Q_ARG("QVariant", 1),
        )
        _pump_events(qapp)

        edit_dlg = win.findChild(object, "editBookDialog")
        assert edit_dlg is not None and edit_dlg.property("visible") is True

        long_title = "ชื่อหนังสือปรับปรุงใหม่ที่มีขนาดยาวเป็นพิเศษเพื่อทดสอบการรองรับข้อความยาวมาก" * 3
        long_author = "ผู้แต่งปรับปรุงใหม่ศาสตราจารย์เกียรติคุณ" * 2
        long_shelf = "ตู้หนังสือประวัติศาสตร์แถว 99 ชั้น 88 ห้องสมุดกลาง"

        win.findChild(object, "editBookTitleInput").setProperty("text", long_title)
        win.findChild(object, "editBookAuthorInput").setProperty("text", long_author)
        win.findChild(object, "editBookIsbnInput").setProperty("text", "978-616-00-9999-9")
        win.findChild(object, "editBookShelfInput").setProperty("text", long_shelf)
        QMetaObject.invokeMethod(win, "submitEditBook", Qt.DirectConnection)
        _pump_events(qapp)

        book_info = json.loads(adapter.getBook(1))
        assert book_info["title"] == long_title
        assert book_info["author"] == long_author
        assert book_info["shelf_location"] == long_shelf
    finally:
        _cleanup_window(qapp, engine, conn, win)


# ---------------------------------------------------------------------------
# Test 10: Student Search Delegate Idempotency
# ---------------------------------------------------------------------------

def test_student_search_delegate_scaling_and_idempotency(qapp, tmp_path):
    """Verify StudentSearchView delegate grows under active scaling and restores cleanly."""
    engine, conn, _, win = _create_student_window(tmp_path)
    try:
        _pump_events(qapp)

        student_list = win.findChild(object, "studentList")
        del_comp = student_list.property("delegate")

        ctx = QQmlContext(engine.rootContext())
        ctx.setContextProperty("window", win)
        ctx.setContextProperty(
            "model",
            {
                "_empty": False,
                "student_id": 1001,
                "full_name": "นายสมชาย ใจดี",
                "grade_level": 1,
                "room": 1,
                "status": "active",
            },
        )

        del_item = del_comp.create(ctx)
        assert del_item is not None
        h_init = del_item.property("implicitHeight")
        assert h_init >= 48
        del_item.deleteLater()

        # Scale settings to 24px and 150% (~2.57x)
        settings = win.findChild(object, "settingsView")
        settings.findChild(object, "fontSizeSlider").setProperty("value", 24)
        settings.findChild(object, "scaleSlider").setProperty("value", 150)
        _pump_events(qapp)

        del_item_scaled = del_comp.create(ctx)
        assert del_item_scaled is not None
        h_scaled = del_item_scaled.property("implicitHeight")
        assert h_scaled > h_init, f"Expected delegate height to grow: {h_scaled} <= {h_init}"
        del_item_scaled.deleteLater()

        # Reset back to 1.0x and verify restoration
        settings.findChild(object, "btnResetSettings").clicked.emit()
        _pump_events(qapp)
        assert win.property("fontScale") == 1.0
        del_item_reset = del_comp.create(ctx)
        assert del_item_reset is not None
        h_reset = del_item_reset.property("implicitHeight")
        assert abs(h_reset - h_init) <= 2, f"Delegate height drifted after reset: {h_reset} vs {h_init}"
        del_item_reset.deleteLater()
    finally:
        _cleanup_window(qapp, engine, conn, win)
