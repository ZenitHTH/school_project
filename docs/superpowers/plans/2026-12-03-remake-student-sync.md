# Remake "Sync ข้อมูลนักเรียน" (Student Sync) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild Student Sync (`"📥 Sync ข้อมูลนักเรียน"`) so Librarian Management safely syncs monthly school `.xlsx` rosters and `.sqlite` snapshots to match the Excel state while preserving library circulation history and rotating 10 automatic pre-sync backups.

**Architecture:** Fix root-cause bugs in `core/importers/` (string student IDs, `"น.ส."` gender prefix, clean `track`, Buddhist-era serial dates, CE `academic_year`, deterministic status/name precedence) and latest-enrollment queries (`data/repositories/student_repo.py`, `data/sync/export.py`, migration `0011`). Add `max_backups` 10-file rotation to `core/shared/db_transfer/backup.py`, extract shared workbook snapshot normalization in `core/student/services/student_sync_xlsx.py` and unified preview/apply orchestration in `core/student/services/student_sync_service.py`, then wire `LibrarianAdminAdapter` and `StudentSyncView.qml` (`FileDialog`, `missing_policy`, preview invalidation, warnings, backup banner).

**Tech Stack:** Python 3.14, SQLite (`sqlite3`, FTS5 trigram), `openpyxl>=3.1.0`, PySide6 / Qt Quick QML (`QtQuick.Dialogs` `FileDialog`), `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-03-remake-student-sync-design.md`

## Global Constraints

- Service boundaries must return `Result[T, E]`, `Ok`, or `Err` (`core.shared.result`) and never raise unhandled exceptions.
- Adapter payloads returned to QML must pass through `_sanitize_for_qml` (`core.shared.mock_qt`), and file paths must normalize `file://` URIs, reject symlinks, and reject reading/overwriting the active SQLite database.
- Zero new external Python dependencies: use stdlib and already-installed `openpyxl`.
- Clean Code limits: keep new modules under 200 lines and functions under 20 lines where practical.
- QML invariants (AGENTS.md rules 6–7): no hardcoded pixel heights on buttons/cards/delegates (`implicitHeight` derived from content), explicit `AlignLeft` + `AlignVCenter` (`128`) with >= 12px `leftPadding` on inputs/ComboBoxes, `Component.onCompleted: Typography.applyToItem(this)` on dynamic delegates, and preserve existing `objectName`s (`snapshotPathInput`, `btnPreviewDiff`, `applySyncBtn`, `diffSummaryText`, `diffDetailsList`, `diffModel`).
- Git branch invariant: commit exclusively on `dev` (never `main`).
- Run `QT_QPA_PLATFORM=offscreen .venv/bin/pytest tests/` after completion and update `wiki/` + `wiki/log.md`.

## Review Focus

1. **String-typed IDs, `"น.ส."` prefixes, and serial dates in `.xlsx`:** Text-formatted IDs (`"33512"`), `"น.ส."` prefixes, `"เด้กหญิง"` typos, and unformatted Buddhist-era Excel serial numbers (`244284.0`) must parse into valid integer IDs, gender `'F'`, and ISO CE dates instead of dropping rows or leaving `gender = NULL`.
2. **Active returnees vs stale `ย้ายออก` / `พักการเรียน`:** A student listed in an active `ม.1`–`ม.6` roster after an earlier `leave_of_absence` or `transfers_out` must resolve to `'active'` (while a later-dated transfer-out overrides an earlier leave), and historical auxiliary rows must never overwrite a newer `full_name` or wipe existing `national_id`s.
3. **Rotating 10-file backup & encrypted `.salt` pruning:** Creating an 11th+ backup must remove the oldest `*.pre_import_*` SQLite file *and* its matching `.salt` sidecar so at most 10 backup sets remain in `backups/`.
4. **Live `loans` / `fines` / `reservations` preservation:** Syncing with `missing_policy="mark_transferred_out"` must deactivate absent students without deleting `students` rows or breaking loan FKs, and `mode="replace"` must fail closed if active loans, unpaid fines, or active reservations exist.
5. **UI preview invalidation & legacy `.xls` rejection:** Editing the file path or changing `missing_policy` after Preview must immediately disable `applySyncBtn`, selecting `.xls` must return a clear Thai `.xlsx` conversion message, and existing `previewSync` / `applySync` callers must remain backward-compatible.

---

### Task 1: Rotating 10-File Pre-Import Backup (`core/shared/db_transfer/backup.py`)

**Files:**
- Modify: `core/shared/db_transfer/backup.py:12-37`
- Test: `tests/test_db_transfer_core.py`

**Interfaces:**
- Produces: `create_pre_import_backup(conn: sqlite3.Connection, db_path: str, max_backups: Optional[int] = None) -> Result[str, str]`

- [ ] **Step 1: Write the failing test in `tests/test_db_transfer_core.py`**

```python
def test_create_pre_import_backup_rotates_to_max_backups_and_prunes_salts(tmp_path):
    db_file = tmp_path / "library.sqlite"
    salt_file = tmp_path / "library.sqlite.salt"
    salt_file.write_bytes(b"salt1234")
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()

    created = []
    for _ in range(12):
        res = create_pre_import_backup(conn, str(db_file), max_backups=10)
        assert res.is_ok()
        created.append(res.unwrap())
    conn.close()

    backup_dir = tmp_path / "backups"
    kept_dbs = sorted(backup_dir.glob("library.pre_import_*.sqlite"))
    kept_salts = sorted(backup_dir.glob("library.pre_import_*.sqlite.salt"))
    assert len(kept_dbs) == 10
    assert len(kept_salts) == 10
    assert not os.path.exists(created[0])
    assert not os.path.exists(f"{created[0]}.salt")
    assert os.path.exists(created[-1])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_db_transfer_core.py::test_create_pre_import_backup_rotates_to_max_backups_and_prunes_salts -v`
Expected: FAIL with `TypeError: create_pre_import_backup() got an unexpected keyword argument 'max_backups'`

- [ ] **Step 3: Implement `max_backups` rotation in `core/shared/db_transfer/backup.py`**

Add `_prune_old_backups(backup_dir: Path, stem: str, suffix: str, max_backups: int) -> None` that globs `f"{stem}.pre_import_*{suffix}"`, skips `.salt` matches, sorts by filename descending (timestamp format `%Y%m%d_%H%M%S_%f` is lexicographically chronological), and unlinks surplus files plus their `.salt` sidecars. Call it after `shutil.copy2` when `max_backups is not None and max_backups > 0`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_db_transfer_core.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/shared/db_transfer/backup.py tests/test_db_transfer_core.py
git commit -m "feat(backup): add max_backups rotation and salt sidecar pruning"
```

---

### Task 2: Fix Core Roster Parser (`core/importers/roster_parser.py`)

**Files:**
- Modify: `core/importers/roster_parser.py:6-141`
- Test: `tests/test_importers.py`

**Interfaces:**
- Produces: updated `PREFIXES`, `FEMALE_PREFIXES`, `split_name`, `normalize_date`, `_parse_header_meta`, `iter_grade_rows` (accepts str/int/float student IDs) and `iter_grade_rows_with_warnings` / `parse_grade_workbook_with_warnings` (or keeps `parse_grade_workbook` compatible).

- [ ] **Step 1: Write failing tests in `tests/test_importers.py`**

```python
def test_roster_parser_handles_string_ids_prefixes_tracks_and_be_serial_dates():
    import openpyxl
    from core.importers.roster_parser import normalize_date, split_name, iter_grade_rows

    assert split_name("น.ส.จารุวรรณ  อ่องยิ่ง") == ("น.ส.", "จารุวรรณ", "อ่องยิ่ง", "น.ส.จารุวรรณ  อ่องยิ่ง", "F")
    assert split_name("เด้กหญิงอรริชา  มานุช")[4] == "F"
    assert normalize_date(244284.0) == "2025-10-27" or normalize_date(244284.0).startswith("2025-")
    assert normalize_date("16/5/2567") == "2024-05-16"
    assert normalize_date("ตรวจสอบวันที่ 5มิย68") == "ตรวจสอบวันที่ 5มิย68"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["รายชื่อนักเรียนชั้นมัธยมศึกษาปีที่  1/8 ห้องเรียนโครงการฯวิทย์ คณิต -ญี่ปุ่น (IJP) ม.1/8 ภาคเรียนที่ 2 ปีการศึกษา 2569"])
    ws.append(["ที่", "เลขประจำตัว", "ชื่อ - นามสกุล"])
    ws.append([1, "33512", "นายอังครากร  บุญตา"])
    rows = list(iter_grade_rows(ws))
    assert len(rows) == 1
    assert rows[0]["student_id"] == 33512
    assert rows[0]["academic_year"] == 2026
    assert rows[0]["semester"] == 2
    assert "รายชื่อนักเรียน" not in (rows[0]["track"] or "")
    assert "ม.1/8" not in (rows[0]["track"] or "")
```

*(Note: verify exact Excel Buddhist-era serial conversion formula against `244284.0` vs `2025-10-27` in Step 3 before locking the exact day assertion — e.g. check what Excel BE serial epoch `244284` corresponds to via Python `datetime.date` against `27 ตุลาคม 2568` = `2025-10-27`!)*

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_importers.py::test_roster_parser_handles_string_ids_prefixes_tracks_and_be_serial_dates -v`
Expected: FAIL (`split_name` gender is `None`, `iter_grade_rows` returns `[]` for `"33512"`, `normalize_date(244284.0)` returns `244284.0`).

- [ ] **Step 3: Update `core/importers/roster_parser.py`**

- Add `"น.ส."` to `PREFIXES` and `FEMALE_PREFIXES`; normalize `"เด้กหญิง"` → `"เด็กหญิง"` and `"เด้กชาย"` → `"เด็กชาย"` in `split_name` before prefix matching.
- In `_parse_header_meta`, strip leading `"รายชื่อนักเรียน"` and duplicate grade/room token `r"ม\.\s*\d+\s*/\s*\d+"` from `track`.
- In `iter_grade_rows`, parse `sid = to_int(b)` and accept row whenever `in_block and sid is not None and c`.
- In `normalize_date`, support numeric Excel serials (`int`/`float` > 0): standard 1900-epoch (`datetime(1899, 12, 30) + timedelta(days=int(val))`) and Buddhist-era 1900+543-year serials (`> 200000`, subtract 543 years safely).

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_importers.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/importers/roster_parser.py tests/test_importers.py
git commit -m "fix(importer): handle string student IDs, prefix variants, track cleanup, and serial dates"
```

---

### Task 3: Fix Authoritative Status/Name Precedence & CE Year Consistency (`build_db.py`, `xlsx_diff_importer.py`, `StudentActionDialogs.qml`, Migration `0011`)

**Files:**
- Create: `data/migrations/0011_active_class_stats_view.sql`
- Modify: `core/importers/build_db.py:36-204`
- Modify: `core/importers/xlsx_diff_importer.py:33-213`
- Modify: `apps/student_management_app/qml/dialogs/StudentActionDialogs.qml:336-340`
- Modify: `data/repositories/student_repo.py:24-42`
- Modify: `data/sync/export.py:87-93`
- Test: `tests/test_importers.py`, `tests/test_xlsx_diff_importer.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces:
  - `extract_workbook_snapshot(wb) -> Tuple[Dict[str, Any], List[str]]` in `core/importers/build_db.py` (cleanly separated from DB writes so `student_sync_xlsx.py` can reuse it directly without duplicating parsing or status-precedence rules!)
  - `enrollments.academic_year` always CE (`year - 543` if `> 2400`)
  - Latest enrollment queries ordered by `(academic_year DESC, semester DESC, id DESC)`
  - `v_class_statistics` filtered to `WHERE s.status = 'active'`

- [ ] **Step 1: Write failing tests for status precedence, old-name protection, anomaly warnings, CE year normalization, and active stats view**

Add tests in `tests/test_importers.py` and `tests/test_xlsx_diff_importer.py` asserting:
1. A student appearing in `รายชื่อพักการเรียน` (older leave) and also in `ม.2` (active grade sheet) ends up `status == 'active'`; a student in both `รายชื่อพักการเรียน` and `ย้ายออก` ends up `status == 'transferred_out'`.
2. Auxiliary sheets (`ย้ายห้อง`, `ย้ายออก`, `พักการเรียน`) never overwrite `students.full_name` set by `ม.1`–`ม.6`, and `upsert_student` preserves `national_id` via `COALESCE`.
3. Duplicate `student_id` in `ย้ายออก` (`36538`) and skipped `ย้ายห้อง` rows without `student_id` emit explicit warnings in `extract_workbook_snapshot`.
4. `apply_xlsx_diff(..., academic_year=2569, semester=2)` normalizes `academic_year` to `2026`, and `calculate_xlsx_diff` detects same-room semester rollovers (`2026 sem 1` → `2026 sem 2`).
5. `v_class_statistics` excludes `transferred_out` and `on_leave` students, and `student_repo` / `export_snapshot` select the highest `(academic_year, semester, id)` enrollment.

- [ ] **Step 2: Run new tests to verify they fail**

Run: `.venv/bin/pytest tests/test_importers.py tests/test_xlsx_diff_importer.py -k "precedence or rollover or active_class_stats" -v`
Expected: FAIL

- [ ] **Step 3: Implement precedence extractor, CE normalization, ordering fixes, and migration `0011`**

- Extract `extract_workbook_snapshot(wb)` in `core/importers/build_db.py` (splitting auxiliary parsers cleanly, keeping files under 200 lines — move auxiliary sheet parsers into `core/importers/aux_sheet_parser.py` if `build_db.py` exceeds 200 lines).
- Resolve each student's authoritative `full_name`, `national_id` (`COALESCE`), and `status` (`active` if in latest term's `ม.1`–`ม.6` unless newer transfer-out/leave event applies; else `transferred_out` > `on_leave`), plus collect anomaly warnings (duplicate `student_id`, shifted `national_id`, missing-ID rows).
- Update `xlsx_diff_importer.py` to normalize `academic_year` (`year - 543` if `> 2400`), flag semester/year rollover changes (`f_year != db_year or f_sem != db_sem`), and update `prefix`/`first_name`/`last_name` cleanly; update `StudentActionDialogs.qml` line 337 to normalize CE or let backend normalize.
- Add `data/migrations/0011_active_class_stats_view.sql` recreating `v_class_statistics` with `WHERE s.status = 'active'`, and update `student_repo.py` + `data/sync/export.py` latest-enrollment selection to order by `academic_year DESC, semester DESC, id DESC`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_importers.py tests/test_xlsx_diff_importer.py tests/test_migrations.py tests/test_repositories.py tests/test_sync.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/importers/ data/migrations/0011_active_class_stats_view.sql data/repositories/student_repo.py data/sync/export.py apps/student_management_app/qml/dialogs/StudentActionDialogs.qml tests/
git commit -m "fix(student): enforce status precedence, CE academic_year, latest-term ordering, and active stats view"
```

---

### Task 4: Unified Student Sync Service (`core/student/services/student_sync_service.py`)

**Files:**
- Create: `core/student/services/student_sync_service.py` (< 200 lines)
- Test: `tests/test_student_sync_service.py`

**Interfaces:**
- Consumes: `core.importers.build_db.extract_workbook_snapshot`, `core.importers.xlsx_validator.validate_xlsx_structure`, `core.shared.db_transfer` (`create_pre_import_backup`, `read_sqlite_bundle`), `data.sync.diff` (`load_snapshot_data`, `diff_snapshot_data`), `core.shared.result.Result`, `core.shared.log_service.record_activity`.
- Produces:
  - `preview_student_sync(conn: sqlite3.Connection, file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out") -> Result[dict, str]`
  - `apply_student_sync(conn: sqlite3.Connection, file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out", db_path: str = "", actor: str = "LIBRARIAN") -> Result[dict, str]`

- [ ] **Step 1: Write failing tests in `tests/test_student_sync_service.py`**

Cover:
1. `.xlsx` sync preview & apply: adds new students, updates changed names/rooms/statuses, refreshes current-term enrollments without deleting `loans`/`fines`/`reservations`, marks missing active students as `'transferred_out'` when `missing_policy="mark_transferred_out"` (and preserves them when `"keep"`), and surfaces source anomaly warnings.
2. `snapshot.sqlite` and `db_transfer` `.sqlite` bundle sync: validates schema/SHA-256 manifest, rejects views/triggers/wrong domain, cascades `student_id_changes` (`ON UPDATE CASCADE`), preserves loans.
3. Automatic 10-file rotating backup on file-backed DB (11 syncs keep 10 files in `backups/`, response includes `backup_path`).
4. `mode="replace"` sets `can_apply = False` and refuses when active `loans`, unpaid `fines`, or active `reservations` exist.
5. Legacy `.xls` returns `Result.fail` with clear `.xlsx` conversion message; symlinks and active DB path fail closed.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_student_sync_service.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `core/student/services/student_sync_service.py`**

Keep functions small (< 20 lines each), single-purpose:
- `_detect_and_load_source(file_path)`: `.xls` → clear Thai error; `.xlsx` → `validate_xlsx_structure` + `extract_workbook_snapshot`; `.sqlite`/`.db` → try `db_transfer` `read_sqlite_bundle("students", ...)` if `transfer_manifest` table exists, else `load_snapshot_data`.
- `preview_student_sync(...)`: computes diff summary (`new_count`, `updated_count`, `status_changes_count`, `id_renumbered_count`, `missing_count`), categorized display items, `warnings`, `detected_year`, `detected_semester`, `can_apply`, `blocked_reason`.
- `apply_student_sync(...)`: runs `create_pre_import_backup(conn, db_path, max_backups=10)` when `db_path` is file-backed, then executes atomic `with conn:` update (ID cascades, student upserts with `COALESCE(national_id)`, enrollment upsert/update, `missing_policy` status updates, optional aux table refresh for `.xlsx`, `sync_state` + `activity_logs`).

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_student_sync_service.py tests/test_sync.py tests/test_sync_edge_cases.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add core/student/services/student_sync_service.py tests/test_student_sync_service.py
git commit -m "feat(sync): add unified student_sync_service for xlsx/sqlite with 10-file backup"
```

---

### Task 5: Wire Adapter & Remake `StudentSyncView.qml` (`LibrarianAdminAdapter`, `Main.qml`, `StudentSyncView.qml`)

**Files:**
- Modify: `apps/librarian_management_app/adapters/librarian_admin_adapter.py:520-540`
- Modify: `apps/librarian_management_app/qml/views/StudentSyncView.qml`
- Modify: `apps/librarian_management_app/qml/Main.qml:380-390, 609-641`
- Test: `tests/test_ui_librarian.py`, `tests/test_ui_barcode_generator_fields.py`, `tests/test_adapters.py`, `tests/test_security_adapters.py`

**Interfaces:**
- Adapter slots:
  - `previewStudentSync(file_path: str, missing_policy: str = "mark_transferred_out") -> str`
  - `applyStudentSync(file_path: str, mode: str = "merge", missing_policy: str = "mark_transferred_out", actor: str = "LIBRARIAN") -> str`
  - Backward-compatible `previewSync(snapshot_path)` and `applySync(snapshot_path)` (delegating to `student_sync_service` with `missing_policy="keep"` / `db_path=self._active_db_realpath() or ""` and preserving `"new_count"`, `"changed_count"`, `"status_changes_count"`, `"id_renumbered_count"`, `"changed"`, `"id_renumbered"` keys!).

- [ ] **Step 1: Write failing adapter and QML UI tests in `tests/test_adapters.py` and `tests/test_ui_librarian.py`**

Add tests checking:
1. `previewStudentSync` / `applyStudentSync` work with `.xlsx` and `.sqlite`, rotate backups in `backups/`, and reject `.xls` / active DB path.
2. In `StudentSyncView.qml`, `snapshotPathInput`, `btnPreviewDiff`, `applySyncBtn`, `diffSummaryText`, `diffDetailsList`, `diffModel` all exist; editing `snapshotPathInput` after preview clears preview and sets `applySyncBtn.enabled == False`; `missingPolicyCombo` exists; syncing `.xlsx` updates `diffSummaryText` with `"สำเร็จเรียบร้อย"` and shows backup confirmation.

- [ ] **Step 2: Run targeted UI & adapter tests to verify new assertions fail**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/pytest tests/test_adapters.py tests/test_ui_librarian.py -k "sync or Sync" -v`
Expected: FAIL on new assertions

- [ ] **Step 3: Update `LibrarianAdminAdapter`, `StudentSyncView.qml`, and `Main.qml`**

- Wire `previewStudentSync` / `applyStudentSync` (and update `previewSync` / `applySync` safely) in `librarian_admin_adapter.py`.
- Remake `StudentSyncView.qml` with `FileDialog` (`*.xlsx *.sqlite *.db`), `StyledTextInput` (`objectName: "snapshotPathInput"`), `missingPolicyCombo` (`"ย้ายออกอัตโนมัติ (แนะนำ)"` / `"คงสถานะเดิม"`), filter chips, `ActionFeedbackBanner` showing backup path & anomaly warnings, and `onTextChanged` / `onCurrentIndexChanged` preview invalidation. Keep every existing `objectName` and `Main.qml` `previewDiff()` / `applySync()` text expectations (`"ผลการตรวจสอบ"`, `"สำเร็จเรียบร้อย"`).

- [ ] **Step 4: Run full UI, adapter, and security test suites**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/pytest tests/test_adapters.py tests/test_security_adapters.py tests/test_ui_librarian.py tests/test_ui_barcode_generator_fields.py tests/test_ui_responsive_delegates.py tests/test_ui_text_and_dropdown_alignment.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add apps/librarian_management_app/ tests/test_adapters.py tests/test_ui_librarian.py
git commit -m "feat(ui): remake StudentSyncView for xlsx/sqlite sync and 10-file backup"
```

---

### Task 6: Full Regression Suite & Wiki Sync

**Files:**
- Modify: `wiki/services/sync-service.md`
- Modify: `wiki/services/excel-diff-importer.md`
- Modify: `wiki/apps/librarian-management-app.md`
- Modify: `wiki/database/schema.md`
- Modify: `wiki/log.md`

- [ ] **Step 1: Run complete pytest suite**

Run: `QT_QPA_PLATFORM=offscreen .venv/bin/pytest tests/`
Expected: 100% PASS with 0 failures

- [ ] **Step 2: Update `wiki/` pages and append entry to `wiki/log.md`**

Document `student_sync_service.py`, 10-file rotating backup in `core/shared/db_transfer/backup.py`, `roster_parser.py` / `build_db.py` fixes, migration `0011`, and the remade `StudentSyncView.qml`.

- [ ] **Step 3: Commit**

```bash
git add wiki/
git commit -m "docs(wiki): document student sync remake, parser fixes, and rotating backup"
```
