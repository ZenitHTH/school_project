"""Crash, uncaught-exception, faulthandler, and Qt/QML logging hooks."""
import faulthandler
import io
import logging
import sys
import threading
from pathlib import Path
from typing import IO, Any, Optional

_crash_log_file: Optional[IO[str]] = None
_qt_handler_installed = False
_qt_message_handler: Any = None


def _safe_log_crash(message: str, exc_info: Any) -> None:
    try:
        logging.getLogger("smte.crash").critical(message, exc_info=exc_info)
    except Exception:
        pass


def _install_sys_excepthook() -> None:
    if getattr(sys.excepthook, "_smte_crash_hook", False):
        return
    prev_hook = sys.excepthook

    def _hook(exc_type: Any, exc_value: Any, exc_tb: Any) -> None:
        is_kbd = isinstance(exc_type, type) and issubclass(exc_type, KeyboardInterrupt)
        if not is_kbd:
            _safe_log_crash("Unhandled exception", (exc_type, exc_value, exc_tb))
        try:
            if prev_hook is not None:
                prev_hook(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    _hook._smte_crash_hook = True  # type: ignore[attr-defined]
    sys.excepthook = _hook


def _install_threading_excepthook() -> None:
    if getattr(threading.excepthook, "_smte_crash_hook", False):
        return
    prev_hook = threading.excepthook

    def _hook(args: threading.ExceptHookArgs) -> None:
        thread_name = getattr(args.thread, "name", "unknown") if args.thread is not None else "unknown"
        _safe_log_crash(
            f"Unhandled thread exception in {thread_name}",
            (args.exc_type, args.exc_value, args.exc_traceback),
        )
        try:
            if prev_hook is not None:
                prev_hook(args)
        except Exception:
            pass

    _hook._smte_crash_hook = True  # type: ignore[attr-defined]
    threading.excepthook = _hook


def install_exception_hooks() -> None:
    """Idempotently wrap sys.excepthook and threading.excepthook to log crashes."""
    _install_sys_excepthook()
    _install_threading_excepthook()


def _close_crash_log_file() -> None:
    global _crash_log_file
    if _crash_log_file is None:
        return
    try:
        faulthandler.disable()
    except Exception:
        pass
    try:
        _crash_log_file.close()
    except Exception:
        pass
    _crash_log_file = None


def enable_faulthandler(log_dir: Path) -> None:
    """Enable faulthandler writing fatal/C++ traces into <log_dir>/crash.log."""
    global _crash_log_file
    _close_crash_log_file()
    try:
        target_dir = Path(log_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        fh = (target_dir / "crash.log").open("a", encoding="utf-8")
    except OSError as exc:
        logging.getLogger("smte.crash").warning("Failed to open crash.log: %s", exc)
        return
    _crash_log_file = fh
    try:
        faulthandler.enable(file=fh, all_threads=True)
    except (AttributeError, ValueError, OSError, RuntimeError, io.UnsupportedOperation) as exc:
        logging.getLogger("smte.crash").warning("faulthandler unavailable: %s", exc)


def _qt_level_for(msg_type: Any, qt_msg_type: Any) -> int:
    if msg_type == qt_msg_type.QtDebugMsg:
        return logging.DEBUG
    if msg_type == qt_msg_type.QtInfoMsg:
        return logging.INFO
    if msg_type == qt_msg_type.QtWarningMsg:
        return logging.WARNING
    if msg_type == qt_msg_type.QtCriticalMsg:
        return logging.ERROR
    return logging.CRITICAL


def _format_qt_message(context: Any, message: str) -> str:
    file_name = getattr(context, "file", None)
    line = getattr(context, "line", 0)
    if file_name:
        loc = f"{file_name}:{line}" if line else str(file_name)
        return f"{message} ({loc})"
    return str(message)


def install_qt_message_handler() -> None:
    """Idempotently install Qt message handler routing Qt/QML logs to smte.qt."""
    global _qt_handler_installed, _qt_message_handler
    if _qt_handler_installed:
        return
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return
    logger = logging.getLogger("smte.qt")

    def _handler(msg_type: Any, context: Any, message: str) -> None:
        try:
            logger.log(_qt_level_for(msg_type, QtMsgType), "%s", _format_qt_message(context, message))
        except Exception:
            pass

    _qt_message_handler = _handler
    qInstallMessageHandler(_handler)
    _qt_handler_installed = True


def _log_qml_warnings(warnings_list: Any) -> None:
    logger = logging.getLogger("smte.qt")
    for item in warnings_list or []:
        try:
            text = item.toString() if hasattr(item, "toString") else str(item)
            logger.warning("QML warning: %s", text)
        except Exception:
            pass


def connect_qml_engine_warnings(engine: Any) -> None:
    """Connect QQmlEngine.warnings signal to smte.qt logger idempotently."""
    if engine is None or getattr(engine, "_smte_warnings_connected", False):
        return
    warnings_signal = getattr(engine, "warnings", None)
    connect_fn = getattr(warnings_signal, "connect", None)
    if not callable(connect_fn):
        return
    connect_fn(_log_qml_warnings)
    try:
        engine._smte_warnings_connected = True
    except Exception:
        pass
