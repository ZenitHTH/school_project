---
owners:
  - core/importers/xlsx_validator.py
  - core/importers/roster_parser.py
  - core/importers/aux_sheet_parser.py
  - core/importers/snapshot_extractor.py
  - core/importers/build_db.py
  - core/importers/xlsx_diff_importer.py
  - apps/student_management_app/adapters/roster_import_helper.py
tests:
  - tests/test_importers.py
  - tests/test_xlsx_diff_importer.py
  - tests/test_security_rce.py
  - tests/test_repositories.py
last_synced: 19061d9
---

# Excel Roster Parser, Snapshot Extractor & Diff Importer (`core/importers/`)

## 1. Overview
`core/importers/` powers three ingestion paths for Thai school roster workbooks (`.xlsx`):
1. **Full destructive roster import** (`build_db.import_roster`, wrapped by `apps/student_management_app/adapters/roster_import_helper.py`).
2. **Non-destructive term-over-term Excel diff import** (`xlsx_diff_importer.{calculate_xlsx_diff,apply_xlsx_diff}`).
3. **Unified student sync workbook parsing** (`snapshot_extractor.extract_workbook_snapshot`, called via `build_db` re-export by `student_sync_loader.py` — see [[wiki/services/sync-service|Air-Gapped Sync & Unified Student Sync]]).

```mermaid
flowchart LR
    Val["xlsx_validator.py"] --> Diff["xlsx_diff_importer.py"]
    Val --> Helper["roster_import_helper.py"]
    Val --> SyncLoader["student_sync_loader.py"]
    Roster["roster_parser.py"] --> Diff
    Roster --> Aux["aux_sheet_parser.py"]
    Roster --> Snap["snapshot_extractor.py"]
    Aux --> Snap
    Snap --> Build["build_db.py (import_roster)"]
    Helper --> Build
    Snap -. "re-export" .-> Build
    Build --> SyncLoader
```

---

## 2. Structural Validation (`core/importers/xlsx_validator.py`)
- **`validate_xlsx_structure(file_path) -> Result`**:
  - Checks file existence; reads sheet names via `openpyxl.load_workbook(..., read_only=True)` when installed, otherwise falls back to `zipfile` + `xl/workbook.xml` parsed with `xml.etree.ElementTree` capped at `_MAX_WORKBOOK_XML_BYTES` (10 MB).
  - Requires all six `GRADE_SHEETS` (`ม.1`–`ม.6`), matched after `.strip()` (handling trailing-space sheet names like `'ม.1 '`..`'ม.6 '`) while returning original `sheet_names`.
- **`validate_sqlite_file(file_path, conn=None) -> Result`**:
  - Opens read-only URI (`?mode=ro`) with `PRAGMA trusted_schema = OFF`.
  - Excludes views and `CREATE VIRTUAL TABLE` entries; requires 7 regular tables (`students`, `enrollments`, `room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions`) plus `students.{student_id,full_name}`.
  - Currently called only in tests (no production callers in `apps/` or `core/`).
- **`check_live_data_exists(conn) -> Tuple[bool, str]`**:
  - Returns `(True, reason)` if `activity_log` or `loans` contains any rows. Used by `roster_import_helper.execute_safe_roster_import` before destructive wipes.

---

## 3. Shared Roster Parser (`core/importers/roster_parser.py`)
Pure read-only parser with zero `core/` or `data/` imports (lazy-imports `openpyxl` inside `parse_grade_workbook`).
- **Streaming**: `parse_grade_workbook(file_path)` opens `.xlsx` with `read_only=True, data_only=True`, matches `name.strip() in GRADE_SHEETS` (`ม.1`–`ม.6`) while indexing `wb[name]`, iterates via `iter_grade_rows(ws)`, and closes `wb` in `finally`.
- **Numbers & IDs**: `to_int(val)` handles `int`, finite `float`, digit strings, and `"123.0"`; `clean_national_id(val)` strips trailing `.0` from integral floats.
- **Name Splitting & Typo Fix**: `PREFIXES` covers `"เด็กชาย"`, `"เด็กหญิง"`, `"นางสาว"`, `"น.ส."`, `"นาย"`, `"นาง"`, `"ด.ช."`, `"ด.ญ."` (`MALE_PREFIXES` / `FEMALE_PREFIXES`). `split_name(raw_name)` normalizes `"เด้กหญิง"` → `"เด็กหญิง"` and `"เด้กชาย"` → `"เด็กชาย"` and collapses internal whitespace (`re.sub(r"\s+", " ", name)`) before splitting `prefix`, `first_name`, `last_name`, `full_name`, and `gender` (`"M"` / `"F"`).
- **Header Metadata & CE Year**: `_parse_header_meta(header)` extracts grade/room (`TITLE_RE`), year (`YEAR_RE`, BE `> 2400` → `year - 543`), semester (`SEM_RE`), and `track` (stripping `"รายชื่อนักเรียน"`, `"ภาคเรียนที่"`, and `ROOM_TOKEN_RE` tokens).
- **Dates**: `normalize_date(val)` handles `datetime`/`date`, positive finite Excel serial numbers (`0 < val < 2958465`, `_EXCEL_EPOCH = 1899-12-30`), and `DD/MM/YYYY` strings via `_format_ymd` (BE `> 2400` → CE ISO date).

---

## 4. Auxiliary Sheet Parser (`core/importers/aux_sheet_parser.py`)
Consumes `roster_parser.{clean,clean_national_id,col,normalize_date,to_int}`. `extract_all_aux_sheets(wb, nid_owners, warnings)` matches sheet names via a `s.strip() -> s` `sheet_map` (handling trailing spaces while indexing `wb[raw_name]`, including `_RETENTION_SHEET_RE.match(name.strip())`) and parses optional worksheets when present:
- **Transfers Out** (`TRANSFER_OUT_SHEETS`): `("ย้ายออก", 1)`, `("ย้ายออกส่งเขต1", 3)`, `("ย้ายออกส่งเขต (2)", 3)` (second element is `header_rows`). Warns on duplicate `student_id`.
- **Transfers In**: `"ย้ายเข้า"` (`min_row=4`, prefers `new_id` over `old_id`).
- **Room Changes**: `"ย้ายห้อง"` (`min_row=5`, warns on count of skipped rows that have a name but no `student_id`).
- **Leave of Absence**: `"รายชื่อพักการเรียน"` (`min_row=4`).
- **Retentions**: `"รายชื่อไม่ได้เลื่อนชั้นปี69"` (`min_row=2, year=2026, mode="69"`), `"รายชื่อไม่ได้เลื่อนชั้นปี68"` (`min_row=3, year=2025, mode="68"`), `"นักเรียนม.3ชั้น"` (`min_row=2, year=None, mode="repeat"`).
- **Anomaly Check**: `check_national_id_anomaly` flags non-digit/shifted or duplicate `national_id` values across grade, transfer-out, and leave sheets without aborting import.

---

## 5. Snapshot Extractor & `build_db.py` Pipeline

### 5.1 `core/importers/snapshot_extractor.py`
`extract_workbook_snapshot(wb) -> Tuple[Dict[str, Any], List[str]]`:
1. `_collect_grade_rows`: builds a `s.strip() -> s` `sheet_map`, iterates `ม.1`–`ม.6` via `wb[sheet_map[name]]`, reports stripped `name` in warnings, warns on duplicate `student_id` or `national_id` anomalies, and computes `active_ids` (students present in the latest `(academic_year, semester)`).
2. `aux_sheet_parser.extract_all_aux_sheets`: collects all 5 aux lists plus `(student_id, national_id, raw_name)` `hints`.
3. `_build_students_map`: sources names from grade sheets first; aux `hints` only insert students missing from grade sheets and never overwrite existing grade-sheet names (`national_id` uses fallback preservation).
4. `_dedupe_enrollments`: deduplicates on `(student_id, academic_year, semester, grade_level, room)`.
5. `_apply_status_precedence` / `_resolve_status`:
   - Term start is computed as `{det_yr}-11-01` (semester 2) or `{det_yr}-05-01` (semester 1).
   - Students in `active_ids` remain `"active"` unless a `transfers_out` or `leave_of_absence` record has an ISO date strictly after `term_start` (`"transferred_out"` wins ties).
   - Students absent from `active_ids` resolve to `"transferred_out"` over `"on_leave"` unless max ISO `leave_date > max transfer_date`.

### 5.2 `core/importers/build_db.py` (159L)
- Serves as a **re-export facade** (`__all__`) for core `roster_parser` / `snapshot_extractor` symbols plus `parse_grade_sheet` (retained for rollback test coverage in `tests/test_importers.py:128`). The 7 dead legacy `parse_*` helpers (`parse_transfers_out`, `parse_transfers_in`, `parse_room_changes`, `parse_leave`, `parse_retentions_69`, `parse_retentions_68`, `parse_repeat_room`) and `_insert_aux` were removed in Wave 5.
- **`import_roster(xlsx_path, conn=None, db_path=None) -> Result`**:
  - Opens workbook `read_only=True, data_only=True`.
  - Sets `PRAGMA foreign_keys = OFF`, runs `with conn:` wiping 7 tables (`retentions`, `leave_of_absence`, `transfers_in`, `transfers_out`, `room_changes`, `enrollments`, `students`), runs `extract_workbook_snapshot` (with a `sheet_map`-aware monkeypatch guard if `parse_grade_sheet` is replaced), writes all rows via `_write_snapshot`, attaches anomaly warnings, and restores `PRAGMA foreign_keys = ON` + `wb.close()` in `finally`.
- CLI entrypoint (`__main__`): `python -m core.importers.build_db [xlsx_path] [db_path]` (defaults: `default.profraw.xlsx` → `school.sqlite`).
- App callers:
  - `apps/student_management_app/adapters/roster_import_helper.py`: `execute_safe_roster_import` (validates + checks `check_live_data_exists` before calling `import_roster`) and `execute_forced_roster_import` (skips live-data check). Records `first_launch_done = '1'` in `sync_state` and logs `student.import_xlsx`.
  - `apps/librarian_management_app/adapters/librarian_admin_adapter.py`: calls `import_roster` directly during legacy roster import.

---

## 6. Excel Diff Importer (`core/importers/xlsx_diff_importer.py`)
`student_admin_adapter.py` validates with `validate_xlsx_structure` first, then calls `calculate_xlsx_diff` and `apply_xlsx_diff`. **`xlsx_diff_importer.py` does NOT call `xlsx_validator` or `aux_sheet_parser` internally** (grade sheets only).

### 6.1 Diff Calculation (`calculate_xlsx_diff`)
- Calls `parse_roster_sheets` → `roster_parser.parse_grade_workbook`.
- Compares against `_fetch_db_students(conn)` (latest enrollment ordered by `academic_year DESC, semester DESC, id DESC`).
- Normalizes detected and explicit `academic_year` values to CE (`_normalize_academic_year`).
- Returns `Result.success({...})` with:
  - `new_students`: IDs absent from DB.
  - `grade_room_changes`: existing students where `room_changed or term_changed`.
  - `missing_students`: `'active'` DB students absent from file.
  - `identity_conflicts`: matching IDs whose `full_name` differs between file and DB.
  - Non-fatal warnings attached via `.with_warning(...)` for conflicts and missing students.

### 6.2 Atomic Application (`apply_xlsx_diff`)
Inside `with conn:` with CE `academic_year` normalization:
1. `_upsert_new_student`: upserts `students` (preserving `national_id`/`gender` via `COALESCE`) and enrollment.
2. `_upsert_enrollment`: `ON CONFLICT(student_id, academic_year, semester, grade_level, room) DO UPDATE SET track=excluded.track, seq_no=excluded.seq_no` (preserves historical terms).
3. `_apply_name_updates`: updates `prefix`, `first_name`, `last_name`, `full_name`, `gender` for `identity_conflicts` (falls back to `split_name` if first/last names are both `None`).
4. `record_activity(conn, action="xlsx_diff_import", entity_type="enrollment", entity_id="bulk", ...)`.

---

## 7. Known Caveats / Code Drift
- **Missing-student policy in diff importer**: `calculate_xlsx_diff` reports `missing_students`, but `apply_xlsx_diff` does not change their status.
- **No internal validator/aux parsing in `xlsx_diff_importer`**: callers must run `xlsx_validator.validate_xlsx_structure` themselves, and auxiliary sheets (`ย้ายออก`, `ย้ายเข้า`, `ย้ายห้อง`, `รายชื่อพักการเรียน`, retentions) are ignored by the diff flow (use unified sync for full aux ingestion).
- **Thai term-start heuristic**: `snapshot_extractor._apply_status_precedence` assumes fixed term start dates (`May 1` for sem 1, `Nov 1` for sem 2).
- *(Resolved in Wave 2b / Wave 5: `aux_sheet_parser.py` parses retention sheet years dynamically via regex; `xlsx_diff_importer._apply_name_updates` logs real name diffs into `student_name_changes`; 7 dead `parse_*` helpers removed from `build_db.py`.)*

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/sync-service|Air-Gapped Sync & Unified Student Sync]]
- [[wiki/database/schema|Database Schema]]
- [[wiki/database/encryption-and-security|Encryption & Security]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/glossary|Domain Glossary]]
