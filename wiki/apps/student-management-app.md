---
owners:
  - apps/student_management_app/
tests:
  - tests/test_ui_student.py
  - tests/test_ui_student_modernization.py
  - tests/test_adapters.py
  - tests/test_adapter_crash_guards.py
  - tests/test_security_adapters.py
  - tests/test_app_logging_wiring.py
  - tests/test_qml_loads.py
last_synced: d995b7f
---

# Student Management App Architecture (`apps/student_management_app/`)

Desktop administration app for the authoritative school student registry, enrollment changes, recurring Excel roster diff imports, and air-gapped `snapshot.sqlite` exports to [[wiki/apps/librarian-management-app|Librarian Management]].

---

## 1. Directory Structure
```
apps/student_management_app/
├── main.py                           # Entrypoint (SMTE-StudentManagement, CLI fallback, Qt/Linux env)
├── adapters/
│   ├── student_admin_adapter.py      # StudentAdminAdapter (QObject + SettingsAdapterMixin)
│   └── roster_import_helper.py       # Safe/forced XLSX roster import & first-launch state helper
└── qml/
    ├── Main.qml                      # Sidebar (7 items) + StackLayout (0..6) + FirstLaunchDialog
    ├── views/
    │   ├── StudentSearchView.qml     # Tab 0: FTS5 search table + PaginationBar
    │   ├── StudentDetailView.qml     # Tab 1: Profile card, history, action triggers
    │   ├── BulkPromotionView.qml     # Tab 2: Yearly bulk promotion
    │   ├── LineSyncExportView.qml    # Tab 3: Air-gapped snapshot.sqlite export
    │   └── ExcelImportView.qml       # Tab 5: Recurring Excel diff preview & import
    └── dialogs/
        └── StudentActionDialogs.qml  # roomDialog, statusDialog, nameDialog, idDialog, confirmImportDialog
```

*(Tab 4 `AuditLogView` and Tab 6 `SettingsView` are mounted directly from [[wiki/apps/common-qml|common_qml]].)*

---

## 2. Startup Sequence (`main.py`)
1. Adds `PROJECT_ROOT` to `sys.path` and calls `setup_app_logging("SMTE-StudentManagement")` ([[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]).
2. Opens `STUDENT_DB_PATH` (default `get_default_db_path("SMTE-StudentManagement", "student.sqlite")`) with `STUDENT_DB_PIN` (default `"123456"`), then runs `apply_migrations(conn, db_path=db_path)`.
3. Instantiates `StudentAdminAdapter(conn)`.
4. If `--cli` or PySide6 is absent, runs `_run_cli_mode()` (prompts `run_cli_first_launch()` on empty DB when interactive TTY).
5. In GUI mode: calls `setup_linux_runtime_env()` (`apps/common_linux_env.py`), sets `QQuickStyle.setStyle("Fusion")`, applies app icon (`studentmanagement`) and bundled fonts (`register_startup_fonts()`), registers context property `"studentAdmin"`, adds `common_qml` import paths, installs `install_qt_logging(engine)`, and loads `Main.qml` (using `AppFileDialog` from `common_qml`). Closes `conn` in `finally`. *(The dead standalone `"searchStudents"` context property was removed in Wave 5.)*

---

## 3. Navigation & Views (Tab 0–6)

| Tab | Component | Source | Adapter Slots Called | Key ObjectNames |
|---|---|---|---|---|
| 0 | `StudentSearchView.qml` | local | `countStudents`, `searchStudents` (via `Main.doSearch`) | `searchInput`, `searchButton`, `studentList`, `searchResultsModel`, `btnViewDetail` |
| 1 | `StudentDetailView.qml` | local | `getStudent`, `searchStudents` (direct lookup) | `infoCard`, `detailStatusBadge`, `btnChangeRoom`, `btnChangeStatus`, `btnEditName`, `btnChangeId`, `actionFeedback` |
| 2 | `BulkPromotionView.qml` | local | `bulkPromote` | `btnPromote`, `promoteResultText` |
| 3 | `LineSyncExportView.qml` | local | `exportSnapshot` | `btnExportSnapshot`, `exportStatusText` |
| 4 | `AuditLogView.qml` | `common_qml` | `getActivityLogs`; Tab 1 `SystemLogPanel`: `getSystemLogs`, `openLogFolder` | `tabAuditLogs`, `tabSystemLogs`, `logList`, `logModel`, `systemLogPanel` |
| 5 | `ExcelImportView.qml` | local | `previewXlsxDiff`, `importXlsx` (+ `applyXlsxDiff` via confirm dialog) | `selectFileButton`, `selectedFilePath`, `btnPreviewDiff`, `importButton`, `diffListView`, `newBadgeBox`, `promoBadgeBox`, `missingBadgeBox`, `conflictBadgeBox` |
| 6 | `SettingsView.qml` | `common_qml` | `loadSettings`, `saveSettings`, `resetSettings`, `setAppFont`, `getLogInfo`, `openLogFolder` | `settingsView`, `settingsDiagnosticsCard`, `btnSaveSettings`, `btnResetSettings` |

Plus startup/wizard modals:
- `FirstLaunchDialog` (`common_qml`) -> `initializeBlankDatabase("Admin")`, `importXlsx(path, false, "Admin")`.
- `StudentActionDialogs.qml`:
  - `roomDialog` -> `changeClassroom(student_id, new_room, reason, "Admin")` (`newRoomInput`, `roomReasonInput`)
  - `statusDialog` -> `updateStatus(student_id, new_status, reason, "Admin")` (`statusCombo`, `statusReasonInput`)
  - `nameDialog` -> `updateName(student_id, prefix, first, last, reason, "Admin")` (`editPrefixInput`, `editFirstNameInput`, `editLastNameInput`, `nameReasonInput`)
  - `idDialog` -> `changeStudentID(old_id, new_id, reason, "Admin")` (`newIdInput`, `idReasonInput`)
  - `confirmImportDialog` -> `applyXlsxDiff(xlsx_path, yr, sem, "Admin")`

---

## 4. Adapter & Import Helper (`StudentAdminAdapter` + `roster_import_helper.py`)

### 4.1 `roster_import_helper.py`
Encapsulates initial/forced `.xlsx` roster imports (`execute_safe_roster_import`, `execute_forced_roster_import`, `execute_roster_import`):
1. Validates workbook structure via `core.importers.xlsx_validator.validate_xlsx_structure`.
2. In safe mode, checks `check_live_data_exists(conn)` and returns `{"ok": False, "need_confirm": True, "warning": ...}` instead of overwriting live records.
3. Calls `core.importers.build_db.import_roster(xlsx_path, conn=conn)`.
4. On success, sets `sync_state('first_launch_done', '1')` and logs `student.import_xlsx` via `core.shared.log_service.record_activity` (logger `smte.student.importer`).

### 4.2 Path Validation Helpers (`student_admin_adapter.py`)
- `_active_db_realpath(conn)`: resolves canonical path of the file-backed SQLite `main` DB (`PRAGMA database_list`).
- `_validate_input_path(raw_path, allowed_exts, conn)`: normalizes file URL/path, rejects NUL bytes, symlinks, disallowed extensions, missing files, and the active DB file.
- `_validate_output_path(raw_path, allowed_exts, conn)` (`b260b0c`): rejects NUL bytes, symlinks, directories, missing parent directories, disallowed extensions, and active DB overwrite; **auto-appends `allowed_exts[0]`** (e.g. `.sqlite`) when a non-link, non-dir output path has no extension.
- `_default_snapshot_output_path()`: returns `<Documents>/snapshot.sqlite` if writable, else `<app_data_dir>/snapshot.sqlite`.

### 4.3 Slot → Core Mapping
- **No `@Property` declarations**; all data crosses as JSON strings.
- Inherits `SettingsAdapterMixin` (`log_app_name = "SMTE-StudentManagement"`, 7 mixin slots + 17 adapter slots). All slots are decorated with `@safe_slot_*` from `core/shared/result_guards.py` (see [[wiki/architecture/result-type|Result Type & Crash Guards]]).
- `isFirstLaunch` / `initializeBlankDatabase` → direct SQL on `students` / `sync_state` + `record_activity`
- `searchStudents` (limit=50), `countStudents`, `getStudent`, `updateStatus`, `changeStudentID`, `updateName`, `getHistory` → [[wiki/services/student-service|`StudentService`]]
- `changeClassroom`, `bulkPromote` → [[wiki/services/student-service|`EnrollmentService`]]
- `exportSnapshot` → [[wiki/services/sync-service|`data.sync.export.export_snapshot`]]
- `importXlsx` → `roster_import_helper.execute_{safe,forced}_roster_import`
- `previewXlsxDiff` / `applyXlsxDiff` → `xlsx_validator.validate_xlsx_structure` + [[wiki/services/excel-diff-importer|`xlsx_diff_importer.{calculate_xlsx_diff, apply_xlsx_diff}`]] (caches diff by `(clean_path, st_mtime_ns, st_size, conn.total_changes)`)
- `getActivityLogs` → `log_repo.get_activity_logs(conn, limit=100)`
- `setAppFont` → `apply_qt_app_font`

---

## 5. Responsive Layout & Dark-Mode Guard
- `Main.qml` enforces a light `palette.*` block so `Fusion` does not inherit dark-mode text inversion.
- Sidebar delegates use dynamic `implicitHeight: Math.max(38, Math.round(navText.implicitHeight + 12))` and scale fonts via `window.fontScale`.
- `StudentDetailView.qml` uses dynamic heights for `infoCard`, `detailStatusBadge`, and action buttons, plus `Typography.applyToItem`.
- `ExcelImportView.qml` diff summary badges (`newBadgeBox`, `promoBadgeBox`, `missingBadgeBox`, `conflictBadgeBox`) use dynamic heights and scaling.

---

## Known Caveats / Code Drift
- **Unused slot**: `StudentAdminAdapter.getHistory(student_id)` is never called from QML.
- *(Resolved in Wave 4 / Wave 4.5 / Wave 5: `BulkPromotionView.qml` now uses dynamic BE source/target term controls defaulting from `getLatestEnrollmentTerm()`; `StudentDetailView.qml` uses `!root.selectedStudent` / `!!root.selectedStudent` and adopts `StatusBadge`; `StudentActionDialogs.qml` adds `"graduated"` and dynamic default year; `student_admin_adapter.py` reuses `core.shared.path_validation`, enforces `_sanitize_for_qml` via `_json_result`, drops `.xls` from `allowed_exts`, and drops the redundant `setAppFont` override; dead `"searchStudents"` root context property removed from `main.py`.)*

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/apps/common-qml|Common QML Library]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/excel-diff-importer|Excel Diff Importer]]
- [[wiki/services/sync-service|Unified Sync Service]]
- [[wiki/database/student-search-fts5|Student Search (FTS5)]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/glossary|Domain Glossary]]
