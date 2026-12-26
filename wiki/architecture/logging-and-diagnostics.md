---
owners:
  - core/shared/app_logging.py
  - core/shared/crash_hooks.py
  - core/shared/log_diagnostics.py
  - core/shared/log_service.py
  - core/shared/settings_adapter_mixin.py
  - core/shared/settings_service.py
  - data/paths.py
tests:
  - tests/test_crash_logging.py
  - tests/test_app_logging_wiring.py
  - tests/test_ui_system_logs.py
  - tests/test_isbn_logging.py
  - tests/test_file_locations.py
last_synced: b260b0c
---

# Logging, Crash Capture & System Diagnostics

Cross-application diagnostic logging, crash capture, activity auditing, and in-app troubleshooting shared by **Student Management**, **Librarian Management**, and **Booth Kiosk**.

---

## 1. Two Distinct Logging Systems

| System | Storage | Purpose | UI Location |
|---|---|---|---|
| **System / Crash / Debug Log** | `app.log` (`1 MB × 3` rotating) + `crash.log` (`faulthandler`) | Python exceptions, thread crashes, C++/Qt aborts, Qt/QML warnings, adapter/LAN/service errors, ISBN HTTP traces | `AuditLogView` (`SystemLogPanel`) + `SettingsView` (`settingsDiagnosticsCard`) |
| **Business Audit Log** | SQLite `activity_log` table (`core/shared/log_service.py`) | Validated domain actions written inside the caller's active DB transaction (`catalog.*`, `loan.*`, `fine.*`, `reservation.*`, `student.*`, `enrollment.*`, `sync.*`) | `AuditLogView` (`ประวัติกิจกรรม (Audit)`) |

---

## 2. Per-App Log Locations (`data/paths.py`)

Configured via `setup_app_logging(app_name)` at process startup in all three `apps/*/main.py` entrypoints:
- `SMTE-LibrarianManagement` (`apps/librarian_management_app/main.py`)
- `SMTE-StudentManagement` (`apps/student_management_app/main.py`)
- `SMTE-Booth` (`apps/booth_app/main.py`)

Resolved via `data.paths.get_app_log_dir(app_name)` (`platformdirs.user_log_path(app_name, appauthor=False)` with OS fallback):
- **macOS**: `~/Library/Logs/<AppName>/` (`app.log`, `app.log.1`..`.3`, `crash.log`)
- **Windows**: `%LOCALAPPDATA%\<AppName>\Logs\` (fallback `%LOCALAPPDATA%\<AppName>\logs\`)
- **Linux**: `$XDG_CACHE_HOME/<AppName>/log/` (fallback `$XDG_STATE_HOME/<AppName>/logs/`)

---

## 3. Capture Architecture

### `core/shared/app_logging.py`
- **`setup_app_logging(app_name, install_hooks=True)`**: idempotent per `app_name` (tracked on `logging.getLogger("smte")._smte_app`). Clears managed handlers on switch, attaches rotating UTF-8 `app.log` (`DEBUG+`, `maxBytes=1_000_000`, `backupCount=3`) and `stderr` (`WARNING+`, skipped when `sys.stderr is None` on GUI frozen builds) to `smte` (`propagate=False`) plus `apps`, `core`, and `data` (propagation kept enabled for pytest `caplog`).
- Active domain loggers: `smte.crash`, `smte.qt`, `smte.librarian`, `smte.student`, `smte.student.importer`, `smte.booth`, `smte.lan`, `smte.isbn`, `smte.service`, `smte.adapter`, `smte.diagnostics`.
- **`install_qt_logging(engine=None)`**: delegates to `crash_hooks.install_qt_message_handler()` and optionally `connect_qml_engine_warnings(engine)`.
- **`get_active_app_name()`**: returns active `app_name`.
- **`log_exception(logger_name, context, exc)`**: helper logging traceback *(currently unused in prod)*.

### `core/shared/crash_hooks.py`
- **`install_exception_hooks()`**: idempotently wraps `sys.excepthook` and `threading.excepthook` (marked `_smte_crash_hook = True`) to emit `CRITICAL` tracebacks to `smte.crash` before chaining to prior hooks (`KeyboardInterrupt` ignored).
- **`enable_faulthandler(log_dir)`**: closes any previous handle, opens `<log_dir>/crash.log` in append mode, and calls `faulthandler.enable(file=fh, all_threads=True)`.
- **`install_qt_message_handler()`**: installs `qInstallMessageHandler` mapping `QtDebugMsg`..`QtFatalMsg` into `smte.qt` with `(file:line)` context when present.
- **`connect_qml_engine_warnings(engine)`**: connects `QQmlEngine.warnings` idempotently to `smte.qt`.

### `core/shared/log_service.py`
- **`record_activity(conn, action, entity_type, entity_id, detail=None, actor=None)`**: inserts into `activity_log` using UTC ISO timestamp **inside the caller's active transaction** (does not commit). Casts `entity_type` and `entity_id` to `str`.

---

## 4. Diagnostics & Shared Adapter Mixin

- **`core/shared/log_diagnostics.py`**:
  - `get_active_app_name()` (checks `app_logging` then `smte._smte_app`), `get_log_paths(app_name)`.
  - `read_diagnostic_logs(app_name=None, max_lines=300, errors_only=False)`: parses `app.log` (including multiline continuation tracebacks) returning newest-first entries + tail 80 lines of `crash.log` (`crash_excerpt`).
  - `open_log_folder(app_name=None)`: opens directory with `os.startfile` (Win) / `open` (macOS) / `xdg-open` (Linux), falling back to `QDesktopServices.openUrl`.
- **`core/shared/settings_adapter_mixin.py` (`SettingsAdapterMixin`)**:
  - Inherited by `StudentAdminAdapter`, `LibrarianAdminAdapter`, and `BoothAdapter`.
  - Exposes 7 guarded `@Slot`s: `saveSettings`, `loadSettings`, `resetSettings` (`SettingsService`), `setAppFont` (`apply_qt_app_font`), `getLogInfo`, `getSystemLogs(max_lines, errors_only)`, `openLogFolder`.
  - Resolves `log_diagnostics` lazily if module import fails at load time.

---

## Known Caveats / Code Drift
- `SettingsService` (`core/shared/settings_service.py`) writes to `~/.school_project/settings.json` instead of `data.paths.get_app_data_dir`.
- `SettingsAdapterMixin` duplicates `setAppFont` behavior that `StudentAdminAdapter` and `LibrarianAdminAdapter` also override directly.
- `app_logging.log_exception` has no production callers.

---

## Related Pages
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/apps/common-qml|Common QML Components]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/apps/booth-app|Booth Kiosk App]]
