"""Diagnostic log readers and OS log-folder launcher for in-app troubleshooting."""
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.shared import app_logging
from data.paths import get_app_log_dir

_LOG_LINE_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+(DEBUG|INFO|WARNING|ERROR|CRITICAL)\s+([^:]+):\s*(.*)$"
)
_ERROR_LEVELS = frozenset({"ERROR", "CRITICAL"})


def get_active_app_name() -> Optional[str]:
    """Return active app name registered via setup_app_logging, if any."""
    name = app_logging.get_active_app_name()
    if name:
        return name
    return getattr(logging.getLogger("smte"), "_smte_app", None)


def get_log_paths(app_name: Optional[str] = None) -> Dict[str, str]:
    """Return resolved log directory and file paths for the active or given app."""
    resolved = app_name or get_active_app_name() or "SMTE"
    log_dir = get_app_log_dir(resolved)
    return {
        "app_name": resolved,
        "log_dir": str(log_dir),
        "app_log": str(log_dir / "app.log"),
        "crash_log": str(log_dir / "crash.log"),
    }


def _append_continuation(entries: List[Dict[str, str]], line: str) -> None:
    if entries:
        prev = entries[-1]
        prev["message"] = f"{prev['message']}\n{line}" if prev["message"] else line
        prev["raw"] = f"{prev['raw']}\n{line}"
        return
    if line.strip():
        entries.append({"timestamp": "", "level": "INFO", "logger": "", "message": line, "raw": line})


def _parse_log_entries(text: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    for line in text.splitlines():
        match = _LOG_LINE_RE.match(line)
        if not match:
            _append_continuation(entries, line)
            continue
        ts, lvl, logger_name, msg = match.groups()
        entries.append(
            {"timestamp": ts, "level": lvl, "logger": logger_name.strip(), "message": msg, "raw": line}
        )
    return entries


def _read_crash_excerpt(crash_path: Path, max_lines: int = 80) -> str:
    if not crash_path.is_file():
        return ""
    lines = crash_path.read_text(encoding="utf-8", errors="replace").splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    return "\n".join(lines).strip()


def _select_entries(text: str, max_lines: int, errors_only: bool) -> List[Dict[str, str]]:
    entries = _parse_log_entries(text)
    if errors_only:
        entries = [entry for entry in entries if entry["level"] in _ERROR_LEVELS]
    limit = int(max_lines)
    if limit <= 0:
        return []
    return list(reversed(entries[-limit:]))


def _build_diag_payload(
    paths: Dict[str, str], entries: List[Dict[str, str]], crash_excerpt: str
) -> Dict[str, Any]:
    return {
        "ok": True,
        "data": {
            "app_name": paths["app_name"],
            "log_dir": paths["log_dir"],
            "app_log_path": paths["app_log"],
            "crash_log_path": paths["crash_log"],
            "entries": entries,
            "crash_excerpt": crash_excerpt,
        },
        "error": None,
    }


def read_diagnostic_logs(
    app_name: Optional[str] = None, max_lines: int = 300, errors_only: bool = False
) -> Dict[str, Any]:
    """Read app.log and crash.log, returning parsed entries in newest-first order."""
    paths = get_log_paths(app_name)
    app_log = Path(paths["app_log"])
    crash_log = Path(paths["crash_log"])
    try:
        text = app_log.read_text(encoding="utf-8", errors="replace") if app_log.is_file() else ""
        entries = _select_entries(text, max_lines=max_lines, errors_only=errors_only)
        crash_excerpt = _read_crash_excerpt(crash_log)
    except OSError as exc:
        return {"ok": False, "data": None, "error": str(exc)}
    return _build_diag_payload(paths, entries, crash_excerpt)


def _try_qt_open(log_dir: Path) -> bool:
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices, QGuiApplication

        if QGuiApplication.instance() is None:
            return False
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_dir))))
    except Exception:
        return False


def _launch_folder(log_dir: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(log_dir))  # type: ignore[attr-defined]
        return
    cmd = ["open", str(log_dir)] if sys.platform == "darwin" else ["xdg-open", str(log_dir)]
    subprocess.Popen(cmd)


def open_log_folder(app_name: Optional[str] = None) -> Dict[str, Any]:
    """Open the per-app log directory in the OS file manager without raising."""
    paths = get_log_paths(app_name)
    log_dir = Path(paths["log_dir"])
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        _launch_folder(log_dir)
        return {"ok": True, "path": str(log_dir), "error": None}
    except Exception as exc:
        if _try_qt_open(log_dir):
            return {"ok": True, "path": str(log_dir), "error": None}
        return {"ok": False, "path": str(log_dir), "error": str(exc)}
