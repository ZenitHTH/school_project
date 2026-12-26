"""Tests for app/Qt logging wiring, SettingsAdapterMixin diagnostic slots, and error logging."""

import http.client
import importlib
import json
import logging
import os
import sqlite3
import sys
import types
from typing import Any, Dict, List

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from apps.booth_app.adapters.booth_adapter import BoothAdapter
from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter
from apps.student_management_app.adapters import roster_import_helper
from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter
from core.network.lan_client import BoothLanClient
from core.network.lan_manager import LanServiceManager
from core.network.lan_server import BoothLanServer
from core.shared import settings_adapter_mixin
from data.db import get_connection
from data.migrate import apply_migrations


def _make_fake_diagnostics(calls: List[tuple]) -> types.ModuleType:
    mod = types.ModuleType("core.shared.log_diagnostics")

    def get_active_app_name():
        return None

    def get_log_paths(app_name=None):
        calls.append(("paths", app_name))
        return {
            "app_name": app_name or "SMTE",
            "log_dir": "/tmp/smte-logs",
            "app_log": "/tmp/smte-logs/app.log",
            "crash_log": "/tmp/smte-logs/crash.log",
        }

    def read_diagnostic_logs(app_name=None, max_lines=300, errors_only=False):
        calls.append(("read", app_name, max_lines, errors_only))
        return {
            "ok": True,
            "data": {
                "app_name": app_name or "SMTE",
                "log_dir": "/tmp/smte-logs",
                "app_log_path": "/tmp/smte-logs/app.log",
                "crash_log_path": "/tmp/smte-logs/crash.log",
                "entries": [
                    {
                        "timestamp": "2026-12-03 10:00:00",
                        "level": "ERROR",
                        "logger": "smte.test",
                        "message": "boom",
                        "raw": "2026-12-03 10:00:00 ERROR smte.test: boom",
                    }
                ],
                "crash_excerpt": "",
            },
            "error": None,
        }

    def open_log_folder(app_name=None):
        calls.append(("open", app_name))
        return {"ok": True, "path": "/tmp/smte-logs", "error": None}

    mod.get_active_app_name = get_active_app_name  # type: ignore[attr-defined]
    mod.get_log_paths = get_log_paths  # type: ignore[attr-defined]
    mod.read_diagnostic_logs = read_diagnostic_logs  # type: ignore[attr-defined]
    mod.open_log_folder = open_log_folder  # type: ignore[attr-defined]
    return mod


# ---------------------------------------------------------------------------
# 1. All 3 main.py entrypoints wire setup_app_logging & install_qt_logging
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "module_path,expected_app_name,extra_env",
    [
        ("apps.librarian_management_app.main", "SMTE-LibrarianManagement", "LIBRARY_DB_PATH"),
        ("apps.student_management_app.main", "SMTE-StudentManagement", "STUDENT_DB_PATH"),
        ("apps.booth_app.main", "SMTE-Booth", None),
    ],
)
def test_main_wires_setup_app_logging_and_logs_fatal_error(
    module_path, expected_app_name, extra_env, tmp_path, monkeypatch, caplog
):
    mod = importlib.import_module(module_path)
    calls: List[str] = []
    monkeypatch.setattr(mod, "setup_app_logging", lambda name: calls.append(name))
    monkeypatch.setattr(sys, "argv", ["main.py", "--cli"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    if extra_env:
        monkeypatch.setenv(extra_env, str(tmp_path / "app.sqlite"))
    if module_path == "apps.booth_app.main":
        monkeypatch.setattr(mod, "resolve_booth_lan_config", lambda *_a, **_kw: {"host": "", "port": 8765, "token": "t"})
        monkeypatch.setattr(mod, "get_default_db_path", lambda *_a: tmp_path / "booth_config.json")
        mod.main()
    else:
        mod.main()
    assert calls == [expected_app_name]

    # Unexpected crash inside main() is logged at CRITICAL and re-raised
    if module_path == "apps.booth_app.main":
        monkeypatch.setattr(mod, "resolve_booth_lan_config", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")))
    else:
        monkeypatch.setattr(mod, "get_connection", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level(logging.CRITICAL, logger="smte"):
        with pytest.raises(RuntimeError, match="boom"):
            mod.main()
    assert any("Unhandled fatal error" in r.message for r in caplog.records)


def test_librarian_gui_wires_install_qt_logging_and_logs_empty_root(tmp_path, monkeypatch, caplog):
    from PySide6 import QtQml
    from apps.librarian_management_app import main as lib_main

    events: List[str] = []

    class FakeEngine:
        def load(self, qml_file):
            events.append(f"load:{qml_file}")

        def rootObjects(self):
            return []

    class FakeApp:
        def exec(self):
            return 0

    class FakeLanMgr:
        lan_server = None

        def stop(self):
            events.append("lan_stop")

    conn = get_connection(str(tmp_path / "lib.sqlite"), pin="123456", check_same_thread=False)
    try:
        apply_migrations(conn)
        monkeypatch.setattr(lib_main, "_create_lan_manager", lambda c: FakeLanMgr())
        monkeypatch.setattr(lib_main, "_create_qt_app", lambda: FakeApp())
        monkeypatch.setattr(lib_main, "_create_qml_engine", lambda a: (FakeEngine(), "/fake/lib/Main.qml"))
        monkeypatch.setattr(lib_main, "install_qt_logging", lambda eng: events.append(f"qt_log:{type(eng).__name__}"))

        with caplog.at_level(logging.CRITICAL, logger="smte.librarian"):
            rc = lib_main._run_gui_mode(conn)

        assert rc == -1
        assert events[:2] == ["qt_log:FakeEngine", "load:/fake/lib/Main.qml"]
        assert "lan_stop" in events
        assert any("/fake/lib/Main.qml" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_student_gui_wires_install_qt_logging_and_logs_empty_root(tmp_path, monkeypatch, caplog):
    from PySide6 import QtGui, QtQml, QtQuickControls2
    from apps.student_management_app import main as stu_main

    events: List[str] = []

    class FakeCtx:
        def setContextProperty(self, *_a):
            pass

    class FakeEngine:
        def rootContext(self):
            return FakeCtx()

        def addImportPath(self, *_a):
            pass

        def load(self, qml_file):
            events.append(f"load:{qml_file}")

        def rootObjects(self):
            return []

    class FakeApp:
        def __init__(self, *_a):
            pass

        def setApplicationVersion(self, *_a):
            pass

        def exec(self):
            return 0

    conn = get_connection(str(tmp_path / "stu.sqlite"), pin="123456")
    try:
        apply_migrations(conn)
        adapter = StudentAdminAdapter(conn)
        monkeypatch.setattr(QtGui, "QGuiApplication", FakeApp)
        monkeypatch.setattr(QtQml, "QQmlApplicationEngine", FakeEngine)
        monkeypatch.setattr(QtQuickControls2.QQuickStyle, "setStyle", lambda *_a: None)
        monkeypatch.setattr("core.shared.mock_qt.apply_app_icon", lambda *_a: None)
        monkeypatch.setattr("core.shared.mock_qt.register_startup_fonts", lambda *_a: [])
        monkeypatch.setattr(stu_main, "_resolve_qml_paths", lambda: ("/fake/common", "/fake/stu/Main.qml"))
        monkeypatch.setattr(stu_main, "install_qt_logging", lambda eng: events.append(f"qt_log:{type(eng).__name__}"))

        with caplog.at_level(logging.CRITICAL, logger="smte.student"):
            rc = stu_main._run_gui_mode(conn, adapter)

        assert rc == -1
        assert events == ["qt_log:FakeEngine", "load:/fake/stu/Main.qml"]
        assert any("/fake/stu/Main.qml" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_booth_gui_wires_install_qt_logging_and_logs_empty_root(tmp_path, monkeypatch, caplog):
    from PySide6 import QtQml
    from apps.booth_app import main as booth_main

    events: List[str] = []

    class FakeCtx:
        def setContextProperty(self, *_a):
            pass

    class FakeEngine:
        def rootContext(self):
            return FakeCtx()

        def addImportPath(self, *_a):
            pass

        def load(self, qml_file):
            events.append(f"load:{qml_file}")

        def rootObjects(self):
            return []

    class FakeApp:
        def exec(self):
            return 0

    client = BoothLanClient(host="127.0.0.1", port=8765, token="t")
    adapter = BoothAdapter(client=client, config_path=str(tmp_path / "cfg.json"))
    monkeypatch.setattr(booth_main, "_create_qt_app", lambda: FakeApp())
    monkeypatch.setattr(QtQml, "QQmlApplicationEngine", FakeEngine)
    monkeypatch.setattr(booth_main, "install_qt_logging", lambda eng: events.append(f"qt_log:{type(eng).__name__}"))

    with caplog.at_level(logging.CRITICAL, logger="smte.booth"):
        rc = booth_main._run_qt_app(adapter)

    adapter.close()
    assert rc == -1
    assert events[0] == "qt_log:FakeEngine"
    assert events[1].startswith("load:") and events[1].endswith("Main.qml")
    assert any("Failed to load QML root object" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# 2. SettingsAdapterMixin diagnostic slots across all 3 adapters
# ---------------------------------------------------------------------------


def test_all_adapters_expose_diagnostic_log_slots(tmp_path, monkeypatch):
    calls: List[tuple] = []
    fake_diag = _make_fake_diagnostics(calls)
    monkeypatch.setitem(sys.modules, "core.shared.log_diagnostics", fake_diag)
    monkeypatch.setattr(settings_adapter_mixin, "_log_diagnostics", fake_diag)

    lib_conn = get_connection(str(tmp_path / "l.sqlite"), pin="123456")
    stu_conn = get_connection(str(tmp_path / "s.sqlite"), pin="123456")
    apply_migrations(lib_conn)
    apply_migrations(stu_conn)

    adapters = [
        (LibrarianAdminAdapter(lib_conn), "SMTE-LibrarianManagement"),
        (StudentAdminAdapter(stu_conn), "SMTE-StudentManagement"),
        (BoothAdapter(client=BoothLanClient(host="127.0.0.1", port=8765, token="t")), "SMTE-Booth"),
    ]
    try:
        for adapter, expected_app in adapters:
            info = json.loads(adapter.getLogInfo())
            assert info["ok"] is True
            assert info["data"]["app_name"] == expected_app

            logs = json.loads(adapter.getSystemLogs(250, True))
            assert logs["ok"] is True
            assert logs["data"]["entries"][0]["level"] == "ERROR"

            opened = json.loads(adapter.openLogFolder())
            assert opened == {"ok": True, "path": "/tmp/smte-logs", "error": None}

        for expected_app in ("SMTE-LibrarianManagement", "SMTE-StudentManagement", "SMTE-Booth"):
            assert ("paths", expected_app) in calls
            assert ("read", expected_app, 250, True) in calls
            assert ("open", expected_app) in calls
    finally:
        adapters[2][0].close()
        lib_conn.close()
        stu_conn.close()


def test_diagnostic_slots_handle_errors_cleanly(tmp_path, monkeypatch, caplog):
    bad_diag = types.ModuleType("core.shared.log_diagnostics")

    def _boom(*_a, **_kw):
        raise OSError("disk unavailable")

    bad_diag.get_active_app_name = lambda: None  # type: ignore[attr-defined]
    bad_diag.get_log_paths = _boom  # type: ignore[attr-defined]
    bad_diag.read_diagnostic_logs = _boom  # type: ignore[attr-defined]
    bad_diag.open_log_folder = _boom  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "core.shared.log_diagnostics", bad_diag)
    monkeypatch.setattr(settings_adapter_mixin, "_log_diagnostics", bad_diag)

    conn = get_connection(str(tmp_path / "err.sqlite"), pin="123456")
    adapter = StudentAdminAdapter(conn)
    try:
        with caplog.at_level(logging.ERROR, logger="smte.diagnostics"):
            info = json.loads(adapter.getLogInfo())
            logs = json.loads(adapter.getSystemLogs(100, False))
            opened = json.loads(adapter.openLogFolder())
        assert info["ok"] is False and "disk unavailable" in info["error"]
        assert logs["ok"] is False and "disk unavailable" in logs["error"]
        assert opened["ok"] is False and "disk unavailable" in opened["error"]
        assert len(caplog.records) >= 3
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Adapter, importer, and LAN error catches emit smte.* log records
# ---------------------------------------------------------------------------


def test_roster_import_helper_uses_smte_logger_and_logs_errors(tmp_path, caplog):
    assert roster_import_helper.logger.name == "smte.student.importer"
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE activity_log (id INTEGER PRIMARY KEY, logged_at TEXT, actor TEXT, "
        "action TEXT, entity_type TEXT, entity_id TEXT, detail TEXT)"
    )
    try:
        with caplog.at_level(logging.WARNING, logger="smte.student.importer"):
            roster_import_helper._record_import_sync_state(conn, "/tmp/x.xlsx", "Admin")
            res = roster_import_helper.execute_safe_roster_import(
                conn, str(tmp_path / "missing.xlsx"), "Admin"
            )
        assert res["ok"] is False
        assert any("Failed to record first_launch_done" in r.message for r in caplog.records)
        assert any("Roster validation failed" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_adapter_error_boundaries_emit_logs(tmp_path, caplog):
    lib_conn = get_connection(str(tmp_path / "lib.sqlite"), pin="123456")
    stu_conn = get_connection(str(tmp_path / "stu.sqlite"), pin="123456")
    booth_conn = get_connection(str(tmp_path / "booth.sqlite"), pin="123456")
    lib_adapter = LibrarianAdminAdapter(lib_conn)
    stu_adapter = StudentAdminAdapter(stu_conn)
    booth_adapter = BoothAdapter(conn=booth_conn)
    lib_conn.close()
    stu_conn.close()
    booth_conn.close()

    with caplog.at_level(logging.WARNING, logger="smte"):
        assert lib_adapter.isFirstLaunch() is False
        assert json.loads(lib_adapter.getCategories()) == []
        assert stu_adapter.isFirstLaunch() is False
        assert booth_adapter.isDatabaseEmpty() is True

    names = {r.name for r in caplog.records}
    assert "smte.librarian" in names
    assert "smte.student" in names
    assert "smte.booth" in names


def test_lan_manager_and_server_log_failures_and_http_500(tmp_path, monkeypatch, caplog):
    conn = get_connection(str(tmp_path / "lan.sqlite"), pin="123456", check_same_thread=False)
    apply_migrations(conn)

    # 1. LanServiceManager logs invalid config & start bind error
    mgr = LanServiceManager(conn, config_path=str(tmp_path / "lan_cfg.json"))
    with caplog.at_level(logging.WARNING, logger="smte.lan"):
        bad = mgr.apply_config(True, 0, 8766, "tok")
        assert bad["ok"] is False

    class FailingServer:
        def __init__(self, *_a, **_kw):
            pass

        def start(self):
            raise OSError("address already in use")

        def stop(self):
            pass

    monkeypatch.setattr("core.network.lan_manager.BoothLanServer", FailingServer)
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="smte.lan"):
        assert mgr.start() is False
    assert any("Failed to start LAN services" in r.message for r in caplog.records)

    # 2. BoothLanServer logs unhandled handler exception as 500 + handle_health failure
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    try:
        monkeypatch.setattr(server, "handle_students", lambda _q: (_ for _ in ()).throw(RuntimeError("db crashed")))
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="smte.lan"):
            http_conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=3.0)
            http_conn.request("GET", "/api/students?q=1", headers={"X-Booth-Token": "tok"})
            resp = http_conn.getresponse()
            body = json.loads(resp.read().decode("utf-8"))
            http_conn.close()
        assert resp.status == 500
        assert body == {"ok": False, "error": "Internal server error"}
        assert any("Unhandled error in LAN GET" in r.message for r in caplog.records)
    finally:
        server.stop()

    conn.close()
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="smte.lan"):
        res = server.handle_health()
    assert res["empty"] is True
    assert any("LAN health check DB query failed" in r.message for r in caplog.records)
