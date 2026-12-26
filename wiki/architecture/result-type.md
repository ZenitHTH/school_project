---
owners:
  - core/shared/result.py
  - core/shared/result_guards.py
tests:
  - tests/test_result_type.py
  - tests/test_service_crash_guards.py
  - tests/test_adapter_crash_guards.py
  - tests/test_safe_boundaries.py
last_synced: b260b0c
---

# Rust-Style Result Type & Crash Guards

All service boundaries return `Result[T, E]` from `core/shared/result.py` instead of raising unhandled exceptions across layers. Boundary decorators in `core/shared/result_guards.py` enforce safe failure conversion at both the service and Qt `@Slot` layers.

---

## 1. `Result[T, E]` API (`core/shared/result.py`)

```python
from core.shared.result import Ok, Err, Result, UnwrapFailedError

res_ok = Ok("value", warnings=["non-critical warning"])
res_err = Err("error message", data=None, warnings=["context"])

# Backward-compatible factory methods
res_leg = Result.success(data="legacy")
res_fail = Result.fail(error="failed")
```

- **Fields**: `ok: bool`, `error: Optional[E]`, `data: Optional[T]`, `warnings: List[str]`.
- **Inspectors**: `is_ok()`, `is_err()`, `has_warnings()`.
- **Warnings**: fluent `with_warning(msg)`, `with_warnings(msgs)`.
- **Unwraps**: `unwrap()`, `unwrap_or(default)`, `expect(msg)` (raises `UnwrapFailedError` on `Err`).
- **Combinators**: `map(op)`, `map_err(op)`, `and_then(op)` (merges warnings from both steps).
- **Serialization**: `to_dict()` → `{"ok", "data", "error", "warnings"}`.

### Constructor Style Split Across the Codebase
Both styles produce identical `Result` instances, with each module consistently using one convention:

| Style | Modules |
|---|---|
| `Result.success(...)` / `Result.fail(...)` (legacy) | `core/importers/{build_db,xlsx_diff_importer,xlsx_validator}.py`, `core/library/services/{catalog,fine,loan,reservation}_service.py`, `core/student/services/{enrollment,student}_service.py`, `data/sync/{apply,diff,export}.py`, `core/shared/result_guards.py` |
| `Ok(...)` / `Err(...)` (Rust-style) | `core/library/services/{book_transfer,chulabook,isbn}_service.py`, `core/student/services/{student_sync_loader,student_sync_service}.py`, `core/shared/settings_service.py`, `core/shared/db_transfer/{backup,manifest,sqlite_io,xlsx_io}.py` |

---

## 2. Crash-Boundary Guards (`core/shared/result_guards.py`)

### Service-Layer Guard (`@catch_result`)
```python
@catch_result(logger_name="smte.service", default_error=DEFAULT_ERROR_MSG, log_err=True)
```
- Catches unhandled `Exception`s, logs full traceback via `logger.exception(...)`, and returns `Result.fail(f"{default_error}: {type(exc).__name__}: {exc}")` (default Thai message: `"เกิดข้อผิดพลาดภายในระบบ"`).
- When `log_err=True` and the wrapped function returns an `Err` (`isinstance(res, Result) and not res.ok`), logs a `WARNING`.
- Marks wrapper with `_smte_result_guard = True`.
- Applied **55 times** across `core/` services (`core/library/services/`, `core/student/services/`, `core/shared/settings_service.py`), verified by `tests/test_service_crash_guards.py`.

### Qt `@Slot` Boundary Guards (`@safe_slot_*`)
Every `@safe_slot_*` decorator **must sit directly beneath `@Slot(...)`** so PySide6 registers the guarded wrapper (tracked via `_smte_slot_order_ok = not hasattr(fn, "_slots")`).

| Decorator | Fallback on Unhandled Exception | Extra Behavior |
|---|---|---|
| `@safe_slot_result(logger_name, default_error)` | `{"ok": False, "error": "<msg>: <Exc>: <detail>", "data": None}` | Logs `WARNING` when returned JSON object has `"ok": false` |
| `@safe_slot_list(logger_name)` | `"[]"` | Logs full traceback |
| `@safe_slot_dict(logger_name)` | `"{}"` | Logs full traceback |
| `@safe_slot_bool(default=False, logger_name=...)` | `default` (`bool`) | Backed by `safe_slot_value` |
| `@safe_slot_int(default=0, logger_name=...)` | `default` (`int`) | Backed by `safe_slot_value` |
| `@safe_slot_void(logger_name)` | `None` | Logs and swallows exception |

- `safe_slot_value` copies mutable fallbacks (`list`, `dict`, `set`) before returning.
- **`inspect_qt_slot_safety(cls) -> list[str]`**: walks `cls.__mro__` (skipping `object` and `PySide6`) and returns any `@Slot` method missing `_smte_safe_slot` or placed above `@Slot` (`_smte_slot_order_ok == False`). Used by `tests/test_safe_boundaries.py` and `tests/test_adapter_crash_guards.py` (no production callers).
- Guards **85** distinct Qt `@Slot` methods (`SettingsAdapterMixin`: 7, `LibrarianAdminAdapter`: 50, `StudentAdminAdapter`: 17, `BoothAdapter`: 11).

---

## Known Caveats / Code Drift
- `SettingsAdapterMixin` (`core/shared/settings_adapter_mixin.py`) wraps `getLogInfo`, `getSystemLogs`, and `openLogFolder` in inner `try/except` blocks even though `@safe_slot_result` is already applied, and its `saveSettings`/`loadSettings`/`resetSettings` JSON payloads omit the `"warnings"` key.
- `core/network/lan_server.py` wraps service results in JSON via HTTP handlers rather than `@catch_result` (protocol errors return 4xx/5xx; business errors return HTTP 200 with `{"ok": false, ...}`).

---

## Related Pages
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/services/excel-diff-importer|Excel Diff Importer]]
- [[wiki/services/sync-service|Sync Service]]
- [[wiki/architecture/overview|System Overview]]
