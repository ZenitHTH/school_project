import os
import json
import logging
import sqlite3
import datetime
from typing import Any, Dict, List, Optional, Tuple

from core.shared.mock_qt import (
    QObject, Signal, Slot, HAVE_QT,
    NUMERIC_KEYS, _sanitize_for_qml, normalize_file_path,
)
from core.shared.path_validation import (
    active_db_realpath as _active_db_realpath,
    validate_input_path as _validate_input_path,
    validate_output_path as _validate_output_path,
)
from core.shared.result_guards import (
    safe_slot_bool,
    safe_slot_dict,
    safe_slot_int,
    safe_slot_list,
    safe_slot_result,
)
from core.shared.settings_service import SettingsService
from core.shared.settings_adapter_mixin import SettingsAdapterMixin
from core.importers.xlsx_validator import validate_xlsx_structure
from core.student.services.student_service import StudentService
from core.student.services.enrollment_service import EnrollmentService
from data.paths import get_app_data_dir, get_default_documents_dir
from data.repositories import log_repo
from data.sync.export import export_snapshot
from apps.student_management_app.adapters.roster_import_helper import (
    execute_safe_roster_import,
    execute_forced_roster_import,
)


logger = logging.getLogger("smte.student")


def _json_result(ok: bool, data: Any = None, error: Optional[str] = None, warnings: Optional[List[Any]] = None) -> str:
    payload: Dict[str, Any] = {
        "ok": bool(ok),
        "error": error,
        "data": _sanitize_for_qml(data) if data is not None else None,
    }
    if warnings is not None:
        payload["warnings"] = _sanitize_for_qml(warnings)
    return json.dumps(payload)


def _default_snapshot_output_path() -> str:
    """Resolve a safe user-writable default path for snapshot export."""
    docs = get_default_documents_dir()
    if docs.is_dir() and os.access(docs, os.W_OK):
        return str(docs / "snapshot.sqlite")
    return str(get_app_data_dir("SMTE-StudentManagement") / "snapshot.sqlite")


class StudentAdminAdapter(QObject, SettingsAdapterMixin):
    """Bridge between PySide6/QML and core services for Student Management App."""

    log_app_name = "SMTE-StudentManagement"

    def __init__(self, conn: sqlite3.Connection, settings_service: Optional[SettingsService] = None):
        super().__init__()
        self.conn = conn
        self.student_svc = StudentService(conn)
        self.enrollment_svc = EnrollmentService(conn)
        self.settings_svc = settings_service or SettingsService()
        self._diff_cache: Optional[Tuple[str, int, int, int, Any]] = None

    @Slot(result=bool)
    @safe_slot_bool(default=False, logger_name="smte.student")
    def isFirstLaunch(self) -> bool:
        """Return True if no students exist and first-launch setup has not been completed."""
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT COUNT(*) FROM students;")
            if cur.fetchone()[0] > 0:
                return False
            cur.execute("SELECT value FROM sync_state WHERE key = 'first_launch_done';")
            row = cur.fetchone()
            return row is None or row[0] != "1"
        except Exception as exc:
            logger.exception("isFirstLaunch check failed: %s", exc)
            return False

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def initializeBlankDatabase(self, actor: str = "Admin") -> str:
        """Confirm blank database initialization and mark first-launch complete."""
        try:
            now = datetime.datetime.now().isoformat()
            self.conn.execute(
                "INSERT OR REPLACE INTO sync_state (key, value, updated_at) VALUES ('first_launch_done', '1', ?);",
                (now,),
            )
            self.conn.commit()
            from core.shared.log_service import record_activity
            record_activity(
                self.conn, action="system.init_blank_db", entity_type="system", entity_id=0,
                detail="Initialized blank database following table rules.", actor=actor,
            )
            return json.dumps({"ok": True, "message": "Initialized blank database successfully."})
        except Exception as e:
            logger.exception("Failed to initialize blank student database: %s", e)
            return json.dumps({"ok": False, "error": str(e)})

    @Slot(str, int, result=str)
    @safe_slot_list(logger_name="smte.student")
    def searchStudents(self, query: str, offset: int = 0) -> str:
        """Search students and return JSON string for QML ListModel."""
        res = self.student_svc.search(query=query, limit=50, offset=offset)
        data = _sanitize_for_qml(res.data) if res.ok else []
        return json.dumps(data)

    @Slot(str, result=int)
    @safe_slot_int(default=0, logger_name="smte.student")
    def countStudents(self, query: str) -> int:
        """Count total students matching query for pagination."""
        res = self.student_svc.count(query=query)
        return res.data if res.ok else 0

    @Slot(int, result=str)
    @safe_slot_dict(logger_name="smte.student")
    def getStudent(self, student_id: int) -> str:
        """Get student detail and return JSON string."""
        res = self.student_svc.get(student_id)
        data = _sanitize_for_qml(res.data) if res.ok else {}
        return json.dumps(data)

    @Slot(result=str)
    @safe_slot_dict(logger_name="smte.student")
    def getLatestEnrollmentTerm(self) -> str:
        """Return latest CE academic_year and semester from enrollments, or current year/1."""
        row = self.conn.execute(
            "SELECT academic_year, semester FROM enrollments ORDER BY academic_year DESC, semester DESC LIMIT 1;"
        ).fetchone()
        if row and row[0]:
            year = int(row[0])
            if year > 2400:
                year -= 543
            sem = int(row[1]) if row[1] in (1, 2) else 1
            return json.dumps({"academic_year": year, "semester": sem})
        return json.dumps({"academic_year": datetime.date.today().year, "semester": 1})

    @Slot(int, str, str, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def updateStatus(self, student_id: int, new_status: str, reason: str = "", actor: str = "Admin") -> str:
        """Execute legal status change."""
        res = self.student_svc.update_status(student_id, new_status, reason=reason or None, actor=actor)
        return _json_result(res.ok, res.data, res.error)

    @Slot(int, int, str, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def changeStudentID(self, old_id: int, new_id: int, reason: str = "", actor: str = "Admin") -> str:
        """Change student ID with cascade."""
        res = self.student_svc.change_student_id(old_id, new_id, reason=reason or None, actor=actor)
        return _json_result(res.ok, res.data, res.error)

    @Slot(int, str, str, str, str, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def updateName(self, student_id: int, prefix: str, first_name: str, last_name: str, reason: str = "", actor: str = "Admin") -> str:
        """Update student name."""
        res = self.student_svc.update_name(
            student_id, prefix=prefix or None, first_name=first_name,
            last_name=last_name, reason=reason or None, actor=actor,
        )
        return _json_result(res.ok, error=res.error)

    @Slot(int, int, str, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def changeClassroom(self, student_id: int, new_room: int, reason: str = "", actor: str = "Admin") -> str:
        """Move student to another room."""
        res = self.enrollment_svc.change_classroom(student_id, new_room, reason=reason or None, actor=actor)
        return _json_result(res.ok, res.data, res.error)

    @Slot(int, int, int, int, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def bulkPromote(self, src_year: int, src_sem: int, tgt_year: int, tgt_sem: int, actor: str = "Admin") -> str:
        """Run year-end bulk promotion."""
        res = self.enrollment_svc.promote_students(src_year, src_sem, tgt_year, tgt_sem, actor=actor)
        return _json_result(res.ok, res.data, res.error)

    @Slot(str, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def exportSnapshot(self, output_path: str = "", actor: str = "Admin") -> str:
        """Export snapshot for LINE sync."""
        target = output_path if (output_path or "").strip() else _default_snapshot_output_path()
        normalized, real_path, err = _validate_output_path(target, (".sqlite", ".db"), self.conn)
        if err or not real_path or not normalized:
            return _json_result(False, None, err or "Invalid snapshot output path.")
        res = export_snapshot(self.conn, real_path, actor=actor)
        if not res.ok:
            logger.warning("Snapshot export failed (%s): %s", real_path, res.error)
        data = dict(res.data) if res.ok and isinstance(res.data, dict) else res.data
        if res.ok and isinstance(data, dict):
            data["output_path"] = normalized
        return _json_result(res.ok, data, res.error)

    @Slot(int, result=str)
    @safe_slot_dict(logger_name="smte.student")
    def getHistory(self, student_id: int) -> str:
        """Fetch student audit history."""
        res = self.student_svc.get_history(student_id)
        return json.dumps(_sanitize_for_qml(res.data) if res.ok else {})

    @Slot(str, bool, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def importXlsx(self, xlsx_path: str, force: bool = False, actor: str = "Admin") -> str:
        """Validate and import student roster xlsx with re-import safeguard."""
        clean_path, err = _validate_input_path(xlsx_path, (".xlsx",), self.conn)
        if err or not clean_path:
            return _json_result(False, None, err or "Invalid Excel path.")
        if force:
            res = execute_forced_roster_import(self.conn, clean_path, actor=actor)
        else:
            res = execute_safe_roster_import(self.conn, clean_path, actor=actor)
        return json.dumps(_sanitize_for_qml(res))

    def _xlsx_cache_key(self, clean_path: str) -> Optional[Tuple[str, int, int, int]]:
        try:
            st = os.stat(clean_path)
            return (clean_path, st.st_mtime_ns, st.st_size, self.conn.total_changes)
        except OSError as exc:
            logger.debug("Unable to stat xlsx path %s: %s", clean_path, exc)
            return None

    @Slot(str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def previewXlsxDiff(self, xlsx_path: str) -> str:
        """Preview categorized diff for recurring xlsx re-import / promotion."""
        clean_path, err = _validate_input_path(xlsx_path, (".xlsx",), self.conn)
        if err or not clean_path:
            return _json_result(False, None, err or "Invalid Excel path.")
        key = self._xlsx_cache_key(clean_path)
        if key is not None and self._diff_cache is not None and self._diff_cache[:4] == key:
            res = self._diff_cache[4]
            return _json_result(res.ok, res.data, res.error, list(res.warnings or []))
        val_res = validate_xlsx_structure(clean_path)
        if not val_res.ok:
            return _json_result(False, None, val_res.error)
        from core.importers.xlsx_diff_importer import calculate_xlsx_diff
        res = calculate_xlsx_diff(self.conn, clean_path)
        if res.ok and key is not None:
            self._diff_cache = (*key, res)
        return _json_result(res.ok, res.data, res.error, list(res.warnings or []))

    @Slot(str, int, int, str, result=str)
    @safe_slot_result(logger_name="smte.student")
    def applyXlsxDiff(self, xlsx_path: str, academic_year: int, semester: int, actor: str = "Admin") -> str:
        """Apply xlsx diff atomically inside one transaction."""
        clean_path, err = _validate_input_path(xlsx_path, (".xlsx",), self.conn)
        if err or not clean_path:
            return _json_result(False, None, err or "Invalid Excel path.", [])
        from core.importers.xlsx_diff_importer import calculate_xlsx_diff, apply_xlsx_diff
        key = self._xlsx_cache_key(clean_path)
        if key is not None and self._diff_cache is not None and self._diff_cache[:4] == key:
            diff_res = self._diff_cache[4]
        else:
            diff_res = calculate_xlsx_diff(self.conn, clean_path)
        self._diff_cache = None
        if not diff_res.ok:
            logger.warning("Xlsx diff preview failed (%s): %s", clean_path, diff_res.error)
            return _json_result(False, None, diff_res.error, list(diff_res.warnings or []))
        res = apply_xlsx_diff(self.conn, diff_res.data, academic_year, semester, actor=actor)
        if not res.ok:
            logger.warning("Xlsx diff apply failed (%s): %s", clean_path, res.error)
        return _json_result(res.ok, res.data, res.error, list(res.warnings or []))

    @Slot(result=str)
    @safe_slot_list(logger_name="smte.student")
    def getActivityLogs(self) -> str:
        """Fetch local activity log entries."""
        rows = log_repo.get_activity_logs(self.conn, limit=100)
        return json.dumps(_sanitize_for_qml([dict(r) for r in rows]))
