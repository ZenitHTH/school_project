"""Rust-style boundary decorators for Result services and PySide6 Qt @Slot adapters.

Provides `catch_result` (catch_unwind -> Result.fail) for service functions and
`safe_slot_*` decorators for Qt @Slot adapter methods so unhandled exceptions
never escape into QML or crash the UI.
"""
from __future__ import annotations

import functools
import json
import logging
from typing import Any, Callable, TypeVar

from core.shared.result import Result

F = TypeVar("F", bound=Callable[..., Any])

DEFAULT_ERROR_MSG = "เกิดข้อผิดพลาดภายในระบบ"


def _format_exc_message(default_error: str, exc: Exception) -> str:
    return f"{default_error}: {type(exc).__name__}: {exc}"


def _slot_error_json(default_error: str, exc: Exception) -> str:
    payload = {"ok": False, "error": _format_exc_message(default_error, exc), "data": None}
    return json.dumps(payload, ensure_ascii=False)


def _warn_if_json_error(logger: logging.Logger, qualname: str, result: Any) -> None:
    if not isinstance(result, str) or not result.lstrip().startswith("{"):
        return
    try:
        payload = json.loads(result)
    except Exception:
        return
    if isinstance(payload, dict) and payload.get("ok") is False:
        logger.warning("%s returned error: %s", qualname, payload.get("error"))


def _wrap_result(fn: F, logger_name: str, default_error: str, log_err: bool) -> F:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        logger = logging.getLogger(logger_name)
        try:
            res = fn(*args, **kwargs)
        except Exception as exc:
            logger.exception("Unhandled error in %s: %s", fn.__qualname__, exc)
            return Result.fail(_format_exc_message(default_error, exc))
        if log_err and isinstance(res, Result) and not res.ok:
            logger.warning("%s failed: %s", fn.__qualname__, res.error)
        return res

    wrapper._smte_result_guard = True  # type: ignore[attr-defined]
    return wrapper  # type: ignore[return-value]


def catch_result(
    logger_name: str = "smte.service",
    default_error: str = DEFAULT_ERROR_MSG,
    log_err: bool = True,
) -> Callable[[F], F]:
    """Catch unhandled exceptions in Result-returning functions and return Result.fail."""

    def decorator(fn: F) -> F:
        return _wrap_result(fn, logger_name, default_error, log_err)

    return decorator


def _wrap_slot_result(fn: F, logger_name: str, default_error: str) -> F:
    slot_order_ok = not hasattr(fn, "_slots")

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        logger = logging.getLogger(logger_name)
        try:
            res = fn(*args, **kwargs)
        except Exception as exc:
            logger.exception("Unhandled slot error in %s: %s", fn.__qualname__, exc)
            return _slot_error_json(default_error, exc)
        _warn_if_json_error(logger, fn.__qualname__, res)
        return res

    wrapper._smte_safe_slot = "result"  # type: ignore[attr-defined]
    wrapper._smte_slot_order_ok = slot_order_ok  # type: ignore[attr-defined]
    return wrapper  # type: ignore[return-value]


def safe_slot_result(
    logger_name: str = "smte.adapter",
    default_error: str = DEFAULT_ERROR_MSG,
) -> Callable[[F], F]:
    """Guard a Qt @Slot returning JSON {'ok', 'error', 'data'} against unhandled exceptions."""

    def decorator(fn: F) -> F:
        return _wrap_slot_result(fn, logger_name, default_error)

    return decorator


def _copy_fallback(fallback: Any) -> Any:
    return fallback.copy() if isinstance(fallback, (list, dict, set)) else fallback


def _wrap_slot_value(fn: F, fallback: Any, logger_name: str, kind: str) -> F:
    slot_order_ok = not hasattr(fn, "_slots")

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            logging.getLogger(logger_name).exception(
                "Unhandled slot error in %s: %s", fn.__qualname__, exc
            )
            return _copy_fallback(fallback)

    wrapper._smte_safe_slot = kind  # type: ignore[attr-defined]
    wrapper._smte_slot_order_ok = slot_order_ok  # type: ignore[attr-defined]
    return wrapper  # type: ignore[return-value]


def safe_slot_value(
    fallback: Any,
    logger_name: str = "smte.adapter",
    *,
    _kind: str = "value",
) -> Callable[[F], F]:
    """Guard a Qt @Slot returning a fixed fallback value on unhandled exceptions."""

    def decorator(fn: F) -> F:
        return _wrap_slot_value(fn, fallback, logger_name, _kind)

    return decorator


def safe_slot_list(logger_name: str = "smte.adapter") -> Callable[[F], F]:
    """Guard a Qt @Slot returning a JSON array string, falling back to '[]'."""
    return safe_slot_value("[]", logger_name=logger_name, _kind="list")


def safe_slot_dict(logger_name: str = "smte.adapter") -> Callable[[F], F]:
    """Guard a Qt @Slot returning a JSON object string, falling back to '{}'."""
    return safe_slot_value("{}", logger_name=logger_name, _kind="dict")


def safe_slot_bool(default: bool = False, logger_name: str = "smte.adapter") -> Callable[[F], F]:
    """Guard a Qt @Slot(..., result=bool), falling back to `default`."""
    return safe_slot_value(default, logger_name=logger_name, _kind="bool")


def safe_slot_int(default: int = 0, logger_name: str = "smte.adapter") -> Callable[[F], F]:
    """Guard a Qt @Slot(..., result=int), falling back to `default`."""
    return safe_slot_value(default, logger_name=logger_name, _kind="int")


def safe_slot_void(logger_name: str = "smte.adapter") -> Callable[[F], F]:
    """Guard a void Qt @Slot(...) with no return value."""
    return safe_slot_value(None, logger_name=logger_name, _kind="void")


def inspect_qt_slot_safety(cls: type) -> list[str]:
    """Return names of @Slot methods on cls missing a @safe_slot_* guard below @Slot."""
    unguarded: list[str] = []
    seen: set[str] = set()
    for base in cls.__mro__:
        if base is object or base.__module__.startswith("PySide6"):
            continue
        for name, member in base.__dict__.items():
            if name in seen or not callable(member):
                continue
            seen.add(name)
            if not hasattr(member, "_slots"):
                continue
            has_guard = bool(getattr(member, "_smte_safe_slot", None))
            order_ok = getattr(member, "_smte_slot_order_ok", True)
            if not has_guard or not order_ok:
                unguarded.append(name)
    return unguarded
