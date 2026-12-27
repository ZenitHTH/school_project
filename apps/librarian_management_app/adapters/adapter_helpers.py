"""Shared JSON serialization and worker signal helpers for LibrarianAdminAdapter."""

import json
import logging
from typing import Any, Optional

from core.shared.qt_compat import QObject, Signal, _sanitize_for_qml

logger = logging.getLogger("smte.librarian")


class _IsbnWorkerSignals(QObject):
    done = Signal(str, object)


def _json_result(ok: bool, data: Any = None, error: Optional[str] = None) -> str:
    return json.dumps({
        "ok": bool(ok),
        "error": error,
        "data": _sanitize_for_qml(data) if data is not None else None,
    })


def _json_list(res: Any) -> str:
    return json.dumps(_sanitize_for_qml(res.data) if res.ok else [])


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


def _serialize_transfer_result(res: Any) -> str:
    if not res.ok:
        logger.warning("Librarian DB transfer failed: %s", res.error)
    payload = {
        "ok": bool(res.ok),
        "error": res.error,
        "data": _sanitize_for_qml(res.data) if res.ok else None,
    }
    return json.dumps(payload)
