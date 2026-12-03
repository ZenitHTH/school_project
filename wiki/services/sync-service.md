# Air-Gapped Sync, Unified Student Sync & Snapshot Architecture

## 1. Motivation
The school system operates in an air-gapped environment where the Registrar's office (Student Management) and the Library (Librarian App) may not share a live local area network. Library staff can synchronize student records directly from an official school roster workbook (`.xlsx`), a `snapshot.sqlite` exported from Student Management, or a `db_transfer` SQLite bundle (`.sqlite`/`.db`).

---

## 2. Unified Student Sync Pipeline (`core/student/services/`)

```mermaid
sequenceDiagram
    participant Source as .xlsx / snapshot.sqlite / db_transfer
    participant Loader as student_sync_loader.py
    participant Service as student_sync_service.py
    participant Backup as db_transfer/backup.py
    participant Apply as student_sync_apply.py

    Source->>Loader: validate_sync_source_path + load_sync_source
    Loader-->>Service: normalized snapshot + warnings
    Service->>Service: preview_student_sync (new / changed / missing / renumbered)
    Service->>Backup: create_pre_import_backup(conn, db_path, max_backups=10)
    Service->>Apply: execute_apply_tx (atomic SQLite transaction)
```

### 2.1 Source Validation & Loading (`core/student/services/student_sync_loader.py`)
- **`validate_sync_source_path(conn, file_path)`**: Normalizes `file://` URIs via `normalize_file_path`, rejects null bytes, symlinks, missing files, and syncing from the active database (`main_db_path(conn)`). Legacy `.xls` files are rejected with Thai guidance to re-save as `.xlsx`; allowed extensions are `.xlsx`, `.sqlite`, and `.db`.
- **`load_sync_source(conn, file_path)`**: Auto-detects the input format:
  - **`school_xlsx`** (`.xlsx`): Validates sheet structure with `validate_xlsx_structure`, streams read-only via `core.importers.snapshot_extractor.extract_workbook_snapshot(wb)`, normalizes `academic_year` to CE (`normalize_year_ce`, subtracting `543` when `> 2400`), and preserves anomaly `warnings` plus auxiliary tables (`room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions`).
  - **`db_transfer_sqlite`** (SQLite containing `transfer_manifest`): Loaded via `core.shared.db_transfer.read_sqlite_bundle(..., expected_domain="students", required_tables=["students", "enrollments"])`.
  - **`snapshot_sqlite`** (legacy `snapshot.sqlite`): Loaded via `data.sync.diff.load_snapshot_data` with `PRAGMA trusted_schema = OFF` and view/trigger/virtual-table rejection.
- **`enrich_students_by_id` / `detect_latest_term`**: Attaches each student's latest enrollment (`grade_level`, `room`, `track`) ordered by `(CE academic_year, semester, id/index)`.

### 2.2 Diff Preview & Apply (`core/student/services/student_sync_service.py`)
- **`preview_student_sync(conn, file_path, mode="merge", missing_policy="mark_transferred_out") -> Result[Dict[str, Any], str]`**:
  - Validates `mode` (`"merge"` | `"replace"`) and `missing_policy` (`"mark_transferred_out"` | `"keep"`).
  - Computes `summary` (`new_count`, `changed_count`, `updated_count`, `status_changes_count`, `id_renumbered_count`, `missing_count`, `enrollment_count`), `new`, `changed` (diffing `full_name`, `status`, `grade_level`, `room`), `id_renumbered`, `missing` (active local students absent from incoming source and not renumbered), `warnings`, `can_apply`, and `blocked_reason`.
  - In `"replace"` mode, `_check_replace_blockers` sets `can_apply=False` if active/overdue `loans`, unpaid `fines` (`paid = 0`), or `waiting`/`ready` `reservations` exist.
- **`apply_student_sync(conn, file_path, mode="merge", missing_policy="mark_transferred_out", db_path="", actor="LIBRARIAN") -> Result[Dict[str, Any], str]`**:
  - Enforces `"replace"` blockers, creates a pre-import backup when file-backed, and runs `execute_apply_tx`. Returns `applied_at`, `source_type`, `backup_path`, `detected_year`, `detected_semester`, `summary`, `warnings`, `mode`, and `missing_policy`.

### 2.3 Rotating Pre-Import Backup (`core/shared/db_transfer/backup.py`)
- **`create_pre_import_backup(conn, db_path, max_backups=None) -> Result[str, str]`**:
  - Uses SQLite's online `conn.backup()` API to write `{stem}.pre_import_{YYYYMMDD_HHMMSS_ffffff}{suffix}` (and copies `{db_path}.salt` if present) into `backups/` beside the database file.
  - Existing callers passing `max_backups=None` retain all backups; `student_sync_service` passes `max_backups=10`, invoking `_prune_old_backups` so at most 10 backup files and their matching `.salt` sidecars are kept.

### 2.4 Atomic Database Mutation (`core/student/services/student_sync_apply.py`)
`execute_apply_tx` executes all updates inside a single `with conn:` transaction:
1. `_apply_id_changes`: Updates `students.student_id` (`ON UPDATE CASCADE`) when `old_id` exists locally and `new_id` does not.
2. `_upsert_students`: Batched `executemany` upsert preserving existing `national_id` and `gender` via `COALESCE` when incoming fields are `NULL`.
3. `_apply_enrollments`: Clears `enrollments` in `"replace"` mode; otherwise upserts per `(student_id, academic_year, semester, grade_level, room)` (removing stale same-term different-room rows when CE `academic_year` and `semester` are present).
4. `_refresh_aux_tables`: Refreshes `room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, and `retentions` when `source_type == "school_xlsx"` or `mode == "replace"`.
5. `_apply_missing_policy`: In `"merge"` + `"mark_transferred_out"`, marks absent `'active'` students as `'transferred_out'`; in `"replace"`, deletes absent students with no FK references in `loans`, `reservations`, or `student_name_changes`, or marks them `'transferred_out'` if referenced.
6. `_update_sync_state` & `record_activity`: Writes `last_synced_at`, `last_sync_source`, `last_backup_path`, and `first_launch_done` to `sync_state`, and logs `sync.import`.

---

## 3. Legacy Snapshot Modules (`data/sync/`)

### 3.1 `export.py` (`export_snapshot`)
- Exports `students`, each student's latest enrollment (`ROW_NUMBER() OVER (PARTITION BY student_id ORDER BY academic_year DESC, semester DESC, id DESC)`), `student_id_changes`, and `snapshot_meta` (`exported_at`, `student_count`, `enrollment_count`) into a standalone `snapshot.sqlite` and records `sync.export`.

### 3.2 `diff.py` (`load_snapshot_data`, `diff_snapshot_data`, `compute_diff`)
- Opens `snapshot.sqlite` read-only (`mode=ro`, `PRAGMA trusted_schema = OFF`), rejects views, triggers, and virtual tables, and compares `students`, `enrollments`, and `student_id_changes` against the local SQLite database.

### 3.3 `apply.py` (`apply_sync`)
- Applies `snapshot.sqlite` atomically within a single SQL transaction, preserving historical loan and fine records.
