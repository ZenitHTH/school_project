"""Tests verifying @catch_result crash boundaries across all core services."""

import ast
import glob
import logging
import sqlite3
from unittest.mock import patch

import pytest

from core.library.services import book_transfer_service, chulabook_service, label_service
from core.library.services.catalog_service import CatalogService
from core.library.services.fine_service import FineService
from core.library.services.isbn_providers import _fetch_json
from core.library.services.isbn_service import IsbnLookupService
from core.library.services.loan_service import LoanService
from core.library.services.reservation_service import ReservationService
from core.shared.result import Ok, Result
from core.shared.settings_service import SettingsService
from core.student.services import student_sync_loader, student_sync_service
from core.student.services.enrollment_service import EnrollmentService
from core.student.services.student_service import StudentService

_SERVICE_GLOBS = (
    "core/library/services/*.py",
    "core/student/services/*.py",
    "core/shared/settings_service.py",
)


class _BrokenConn:
    """Stub connection simulating sqlite3.OperationalError on any DB access."""

    def cursor(self):
        raise sqlite3.OperationalError("simulated database crash")

    def execute(self, *_args, **_kwargs):
        raise sqlite3.OperationalError("simulated database crash")

    def __enter__(self):
        raise sqlite3.OperationalError("simulated database crash")

    def __exit__(self, *_args):
        return False


def _is_result_annotation(node: ast.FunctionDef) -> bool:
    if node.returns is None:
        return False
    ret = ast.unparse(node.returns)
    return ret == "Result" or ret.startswith("Result[")


def _has_catch_result_decorator(node: ast.FunctionDef) -> bool:
    for dec in node.decorator_list:
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "catch_result":
            return True
        if isinstance(dec, ast.Name) and dec.id == "catch_result":
            return True
    return False


def _audit_service_ast():
    missing, wrong = [], []
    paths = sorted(p for pat in _SERVICE_GLOBS for p in glob.glob(pat))
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            nodes.extend(m for m in cls.body if isinstance(m, ast.FunctionDef))
        for fn in nodes:
            is_pub_res = (not fn.name.startswith("_")) and _is_result_annotation(fn)
            has_dec = _has_catch_result_decorator(fn)
            if is_pub_res and not has_dec:
                missing.append(f"{path}:{fn.name}")
            elif not is_pub_res and has_dec:
                wrong.append(f"{path}:{fn.name}")
    return missing, wrong


def _assert_crash_caught(caplog, logger_prefix: str, fn, *args, **kwargs):
    caplog.clear()
    with caplog.at_level(logging.ERROR, logger="smte"):
        res = fn(*args, **kwargs)
    assert isinstance(res, Result)
    assert res.ok is False
    assert res.error
    errs = [r for r in caplog.records if r.name.startswith(logger_prefix) and r.levelno >= logging.ERROR]
    assert errs, f"Expected ERROR log under {logger_prefix}, got {[r.name for r in caplog.records]}"
    assert any(r.exc_info is not None for r in errs), "Expected full traceback (exc_info)"


def test_ast_all_public_result_services_are_guarded():
    missing, wrong = _audit_service_ast()
    assert missing == [], f"Public Result functions missing @catch_result: {missing}"
    assert wrong == [], f"Non-Result or private functions wrongly decorated: {wrong}"


def test_non_result_helpers_remain_unguarded():
    for fn in (
        label_service.export_label_sheet_pdf,
        _fetch_json,
        FineService.get_unpaid_total,
        StudentService.get_status,
        ReservationService.has_waiting,
        ReservationService.promote_next,
        SettingsService.load_settings,
        IsbnLookupService.save_cache,
    ):
        assert not getattr(fn, "_smte_result_guard", False)
    with pytest.raises(ValueError, match="No copies provided"):
        label_service.export_label_sheet_pdf([], "unused.pdf")


@pytest.mark.parametrize(
    "logger_prefix, call_fn",
    [
        ("smte.library.catalog", lambda: CatalogService(_BrokenConn()).list_categories()),
        ("smte.library.catalog", lambda: CatalogService(_BrokenConn()).adjust_total_copies(1, 3)),
        ("smte.library.loan", lambda: LoanService(_BrokenConn()).checkout(1001, book_id=1)),
        ("smte.library.loan", lambda: LoanService(_BrokenConn()).get_active_loans()),
        ("smte.library.fine", lambda: FineService(_BrokenConn()).list_fines()),
        ("smte.library.fine", lambda: FineService(_BrokenConn()).assess_overdue(1, 5)),
        ("smte.library.reservation", lambda: ReservationService(_BrokenConn()).list_reservations()),
        ("smte.library.transfer", lambda: book_transfer_service.export_books_db(_BrokenConn(), "out.sqlite", "sqlite")),
        ("smte.student", lambda: StudentService(_BrokenConn()).get(1001)),
        ("smte.student", lambda: StudentService(_BrokenConn()).search("test")),
        ("smte.student.enrollment", lambda: EnrollmentService(_BrokenConn()).current_enrollment(1001)),
        ("smte.student.enrollment", lambda: EnrollmentService(_BrokenConn()).promote_students(2025, 1, 2026, 1)),
    ],
)
def test_db_services_catch_operational_error_and_log_traceback(caplog, logger_prefix, call_fn):
    _assert_crash_caught(caplog, logger_prefix, call_fn)


def test_isbn_and_chulabook_services_catch_runtime_crashes(caplog):
    mem_conn = sqlite3.connect(":memory:")
    isbn_svc = IsbnLookupService(mem_conn)
    isbn_svc.conn = _BrokenConn()
    _assert_crash_caught(caplog, "smte.isbn", isbn_svc.lookup, "9780140328721")
    mem_conn.close()

    with patch.object(chulabook_service, "ThreadPoolExecutor", side_effect=RuntimeError("pool failure")):
        real_conn = sqlite3.connect(":memory:")
        real_conn.execute("CREATE TABLE books (book_id INTEGER, isbn TEXT, title TEXT, author TEXT)")
        _assert_crash_caught(caplog, "smte.isbn", chulabook_service.detect_chulabook_books, real_conn)
        real_conn.close()


def test_sync_services_catch_crashes_and_log_traceback(caplog, tmp_path):
    fake_snap = {
        "source_type": "snapshot_sqlite", "detected_year": 2025, "detected_semester": 1,
        "students": [], "enrollments": [], "id_changes": [], "students_by_id": {}, "warnings": [],
    }
    with patch.object(student_sync_service, "load_sync_source", return_value=Ok(fake_snap)):
        _assert_crash_caught(caplog, "smte.student.sync", student_sync_service.preview_student_sync, _BrokenConn(), "x.sqlite")
        _assert_crash_caught(caplog, "smte.student.sync", student_sync_service.apply_student_sync, _BrokenConn(), "x.sqlite")

    with patch.object(student_sync_loader, "normalize_file_path", side_effect=RuntimeError("path crash")):
        _assert_crash_caught(caplog, "smte.student.sync", student_sync_loader.validate_sync_source_path, _BrokenConn(), "x.xlsx")

    # Exercise load_sync_source's own @catch_result decorator directly
    sqlite_file = tmp_path / "x.sqlite"
    sqlite_file.write_bytes(b"")
    with patch.object(student_sync_loader, "_has_transfer_manifest", side_effect=RuntimeError("loader crash")):
        _assert_crash_caught(caplog, "smte.student.sync", student_sync_loader.load_sync_source, _BrokenConn(), str(sqlite_file))


def test_settings_service_catches_io_crash_and_logs_traceback(caplog, tmp_path):
    blocker = tmp_path / "file_not_dir"
    blocker.write_text("occupied", encoding="utf-8")
    svc = SettingsService(str(blocker / "settings.json"))
    _assert_crash_caught(caplog, "smte.settings", svc.save_settings, {"font_size": 16})
    _assert_crash_caught(caplog, "smte.settings", svc.reset_settings)
