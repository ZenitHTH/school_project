"""AST coverage and runtime crash-guard tests for all adapter @Slot boundaries."""

import ast
import json
import logging
import pathlib
import sqlite3
from typing import Dict, List, Tuple

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent

ADAPTER_TARGETS: List[Tuple[str, str]] = [
    ("core/shared/settings_adapter_mixin.py", "SettingsAdapterMixin"),
    ("apps/librarian_management_app/adapters/librarian_admin_adapter.py", "LibrarianAdminAdapter"),
    ("apps/librarian_management_app/adapters/catalog_mixin.py", "CatalogAdapterMixin"),
    ("apps/librarian_management_app/adapters/circulation_mixin.py", "CirculationAdapterMixin"),
    ("apps/librarian_management_app/adapters/lan_config_mixin.py", "LanConfigAdapterMixin"),
    ("apps/student_management_app/adapters/student_admin_adapter.py", "StudentAdminAdapter"),
    ("apps/booth_app/adapters/booth_adapter.py", "BoothAdapter"),
]

EXPECTED_LIST_SLOTS = {
    "searchStudents", "searchBooks", "getBooksWithBarcodes", "getCategories",
    "getActiveLoans", "getStudentBorrowHistory", "getCopyBorrowHistory",
    "listFines", "listCategories", "getBooksInCategory", "getActivityLogs",
}
EXPECTED_DICT_SLOTS = {
    "getBook", "getStudent", "getHistory", "getLanServerInfo",
    "getLanConfig", "getConnectionStatus", "configureConnection",
    "getLatestEnrollmentTerm",
}


def _decorator_name(node: ast.expr) -> str:
    target = node.func if isinstance(node, ast.Call) else node
    return target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")


def _slot_result_kw(node: ast.expr) -> str:
    if not isinstance(node, ast.Call):
        return "void"
    for kw in node.keywords:
        if kw.arg == "result" and isinstance(kw.value, ast.Name):
            return kw.value.id
    return "void"


def _collect_slot_decorators() -> Dict[str, Tuple[List[str], List[ast.expr]]]:
    found: Dict[str, Tuple[List[str], List[ast.expr]]] = {}
    for rel_path, cls_name in ADAPTER_TARGETS:
        tree = ast.parse((ROOT / rel_path).read_text(encoding="utf-8"))
        cls = next(
            n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls_name
        )
        for item in cls.body:
            if isinstance(item, ast.FunctionDef):
                names = [_decorator_name(d) for d in item.decorator_list]
                if "Slot" in names:
                    found[f"{cls_name}.{item.name}"] = (names, item.decorator_list)
    return found


def test_every_adapter_slot_has_matching_safe_slot_guard():
    """Verify 100% of @Slot methods have matching @safe_slot_* right below @Slot."""
    slots = _collect_slot_decorators()
    assert len(slots) >= 84
    for qual, (names, raw_decs) in slots.items():
        method_name = qual.split(".", 1)[1]
        last_slot_idx = max(i for i, n in enumerate(names) if n == "Slot")
        assert last_slot_idx + 1 < len(names), f"{qual} missing guard after @Slot"
        guard = names[last_slot_idx + 1]
        assert guard.startswith("safe_slot_"), f"{qual} guard must follow @Slot: {names}"

        slot_ret = _slot_result_kw(raw_decs[last_slot_idx])
        if slot_ret == "void":
            assert guard == "safe_slot_void", f"{qual} expected safe_slot_void, got {guard}"
        elif slot_ret == "bool":
            assert guard == "safe_slot_bool", f"{qual} expected safe_slot_bool, got {guard}"
        elif slot_ret == "int":
            assert guard == "safe_slot_int", f"{qual} expected safe_slot_int, got {guard}"
        elif method_name in EXPECTED_LIST_SLOTS:
            assert guard == "safe_slot_list", f"{qual} expected safe_slot_list, got {guard}"
        elif method_name in EXPECTED_DICT_SLOTS:
            assert guard == "safe_slot_dict", f"{qual} expected safe_slot_dict, got {guard}"
        else:
            assert guard == "safe_slot_result", f"{qual} expected safe_slot_result, got {guard}"


def test_runtime_inspect_qt_slot_safety():
    """Verify runtime Qt @Slot + @safe_slot_* ordering across all 4 adapter classes."""
    from apps.booth_app.adapters.booth_adapter import BoothAdapter
    from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter
    from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter
    from core.shared.result_guards import inspect_qt_slot_safety
    from core.shared.settings_adapter_mixin import SettingsAdapterMixin

    for cls in (SettingsAdapterMixin, LibrarianAdminAdapter, StudentAdminAdapter, BoothAdapter):
        assert inspect_qt_slot_safety(cls) == []


def _boom(*_args, **_kwargs):
    raise sqlite3.OperationalError("simulated db failure")


def test_librarian_adapter_slot_crash_guards(monkeypatch, caplog):
    """LibrarianAdminAdapter slots catch exceptions, log traceback, and return valid fallbacks."""
    from apps.librarian_management_app.adapters.librarian_admin_adapter import LibrarianAdminAdapter

    conn = sqlite3.connect(":memory:")
    try:
        adapter = LibrarianAdminAdapter(conn)
        monkeypatch.setattr(adapter.catalog_svc, "add_book", _boom)
        monkeypatch.setattr(adapter.catalog_svc, "search", _boom)
        monkeypatch.setattr(adapter.catalog_svc, "get_book", _boom)
        monkeypatch.setattr("apps.librarian_management_app.adapters.catalog_mixin._validate_input_path", _boom)
        monkeypatch.setattr("core.shared.settings_adapter_mixin.apply_qt_app_font", _boom)

        with caplog.at_level(logging.ERROR, logger="smte"):
            res = json.loads(adapter.addBook("Book"))
            assert res["ok"] is False and "OperationalError" in res["error"] and res["data"] is None
            assert json.loads(adapter.searchBooks("x")) == []
            assert json.loads(adapter.getBook(1)) == {}
            assert adapter.openLocalFile("/tmp/test.pdf") is False
            assert adapter.setAppFont("Sarabun", 14) is None
    finally:
        conn.close()
    assert sum(1 for r in caplog.records if r.name == "smte.librarian" and r.exc_info) >= 4
    assert any(r.name == "smte.adapter" and r.exc_info for r in caplog.records)


def test_student_adapter_and_mixin_slot_crash_guards(monkeypatch, caplog):
    """StudentAdminAdapter + SettingsAdapterMixin slots never raise and log to smte.*."""
    from apps.student_management_app.adapters.student_admin_adapter import StudentAdminAdapter

    conn = sqlite3.connect(":memory:")
    try:
        adapter = StudentAdminAdapter(conn)
        monkeypatch.setattr(adapter.student_svc, "update_status", _boom)
        monkeypatch.setattr(adapter.student_svc, "search", _boom)
        monkeypatch.setattr(adapter.student_svc, "get", _boom)
        monkeypatch.setattr(adapter.student_svc, "count", _boom)
        monkeypatch.setattr(adapter.settings_svc, "load_settings", _boom)
        monkeypatch.setattr("core.shared.settings_adapter_mixin.apply_qt_app_font", _boom)

        with caplog.at_level(logging.ERROR, logger="smte"):
            res = json.loads(adapter.updateStatus(1, "active"))
            assert res["ok"] is False and "OperationalError" in res["error"] and res["data"] is None
            assert json.loads(adapter.searchStudents("a")) == []
            assert json.loads(adapter.getStudent(1)) == {}
            assert adapter.countStudents("a") == 0
            settings_res = json.loads(adapter.loadSettings())
            assert settings_res["ok"] is False and "OperationalError" in settings_res["error"]
            assert adapter.setAppFont("Sarabun", 14) is None
    finally:
        conn.close()
    assert any(r.name == "smte.student" and r.exc_info for r in caplog.records)
    assert any(r.name == "smte.adapter" and r.exc_info for r in caplog.records)


def test_booth_adapter_slot_crash_guards(monkeypatch, caplog):
    """BoothAdapter slots catch client/DB failures, log to smte.booth, and return fallbacks."""
    from apps.booth_app.adapters.booth_adapter import BoothAdapter

    class BrokenClient:
        host = "127.0.0.1"
        port = 8765
        token = "tok"

        def __getattr__(self, _name):
            return _boom

        def close(self):
            pass

    adapter = BoothAdapter(client=BrokenClient(), auto_discover=False)  # type: ignore[arg-type]
    monkeypatch.setattr("core.shared.settings_adapter_mixin.apply_qt_app_font", _boom)

    try:
        with caplog.at_level(logging.ERROR, logger="smte"):
            assert adapter.isDatabaseEmpty() is True
            assert json.loads(adapter.searchBooks("q")) == []
            assert json.loads(adapter.getConnectionStatus()) == {}
            co = json.loads(adapter.checkout(1, "BC-1"))
            assert co["ok"] is False and "OperationalError" in co["error"] and co["data"] is None
            assert adapter.setAppFont("Sarabun", 14) is None
    finally:
        adapter.close()

    assert sum(1 for r in caplog.records if r.name == "smte.booth" and r.exc_info) >= 4
    assert any(r.name == "smte.adapter" and r.exc_info for r in caplog.records)
