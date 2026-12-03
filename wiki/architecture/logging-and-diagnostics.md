# Logging, Crash Capture & System Diagnostics

This page documents the cross-application diagnostic logging, crash capture, and in-app troubleshooting architecture shared by **Student Management**, **Librarian Management**, and **Booth Kiosk**.

---

## 1. Two Distinct Logging Systems

| System | Storage | Purpose | UI Location |
|---|---|---|---|
| **System / Crash / Debug Log** | `app.log` (`1 MB × 3` rotating) + `crash.log` (`faulthandler`) | Python exceptions, thread crashes, C++/Qt aborts, Qt/QML warnings, adapter/LAN/service errors, ISBN HTTP traces | `AuditLogView` (`บันทึกข้อผิดพลาดระบบ`) + `SettingsView` (`settingsDiagnosticsCard`) |
| **Business Audit Log** | SQLite `activity_log` table (`core/shared/log_service.py`) | Validated domain actions inside DB transactions (`CREATE`, `LOAN`, `RETURN`, `IMPORT`, `SYNC`) | `AuditLogView` (`ประวัติกิจกรรม (Audit)`) |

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

## 3. Capture Architecture (`app_logging.py` & `crash_hooks.py`)

1. **Logger Namespaces (`core/shared/app_logging.py`)**:
   - Attaches rotating UTF-8 `app.log` (`DEBUG+`) and guarded `stderr` (`WARNING+`, skipped safely when `sys.stderr is None` on Windows GUI frozen builds) to `smte` (`propagate=False`) plus `apps`, `core`, and `data` (preserving propagation for pytest `caplog`).
   - Active domain loggers: `smte.crash`, `smte.qt`, `smte.librarian`, `smte.student`, `smte.student.importer`, `smte.booth`, `smte.lan`, `smte.isbn`, `smte.service`, `smte.adapter`, `smte.diagnostics`.
2. **Process & Thread Crash Hooks (`core/shared/crash_hooks.py`)**:
   - `install_exception_hooks()`: idempotently wraps `sys.excepthook` and `threading.excepthook` to write `CRITICAL` full tracebacks into `smte.crash`, then delegates to prior hooks (`KeyboardInterrupt` excluded from crash logging; `SystemExit` re-raised cleanly in `main.py`).
   - `enable_faulthandler(log_dir)`: opens `<log_dir>/crash.log` and enables `faulthandler.enable(file=..., all_threads=True)` (safely ignoring missing `fileno()` in test streams) to capture C++/Qt segfaults and aborts.
3. **Qt / QML Runtime Hooks (`install_qt_logging(engine)`)**:
   - `install_qt_message_handler()`: installs `qInstallMessageHandler` mapping `QtDebugMsg`..`QtFatalMsg` (including QML `ReferenceError` / binding loops) into `smte.qt`.
   - `connect_qml_engine_warnings(engine)`: forwards `QQmlEngine.warnings` into `smte.qt`; startup entrypoints also log `CRITICAL` with `qml_file` if `not engine.rootObjects()`.
4. **Rust-Style Function Boundaries (`core/shared/result_guards.py`)**:
   - **55/55** public `Result`-returning service functions wrapped with `@catch_result` and **85/85** Qt `@Slot` methods wrapped with `@safe_slot_*` (`SettingsAdapterMixin` + all 3 adapters), guaranteeing internal crashes log tracebacks and return `Result.fail(...)` or safe JSON/scalar fallbacks rather than crashing QML.
   - HTTP server boundaries in `core/network/lan_server.py` (`do_GET` / `do_POST`) log `smte.lan` exceptions and return JSON `500`.

---

## 4. Diagnostics & In-App UI (`log_diagnostics.py`, `SettingsAdapterMixin`, `common_qml`)

- **`core/shared/log_diagnostics.py`**:
  - `get_log_paths(app_name)` -> `app_name`, `log_dir`, `app_log`, `crash_log`.
  - `read_diagnostic_logs(app_name, max_lines=300, errors_only=False)` -> parses `app.log` + multiline tracebacks newest-first + latest `crash.log` excerpt (`crash_excerpt`).
  - `open_log_folder(app_name)` -> launches native Finder/Explorer/file manager (`open` / `os.startfile` / `xdg-open` with `QDesktopServices` fallback).
- **Shared Qt Slots (`core/shared/settings_adapter_mixin.py`)**:
  - `getLogInfo()`, `getSystemLogs(max_lines, errors_only)`, and `openLogFolder()` exposed across `LibrarianAdminAdapter`, `StudentAdminAdapter`, and `BoothAdapter`.
- **QML Viewer**:
  - `apps/common_qml/AuditLogView.qml` + `SystemLogPanel.qml` provide `tabSystemLogs`, `crashAlertBanner`, `chkErrorsOnly`, `btnRefreshSystemLogs`, and `btnOpenLogFolder`.
  - `apps/common_qml/SettingsView.qml` renders `settingsDiagnosticsCard` (`btnSettingsOpenLogFolder`), giving Booth App direct log-folder access without an `AuditLogView` tab.
