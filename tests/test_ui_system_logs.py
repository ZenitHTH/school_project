"""
tests/test_ui_system_logs.py
Tests the shared in-app System/Crash Log Viewer in AuditLogView.qml + SystemLogPanel.qml
and the Diagnostics footer card in SettingsView.qml.
"""
import json
import os
import sys
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlContext, QQmlProperty
from PySide6.QtQuickControls2 import QQuickStyle


@pytest.fixture(scope="session")
def qapp():
    QQuickStyle.setStyle("Fusion")
    return QGuiApplication.instance() or QGuiApplication(sys.argv)


def _pump(app, n=8):
    for _ in range(n):
        app.processEvents()


class MockLogAdapter(QObject):
    def __init__(self, crash_excerpt="Traceback (most recent call last):\nRuntimeError: boom"):
        super().__init__()
        self.calls = []
        self.open_calls = 0
        self.info_calls = 0
        self.crash_excerpt = crash_excerpt
        self.all_entries = [
            {
                "timestamp": "2026-12-03 10:00:01",
                "level": "CRITICAL",
                "logger": "crash",
                "message": "Unhandled exception in circulation worker",
                "raw": "2026-12-03 10:00:01 CRITICAL [crash] Unhandled exception",
            },
            {
                "timestamp": "2026-12-03 10:00:02",
                "level": "ERROR",
                "logger": "lan.client",
                "message": "Connection refused to 192.168.1.50:8765",
                "raw": "2026-12-03 10:00:02 ERROR [lan.client] Connection refused",
            },
            {
                "timestamp": "2026-12-03 10:00:03",
                "level": "WARNING",
                "logger": "qt",
                "message": "Binding loop detected on implicitHeight",
                "raw": "2026-12-03 10:00:03 WARNING [qt] Binding loop",
            },
            {
                "timestamp": "2026-12-03 10:00:04",
                "level": "INFO",
                "logger": "app",
                "message": "Application initialized successfully",
                "raw": "2026-12-03 10:00:04 INFO [app] Application initialized",
            },
        ]

    @Slot(result=str)
    def getLogInfo(self):
        self.info_calls += 1
        return json.dumps({
            "ok": True,
            "data": {
                "app_name": "SMTE-Test",
                "log_dir": "/tmp/smte_logs",
                "app_log": "/tmp/smte_logs/app.log",
                "crash_log": "/tmp/smte_logs/crash.log",
            },
        })

    @Slot(int, bool, result=str)
    def getSystemLogs(self, max_lines, errors_only):
        self.calls.append((max_lines, errors_only))
        entries = (
            [e for e in self.all_entries if e["level"] in ("CRITICAL", "ERROR")]
            if errors_only
            else list(self.all_entries)
        )
        return json.dumps({
            "ok": True,
            "data": {
                "app_log_path": "/tmp/smte_logs/app.log",
                "crash_log_path": "/tmp/smte_logs/crash.log",
                "log_dir": "/tmp/smte_logs",
                "entries": entries[:max_lines],
                "crash_excerpt": self.crash_excerpt,
            },
        })

    @Slot(result=str)
    def openLogFolder(self):
        self.open_calls += 1
        return json.dumps({"ok": True, "path": "/tmp/smte_logs", "error": None})


def _load_audit_window(qapp, context_name=None, adapter=None):
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda ws: warnings.extend([w.toString() for w in ws]))
    engine.addImportPath(os.path.abspath("apps"))
    engine.addImportPath(os.path.abspath("apps/common_qml"))
    if context_name and adapter is not None:
        engine.rootContext().setContextProperty(context_name, adapter)

    harness_qml = """
    import QtQuick 2.15
    import QtQuick.Controls 2.15
    import common_qml 1.0

    ApplicationWindow {
        id: win
        visible: true
        width: 960
        height: 700
        property alias auditView: auditView
        function verifyAliases() {
            return auditView.logList !== null && auditView.logModel !== null
        }
        function appendAuditRow(loggedAt, action, detail) {
            auditView.logModel.append({logged_at: loggedAt, action: action, detail: detail})
        }
        AuditLogView {
            id: auditView
            objectName: "auditView"
            anchors.fill: parent
        }
    }
    """
    engine.loadData(harness_qml.encode("utf-8"), QUrl.fromLocalFile(os.path.abspath("apps/common_qml/test_audit_harness.qml")))
    assert len(engine.rootObjects()) > 0, f"QML load errors: {warnings}"
    win = engine.rootObjects()[0]
    audit = win.findChild(QObject, "auditView")
    _pump(qapp)
    return engine, win, audit, warnings


def test_audit_log_view_backward_compat_and_no_adapter(qapp):
    engine, win, root, warnings = _load_audit_window(qapp)
    assert root.property("title") == "บันทึกประวัติกิจกรรม (Audit Log)"
    root.setProperty("title", "Custom Audit")
    assert root.property("title") == "Custom Audit"

    log_list = root.findChild(QObject, "logList")
    log_model = root.findChild(QObject, "logModel")
    assert log_list is not None and log_model is not None
    assert QQmlProperty(root, "logList").isValid()
    assert QQmlProperty(root, "logModel").isValid()
    assert win.verifyAliases() is True

    win.appendAuditRow("2026-12-03T10:00:00", "LOGIN", "Admin signed in")
    _pump(qapp)
    assert log_model.property("count") == 1

    # Switching to System Logs without an adapter must not raise QML errors
    tab_sys = root.findChild(QObject, "tabSystemLogs")
    assert tab_sys is not None
    tab_sys.clicked.emit()
    _pump(qapp)
    ref_errors = [w for w in warnings if "ReferenceError" in w or "TypeError" in w]
    assert not ref_errors, f"Unexpected QML errors: {ref_errors}"
    win.close()


def test_system_logs_tab_populates_entries_and_crash_banner(qapp):
    adapter = MockLogAdapter()
    engine, win, root, warnings = _load_audit_window(qapp, "librarianAdmin", adapter)

    tab_sys = root.findChild(QObject, "tabSystemLogs")
    assert tab_sys is not None
    tab_sys.clicked.emit()
    _pump(qapp)

    assert adapter.calls == [(250, False)]
    sys_model = root.findChild(QObject, "systemLogModel")
    assert sys_model is not None
    assert sys_model.property("count") == 4

    path_text = root.findChild(QObject, "systemLogPathText")
    assert "/tmp/smte_logs/app.log" in path_text.property("text")

    crash_banner = root.findChild(QObject, "crashAlertBanner")
    crash_excerpt = root.findChild(QObject, "crashExcerptText")
    assert crash_banner.property("visible") is True
    assert "RuntimeError: boom" in crash_excerpt.property("text")

    # Render a frame and verify severity badge styling + dynamic heights across levels
    win.grabWindow()
    _pump(qapp)
    sys_list = root.findChild(QObject, "systemLogList")
    del_comp = sys_list.property("delegate")
    expected_colors = {
        "CRITICAL": "#fee2e2",
        "ERROR": "#fee2e2",
        "WARNING": "#fef3c7",
        "INFO": "#f1f5f9",
        "DEBUG": "#f1f5f9",
    }
    for lvl, expected_hex in expected_colors.items():
        ctx = QQmlContext(engine.rootContext())
        ctx.setContextProperty("index", 0)
        ctx.setContextProperty("model", {
            "timestamp": "2026-12-03 10:00:01",
            "level": lvl,
            "logger": "test",
            "message": "Sample message for " + lvl,
            "raw": "",
        })
        row = del_comp.create(ctx)
        assert row is not None
        assert row.property("implicitHeight") >= 48
        badge = row.findChild(QObject, "severityBadge")
        assert badge is not None
        assert badge.property("color").name().lower() == expected_hex

    ref_errors = [w for w in warnings if "ReferenceError" in w or "TypeError" in w]
    assert not ref_errors, f"Unexpected QML errors: {ref_errors}"
    win.close()


def test_system_logs_empty_crash_banner_hidden(qapp):
    adapter = MockLogAdapter(crash_excerpt="   \n  ")
    engine, win, root, _ = _load_audit_window(qapp, "studentAdmin", adapter)

    root.findChild(QObject, "tabSystemLogs").clicked.emit()
    _pump(qapp)

    crash_banner = root.findChild(QObject, "crashAlertBanner")
    assert crash_banner.property("visible") is False
    win.close()


def test_system_logs_errors_only_toggle_refresh_and_open_folder(qapp):
    adapter = MockLogAdapter()
    engine, win, root, _ = _load_audit_window(qapp, "librarianAdmin", adapter)

    root.findChild(QObject, "tabSystemLogs").clicked.emit()
    _pump(qapp)
    sys_model = root.findChild(QObject, "systemLogModel")
    assert sys_model.property("count") == 4

    chk = root.findChild(QObject, "chkErrorsOnly")
    assert chk is not None and chk.property("checked") is False
    chk.setProperty("checked", True)
    _pump(qapp)

    assert adapter.calls[-1] == (250, True)
    assert sys_model.property("count") == 2

    btn_refresh = root.findChild(QObject, "btnRefreshSystemLogs")
    assert btn_refresh is not None
    btn_refresh.clicked.emit()
    _pump(qapp)
    assert adapter.calls[-1] == (250, True)
    assert len(adapter.calls) == 3

    btn_open = root.findChild(QObject, "btnOpenLogFolder")
    assert btn_open is not None
    btn_open.clicked.emit()
    _pump(qapp)
    assert adapter.open_calls == 1
    banner = root.findChild(QObject, "systemLogFeedbackBanner")
    assert "/tmp/smte_logs" in banner.property("text")
    win.close()


def test_settings_view_diagnostics_card_visibility_and_open_folder(qapp):
    # Without adapter: card stays hidden cleanly
    eng_no = QQmlApplicationEngine()
    eng_no.addImportPath(os.path.abspath("apps"))
    eng_no.addImportPath(os.path.abspath("apps/common_qml"))
    eng_no.load(os.path.abspath("apps/common_qml/SettingsView.qml"))
    root_no = eng_no.rootObjects()[0]
    _pump(qapp)
    assert root_no.findChild(QObject, "settingsDiagnosticsCard").property("visible") is False

    # With boothAdapter exposing getLogInfo & openLogFolder: card is visible & interactive
    adapter = MockLogAdapter()
    eng_yes = QQmlApplicationEngine()
    eng_yes.addImportPath(os.path.abspath("apps"))
    eng_yes.addImportPath(os.path.abspath("apps/common_qml"))
    eng_yes.rootContext().setContextProperty("boothAdapter", adapter)
    eng_yes.load(os.path.abspath("apps/common_qml/SettingsView.qml"))
    root_yes = eng_yes.rootObjects()[0]
    _pump(qapp)

    card = root_yes.findChild(QObject, "settingsDiagnosticsCard")
    path_lbl = root_yes.findChild(QObject, "settingsLogPathText")
    btn_open = root_yes.findChild(QObject, "btnSettingsOpenLogFolder")
    assert card.property("visible") is True
    assert adapter.info_calls == 1
    assert "/tmp/smte_logs" in path_lbl.property("text")

    btn_open.clicked.emit()
    _pump(qapp)
    assert adapter.open_calls == 1
    status_lbl = root_yes.findChild(QObject, "settingsDiagnosticsStatusText")
    assert status_lbl.property("visible") is True
    assert "/tmp/smte_logs" in status_lbl.property("text")
