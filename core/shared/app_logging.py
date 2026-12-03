"""Application-wide logging bootstrap.

Configures the shared "smte" logger and attaches the same rotating file +
stderr handlers to "apps", "core", and "data" namespaces (keeping their
propagation enabled so pytest caplog captures records). Idempotent per app.
"""
import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Any, List, Optional

from core.shared.crash_hooks import (
    connect_qml_engine_warnings,
    enable_faulthandler,
    install_exception_hooks,
    install_qt_message_handler,
)
from data.paths import get_app_log_dir

FMT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DATE_FMT = "%Y-%m-%d %H:%M:%S"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3

_NAMESPACE_LOGGERS = ("apps", "core", "data")
_active_app_name: Optional[str] = None
_managed_handlers: List[logging.Handler] = []


def get_active_app_name() -> Optional[str]:
    """Return the active app_name configured via setup_app_logging."""
    return _active_app_name


def _clear_managed_handlers() -> None:
    for name in ("smte", *_NAMESPACE_LOGGERS):
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            if getattr(handler, "_smte_managed", False):
                logger.removeHandler(handler)
    for handler in _managed_handlers:
        try:
            handler.close()
        except Exception:
            pass
    _managed_handlers.clear()


def _build_handlers(log_dir: Path) -> List[logging.Handler]:
    formatter = logging.Formatter(FMT, DATE_FMT)
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "app.log", maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    file_handler._smte_managed = True  # type: ignore[attr-defined]
    handlers: List[logging.Handler] = [file_handler]
    if sys.stderr is not None:
        stderr_handler = logging.StreamHandler(sys.stderr)
        stderr_handler.setLevel(logging.WARNING)
        stderr_handler.setFormatter(formatter)
        stderr_handler._smte_managed = True  # type: ignore[attr-defined]
        handlers.append(stderr_handler)
    return handlers


def _attach_handlers(handlers: List[logging.Handler]) -> logging.Logger:
    root = logging.getLogger("smte")
    root.setLevel(logging.DEBUG)
    root.propagate = False
    for handler in handlers:
        root.addHandler(handler)
    for ns in _NAMESPACE_LOGGERS:
        ns_logger = logging.getLogger(ns)
        ns_logger.setLevel(logging.DEBUG)
        for handler in handlers:
            ns_logger.addHandler(handler)
    return root


def setup_app_logging(app_name: str, install_hooks: bool = True) -> logging.Logger:
    """Configure shared 'smte' and 'apps'/'core'/'data' loggers for this app."""
    global _active_app_name
    root = logging.getLogger("smte")
    if getattr(root, "_smte_app", None) == app_name:
        return root
    _clear_managed_handlers()
    log_dir = get_app_log_dir(app_name)
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers = _build_handlers(log_dir)
    _managed_handlers.extend(handlers)
    _attach_handlers(handlers)
    _active_app_name = app_name
    root._smte_app = app_name  # type: ignore[attr-defined]
    if install_hooks:
        install_exception_hooks()
        enable_faulthandler(log_dir)
    root.info("logging initialized: file=%s", handlers[0].baseFilename)  # type: ignore[attr-defined]
    return root


def install_qt_logging(engine: Any = None) -> None:
    """Install Qt message handler and optionally attach QML engine warnings."""
    install_qt_message_handler()
    if engine is not None:
        connect_qml_engine_warnings(engine)


def log_exception(logger_name: str, context: str, exc: BaseException) -> None:
    """Log an exception with traceback under the specified logger name."""
    logger = logging.getLogger(logger_name)
    if isinstance(exc, BaseException):
        logger.error("%s: %s", context, exc, exc_info=(type(exc), exc, exc.__traceback__))
        return
    logger.error("%s: %r", context, exc)
