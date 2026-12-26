"""Tests for core/shared/app_logging.py, crash_hooks.py, and log_diagnostics.py."""
import builtins
import io
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

import pytest

from core.shared import app_logging, crash_hooks, log_diagnostics


@pytest.fixture(autouse=True)
def _reset_logging_state():
    orig_sys, orig_thread = sys.excepthook, threading.excepthook
    yield
    app_logging._clear_managed_handlers()
    logging.getLogger("smte")._smte_app = None  # type: ignore[attr-defined]
    app_logging._active_app_name = None
    crash_hooks._close_crash_log_file()
    sys.excepthook, threading.excepthook = orig_sys, orig_thread
    crash_hooks._qt_handler_installed = False
    try:
        from PySide6.QtCore import qInstallMessageHandler

        qInstallMessageHandler(None)
    except ImportError:
        pass


def test_setup_app_logging_namespaces_and_caplog(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    logger = app_logging.setup_app_logging("SMTE-CoreTest", install_hooks=False)
    assert logger.propagate is False and app_logging.get_active_app_name() == "SMTE-CoreTest"
    for ns in ("apps", "core", "data"):
        ns_logger = logging.getLogger(ns)
        assert ns_logger.propagate is True
        assert any(isinstance(h, logging.handlers.RotatingFileHandler) for h in ns_logger.handlers)
    with caplog.at_level(logging.INFO):
        logging.getLogger("apps.sample").info("app event")
        logging.getLogger("core.sample").warning("core warn")
        logging.getLogger("data.sample").error("data err")
    assert all(any(s in m for m in caplog.messages) for s in ("app event", "core warn", "data err"))
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert all(s in text for s in ("app event", "core warn", "data err"))


def test_setup_app_logging_guards_none_stderr_and_switches_apps(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path / name)
    monkeypatch.setattr(sys, "stderr", None)
    app_logging.setup_app_logging("AppA", install_hooks=False)
    smte = logging.getLogger("smte")
    managed_a = [h for h in smte.handlers if getattr(h, "_smte_managed", False)]
    assert len(managed_a) == 1 and isinstance(managed_a[0], logging.handlers.RotatingFileHandler)
    app_logging.setup_app_logging("AppB", install_hooks=False)
    managed_b = [h for h in smte.handlers if getattr(h, "_smte_managed", False)]
    assert app_logging.get_active_app_name() == "AppB" and len(managed_b) == 1
    assert str(tmp_path / "AppB" / "app.log") == managed_b[0].baseFilename


def test_log_exception_writes_traceback(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    app_logging.setup_app_logging("SMTE-ExcTest", install_hooks=False)
    try:
        raise ValueError("bad input value")
    except ValueError as exc:
        app_logging.log_exception("core.test", "while parsing", exc)
    app_logging.log_exception("core.test", "non-exc", "plain text")  # type: ignore[arg-type]
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "while parsing: bad input value" in text
    assert "Traceback (most recent call last):" in text and "ValueError: bad input value" in text
    assert "non-exc: 'plain text'" in text


def test_exception_hooks_idempotent_and_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    app_logging.setup_app_logging("SMTE-HookTest", install_hooks=False)
    prev_calls = []
    monkeypatch.setattr(sys, "excepthook", lambda t, v, tb: (prev_calls.append(v), 1 / 0))
    crash_hooks.install_exception_hooks()
    wrapped = sys.excepthook
    crash_hooks.install_exception_hooks()
    assert sys.excepthook is wrapped
    try:
        raise RuntimeError("boom main")
    except RuntimeError as exc:
        sys.excepthook(type(exc), exc, exc.__traceback__)
    assert len(prev_calls) == 1
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "CRITICAL smte.crash: Unhandled exception" in text and "RuntimeError: boom main" in text


def test_threading_excepthook_logs_worker_thread_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    app_logging.setup_app_logging("SMTE-ThreadHook", install_hooks=False)
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    crash_hooks.install_exception_hooks()
    t = threading.Thread(target=lambda: (_ for _ in ()).throw(KeyError("missing key")), name="bg-worker")
    t.start()
    t.join(timeout=2.0)
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "CRITICAL smte.crash: Unhandled thread exception in bg-worker" in text
    assert "KeyError: 'missing key'" in text


def test_enable_faulthandler_reopens_and_handles_missing_fileno(tmp_path, monkeypatch, caplog):
    crash_hooks.enable_faulthandler(tmp_path / "fh1")
    first_handle = crash_hooks._crash_log_file
    assert first_handle is not None and not first_handle.closed and (tmp_path / "fh1" / "crash.log").exists()
    crash_hooks.enable_faulthandler(tmp_path / "fh2")
    assert first_handle.closed and crash_hooks._crash_log_file is not None
    monkeypatch.setattr(Path, "open", lambda self, *a, **kw: io.StringIO())
    with caplog.at_level(logging.WARNING, logger="smte.crash"):
        crash_hooks.enable_faulthandler(tmp_path / "fh2")
    assert any("faulthandler unavailable" in m for m in caplog.messages)
    caplog.clear()
    monkeypatch.setattr(Path, "mkdir", lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError("ro")))
    with caplog.at_level(logging.WARNING, logger="smte.crash"):
        crash_hooks.enable_faulthandler(tmp_path / "blocked")
    assert any("Failed to open crash.log" in m for m in caplog.messages)


def test_qt_logging_routes_messages_and_qml_warnings(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    app_logging.setup_app_logging("SMTE-QtTest", install_hooks=False)
    from PySide6.QtCore import qCritical, qDebug, qWarning
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    _ = QGuiApplication.instance() or QGuiApplication([])
    engine = QQmlApplicationEngine()
    app_logging.install_qt_logging(engine)
    app_logging.install_qt_logging(engine)
    qDebug("qt debug msg")
    qWarning("qt warn msg")
    qCritical("qt critical msg")
    bad_qml = tmp_path / "Broken.qml"
    bad_qml.write_text("import QtQuick 2.15\nNonExistentType {}\n", encoding="utf-8")
    engine.load(str(bad_qml))
    text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert all(s in text for s in ("DEBUG smte.qt: qt debug msg", "WARNING smte.qt: qt warn msg", "ERROR smte.qt: qt critical msg", "QML warning:"))


def test_qt_hooks_safe_without_pyside6(monkeypatch):
    real_import = builtins.__import__
    monkeypatch.setattr(
        builtins,
        "__import__",
        lambda name, *a, **kw: (_ for _ in ()).throw(ImportError("no qt")) if name.startswith("PySide6") else real_import(name, *a, **kw),
    )
    crash_hooks.install_qt_message_handler()
    assert crash_hooks._qt_handler_installed is False

    connected = []

    class _FakeSignal:
        def connect(self, fn):
            connected.append(fn)

    class _FakeEngine:
        warnings = _FakeSignal()

    eng = _FakeEngine()
    crash_hooks.connect_qml_engine_warnings(eng)
    assert len(connected) == 1
    assert getattr(eng, "_smte_warnings_connected", False) is True
    crash_hooks.connect_qml_engine_warnings(eng)
    assert len(connected) == 1
    crash_hooks.connect_qml_engine_warnings(None)


def test_read_diagnostic_logs_multiline_newest_first_and_errors_only(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, "get_app_log_dir", lambda name: tmp_path)
    monkeypatch.setattr(log_diagnostics, "get_app_log_dir", lambda name: tmp_path)
    app_logging.setup_app_logging("SMTE-Diag", install_hooks=False)
    (tmp_path / "app.log").write_text(
        "2026-12-03 10:00:00 INFO smte.boot: started\n"
        "2026-12-03 10:00:01 WARNING smte.qt: minor warn\n"
        "2026-12-03 10:00:02 ERROR smte.crash: Unhandled exception\n"
        "Traceback (most recent call last):\nRuntimeError: fatal\n"
        "2026-12-03 10:00:05 CRITICAL smte.lan: socket down\n",
        encoding="utf-8",
    )
    (tmp_path / "crash.log").write_text("Fatal Python error: Segfault\n", encoding="utf-8")
    res = log_diagnostics.read_diagnostic_logs(max_lines=10, errors_only=False)
    assert res["ok"] is True and res["data"]["crash_excerpt"] == "Fatal Python error: Segfault"
    entries = res["data"]["entries"]
    assert [e["level"] for e in entries] == ["CRITICAL", "ERROR", "WARNING", "INFO"]
    assert "RuntimeError: fatal" in entries[1]["message"]
    err_only = log_diagnostics.read_diagnostic_logs(max_lines=1, errors_only=True)
    assert len(err_only["data"]["entries"]) == 1 and err_only["data"]["entries"][0]["level"] == "CRITICAL"


def test_read_diagnostic_logs_missing_and_oserror(tmp_path, monkeypatch):
    monkeypatch.setattr(log_diagnostics, "get_app_log_dir", lambda name: tmp_path)
    res = log_diagnostics.read_diagnostic_logs("SMTE-Missing")
    assert res["ok"] is True and res["data"]["entries"] == [] and res["data"]["crash_excerpt"] == ""
    (tmp_path / "app.log").write_text("2026-12-03 10:00:00 INFO smte: ok\n", encoding="utf-8")
    monkeypatch.setattr(Path, "read_text", lambda *a, **kw: (_ for _ in ()).throw(OSError("denied")))
    err = log_diagnostics.read_diagnostic_logs("SMTE-Missing")
    assert err["ok"] is False and "denied" in err["error"]


def test_open_log_folder_cross_platform_and_error_safe(tmp_path, monkeypatch):
    monkeypatch.setattr(log_diagnostics, "get_app_log_dir", lambda name: tmp_path)
    launched, started = [], []
    monkeypatch.setattr(log_diagnostics.subprocess, "Popen", lambda cmd: launched.append(cmd))
    monkeypatch.setattr(log_diagnostics.os, "startfile", lambda p: started.append(p), raising=False)
    for plat in ("darwin", "linux", "win32"):
        monkeypatch.setattr(sys, "platform", plat)
        assert log_diagnostics.open_log_folder("SMTE-Open") == {"ok": True, "path": str(tmp_path), "error": None}
    assert launched == [["open", str(tmp_path)], ["xdg-open", str(tmp_path)]] and started == [str(tmp_path)]
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(log_diagnostics.subprocess, "Popen", lambda cmd: (_ for _ in ()).throw(FileNotFoundError("missing")))
    monkeypatch.setattr(log_diagnostics, "_try_qt_open", lambda p: False)
    fail = log_diagnostics.open_log_folder("SMTE-Open")
    assert fail["ok"] is False and fail["path"] == str(tmp_path) and "missing" in fail["error"]
