---
owners:
  - core/student/services/student_sync_service.py
  - core/student/services/student_sync_loader.py
  - core/student/services/student_sync_apply.py
  - data/sync/export.py
  - data/sync/diff.py
  - data/sync/apply.py
  - core/shared/db_transfer/backup.py
tests:
  - tests/test_student_sync_service.py
  - tests/test_sync.py
  - tests/test_sync_edge_cases.py
  - tests/test_db_transfer_core.py
  - tests/test_security_rce.py
last_synced: d995b7f
---

# Air-Gapped Sync, Unified Student Sync & Snapshot Architecture

## 1. Motivation
The school operates in an air-gapped environment where the Registrar's office (`student_management_app`) and the Library (`librarian_management_app`) may not share a live LAN. Library staff can synchronize student records from three file formats through one unified pipeline:
- Official school roster workbook (`school_xlsx`, `.xlsx`)
- `db_transfer` SQLite bundle (`db_transfer_sqlite`, `.sqlite` / `.db` containing `transfer_manifest`)
- Legacy `snapshot.sqlite` (`snapshot_sqlite`, `.sqlite` / `.db` without `transfer_manifest`)

---

## 2. Unified Student Sync Pipeline (`core/student/services/`)

```mermaid
flowchart TD
    Caller["librarian_admin_adapter.py"] --> Preview["student_sync_service.preview_student_sync"]
    Caller --> Apply["student_sync_service.apply_student_sync"]
    Preview --> Loader["student_sync_loader.load_sync_source"]
    Apply --> Loader
    Loader --> PathVal["validate_sync_source_path"]
    PathVal --> Branch{Extension / Manifest}
    Branch -->|.xlsx| XlsxVal["xlsx_validator.validate_xlsx_structure"]
    XlsxVal --> SnapExt["build_db.extract_workbook_snapshot"]
    Branch -->|.sqlite with transfer_manifest| DbTransfer["db_transfer.read_sqlite_bundle"]
    Branch -->|.sqlite without manifest| LegacyDiff["data.sync.diff.load_snapshot_data"]
    Apply --> Blockers["_check_replace_blockers (mode=replace)"]
    Blockers --> Backup["db_transfer.create_pre_import_backup (max=10)"]
    Backup --> Tx["student_sync_apply.execute_apply_tx"]
    Tx --> DB[("Local SQLite DB + sync_state + activity_log")]
```

### 2.1 Source Validation & Loading (`core/student/services/student_sync_loader.py`)
- **`validate_sync_source_path(conn, file_path) -> Result[str, str]`** (`@catch_result`):
  - Normalizes `file://` URIs via `core.shared.qt_compat.normalize_file_path` (re-exported via `core.shared.mock_qt`).
  - Rejects null bytes (`\x00`), legacy `.xls` (Thai error instructing re-save as `.xlsx`), extensions outside `(.xlsx, .sqlite, .db)`, symlinks (`os.path.islink`), missing files, and syncing from the active `main` DB path (`main_db_path(conn)` via `PRAGMA database_list`).
- **`load_sync_source(conn, file_path) -> Result[Dict[str, Any], str]`**:
  - **`school_xlsx`**: calls `xlsx_validator.validate_xlsx_structure`, opens read-only via `openpyxl`, calls `extract_workbook_snapshot` (imported from `core.importers.build_db` re-export; see [[wiki/services/excel-diff-importer|Excel Roster Parser & Diff Importer]]), normalizes `academic_year` to CE (`normalize_year_ce`: `year - 543` if `> 2400`), keeps anomaly `warnings` and 5 auxiliary tables.
  - **`db_transfer_sqlite`**: detected by `_has_transfer_manifest` (`mode=ro`, `PRAGMA trusted_schema = OFF`). Calls `core.shared.db_transfer.read_sqlite_bundle(real_path, expected_domain="students", required_tables=["students", "enrollments"])`.
  - **`snapshot_sqlite`**: calls `data.sync.diff.load_snapshot_data` (`mode=ro`, `PRAGMA trusted_schema = OFF`, rejects views/triggers/virtual tables).
- **`enrich_students_by_id` / `detect_latest_term`**: attaches latest enrollment (`grade_level`, `room`, `track`) ordered by `(CE academic_year, semester, id or idx)`.

### 2.2 Preview & Apply (`core/student/services/student_sync_service.py`)
Both functions validate `mode` (`"merge"` | `"replace"`) and `missing_policy` (`"mark_transferred_out"` | `"keep"`), and use `Ok` / `Err` (see [[wiki/architecture/result-type|Result Type & Error Handling]]).
- **`preview_student_sync(conn, file_path, mode="merge", missing_policy="mark_transferred_out") -> Result[Dict[str, Any], str]`**:
  - Loads local students via `_LOCAL_STUDENTS_SQL` (latest enrollment by `academic_year DESC, semester DESC, id DESC`).
  - Computes `summary` (`new_count`, `changed_count`, `updated_count`, `status_changes_count`, `id_renumbered_count`, `missing_count`, `enrollment_count`), `new`, `changed` (`full_name`, `status`, `grade_level`, `room`), `id_renumbered`, `missing` (active local students absent from source and not renumbered), `warnings`, `can_apply`, and `blocked_reason`.
  - In `"replace"` mode, `_check_replace_blockers` blocks if active/overdue `loans`, unpaid `fines` (`paid = 0`), or `waiting`/`ready` `reservations` exist.
- **`apply_student_sync(conn, file_path, mode="merge", missing_policy="mark_transferred_out", db_path="", actor="LIBRARIAN") -> Result[Dict[str, Any], str]`**:
  - Re-validates options, loads source, enforces `_check_replace_blockers` for `"replace"`, calls `_run_backup_if_file_backed` (`create_pre_import_backup(..., max_backups=10)` unless `:memory:`), then invokes `execute_apply_tx`.

### 2.3 Atomic Transaction (`core/student/services/student_sync_apply.py`)
`execute_apply_tx` executes inside a single `with conn:` block:
1. `_apply_id_changes`: runs `UPDATE students SET student_id = ? WHERE student_id = ?` (`ON UPDATE CASCADE`) only when `old_id` exists locally and `new_id` does not.
2. `_upsert_students`: batched `executemany` upsert preserving existing `national_id` and `gender` via `COALESCE`.
3. `_apply_enrollments`: in `"replace"` mode clears `enrollments` first; otherwise upserts per `(student_id, academic_year, semester, grade_level, room)` (deleting stale same-term different-room rows when CE `academic_year` and `semester` are present).
4. `_refresh_aux_tables`: operates on `room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions`. Clears them whenever `mode == "replace"` OR `source_type == "school_xlsx"`; re-inserts rows only when `source_type == "school_xlsx"`.
5. `_apply_missing_policy`:
   - `"replace"`: deletes absent students' `enrollments` and 5 aux tables; if referenced by `loans`, `reservations`, or `student_name_changes`, demotes to `status='transferred_out'`; otherwise deletes from `students`.
   - `"merge"` + `"mark_transferred_out"`: marks absent `'active'` students as `'transferred_out'`.
6. `_update_sync_state` & `record_activity`: writes `last_synced_at`, `last_sync_source`, `last_backup_path`, `first_launch_done='1'` into `sync_state`, and logs `sync.import`.

### 2.4 Rotating Pre-Import Backup (`core/shared/db_transfer/backup.py`)
- `create_pre_import_backup(conn, db_path, max_backups=None)` uses SQLite's online `conn.backup()` API to write `backups/{stem}.pre_import_{YYYYMMDD_HHMMSS_ffffff}{suffix}` (plus `.salt` sidecar if present). `student_sync_service` passes `max_backups=10` to prune older backups and matching `.salt` sidecars.

---

## 3. Legacy Snapshot Modules (`data/sync/`)
- **`data/sync/export.py` (`export_snapshot`)**: exports `students`, latest enrollment per student (`ROW_NUMBER() OVER (PARTITION BY student_id ORDER BY academic_year DESC, semester DESC, id DESC)`), `student_id_changes`, and `snapshot_meta` into `snapshot.sqlite`; logs `sync.export`. Called by `student_admin_adapter.py:229` and `librarian_admin_adapter.py:905`.
- **`data/sync/diff.py` (`load_snapshot_data`, `diff_snapshot_data`, `compute_diff`)**: opens `snapshot.sqlite` with `?mode=ro` and `PRAGMA trusted_schema = OFF`, rejects views, triggers, and virtual tables, and compares against local mirror tables. `load_snapshot_data` is reused by `student_sync_loader.py`.
- **`data/sync/apply.py` (`apply_sync`)**: legacy atomic snapshot apply (no pre-import backup, no replace blocker check). Still called by `librarian_admin_adapter.py:197`.

---

## 4. Known Caveats / Code Drift
- **`data/sync/diff.py` enrollment ordering mismatch**: `_LOCAL_STUDENTS_SQL` uses `SELECT max(e2.id)` (`diff.py:40`) and `_build_students_by_id` compares `enr["id"] > latest[sid]["id"]` (`diff.py:50`) instead of `(academic_year, semester, id)`. By contrast, `student_sync_loader.enrich_students_by_id` and `student_sync_service._LOCAL_STUDENTS_SQL` properly order by `(academic_year, semester, id)`.
- **`data/sync/export.py` non-atomic write & missing `seq_no`**: deletes existing `output_path` via `os.remove` (`export.py:20-21`) and writes directly to the target path (no temp file + atomic `os.replace`). Exported `enrollments` schema omits `seq_no`.
- **`_refresh_aux_tables` wipes aux tables on SQLite replace**: when `mode == "replace"` and source is `db_transfer_sqlite` or `snapshot_sqlite` (neither carries aux tables), all 5 aux tables are still deleted without re-population (`student_sync_apply.py:73-82`).
- **`student_sync_apply._apply_id_changes` omits local `student_id_changes` insert**: assumes the source DB/snapshot owns the ID-change history table.
- **`book_transfer_service` skips circulation re-import**: while `export_books_db(..., include_circulation=True)` exports `loans`, `reservations`, `fines`, and `book_copy_status_log`, `apply_books_import` does **not** re-import circulation tables (see [[wiki/services/library-services|Library Services]]).
- **Legacy `data.sync.apply.apply_sync` still wired**: `librarian_admin_adapter.py:197` still invokes the legacy `apply_sync` (which skips backups and active-DB validation).

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/excel-diff-importer|Excel Roster Parser & Diff Importer]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/database/encryption-and-security|Encryption & Security]]
- [[wiki/architecture/result-type|Result Type & Error Handling]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/glossary|Domain Glossary]]
