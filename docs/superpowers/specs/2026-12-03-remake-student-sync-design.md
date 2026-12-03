# Remake "Sync ข้อมูลนักเรียน" (Student Sync) — Design Spec

**Date:** 2026-12-03
**Status:** Approved

---

## 1. Intent & Why

In [`apps/librarian_management_app`](file:///Users/zenithth/Workspace/school_project/apps/librarian_management_app), `"📥 Sync ข้อมูลนักเรียน"` ([`StudentSyncView.qml`](file:///Users/zenithth/Workspace/school_project/apps/librarian_management_app/qml/views/StudentSyncView.qml)) currently only reads a typed path to `snapshot.sqlite` with no file picker, no backup, no checksum verification, and leaves missing students active. Meanwhile:

1. The school's Excel roster (`.xlsx`) is modified **every month** and needs to update the student database to match the Excel file cleanly without breaking active or historical library `loans`, `fines`, or `reservations`.
2. Existing Excel importers ([`roster_parser.py`](file:///Users/zenithth/Workspace/school_project/core/importers/roster_parser.py), [`build_db.py`](file:///Users/zenithth/Workspace/school_project/core/importers/build_db.py), [`xlsx_diff_importer.py`](file:///Users/zenithth/Workspace/school_project/core/importers/xlsx_diff_importer.py)) drop string-typed IDs (`33512`, `33660`, `34173`), omit `"น.ส."` gender, corrupt status via `parse_leave` execution order, overwrite new names with old names, mix BE (`2569`) with CE (`2026`), and wipe `students` on full re-import.
3. Every sync must automatically create a snapshot backup of the database first, rotating to keep the **latest 10 backup files**.

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals
- **Sync to match Excel (`.xlsx`) or Snapshot (`.sqlite` / `.db`):** Librarians can pick either the updated monthly school `.xlsx` workbook or `snapshot.sqlite` / `db_transfer` `.sqlite` bundle via `FileDialog`, preview exact diffs and file warnings, and apply safely.
- **Automatic 10-file rotating snapshot backup:** Before any sync writes to a file-backed DB, automatically capture an online SQLite backup (`conn.backup`) into `<db_dir>/backups/` (including `.salt` sidecar if encrypted) and prune oldest backups beyond **10 files**.
- **Non-destructive student state matching:** Update `students` (name, prefix, gender, status, `COALESCE` on `national_id`), `enrollments` (CE `academic_year`, cleaned `track`, latest ordering `academic_year DESC, semester DESC, id DESC`), and auxiliary history (`room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions`) to match the Excel file while **never deleting `students` rows** referenced by `loans`/`fines`/`reservations`.
- **Missing-student sync:** Default `missing_policy = "mark_transferred_out"` (also configurable to `"keep"` in UI) so active students removed from the monthly Excel roster no longer stay `'active'`, without breaking FK history.
- **Fix shared parser & status precedence bugs** in `core/importers/` so both Student Management and Librarian Management stay consistent.
- **Safe, responsive UI:** `FileDialog`, preview-invalidation on input/option change, Thai diff + anomaly warnings, and full AGENTS.md QML layout compliance.

### Non-Goals
- Automatic LINE/cloud polling (files are selected locally).
- Adding `xlrd` for legacy binary `.xls` (zero new Python dependencies; show a clear Thai message instructing staff to save `.xls` as `.xlsx` — **my call, override if `.xls` reading is mandatory**).
- Modifying Book DB transfer (`book_transfer_service.py`) or Booth LAN protocol.

### Anti-Goals
- Executing `DELETE FROM students;` in `library.sqlite` while circulation tables exist.
- Keeping unlimited backup files on disk or skipping backups before sync.
- Silently mixing BE (`2569`) and CE (`2026`) in `enrollments.academic_year`.

---

## 3. Approaches Considered

1. **Approach A — Unified `student_sync_service.py` + Upgraded `StudentSyncView.qml` *(Selected)***
   - Dedicated orchestrator accepting `.xlsx` rosters and `.sqlite`/`.db` (`snapshot.sqlite` + `db_transfer` SHA-256 bundles), backed by fixed `roster_parser.py`, deterministic status precedence, non-destructive upserts, and rotating 10-file `create_pre_import_backup(..., max_backups=10)`.
   - Trade-off: Touches both `core/importers/` + `core/student/services/` + `StudentSyncView.qml`, but fixes all root-cause Excel/status bugs in one shared place.
2. **Approach B — Strict `DatabaseTransferCard` Reuse (`.sqlite` / flat `.xlsx` `db_transfer` only)**
   - Rejected because it cannot ingest the school's multi-sheet `.xlsx` workbook directly into Librarian App.
3. **Approach C — `snapshot.sqlite`-Only UI Polish**
   - Rejected because the school's monthly `.xlsx` updates are the primary recurring input.

---

## 4. Architecture & Interfaces

### 4.1 Rotating 10-File Snapshot Backup (`core/shared/db_transfer/backup.py`)
- Extend `create_pre_import_backup(conn: sqlite3.Connection, db_path: str, max_backups: Optional[int] = None) -> Result[str, str]`:
  - Existing callers (`max_backups=None`) keep unchanged behavior.
  - Student sync calls `create_pre_import_backup(conn, db_path, max_backups=10)`.
  - Writes `{stem}.pre_import_{YYYYMMDD_HHMMSS_ffffff}{suffix}` (plus `.salt` copy if present) via `sqlite3.Connection.backup`.
  - When `max_backups` is set (> 0), lists `{stem}.pre_import_*{suffix}` in `backups/` sorted newest-first by timestamp/filename and removes excess older `.sqlite`/`.db` backups along with their matching `.salt` sidecars so at most 10 files remain.

### 4.2 Roster Parser & Precedence Fixes (`core/importers/roster_parser.py`, `core/importers/build_db.py`)
- **String IDs:** `iter_grade_rows` converts column B via `to_int(b)` regardless of int/float/str cell type.
- **Prefixes & typos:** Add `"น.ส."` to `FEMALE_PREFIXES` / `PREFIXES`; normalize `"เด้กหญิง"` → `"เด็กหญิง"`.
- **Clean `track`:** Strip `"รายชื่อนักเรียน"` prefix and trailing `"ม.<g>/<r>"` room suffixes in `_parse_header_meta`.
- **Dates:** Extend `normalize_date` for Excel / Buddhist-era numeric serials (converting BE years `> 2400` via `- 543`) while keeping non-date notes safe.
- **Non-fatal anomaly warnings:** Detect and surface duplicate `student_id` collisions (e.g. `36538`), suspected shifted/duplicate `national_id` runs (e.g. `ย้ายออกส่งเขต1`), and skipped `ย้ายห้อง` rows without `student_id` in preview warnings.
- **Deterministic status & name precedence:**
  - Grade sheets (`ม.1`–`ม.6`) are authoritative for active `full_name`, `prefix`, `gender` (`national_id` preserved via `COALESCE`).
  - Status rule: active enrollment in the latest term's grade sheet → `'active'` (unless a newer-dated `transfers_out` or `leave_of_absence` event in the same/later term applies); otherwise `'transferred_out'` overrides `'on_leave'` when both exist with later/equal transfer date.
- **Academic year & ordering:** Always store CE (`year - 543` if `> 2400`) in `enrollments.academic_year` (also fix `xlsx_diff_importer.py` / `StudentActionDialogs.qml`), order latest enrollment by `academic_year DESC, semester DESC, id DESC` in `student_repo.py` and `data/sync/export.py`, and filter `v_class_statistics` to `s.status = 'active'` (via new migration).

### 4.3 Student Sync Service (`core/student/services/student_sync_service.py`)
- `preview_student_sync(conn: sqlite3.Connection, file_path: str, missing_policy: str = "mark_transferred_out") -> Result[dict, str]`
  - Validates path (regular file, no symlinks, not active DB, allowed `.xlsx`/`.sqlite`/`.db`; `.xls` returns clear Thai error).
  - Auto-detects `"school_xlsx"`, `"snapshot_sqlite"`, or `"db_transfer_sqlite"` (verifying SHA-256 manifest for `db_transfer` bundles and `trusted_schema = OFF` + regular-table-only check for all SQLite inputs).
  - Computes diff against `conn`: `new`, `updated` (name/grade/room/track), `status_changes`, `id_renumbered`, `missing` (previously `active` in DB but absent from incoming source), plus `warnings` and `detected_year`/`detected_semester`.
- `apply_student_sync(conn: sqlite3.Connection, file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out", db_path: str = "", actor: str = "LIBRARIAN") -> Result[dict, str]`
  - Creates rotating 10-file backup via `create_pre_import_backup(conn, db_path, max_backups=10)` when `db_path` is file-backed (fails closed if backup fails on a file-backed DB).
  - Inside one atomic `with conn:` transaction:
    - Applies `student_id_changes` (`ON UPDATE CASCADE` preserves `loans` and `reservations`).
    - Upserts `students` (`COALESCE` on `national_id` when null in source).
    - Updates `enrollments` cleanly for the synced term (and refreshes auxiliary tables `room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions` when syncing `.xlsx`).
    - When `missing_policy == "mark_transferred_out"` (default): updates `students SET status = 'transferred_out'` for previously `'active'` students absent from the incoming file (rows stay intact for loan/fine history).
    - Records `sync_state` (`last_synced_at`, `last_sync_source`, `last_backup_path`, `first_launch_done`) and `activity_logs` (`sync.import`).
  - `mode="replace"` is blocked (`can_apply = False`) when active `loans`, unpaid `fines`, or active `reservations` exist.

### 4.4 Adapter & QML UI (`LibrarianAdminAdapter`, `StudentSyncView.qml`, `Main.qml`)
- **`LibrarianAdminAdapter`:**
  - Add `@Slot(str, str, result=str) previewStudentSync(file_path, missing_policy)` and `@Slot(str, str, str, str, result=str) applyStudentSync(file_path, mode, missing_policy, actor)` passing `db_path=self._active_db_realpath() or ""`.
  - Keep existing `previewSync(snapshot_path)` and `applySync(snapshot_path)` intact for backward compatibility with existing tests (backing up 10 files in `applySync` too when file-backed).
- **`StudentSyncView.qml`:**
  - `FileDialog` (`*.xlsx *.sqlite *.db`) + read-only/editable path display; changing path/mode/policy clears preview and disables `Apply Sync`.
  - `missing_policy` selector: `"ย้ายออกอัตโนมัติ (แนะนำ)"` (`mark_transferred_out`) vs `"คงสถานะเดิม"` (`keep`).
  - Filterable diff list (`ทั้งหมด` / `เปลี่ยนสถานะ` / `ย้ายห้อง-อัปเดต` / `นักเรียนใหม่` / `ไม่มีในไฟล์`), file anomaly warning banner, and post-apply backup path confirmation (`backups/` max 10 files).

```text
+------------------------------------------------------------------------+
| Sync ข้อมูลนักเรียน (Excel / Snapshot)                                 |
| อัปเดตข้อมูลนักเรียนในห้องสมุดให้ตรงกับไฟล์ Excel ล่าสุด พร้อมสำรองฐานข้อมูลอัตโนมัติ (เก็บ 10 ไฟล์ล่าสุด) |
+------------------------------------------------------------------------+
| [ เลือกไฟล์ (.xlsx / .sqlite)... ]  [ selected/path/students.xlsx    ] |
| เมื่อไม่พบชื่อในไฟล์ใหม่: [ เปลี่ยนสถานะเป็น ย้ายออก (แนะนำ) v ]          |
| [ ตรวจสอบความเปลี่ยนแปลง (Preview) ]   [ ยืนยัน Sync และสำรองข้อมูล (Apply) ] |
+------------------------------------------------------------------------+
| Banner: ✓ สำรองข้อมูลแล้ว (backups/library.pre_import_...sqlite)       |
| สรุป: ปี 2569 ภาค 2 | ใหม่: 12 | อัปเดต/ย้ายห้อง: 45 | เปลี่ยนสถานะ: 8 | ไม่พบในไฟล์: 31 |
| ⚠️ คำเตือนไฟล์ต้นฉบับ: พบรหัสซ้ำ 36538, ข้ามย้ายห้องไม่มีรหัส 20 แถว      |
| [ ทั้งหมด | เปลี่ยนสถานะ | ย้ายห้อง/ชื่อ | ใหม่ | ไม่พบในไฟล์ ]          |
|   • [สถานะเปลี่ยน] 35565 เด็กชายลภัสดนย์... (on_leave -> active)       |
|   • [ไม่พบในไฟล์] 34411 นายไกรวิชญ์... (active -> transferred_out)    |
+------------------------------------------------------------------------+
```

---

## 5. Calls Made (Open to Your Override)

- **Default `missing_policy = "mark_transferred_out"`** (never deleting `students` rows) so `library.sqlite` mirrors the monthly Excel file while keeping `loans`/`fines`/`reservations` history safe.
- **Keep `.xlsx` + `.sqlite`/`.db` only** (zero new dependencies; binary `.xls` shows a clear Thai prompt to re-save as `.xlsx`).
- **Rotate backups inside `<db_dir>/backups/`** using existing `create_pre_import_backup(..., max_backups=10)` naming (`{stem}.pre_import_{ts}{suffix}` + `.salt`).
- **Keep `previewSync` / `applySync` backward-compatible** alongside the new `previewStudentSync` / `applyStudentSync` slots.
