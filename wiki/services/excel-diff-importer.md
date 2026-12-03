# Excel Roster Parser, Snapshot Extractor & Diff Importer (`core/importers/`)

## 1. Overview
The importer package handles both full school-roster workbook ingestion (`build_db.py`, `snapshot_extractor.py`) and recurring term-over-term Excel roster diffs (`xlsx_diff_importer.py`). Instead of wiping existing data or causing primary key duplicate errors during annual promotions, `xlsx_diff_importer.py` calculates a structural diff against the database and applies promotions and term rollovers non-destructively.

---

## 2. Shared Roster Parser (`core/importers/roster_parser.py`)
Consumed by `xlsx_diff_importer.py`, `snapshot_extractor.py`, and `build_db.py`:
- **Streaming Read-Only Access**: `parse_grade_workbook(file_path)` opens `.xlsx` with `openpyxl.load_workbook(file_path, read_only=True, data_only=True)` and iterates `GRADE_SHEETS` (`ม.1` through `ม.6`) via `iter_grade_rows(ws)` with guaranteed `wb.close()`.
- **Student ID & National ID Parsing**:
  - `to_int(val)` parses `int`, finite `float`, digit strings, and `"123.0"` float-formatted strings.
  - `clean_national_id(val)` cleans strings and integral floats without trailing `.0`.
- **Name Splitting & Typo Normalization**:
  - `PREFIXES` includes `"เด็กชาย"`, `"เด็กหญิง"`, `"นางสาว"`, `"น.ส."`, `"นาย"`, `"นาง"`, `"ด.ช."`, `"ด.ญ."` (`FEMALE_PREFIXES` includes `"น.ส."`).
  - `split_name(raw_name)` normalizes `"เด้กหญิง"` / `"เด้กชาย"` typos before extracting `prefix`, `first_name`, `last_name`, `full_name`, and `gender` (`"M"` / `"F"`).
- **Header Metadata & CE Year Normalization**:
  - `_parse_header_meta(header)` parses `TITLE_RE`, `YEAR_RE`, and `SEM_RE`, converts Buddhist-era `year > 2400` to Common Era (`year - 543`), and strips leading `"รายชื่อนักเรียน"` and `ม.<g>/<r>` tokens (`ROOM_TOKEN_RE`) from `track`.
- **Date Normalization**:
  - `normalize_date(val)` normalizes `datetime`/`date`, positive finite Excel serial numbers (`0 < val < 2958465` from `_EXCEL_EPOCH = 1899-12-30`), and `DD/MM/YYYY` strings via `_format_ymd`, converting Buddhist-era years (`> 2400`) to CE ISO dates.

---

## 3. Workbook Snapshot Extraction & Precedence (`snapshot_extractor.py`, `aux_sheet_parser.py`, `build_db.py`)
Used by `build_db.import_roster` and unified sync (`student_sync_loader.py`):
- **`extract_workbook_snapshot(wb) -> Tuple[Dict[str, Any], List[str]]`**:
  - Collects grade-sheet rows (`_collect_grade_rows`) and auxiliary sheets (`extract_all_aux_sheets` in `core/importers/aux_sheet_parser.py`: `ย้ายออก`, `ย้ายออกส่งเขต1`, `ย้ายออกส่งเขต (2)`, `ย้ายเข้า`, `ย้ายห้อง`, `รายชื่อพักการเรียน`, `รายชื่อไม่ได้เลื่อนชั้นปี69`, `รายชื่อไม่ได้เลื่อนชั้นปี68`, `นักเรียนม.3ชั้น`).
  - Emits non-fatal warnings for duplicate `student_id` in grade or transfer-out sheets, shifted/non-digit or duplicate `national_id` (`check_national_id_anomaly`), and skipped `ย้ายห้อง` rows lacking a `student_id`.
- **Name & National ID Protection**:
  - `_build_students_map` sources `full_name` and name parts from grade sheets first; auxiliary `hints` only create records for students absent from grade sheets and never overwrite existing grade-sheet names (`upsert_student(..., overwrite_name=False)` in `build_db.py`), while `national_id` is preserved via `COALESCE` / fallback.
- **Authoritative Status Precedence (`_resolve_status`, `_apply_status_precedence`)**:
  - `active_ids` are students present in the latest `(academic_year, semester)` found across grade sheets.
  - Students in `active_ids` remain `"active"` unless a `transfers_out` or `leave_of_absence` record carries an ISO date strictly after `term_start` (`{year}-05-01` for semester 1, `{year}-11-01` for semester 2), in which case `"transferred_out"` takes precedence on ties or later dates.
  - Students absent from `active_ids` resolve to `"transferred_out"` over `"on_leave"`, unless a valid `leave_date` is strictly newer than `transfer_date`.

---

## 4. Excel Diff Importer (`core/importers/xlsx_diff_importer.py`)

### 4.1 Diff Calculation (`calculate_xlsx_diff`)
- Queries each student's latest enrollment ordered by `(academic_year DESC, semester DESC, id DESC)`.
- Normalizes both detected and explicit `academic_year` values to CE (`_normalize_academic_year`: `year - 543` if `> 2400`).
- Returns a `Result[dict, str]` containing:
  1. `new_students`: Students in the Excel file whose IDs do not exist in the database.
  2. `grade_room_changes`: Existing students moving to a new grade/room or rolling over to a new academic year/semester in the same room (`room_changed or term_changed`).
  3. `missing_students`: Active students in DB not present in the current Excel roster.
  4. `identity_conflicts`: Students whose registered `full_name` differs between the file and database (carrying `prefix`, `first_name`, `last_name`, `gender`).
  5. **Warnings**: Attached via `.with_warning(...)` when identity conflicts or missing active students are detected.

### 4.2 Atomic Application (`apply_xlsx_diff`)
- Executed inside a single SQLite transaction `with conn:` with CE `academic_year` normalization (`_normalize_academic_year`).
- Upserts new students into `students` (preserving existing `national_id`/`gender` via `COALESCE`).
- Upserts enrollment records into `enrollments` (`ON CONFLICT(student_id, academic_year, semester, grade_level, room) DO UPDATE SET track = excluded.track, seq_no = excluded.seq_no`) without modifying historical terms.
- Applies name/prefix/gender updates (`_apply_name_updates`) for `identity_conflicts`.
- Records `xlsx_diff_import` in `activity_log` via `record_activity`.
