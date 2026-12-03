import os
import json
import logging
import sqlite3
import datetime
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from core.shared.mock_qt import (
    QObject, Signal, Slot, HAVE_QT,
    NUMERIC_KEYS, _sanitize_for_qml, normalize_file_path,
    apply_qt_app_font,
)
from core.shared.result_guards import (
    safe_slot_bool,
    safe_slot_dict,
    safe_slot_list,
    safe_slot_result,
    safe_slot_void,
)
from core.shared.settings_service import SettingsService
from core.shared.settings_adapter_mixin import SettingsAdapterMixin

from core.library.services.catalog_service import CatalogService
from core.library.services.fine_service import FineService
from core.library.services.isbn_service import IsbnLookupService
from core.library.services.chulabook_service import detect_chulabook_books
from core.library.services.loan_service import LoanService
from core.library.services.reservation_service import ReservationService
from core.library.services.book_transfer_service import (
    apply_books_import,
    export_books_db,
    preview_books_import,
)
from core.student.services.student_service import StudentService
from core.student.services.student_sync_service import apply_student_sync, preview_student_sync
from data.repositories import book_repo, log_repo
from data.sync.apply import apply_sync
from data.sync.export import export_snapshot


logger = logging.getLogger("smte.librarian")


class _IsbnWorkerSignals(QObject):
    done = Signal(str, object)


def _active_db_realpath(conn: sqlite3.Connection) -> Optional[str]:
    """Return canonical path of the main file-backed SQLite database, or None if in-memory."""
    try:
        for _seq, name, db_file in conn.execute("PRAGMA database_list;").fetchall():
            if name == "main" and db_file:
                return os.path.realpath(db_file)
    except Exception as exc:
        logger.debug("Failed to resolve active DB realpath: %s", exc)
    return None


def _validate_input_path(
    raw_path: str,
    allowed_exts: Tuple[str, ...],
    conn: sqlite3.Connection,
) -> Tuple[Optional[str], Optional[str]]:
    """Normalize and validate an input file path (regular file, allowed extension, not active DB)."""
    clean = normalize_file_path(raw_path)
    if not clean or "\x00" in clean:
        return None, "Invalid file path."
    if os.path.splitext(clean)[1].lower() not in allowed_exts:
        return None, f"Unsupported file format. Please select {', '.join(allowed_exts)}."
    if os.path.islink(clean):
        return None, "Symbolic links are not allowed."
    real_path = os.path.realpath(clean)
    if os.path.splitext(real_path)[1].lower() not in allowed_exts:
        return None, f"Unsupported target file format. Allowed: {', '.join(allowed_exts)}"
    if not os.path.isfile(real_path):
        return None, f"File not found: {clean}"
    active_db = _active_db_realpath(conn)
    if active_db and real_path == active_db:
        return None, "Refusing to open the active application database."
    return real_path, None


def _validate_output_path(
    raw_path: str,
    allowed_exts: Tuple[str, ...],
    conn: sqlite3.Connection,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Normalize and validate an output path. Returns (normalized_path, real_path, error)."""
    clean = normalize_file_path(raw_path)
    if not clean or "\x00" in clean:
        return None, None, "Invalid output file path."
    if not os.path.islink(clean) and not os.path.isdir(clean) and not os.path.splitext(clean)[1] and allowed_exts:
        clean = f"{clean}{allowed_exts[0]}"
    if os.path.splitext(clean)[1].lower() not in allowed_exts:
        return None, None, f"Unsupported output extension. Expected: {', '.join(allowed_exts)}"
    if os.path.islink(clean):
        return None, None, "Refusing to write to a symbolic link."
    real_path = os.path.realpath(clean)
    if os.path.splitext(real_path)[1].lower() not in allowed_exts:
        return None, None, "Invalid resolved output extension."
    if os.path.isdir(real_path):
        return None, None, "Output path refers to a directory."
    parent_dir = os.path.dirname(real_path)
    if not parent_dir or not os.path.isdir(parent_dir):
        return None, None, f"Output directory does not exist: {os.path.dirname(clean)}"
    active_db = _active_db_realpath(conn)
    if active_db and real_path == active_db:
        return None, None, "Refusing to overwrite the active application database."
    return clean, real_path, None


class LibrarianAdminAdapter(QObject, SettingsAdapterMixin):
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
        self.loan_svc = LoanService(conn, fine_service=self.fine_svc, reservation_service=self.res_svc, student_service=self.student_svc)
        self.isbn_svc = IsbnLookupService(conn)
        self.settings_svc = settings_service or SettingsService()
        self._isbn_workers: List[Any] = []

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
            file_path, (".sqlite", ".db", ".xlsx", ".xls"), self.conn
        )
        if err or not clean_path:
            return json.dumps({"ok": False, "error": err or "Invalid file path."})

        if clean_path.lower().endswith((".sqlite", ".db")):
            res = apply_sync(clean_path, self.conn)
            if res.ok:
                self._mark_first_launch_done()
            return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})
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
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    def _mark_first_launch_done(self) -> None:
        try:
            cur = self.conn.cursor()
            now = datetime.datetime.now().isoformat()
            cur.execute(
                "INSERT OR REPLACE INTO sync_state (key, value, updated_at) VALUES ('library_first_launch_done', '1', ?);",
                (now,)
            )
            self.conn.commit()
        except Exception as exc:
            logger.warning("Failed to mark library_first_launch_done: %s", exc)

    @Slot(str, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def searchStudents(self, query: str) -> str:
        """Mini student search backed by local mirror."""
        res = self.student_svc.search(query=query)
        data = _sanitize_for_qml(res.data) if res.ok else []
        return json.dumps(data)

    @Slot(str, "int", result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def searchBooks(self, query: str = "", category_id: int = 0) -> str:
        """FTS search for catalog. Also matches barcode stickers; optional category filter."""
        res = self.catalog_svc.search(query=query, category_id=category_id or None)
        data = _sanitize_for_qml(res.data) if res.ok else []
        return json.dumps(data)

    @Slot(int, result=str)
    @safe_slot_dict(logger_name="smte.librarian")
    def getBook(self, book_id: int) -> str:
        """Get book info and copies."""
        res = self.catalog_svc.get_book(book_id)
        data = _sanitize_for_qml(res.data) if res.ok else {}
        return json.dumps(data)

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def checkBookByIsbn(self, isbn: str) -> str:
        """Check if an active book with this ISBN already exists."""
        res = self.catalog_svc.get_active_book_by_isbn(isbn)
        if not res.ok:
            return json.dumps({"ok": False, "exists": False, "error": res.error, "book": None})
        if res.data is None:
            return json.dumps({"ok": True, "exists": False, "book": None})
        return json.dumps({"ok": True, "exists": True, "book": _sanitize_for_qml(res.data)})

    @Slot(result=str)
    @Slot(str, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getBooksWithBarcodes(self, query: str = "") -> str:
        """Get active books with persisted non-disposed barcodes."""
        rows = book_repo.list_books_with_barcodes(self.conn, query=query)
        return json.dumps(_sanitize_for_qml(rows))

    @Slot(str, str, str, str, str, str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def addBook(
        self,
        title: str,
        isbn: str = "",
        author: str = "",
        publisher: str = "",
        category_id: str = "",
        shelf_location: str = "",
        barcodes_csv: str = "",
    ) -> str:
        """Add book with auto-generated copies (if number) or explicit barcodes."""
        cat_id = int(category_id) if category_id and category_id.isdigit() else None
        copy_count = 0
        barcodes = None
        if barcodes_csv:
            clean = barcodes_csv.strip()
            if clean.isdigit():
                copy_count = int(clean)
            else:
                barcodes = [b.strip() for b in clean.split(",") if b.strip()]
        else:
            copy_count = 1

        res = self.catalog_svc.add_book(
            title=title,
            isbn=isbn or None,
            author=author or None,
            publisher=publisher or None,
            category_id=cat_id,
            shelf_location=shelf_location or None,
            barcodes=barcodes,
            copy_count=copy_count,
        )
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, str, result=str)
    @Slot(int, int, result=str)
    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def addCopies(self, book_id: int, copies_or_barcodes: Any = "1") -> str:
        """Add additional copies (auto-generated by count or explicit barcodes)."""
        if isinstance(copies_or_barcodes, int):
            additional_count = copies_or_barcodes
            barcodes = None
        else:
            clean = str(copies_or_barcodes).strip() if copies_or_barcodes is not None else ""
            additional_count = 0
            barcodes = None
            if not clean:
                additional_count = 1
            elif clean.isdigit():
                additional_count = int(clean)
            else:
                barcodes = [b.strip() for b in clean.split(",") if b.strip()]

        res = self.catalog_svc.add_copies(
            book_id=book_id,
            barcodes=barcodes,
            additional_count=additional_count,
        )
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    def _attach_book_titles(self, items: list) -> list:
        """Resolve book titles from DB for bare barcode strings or dicts missing title."""
        barcodes_to_lookup = [
            (item["barcode"] if isinstance(item, dict) else str(item)).strip()
            for item in items
            if not (isinstance(item, dict) and item.get("title"))
        ]
        title_map: Dict[str, str] = {}
        if barcodes_to_lookup:
            placeholders = ",".join("?" for _ in barcodes_to_lookup)
            rows = self.conn.execute(
                f"SELECT bc.barcode, b.title FROM book_copies bc "
                f"JOIN books b ON b.book_id = bc.book_id WHERE bc.barcode IN ({placeholders})",
                barcodes_to_lookup,
            ).fetchall()
            title_map = {r["barcode"]: r["title"] for r in rows}

        enriched = []
        for item in items:
            if isinstance(item, dict):
                bc = str(item.get("barcode", "")).strip()
                enriched.append({"barcode": bc, "title": item.get("title") or title_map.get(bc, "")})
            else:
                bc = str(item).strip()
                enriched.append({"barcode": bc, "title": title_map.get(bc, "")})
        return enriched

    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def exportLabelsPdf(self, barcodes_json: str, output_path: str = "") -> str:
        """Export barcode labels to printable A4 PDF."""
        created_temp = False
        temp_path = ""
        try:
            from core.library.services.label_service import export_label_sheet_pdf
            items = self._attach_book_titles(json.loads(barcodes_json))
            if not (output_path or "").strip():
                with tempfile.NamedTemporaryFile(
                    prefix="library_labels_", suffix=".pdf", delete=False
                ) as tf:
                    temp_path = tf.name
                created_temp = True
                normalized = temp_path
                real_path = os.path.realpath(temp_path)
            else:
                normalized, real_path, err = _validate_output_path(output_path, (".pdf",), self.conn)
                if err or not real_path or not normalized:
                    return json.dumps({"ok": False, "error": err or "Invalid PDF output path."})
            export_label_sheet_pdf(items, real_path)
            return json.dumps({"ok": True, "data": {"output_path": normalized}})
        except Exception as e:
            logger.exception("Failed to export labels PDF: %s", e)
            if created_temp and temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                except OSError as exc:
                    logger.warning("Failed to clean up temp PDF %s: %s", temp_path, exc)
            return json.dumps({"ok": False, "error": str(e)})

    @Slot(str, result=bool)
    @safe_slot_bool(default=False, logger_name="smte.librarian")
    def openLocalFile(self, file_path: str) -> bool:
        """Open a validated local PDF file with the OS handler via QUrl.fromLocalFile."""
        real_path, err = _validate_input_path(file_path, (".pdf",), self.conn)
        if err or not real_path or not HAVE_QT:
            return False
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(real_path)))

    def _resolve_next_book_id(self) -> int:
        """Query next book_id from sqlite_sequence or fallback to MAX(book_id)."""
        sql = """
            SELECT COALESCE(
                (SELECT seq FROM sqlite_sequence WHERE name = 'books'),
                (SELECT MAX(book_id) FROM books),
                0
            ) + 1;
        """
        cur = self.conn.cursor()
        cur.execute(sql)
        row = cur.fetchone()
        return row[0] if row else 1

    @Slot(int, int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewBarcodes(self, book_id: int, count: int) -> str:
        """Preview deterministic barcode generation before committing."""
        try:
            from core.library.policy import format_barcode
            from data.repositories import book_repo
            count = max(1, count)
            target_id = self._resolve_next_book_id() if book_id <= 0 else book_id
            start_seq = 1 if book_id <= 0 else (book_repo.count_copies_ever(self.conn, book_id) + 1)
            barcodes = [format_barcode(target_id, seq) for seq in range(start_seq, start_seq + count)]
            return json.dumps({"ok": True, "target_book_id": target_id, "barcodes": barcodes})
        except Exception as e:
            logger.exception("Failed to preview barcodes for book_id=%s: %s", book_id, e)
            return json.dumps({"ok": False, "error": str(e), "barcodes": []})

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getCategories(self) -> str:
        """Return list of available categories."""
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT category_id, name FROM categories ORDER BY category_id;")
            cats = [{"category_id": r[0], "name": r[1]} for r in cur.fetchall()]
            return json.dumps(cats)
        except Exception as exc:
            logger.exception("Failed to load categories: %s", exc)
            return json.dumps([])

    @Slot(int, str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def markCopy(self, copy_id: int, new_status: str, reason: str = "") -> str:
        """Change copy status."""
        res = self.catalog_svc.mark_copy(copy_id, new_status, reason=reason or None)
        return json.dumps({"ok": res.ok, "error": res.error})

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def getCopyByBarcode(self, barcode: str) -> str:
        """Barcode scan lookup."""
        res = self.catalog_svc.get_copy_by_barcode(barcode)
        data = _sanitize_for_qml(res.data) if res.ok else {}
        return json.dumps({"ok": res.ok, "data": data, "error": res.error})

    @Slot(int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def checkout(self, student_id: int, barcode: str) -> str:
        """Checkout book copy to student."""
        res = self.loan_svc.checkout(student_id=student_id, barcode=barcode)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def returnBook(self, loan_id: int) -> str:
        """Return book copy."""
        res = self.loan_svc.return_book(loan_id)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def returnByBarcode(self, barcode: str) -> str:
        """Return book copy directly by barcode without loading all active loans."""
        copy_res = self.catalog_svc.get_copy_by_barcode(barcode)
        if not copy_res.ok or not copy_res.data:
            return json.dumps({"ok": False, "error": copy_res.error})
        row = self.conn.execute(
            "SELECT loan_id FROM loans WHERE copy_id = ? AND status IN ('active', 'overdue')",
            (copy_res.data["copy_id"],),
        ).fetchone()
        if not row:
            return json.dumps({"ok": False, "error": "ไม่พบรายการยืมที่ค้างอยู่สำหรับบาร์โค้ดนี้"})
        res = self.loan_svc.return_book(row[0])
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def renewLoan(self, loan_id: int) -> str:
        """Extend due date."""
        res = self.loan_svc.renew(loan_id)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getActiveLoans(self) -> str:
        """Fetch all currently borrowed books."""
        res = self.loan_svc.get_active_loans()
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getStudentBorrowHistory(self, student_id: int) -> str:
        """Fetch borrow history for student."""
        res = self.loan_svc.get_student_history(student_id)
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getCopyBorrowHistory(self, copy_id: int) -> str:
        """Fetch lending trail for copy."""
        res = self.loan_svc.get_copy_history(copy_id)
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def listFines(self) -> str:
        """Fetch all fines."""
        res = self.fine_svc.list_fines()
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def payFine(self, fine_id: int) -> str:
        """Pay fine."""
        res = self.fine_svc.record_payment(fine_id)
        return json.dumps({"ok": res.ok, "error": res.error})

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def listCategories(self) -> str:
        """List categories."""
        res = self.catalog_svc.list_categories()
        return json.dumps(res.data if res.ok else [])

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def addCategory(self, name: str) -> str:
        """Add category."""
        res = self.catalog_svc.add_category(name)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def renameCategory(self, category_id: int, new_name: str) -> str:
        """Rename category."""
        res = self.catalog_svc.rename_category(category_id, new_name)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getBooksInCategory(self, category_id: int) -> str:
        """Get books assigned to a category."""
        res = self.catalog_svc.get_books_in_category(category_id)
        return json.dumps(res.data if res.ok else [])

    @Slot(int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def deleteCategory(self, category_id: int, reassign_to_id_str: str = "") -> str:
        """Delete category with optional book reassignment."""
        reassign_id = int(reassign_to_id_str) if reassign_to_id_str.strip() else None
        res = self.catalog_svc.delete_category(category_id, reassign_id)
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @staticmethod
    def _serialize_sync_result(res: Any) -> str:
        if not res.ok:
            logger.warning("Librarian student sync failed: %s", res.error)
        payload = {
            "ok": bool(res.ok),
            "error": res.error,
            "data": _sanitize_for_qml(res.data) if res.ok else None,
            "warnings": _sanitize_for_qml(list(getattr(res, "warnings", None) or [])),
        }
        return json.dumps(payload)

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

    @Slot(str, result=str)
    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewStudentSync(
        self, file_path: str, missing_policy: str = "mark_transferred_out"
    ) -> str:
        """Preview diff for importing students from .xlsx, snapshot.sqlite, or db_transfer bundle."""
        clean_path, err_json = self._validate_sync_path(
            file_path, (".xlsx", ".xls", ".sqlite", ".db")
        )
        if err_json or not clean_path:
            return err_json or ""
        res = preview_student_sync(
            self.conn,
            clean_path,
            mode="merge",
            missing_policy=missing_policy or "mark_transferred_out",
        )
        return self._serialize_sync_result(res)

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
            file_path, (".xlsx", ".xls", ".sqlite", ".db")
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
        return self._serialize_sync_result(res)

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewSync(self, snapshot_path: str) -> str:
        """Calculate and return diff preview from incoming snapshot (backward-compatible)."""
        clean_path, err_json = self._validate_sync_path(snapshot_path, (".sqlite", ".db"))
        if err_json or not clean_path:
            return err_json or ""
        res = preview_student_sync(self.conn, clean_path, mode="merge", missing_policy="keep")
        return self._serialize_sync_result(res)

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
        return self._serialize_sync_result(res)

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.librarian")
    def getActivityLogs(self) -> str:
        """Fetch local activity logs."""
        rows = log_repo.get_activity_logs(self.conn, limit=100)
        return json.dumps(_sanitize_for_qml([dict(r) for r in rows]))

    @Slot(int, str, str, str, str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def updateBook(
        self,
        book_id: int,
        title: str,
        isbn: str = "",
        author: str = "",
        category_id_str: str = "",
        shelf_location: str = "",
    ) -> str:
        """Update book metadata from QML."""
        cat_id = int(category_id_str) if category_id_str and category_id_str.isdigit() else None
        res = self.catalog_svc.update_book(
            book_id=book_id,
            title=title,
            isbn=isbn or None,
            author=author or None,
            category_id=cat_id,
            shelf_location=shelf_location or None,
        )
        return json.dumps({"ok": res.ok, "error": res.error, "data": res.data})

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def deleteBook(self, book_id: int) -> str:
        """Retire (soft-delete) a book and all its copies."""
        res = self.catalog_svc.retire_book(book_id)
        return json.dumps({"ok": res.ok, "error": res.error})

    @Slot(int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def getBookCopiesDetail(self, book_id: int) -> str:
        """Get copy breakdown, active loans, and barcode details for editing."""
        res = self.catalog_svc.get_book_copies_summary(book_id)
        data = _sanitize_for_qml(res.data) if res.ok else None
        return json.dumps({"ok": res.ok, "error": res.error, "data": data})

    @Slot(int, int, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def adjustBookCopies(self, book_id: int, target_total: int) -> str:
        """Adjust total copies up or down for a book."""
        res = self.catalog_svc.adjust_total_copies(book_id, target_total, actor="Librarian")
        data = _sanitize_for_qml(res.data) if res.ok else None
        return json.dumps({"ok": res.ok, "error": res.error, "data": data})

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
        from core.library.services.isbn_service import (
            fetch_remote_providers,
            is_arabic_isbn,
            is_valid_isbn,
            normalize_isbn,
        )

        clean_raw = (isbn or "").strip()
        if clean_raw and not is_arabic_isbn(clean_raw):
            self.isbnLookupCompleted.emit(json.dumps({"ok": False, "error": "ลืมเปลี่ยนภาษา", "data": None}))
            return
        norm = normalize_isbn(clean_raw)
        if not is_valid_isbn(norm):
            self.isbnLookupCompleted.emit(json.dumps({"ok": False, "error": "cannot fetch data", "data": None}))
            return
        local_data = self.isbn_svc._lookup_local(norm)
        if local_data:
            payload = json.dumps({"ok": True, "error": None, "data": _sanitize_for_qml(local_data)})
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
                payload = json.dumps({"ok": True, "error": None, "data": _sanitize_for_qml(remote)})
            else:
                payload = json.dumps({"ok": False, "error": "cannot fetch data", "data": None})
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

    @Slot(str, int)
    @safe_slot_void(logger_name="smte.librarian")
    def setAppFont(self, family: str, pixel_size: int) -> None:
        """Update application-level font family and pixel size."""
        apply_qt_app_font(family, pixel_size)

    @Slot(result=str)
    @safe_slot_dict(logger_name="smte.librarian")
    def getLanServerInfo(self) -> str:
        """Return JSON connection details for the embedded Booth LAN server."""
        server = self.lan_manager.lan_server if self.lan_manager is not None else self.lan_server
        if server is None:
            return json.dumps({"running": False, "ip": "", "port": 0, "token": ""})
        running = bool(
            server.running
            if hasattr(server, "running")
            else getattr(server, "_httpd", None) is not None
        )
        if not running:
            return json.dumps({"running": False, "ip": "", "port": 0, "token": ""})
        return json.dumps({
            "running": True,
            "ip": str(server.get_lan_ip()),
            "port": int(server.port),
            "token": str(server.token),
        })

    def _ensure_lan_manager(self) -> Any:
        """Return active LanServiceManager, creating one lazily when needed."""
        if self.lan_manager is None:
            from core.network.lan_manager import LanServiceManager

            self.lan_manager = LanServiceManager(
                self.conn, config_path=self.lan_config_path, lan_server=self.lan_server
            )
        return self.lan_manager

    @Slot(result=str)
    @safe_slot_dict(logger_name="smte.librarian")
    def getLanConfig(self) -> str:
        """Return JSON status and configuration of the Librarian LAN server."""
        try:
            return json.dumps(self._ensure_lan_manager().status_dict())
        except Exception as exc:
            logger.exception("Failed to read LAN config: %s", exc)
            return json.dumps({"ok": False, "error": str(exc)})

    @Slot(bool, int, int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def saveAndApplyLanConfig(
        self, enabled: bool, port: int, discovery_port: int, token: str
    ) -> str:
        """Validate, persist, and live-apply Librarian LAN server settings."""
        try:
            mgr = self._ensure_lan_manager()
            result = mgr.apply_config(enabled, port, discovery_port, token)
            self.lan_server = mgr.lan_server
            return json.dumps(result)
        except Exception as exc:
            logger.exception("Failed to save and apply LAN config: %s", exc)
            return json.dumps({"ok": False, "error": str(exc)})

    def _active_db_realpath(self) -> Optional[str]:
        """Return canonical file path of the active SQLite database if file-backed."""
        return _active_db_realpath(self.conn)

    @staticmethod
    def _serialize_transfer_result(res: Any) -> str:
        if not res.ok:
            logger.warning("Librarian DB transfer failed: %s", res.error)
        payload = {
            "ok": bool(res.ok),
            "error": res.error,
            "data": _sanitize_for_qml(res.data) if res.ok else None,
        }
        return json.dumps(payload)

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
        return self._serialize_transfer_result(res)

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
        return self._serialize_transfer_result(res)

    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def previewBooksImport(self, input_path: str, mode: str = "merge") -> str:
        """Preview diff for importing a books .sqlite or .xlsx bundle."""
        clean_path, err = _validate_input_path(input_path, (".sqlite", ".db", ".xlsx"), self.conn)
        if err or not clean_path:
            return json.dumps({"ok": False, "error": err or "Invalid import path.", "data": None})
        return self._serialize_transfer_result(preview_books_import(self.conn, clean_path, mode=mode))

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
        return self._serialize_transfer_result(res)





