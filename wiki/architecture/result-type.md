# Rust-Style Result Type (`core/shared/result.py`)

## Motivation
In earlier versions, operations returned basic dataclasses or threw exceptions across layers. The new Rust-inspired `Result[T, E]` provides:
1. Explicit success (`Ok`) and failure (`Err`) states.
2. Accumulation of non-fatal warnings (e.g., spelling differences or missing optional attributes).
3. Monadic combinators (`map`, `map_err`, `and_then`) and unwrap methods.
4. 100% backward-compatibility with legacy properties (`ok`, `data`, `error`).

---

## API Summary

```python
from core.shared.result import Ok, Err, Result, UnwrapFailedError

# 1. Constructors
res_ok = Ok("value", warnings=["non-critical warning"])
res_err = Err("error message", data=None, warnings=["context"])

# Legacy factory methods (100% compatible)
res_leg = Result.success(data="legacy")
res_fail = Result.fail(error="failed")

# 2. Inspectors
res.is_ok() -> bool
res.is_err() -> bool
res.has_warnings() -> bool
res.warnings -> List[str]

# 3. Warning Accumulators
res.with_warning("new warning message")
res.with_warnings(["w1", "w2"])

# 4. Unwraps
res.unwrap() -> T                  # Raises UnwrapFailedError on Err
res.unwrap_or(default: T) -> T     # Returns default on Err
res.expect("Custom msg") -> T      # Raises UnwrapFailedError with custom message

# 5. Combinators
res.map(lambda x: x * 2)           # Transforms data if Ok, keeps Err & warnings
res.map_err(lambda e: f"Err: {e}") # Transforms error if Err
res.and_then(fn)                   # Chains function returning Result; merges warnings from both steps

# 6. Serialization
res.to_dict() -> {"ok": bool, "data": Any, "error": Optional[str], "warnings": List[str]}
```

---

## Integration in Codebase
- **Excel Roster Importer (`core/importers/xlsx_diff_importer.py`)**: Emits warnings when names differ slightly (`identity_conflicts`) or when active students are missing from the incoming spreadsheet.
- **Adapters (`apps/student_management_app/adapters/student_admin_adapter.py`)**: Serializes `"warnings": res.warnings` into JSON payload returned to QML.

---

## Crash-Boundary Guards (`core/shared/result_guards.py`)

To ensure unexpected exceptions never escape service boundaries or crash the PySide6/QML runtime with silent `undefined` values, `core/shared/result_guards.py` provides Rust-style `catch_unwind` and Qt `@Slot` decorators:

### 1. Service-Layer Guard (`@catch_result`)
```python
@catch_result(logger_name="smte.service", default_error=DEFAULT_ERROR_MSG, log_err=True)
```
- Catches unhandled `Exception`s in `Result`-returning service functions/methods, logs the full traceback with `logger.exception(...)`, and converts the failure into `Result.fail(f"{default_error}: {type(exc).__name__}: {exc}")` (default fallback message: `"เกิดข้อผิดพลาดภายในระบบ"`).
- When `log_err=True` and the wrapped function returns an `Err` (`isinstance(res, Result) and not res.ok`), emits a `WARNING` log entry automatically.
- Applied across **55/55** public `Result`-returning functions/methods in `core/library/services/`, `core/student/services/`, and `core/shared/settings_service.py` (verified by `tests/test_service_crash_guards.py`).

### 2. Qt `@Slot` Boundary Guards (`@safe_slot_*`)
All `@safe_slot_*` decorators must sit **directly beneath `@Slot(...)`** so PySide6 registers the guarded wrapper rather than bypassing it:

| Decorator | Fallback on Unhandled Exception | Extra Behavior |
|---|---|---|
| `@safe_slot_result(logger_name, default_error)` | `{"ok": False, "error": "<msg>: <Exc>: <detail>", "data": None}` (JSON) | Logs `WARNING` when returned JSON object has `"ok": false` |
| `@safe_slot_list(logger_name)` | `"[]"` (JSON array string) | Logs full traceback via `logger.exception(...)` |
| `@safe_slot_dict(logger_name)` | `"{}"` (JSON object string) | Logs full traceback via `logger.exception(...)` |
| `@safe_slot_bool(default=False, logger_name=...)` | `default` (`bool`) | Backed by `safe_slot_value` |
| `@safe_slot_int(default=0, logger_name=...)` | `default` (`int`) | Backed by `safe_slot_value` |
| `@safe_slot_void(logger_name)` | `None` | Swallows/logs exception on void slots |

- **`inspect_qt_slot_safety(cls) -> list[str]`**: Walks `cls.__mro__` (skipping `object` and `PySide6` bases) and returns any `@Slot` method missing `_smte_safe_slot` or placed above `@Slot` (`_smte_slot_order_ok == False`).
- Enforced across **85/85** Qt `@Slot` methods (`SettingsAdapterMixin`: 7, `LibrarianAdminAdapter`: 50, `StudentAdminAdapter`: 17, `BoothAdapter`: 11), verified by `tests/test_safe_boundaries.py` and `tests/test_adapter_crash_guards.py`.
