"""Tests for Rust-style catch_result and Qt @Slot boundary decorators."""
from __future__ import annotations

import inspect, json, logging, os, sqlite3, sys
import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QObject, QUrl, Qt, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent

from core.shared.result import Err, Ok, Result
from core.shared.result_guards import (
    catch_result, inspect_qt_slot_safety, safe_slot_bool, safe_slot_dict,
    safe_slot_int, safe_slot_list, safe_slot_result, safe_slot_value, safe_slot_void,
)

_QML_SRC = b"""import QtQuick 2.15
QtObject {
    property string resVal: bridge.saveAction("k")
    property string listVal: bridge.listItems()
    property string dictVal: bridge.getDetails()
    property bool boolVal: bridge.isReady()
    property int intVal: bridge.countItems()
    Component.onCompleted: bridge.refresh()
}"""


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QGuiApplication.instance() or QGuiApplication(sys.argv)


def test_catch_result_ok_and_wraps_metadata(caplog):
    @catch_result("smte.service")
    def compute(x: int, y: int = 1) -> Result:
        """Add two integers."""
        return Ok(x + y)

    with caplog.at_level(logging.DEBUG, logger="smte"):
        res = compute(2, y=3)
    assert res.ok and res.data == 5 and caplog.records == []
    assert compute.__name__ == "compute" and compute.__doc__ == "Add two integers."
    assert list(inspect.signature(compute).parameters) == ["x", "y"]


def test_catch_result_logs_err_once_and_respects_suppress(caplog):
    fail_soft = catch_result("smte.service")(lambda: Err("not found"))
    fail_quiet = catch_result("smte.service", log_err=False)(lambda: Err("expected miss"))
    with caplog.at_level(logging.WARNING, logger="smte"):
        r1, r2 = fail_soft(), fail_quiet()
    assert not r1.ok and r1.error == "not found"
    assert not r2.ok and r2.error == "expected miss"
    assert len(caplog.records) == 1 and "failed: not found" in caplog.records[0].message


def test_catch_result_converts_runtime_and_sqlite_errors(caplog):
    @catch_result("smte.loan", default_error="CustomFail")
    def crash_db() -> Result:
        raise sqlite3.OperationalError("database is locked")

    @catch_result("smte.service")
    def crash_rt() -> Result:
        raise RuntimeError("boom")

    with caplog.at_level(logging.ERROR, logger="smte"):
        r_db, r_rt = crash_db(), crash_rt()
    assert not r_db.ok and r_db.error == "CustomFail: OperationalError: database is locked"
    assert not r_rt.ok and "RuntimeError: boom" in (r_rt.error or "")
    assert "Traceback" in caplog.text and "sqlite3.OperationalError" in caplog.text


def test_safe_slot_result_direct_and_json_warning(caplog):
    ok_slot = safe_slot_result("smte.adapter")(lambda: json.dumps({"ok": True, "data": [1]}))
    err_slot = safe_slot_result("smte.adapter")(
        lambda: json.dumps({"ok": False, "error": "bad input", "data": None})
    )

    @safe_slot_result("smte.adapter")
    def crash_slot() -> str:
        raise sqlite3.OperationalError("no such table: books")

    with caplog.at_level(logging.WARNING, logger="smte"):
        assert json.loads(ok_slot())["ok"] is True and json.loads(err_slot())["ok"] is False
        crashed = json.loads(crash_slot())
    assert crashed["ok"] is False and crashed["data"] is None
    assert "OperationalError: no such table: books" in crashed["error"]
    assert any("returned error: bad input" in r.message for r in caplog.records)
    assert "Traceback" in caplog.text


def test_safe_slot_scalar_and_json_fallbacks(caplog):
    def _boom(exc):
        raise exc

    crash_list = safe_slot_list("smte.adapter")(lambda: _boom(ValueError("l")))
    crash_dict = safe_slot_dict("smte.adapter")(lambda: _boom(KeyError("d")))
    crash_bool = safe_slot_bool(True, "smte.adapter")(lambda: _boom(RuntimeError("b")))
    crash_int = safe_slot_int(-1, "smte.adapter")(lambda: _boom(ZeroDivisionError()))
    crash_void = safe_slot_void("smte.adapter")(lambda: _boom(IOError("v")))
    with caplog.at_level(logging.ERROR, logger="smte"):
        assert crash_list() == "[]" and crash_dict() == "{}"
        assert crash_bool() is True and crash_int() == -1 and crash_void() is None
    assert len(caplog.records) == 5


def test_safe_slot_value_copies_mutable_fallback(caplog):
    crash_raw = safe_slot_value([], "smte.adapter")(lambda: (_ for _ in ()).throw(RuntimeError("mut")))
    with caplog.at_level(logging.ERROR, logger="smte"):
        first = crash_raw()
        first.append("x")
        assert crash_raw() == []


class _GuardedQtBridge(QObject):
    def __init__(self, should_crash: bool = False) -> None:
        super().__init__()
        self.should_crash = should_crash

    def _maybe_crash(self, msg: str) -> None:
        if self.should_crash:
            raise sqlite3.OperationalError(msg)

    @Slot(str, result=str)
    @safe_slot_result("smte.adapter")
    def saveAction(self, name: str) -> str:
        self._maybe_crash(f"locked on {name}")
        return json.dumps({"ok": True, "data": name, "error": None})

    @Slot(result=str)
    @safe_slot_list("smte.adapter")
    def listItems(self) -> str:
        self._maybe_crash("list crash"); return json.dumps([1, 2])

    @Slot(result=str)
    @safe_slot_dict("smte.adapter")
    def getDetails(self) -> str:
        self._maybe_crash("dict crash"); return json.dumps({"id": 7})

    @Slot(result=bool)
    @safe_slot_bool(False, "smte.adapter")
    def isReady(self) -> bool:
        self._maybe_crash("bool crash"); return True

    @Slot(result=int)
    @safe_slot_int(0, "smte.adapter")
    def countItems(self) -> int:
        self._maybe_crash("int crash"); return 42

    @Slot()
    @safe_slot_void("smte.adapter")
    def refresh(self) -> None:
        self._maybe_crash("void crash")


def test_qt_metaobject_invoke_method_with_safe_slots(qapp, caplog):
    bridge = _GuardedQtBridge(should_crash=True)
    inv = lambda name, ret=None, *args: QMetaObject.invokeMethod(
        bridge, name, Qt.DirectConnection, *(([Q_RETURN_ARG(ret)] if ret else []) + list(args))
    )
    with caplog.at_level(logging.ERROR, logger="smte"):
        r_json = inv("saveAction", str, Q_ARG(str, "x"))
        assert inv("listItems", str) == "[]" and inv("getDetails", str) == "{}"
        assert inv("isReady", bool) is False and inv("countItems", int) == 0
        inv("refresh")
    assert json.loads(r_json)["ok"] is False and len(caplog.records) == 6


@pytest.mark.parametrize("crash", [False, True])
def test_qml_engine_invokes_safe_slots(qapp, crash):
    bridge = _GuardedQtBridge(should_crash=crash)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("bridge", bridge)
    comp = QQmlComponent(engine)
    comp.setData(_QML_SRC, QUrl())
    assert comp.errors() == []
    obj = comp.create()
    assert obj is not None and json.loads(obj.property("resVal"))["ok"] is (not crash)
    assert json.loads(obj.property("listVal")) == ([] if crash else [1, 2])
    assert json.loads(obj.property("dictVal")) == ({} if crash else {"id": 7})
    assert obj.property("boolVal") is (not crash) and obj.property("intVal") == (0 if crash else 42)
    del obj, comp, engine


def test_inspect_qt_slot_safety_flags_unguarded_and_bad_order():
    class _BrokenBridge(QObject):
        @Slot(result=str)
        def unguardedSlot(self) -> str:
            return "{}"

        @safe_slot_dict()
        @Slot(result=str)
        def badOrderSlot(self) -> str:
            return "{}"

    assert inspect_qt_slot_safety(_GuardedQtBridge) == []
    assert set(inspect_qt_slot_safety(_BrokenBridge)) == {"unguardedSlot", "badOrderSlot"}
