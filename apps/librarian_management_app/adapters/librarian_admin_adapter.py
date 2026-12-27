"""Qt/QML bridge for the Librarian Management desktop application."""

import datetime
import json
import logging
import sqlite3
from typing import Any, List, Optional, Tuple

from apps.librarian_management_app.adapters.adapter_helpers import (
    _IsbnWorkerSignals,
    _json_list,
    _json_result,
    _serialize_sync_result,
    _serialize_transfer_result,
)
from apps.librarian_management_app.adapters.catalog_mixin import CatalogAdapterMixin
from apps.librarian_management_app.adapters.circulation_mixin import CirculationAdapterMixin
from apps.librarian_management_app.adapters.lan_config_mixin import LanConfigAdapterMixin
from core.library.services.book_transfer_service import (
    apply_books_import,
    export_books_db,
    preview_books_import,
)
from core.library.services.catalog_service import CatalogService
from core.library.services.chulabook_service import detect_chulabook_books
from core.library.services.fine_service import FineService
from core.library.services.isbn_service import IsbnLookupService
from core.library.services.loan_service import LoanService
from core.library.services.reservation_service import ReservationService
from core.shared.path_validation import (
    active_db_realpath as _active_db_realpath,
    validate_input_path as _validate_input_path,
    validate_output_path as _validate_output_path,
)
from core.shared.qt_compat import (
    HAVE_QT,
    NUMERIC_KEYS,
    QObject,
    Signal,
    Slot,
    _sanitize_for_qml,
    normalize_file_path,
)
from core.shared.result_guards import (
    safe_slot_bool,
    safe_slot_list,
    safe_slot_result,
    safe_slot_void,
)
from core.shared.settings_adapter_mixin import SettingsAdapterMixin
from core.shared.settings_service import SettingsService
from core.student.services.student_service import StudentService
from core.student.services.student_sync_service import apply_student_sync, preview_student_sync
from data.repositories import log_repo
from data.sync.apply import apply_sync
from data.sync.export import export_snapshot

logger = logging.getLogger("smte.librarian")


class LibrarianAdminAdapter(
    QObject,
    SettingsAdapterMixin,
    CatalogAdapterMixin,
    CirculationAdapterMixin,
    LanConfigAdapterMixin,
):
    """Bridge between PySide6/QML and core services for Librarian Management App."""

    log_app_name = "SMTE-LibrarianManagement"

    isbnLookupStarted = Signal()
    isbnLookupCompleted = Signal(str)
    chulabookCheckStarted = Signal()
    chulabookCheckCompleted = Signal(str)

    def __init__(
        self,
        conn: sqlite3.Connection,
        settings_service: Optional[SettingsService] = None,
        lan_server: Optional[Any] = None,
        lan_manager: Optional[Any] = None,
        lan_config_path: Optional[str] = None,
    ):
        super().__init__()
        self.conn = conn
        self.lan_manager = lan_manager
        self.lan_config_path = lan_config_path
        self.lan_server = (
            lan_server if lan_server is not None else getattr(lan_manager, "lan_server", None)
        )
        self.catalog_svc = CatalogService(conn)
        self.fine_svc = FineService(conn)
        self.res_svc = ReservationService(conn)
        self.student_svc = StudentService(conn)
        self.loan_svc = LoanService(
            conn,
            fine_service=self.fine_svc,
            reservation_service=self.res_svc,
            student_service=self.student_svc,
        )
        self.isbn_svc = IsbnLookupService(conn)
        self.settings_svc = settings_service or SettingsService()
        self._isbn_workers: List[Any] = []
        self._isbn_req_seq: int = 0

    @staticmethod
    def _serialize_sync_result(res: Any) -> str:
        return _serialize_sync_result(res)

    @staticmethod
    def _serialize_transfer_result(res: Any) -> str:
        return _serialize_transfer_result(res)

    def _active_db_realpath(self) -> Optional[str]:
        """Return canonical file path of the active SQLite database if file-backed."""
        return _active_db_realpath(self.conn)

    def _mark_first_launch_done(self) -> None:
        try:
            cur = self.conn.cursor()
            now = datetime.datetime.now().isoformat()
            cur.execute(
                "INSERT OR REPLACE INTO sync_state (key, value, updated_at) "
                "VALUES ('library_first_launch_done', '1', ?);",
                (now,),
            )
            self.conn.commit()
        except Exception as exc:
            logger.warning("Failed to mark library_first_launch_done: %s", exc)

    def _validate_sync_path(
        self, file_path: str, allowed_exts: Tuple[str, ...]
    ) -> Tuple[Optional[str], Optional[str]]:
        clean_path, err = _validate_input_path(file_path, allowed_exts, self.conn)
        if err or not clean_path:
            err_json = json.dumps({
                "ok": False,
                "error": err or "Invalid file path.",
                "data": None,
                "warnings": [],
            })
            return None, err_json
        return clean_path, None

    @Slot(result=bool)
    @safe_slot_bool(default=False, logger_name="smte.librarian")
    def isFirstLaunch(self) -> bool:
        """Return True if no students and no books exist and setup has not been completed."""
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT COUNT(*) FROM students;")
            st_count = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM books;")
            bk_count = cur.fetchone()[0]
            if st_count > 0 or bk_count > 0:
                return False
            cur.execute("SELECT value FROM sync_state WHERE key = 'library_first_launch_done';")
            row = cur.fetchone()
            return row is None or row[0] != "1"
        except Exception as exc:
            logger.exception("isFirstLaunch check failed: %s", exc)
            return False

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def initializeBlankDatabase(self, actor: str = "Librarian") -> str:
        """Confirm blank library database initialization and mark first-launch complete."""
        try:
            self._mark_first_launch_done()
            from core.shared.log_service import record_activity
            record_activity(
                self.conn,
                action="system.init_blank_library_db",
                entity_type="system",
                entity_id=0,
                detail="Initialized blank library database following table rules.",
                actor=actor,
            )
            return json.dumps({"ok": True, "message": "Initialized blank library database successfully."})
        except Exception as e:
            logger.exception("Failed to initialize blank library database: %s", e)
            return json.dumps({"ok": False, "error": str(e)})

    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def importRoster(self, file_path: str, actor: str = "Librarian") -> str:
        """Import or sync student records from .sqlite snapshot or .xlsx roster."""
        clean_path, err = _validate_input_path(
            file_path, (".sqlite", ".db", ".xlsx"), self.conn
        )
        if err or not clean_path:
            return _json_result(False, None, err or "Invalid file path.")

        if clean_path.lower().endswith((".sqlite", ".db")):
            res = apply_sync(clean_path, self.conn)
            if res.ok:
                self._mark_first_launch_done()
            return _json_result(res.ok, res.data, res.error)
        from core.importers.build_db import import_roster
        res = import_roster(clean_path, conn=self.conn)
        if res.ok:
            self._mark_first_launch_done()
            from core.shared.log_service import record_activity
            record_activity(
                self.conn,
                action="library.import_roster_xlsx",
                entity_type="system",
                entity_id=0,
                detail=f"Imported roster xlsx: {clean_path}",
                actor=actor,
            )
        return _json_result(res.ok, res.data, res.error)

    @Slot(str, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def searchStudents(self, query: str) -> str:
        """Mini student search backed by local mirror."""
        res = self.student_svc.search(query=query)
        return _json_list(res)

    @Slot(str, result=str)
    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewStudentSync(
        self, file_path: str, missing_policy: str = "mark_transferred_out"
    ) -> str:
        """Preview diff for importing students from .xlsx, snapshot.sqlite, or db_transfer bundle."""
        clean_path, err_json = self._validate_sync_path(
            file_path, (".xlsx", ".sqlite", ".db")
        )
        if err_json or not clean_path:
            return err_json or ""
        res = preview_student_sync(
            self.conn,
            clean_path,
            mode="merge",
            missing_policy=missing_policy or "mark_transferred_out",
        )
        return _serialize_sync_result(res)

    @Slot(str, result=str)
    @Slot(str, str, result=str)
    @Slot(str, str, str, result=str)
    @Slot(str, str, str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def applyStudentSync(
        self,
        file_path: str,
        mode: str = "merge",
        missing_policy: str = "mark_transferred_out",
        actor: str = "LIBRARIAN",
    ) -> str:
        """Apply validated student sync (.xlsx or .sqlite) with automatic 10-file rotating backup."""
        clean_path, err_json = self._validate_sync_path(
            file_path, (".xlsx", ".sqlite", ".db")
        )
        if err_json or not clean_path:
            return err_json or ""
        res = apply_student_sync(
            self.conn,
            clean_path,
            mode=mode or "merge",
            missing_policy=missing_policy or "mark_transferred_out",
            db_path=self._active_db_realpath() or "",
            actor=actor or "LIBRARIAN",
        )
        if res.ok:
            self._mark_first_launch_done()
        return _serialize_sync_result(res)

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewSync(self, snapshot_path: str) -> str:
        """Calculate and return diff preview from incoming snapshot (backward-compatible)."""
        clean_path, err_json = self._validate_sync_path(snapshot_path, (".sqlite", ".db"))
        if err_json or not clean_path:
            return err_json or ""
        res = preview_student_sync(self.conn, clean_path, mode="merge", missing_policy="keep")
        return _serialize_sync_result(res)

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def applySync(self, snapshot_path: str) -> str:
        """Apply snapshot into local mirror (backward-compatible)."""
        clean_path, err_json = self._validate_sync_path(snapshot_path, (".sqlite", ".db"))
        if err_json or not clean_path:
            return err_json or ""
        res = apply_student_sync(
            self.conn,
            clean_path,
            mode="merge",
            missing_policy="keep",
            db_path=self._active_db_realpath() or "",
            actor="LIBRARIAN",
        )
        if res.ok:
            self._mark_first_launch_done()
        return _serialize_sync_result(res)

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getActivityLogs(self) -> str:
        """Fetch local activity logs."""
        rows = log_repo.get_activity_logs(self.conn, limit=100)
        return json.dumps(_sanitize_for_qml([dict(r) for r in rows]))

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def fetchIsbnMetadata(self, isbn: str) -> str:
        """Fetch book metadata by ISBN for autofill in registration views."""
        self.isbnLookupStarted.emit()
        res = self.isbn_svc.lookup(isbn)
        data = _sanitize_for_qml(res.data) if res.ok else None
        payload = json.dumps({"ok": res.ok, "error": res.error, "data": data})
        self.isbnLookupCompleted.emit(payload)
        return payload

    @Slot(str)
    @safe_slot_void(logger_name="smte.librarian")
    def fetchIsbnMetadataAsync(self, isbn: str) -> None:
        """Fetch ISBN metadata without blocking the UI thread on remote HTTP providers."""
        self.isbnLookupStarted.emit()
        self._isbn_req_seq += 1
        req_id = self._isbn_req_seq
        from core.library.services.isbn_service import (
            fetch_remote_providers,
            is_arabic_isbn,
            is_valid_isbn,
            normalize_isbn,
        )

        clean_raw = (isbn or "").strip()
        if clean_raw and not is_arabic_isbn(clean_raw):
            self.isbnLookupCompleted.emit(
                json.dumps({"ok": False, "error": "ลืมเปลี่ยนภาษา", "data": None, "isbn": clean_raw})
            )
            return
        norm = normalize_isbn(clean_raw)
        if not is_valid_isbn(norm):
            self.isbnLookupCompleted.emit(
                json.dumps({"ok": False, "error": "cannot fetch data", "data": None, "isbn": norm})
            )
            return
        local_data = self.isbn_svc._lookup_local(norm)
        if local_data:
            payload = json.dumps({
                "ok": True,
                "error": None,
                "data": _sanitize_for_qml(local_data),
                "isbn": norm,
            })
            self.isbnLookupCompleted.emit(payload)
            return
        if not HAVE_QT:
            self.fetchIsbnMetadata(isbn)
            return

        from PySide6.QtCore import QRunnable, QThreadPool

        class _IsbnWorker(QRunnable):
            def __init__(self, target_isbn: str, timeout: float):
                super().__init__()
                self.setAutoDelete(False)
                self.target_isbn = target_isbn
                self.timeout = timeout
                self.signals = _IsbnWorkerSignals()

            def run(self) -> None:
                try:
                    remote = fetch_remote_providers(self.target_isbn, timeout=self.timeout)
                except Exception as exc:
                    logger.warning("Async ISBN lookup failed for %s: %s", self.target_isbn, exc)
                    remote = None
                self.signals.done.emit(self.target_isbn, remote)

        worker = _IsbnWorker(norm, self.isbn_svc.timeout)
        self._isbn_workers.append(worker)

        def _on_done(done_isbn: str, remote: Any) -> None:
            if worker in self._isbn_workers:
                self._isbn_workers.remove(worker)
            if remote:
                try:
                    self.isbn_svc._save_metadata(remote)
                except Exception as exc:
                    logger.warning("Failed to cache ISBN metadata for %s: %s", done_isbn, exc)
            if req_id != self._isbn_req_seq:
                return
            if remote:
                payload = json.dumps({
                    "ok": True,
                    "error": None,
                    "data": _sanitize_for_qml(remote),
                    "isbn": done_isbn,
                })
            else:
                payload = json.dumps({
                    "ok": False,
                    "error": "cannot fetch data",
                    "data": None,
                    "isbn": done_isbn,
                })
            self.isbnLookupCompleted.emit(payload)

        worker.signals.done.connect(_on_done)
        QThreadPool.globalInstance().start(worker)

    @Slot(result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def detectChulabookBooks(self) -> str:
        """Flag catalog books found in Chulabook but in no standard ISBN database."""
        self.chulabookCheckStarted.emit()
        res = detect_chulabook_books(self.conn, timeout=5.0)
        payload = json.dumps({
            "ok": res.ok,
            "error": res.error,
            "count": len(res.data) if res.ok else 0,
            "books": _sanitize_for_qml(res.data) if res.ok else [],
        })
        self.chulabookCheckCompleted.emit(payload)
        return payload

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def exportStudentSnapshot(self, output_path: str) -> str:
        """Export current student snapshot to a .sqlite or .db file."""
        normalized, real_path, err = _validate_output_path(output_path, (".sqlite", ".db"), self.conn)
        if err or not real_path or not normalized:
            return json.dumps({"ok": False, "error": err or "Invalid export path.", "data": None})
        res = export_snapshot(self.conn, real_path, actor="LIBRARIAN")
        if res.ok and isinstance(res.data, dict):
            data = dict(res.data)
            data["output_path"] = normalized
            return json.dumps({"ok": True, "error": None, "data": _sanitize_for_qml(data)})
        return _serialize_transfer_result(res)

    @Slot(str, str, bool, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def exportBooksDatabase(
        self, output_path: str, fmt: str = "sqlite", include_circulation: bool = False
    ) -> str:
        """Export catalog and copies (plus optional circulation) to .sqlite or .xlsx."""
        if fmt not in ("sqlite", "xlsx"):
            return json.dumps({"ok": False, "error": f"Unsupported export format: {fmt}", "data": None})
        exts = (".sqlite", ".db") if fmt == "sqlite" else (".xlsx",)
        normalized, real_path, err = _validate_output_path(output_path, exts, self.conn)
        if err or not real_path or not normalized:
            return json.dumps({"ok": False, "error": err or "Invalid export path.", "data": None})
        res = export_books_db(
            self.conn, real_path, fmt=fmt, include_circulation=bool(include_circulation)
        )
        if res.ok and isinstance(res.data, dict):
            data = dict(res.data)
            data["output_path"] = normalized
            return json.dumps({"ok": True, "error": None, "data": _sanitize_for_qml(data)})
        return _serialize_transfer_result(res)

    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewBooksImport(self, input_path: str, mode: str = "merge") -> str:
        """Preview diff for importing a books .sqlite or .xlsx bundle."""
        clean_path, err = _validate_input_path(input_path, (".sqlite", ".db", ".xlsx"), self.conn)
        if err or not clean_path:
            return json.dumps({"ok": False, "error": err or "Invalid import path.", "data": None})
        return _serialize_transfer_result(preview_books_import(self.conn, clean_path, mode=mode))

    @Slot(str, str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def applyBooksImport(
        self, input_path: str, mode: str = "merge", actor: str = "LIBRARIAN"
    ) -> str:
        """Apply validated books .sqlite or .xlsx bundle in merge or replace mode."""
        clean_path, err = _validate_input_path(input_path, (".sqlite", ".db", ".xlsx"), self.conn)
        if err or not clean_path:
            return json.dumps({"ok": False, "error": err or "Invalid import path.", "data": None})
        res = apply_books_import(
            self.conn,
            clean_path,
            mode=mode,
            db_path=self._active_db_realpath() or "",
            actor=actor,
        )
        return _serialize_transfer_result(res)
