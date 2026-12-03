import json
import logging
from typing import Any, Optional
from core.shared.mock_qt import Slot, apply_qt_app_font
from core.shared.result_guards import (
    safe_slot_result,
    safe_slot_void,
)
from core.shared.settings_service import SettingsService

try:
    from core.shared import log_diagnostics as _log_diagnostics
except ImportError:  # pragma: no cover - optional until crash-core lands
    _log_diagnostics = None  # type: ignore[assignment]

logger = logging.getLogger("smte.diagnostics")


def _resolve_log_diagnostics() -> Any:
    """Return the log_diagnostics module, importing lazily when available."""
    if _log_diagnostics is not None:
        return _log_diagnostics
    from core.shared import log_diagnostics
    return log_diagnostics


class SettingsAdapterMixin:
    """Reusable Qt Slot mixin providing visual settings and log diagnostics for adapters."""

    settings_svc: SettingsService
    log_app_name: Optional[str] = None

    def _resolve_log_app_name(self, diag: Any) -> Optional[str]:
        active = diag.get_active_app_name() if hasattr(diag, "get_active_app_name") else None
        return active or getattr(self, "log_app_name", None)

    @Slot(str, int, float, result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def saveSettings(self, fontFamily: str, fontSize: int, uiScale: float) -> str:
        """Persist visual settings to disk."""
        res = self.settings_svc.save_settings(fontFamily, fontSize, uiScale)
        return json.dumps({"ok": res.ok, "data": res.data, "error": res.error})

    @Slot(result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def loadSettings(self) -> str:
        """Load visual settings from disk."""
        data = self.settings_svc.load_settings()
        return json.dumps({"ok": True, "data": data})

    @Slot(result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def resetSettings(self) -> str:
        """Reset visual settings to defaults on disk."""
        res = self.settings_svc.reset_settings()
        return json.dumps({"ok": res.ok, "data": res.data, "error": res.error})

    @Slot(str, int)
    @safe_slot_void(logger_name="smte.adapter")
    def setAppFont(self, family: str, pixel_size: int) -> None:
        """Update application-level font family and pixel size."""
        apply_qt_app_font(family, pixel_size)

    @Slot(result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def getLogInfo(self) -> str:
        """Return JSON metadata and file paths for the active application logs."""
        try:
            diag = _resolve_log_diagnostics()
            app_name = self._resolve_log_app_name(diag)
            paths = diag.get_log_paths(app_name=app_name)
            return json.dumps({"ok": True, "data": paths}, ensure_ascii=False)
        except Exception as exc:
            logger.exception("Failed to get log info: %s", exc)
            return json.dumps({"ok": False, "data": {}, "error": str(exc)}, ensure_ascii=False)

    @Slot(int, bool, result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def getSystemLogs(self, max_lines: int = 200, errors_only: bool = False) -> str:
        """Return JSON diagnostic log entries and crash excerpt for the active app."""
        try:
            diag = _resolve_log_diagnostics()
            app_name = self._resolve_log_app_name(diag)
            limit = max(1, int(max_lines)) if max_lines else 200
            payload = diag.read_diagnostic_logs(
                app_name=app_name, max_lines=limit, errors_only=bool(errors_only)
            )
            return json.dumps(payload, ensure_ascii=False)
        except Exception as exc:
            logger.exception("Failed to read system logs: %s", exc)
            return json.dumps(
                {"ok": False, "data": {"entries": [], "crash_excerpt": ""}, "error": str(exc)},
                ensure_ascii=False,
            )

    @Slot(result=str)
    @safe_slot_result(logger_name="smte.adapter")
    def openLogFolder(self) -> str:
        """Open the OS log directory for the active app and return JSON result."""
        try:
            diag = _resolve_log_diagnostics()
            app_name = self._resolve_log_app_name(diag)
            result = diag.open_log_folder(app_name=app_name)
            return json.dumps(result, ensure_ascii=False)
        except Exception as exc:
            logger.exception("Failed to open log folder: %s", exc)
            return json.dumps({"ok": False, "path": "", "error": str(exc)}, ensure_ascii=False)
