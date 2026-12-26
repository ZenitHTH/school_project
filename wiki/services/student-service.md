---
owners:
  - core/student/models.py
  - core/student/services/student_service.py
  - core/student/services/enrollment_service.py
  - core/student/services/search_parser.py
tests:
  - tests/test_student_service.py
  - tests/test_search_algorithm.py
  - tests/test_all_services_comprehensive.py
  - tests/test_service_crash_guards.py
  - tests/test_id_jump_repro.py
last_synced: b260b0c
---

# Student & Enrollment Services (`core/student/`)

## 1. Overview
The Student domain is the authoritative source of truth for student records, enrollment history, and status lifecycles across the system. All public `Result`-returning methods on `StudentService` and `EnrollmentService` are wrapped with `@catch_result` (`core/shared/result_guards.py`), converting unexpected exceptions into logged `Result.fail(...)` values (see [[wiki/architecture/result-type|Result Type & Error Handling]]).

Domain models (`core/student/models.py`):
- `Student` dataclass: `student_id`, `national_id`, `prefix`, `first_name`, `last_name`, `full_name`, `gender`, `status`, plus optional current-enrollment fields (`grade_level`, `room`, `track`, `academic_year`, `semester`).
- `Enrollment` dataclass: `id`, `student_id`, `academic_year`, `semester`, `grade_level`, `room`, `track`, `seq_no`.
- `LEGAL_STATUS_TRANSITIONS`: allowed `(old_status, new_status)` pairs for the student status state machine.

---

## 2. Student Service (`core/student/services/student_service.py`)

`StudentService(conn)` delegates persistence to `data.repositories.student_repo` (see [[wiki/database/repositories|Repositories & Data Layer]]).

| Method | Signature | Call Chain & Side Effects |
|---|---|---|
| `search` | `(query, grade_level=None, room=None, status=None, limit=50, offset=0) -> Result[List[Dict], str]` | `search_parser.clean_query` → optional `parse_grade_room` → `student_repo.search_students` (FTS5 trigram, suffix ID, or short `LIKE`; see [[wiki/database/student-search-fts5|Student Search & FTS5]]). |
| `count` | `(query, grade_level=None, room=None, status=None) -> Result[int, str]` | Same `clean_query` + `parse_grade_room` preprocessing → `student_repo.count_students`. |
| `get` | `(student_id: int) -> Result[Dict, str]` | `student_repo.get_student` (joins latest enrollment ordered by `academic_year DESC, semester DESC, id DESC`). Fails if missing. |
| `get_status` | `(student_id: int) -> Optional[str]` | **Unwrapped** direct lookup (`student_repo.get_student_status`), called by `LoanService.checkout` (`core/library/services/loan_service.py`). |
| `update_status` | `(student_id, new_status, reason=None, actor=None) -> Result[Dict, str]` | Validates existence, non-no-op, and `LEGAL_STATUS_TRANSITIONS` → `student_repo.update_status`: updates `students.status`, writes side table (`leave_of_absence` insert/update, `transfers_out`, or `transfers_in`; `graduated` writes no side table), logs `student.update_status` via `record_activity`. |
| `change_student_id` | `(old_id, new_id, reason=None, actor=None) -> Result[Dict, str]` | Checks `old_id != new_id` and `!student_repo.student_exists(new_id)` → `student_repo.change_student_id`: runs `UPDATE students SET student_id = ?` (SQLite `ON UPDATE CASCADE`), inserts into `student_id_changes`, logs `student.change_id`. |
| `update_name` | `(student_id, prefix, first_name, last_name, reason=None, actor=None) -> Result[Dict, str]` | Rejects blank first/last names → `student_repo.update_name`: builds `full_name = f"{prefix or ''}{first_name} {last_name}".strip()`, updates `students`, inserts into `student_name_changes`, logs `student.update_name`. |
| `get_history` | `(student_id: int) -> Result[Dict[str, List[Dict]], str]` | `student_repo.get_student_history`: fetches `room_changes`, `transfers_out`, `transfers_in`, `leave_of_absence`, `retentions`, `name_changes` (`student_name_changes`), and `id_changes` (`student_id_changes` matching `old_id` OR `new_id`). |

### Search Query Parsing (`core/student/services/search_parser.py`)
- `clean_query(text)`: collapses internal whitespace and trims.
- `parse_grade_room(query)`: matches `GRADE_WITH_PREFIX_RE` (`^ม\.?(\d)(?:[./](\d+))?$`) or `GRADE_NO_PREFIX_RE` (`^(\d)[./](\d+)$`) and returns `(f"ม.{grade}", int(room) | None)`.
- `StudentService.search` and `.count` invoke `parse_grade_room` only when both `grade_level` and `room` are unset and `query` is non-empty; on match, `query` is cleared and replaced with the parsed filters.

---

## 3. Student Lifecycle & State Machine
Enforced via `LEGAL_STATUS_TRANSITIONS` (`core/student/models.py`):
- `active` → `on_leave` (inserts `leave_of_absence`)
- `on_leave` → `active` (sets `expected_return_date` on latest `leave_of_absence` row)
- `active` → `transferred_out` (inserts `transfers_out`)
- `on_leave` → `transferred_out` (inserts `transfers_out`)
- `transferred_out` → `active` (inserts `transfers_in`)
- `active` → `graduated` (updates `students.status` and `activity_log` only)
- `graduated` is **terminal** (no outgoing transitions).

Non-`active` students (`on_leave`, `transferred_out`, `graduated`) are blocked from checking out library books in `LoanService` (see [[wiki/services/library-services|Library Services]]).

---

## 4. Enrollment Service (`core/student/services/enrollment_service.py`)

`EnrollmentService(conn)` tracks class assignments by academic year and semester via `data.repositories.enrollment_repo`.

| Method | Signature | Call Chain & Notes |
|---|---|---|
| `current_enrollment` | `(student_id: int) -> Result[Dict, str]` | `enrollment_repo.get_current_enrollment` (latest by `academic_year DESC, semester DESC, id DESC`). |
| `change_classroom` | `(student_id, new_room, reason=None, actor=None) -> Result[Dict, str]` | Verifies current enrollment exists and `current["room"] != new_room` → `enrollment_repo.change_classroom`: updates `enrollments.room`, inserts `room_changes`, logs `enrollment.change_classroom`. |
| `enroll_next_period` | `(student_id, academic_year, semester, grade_level, room, track=None, seq_no=None, actor=None) -> Result[Dict, str]` | `enrollment_repo.enroll_next_period` → catches `sqlite3.IntegrityError` for duplicate period enrollments. |
| `get_class_roster` | `(academic_year, semester, grade_level, room) -> Result[List[Dict], str]` | `enrollment_repo.get_class_roster` ordered by `seq_no ASC, student_id ASC`. |
| `get_class_statistics` | `() -> Result[List[Dict], str]` | `enrollment_repo.get_class_statistics` reading view `v_class_statistics`. |
| `promote_students` | `(source_year, source_semester, target_year, target_semester, actor=None) -> Result[Dict, str]` | Bulk promotion inside `with self.conn:` using `GRADE_MAP` (`ม.1`→`ม.2` … `ม.5`→`ม.6`); all other active grades (e.g. `ม.6`) are set to `status = 'graduated'`. |

---

## 5. Callers Across Apps & Core
- `apps/student_management_app/adapters/student_admin_adapter.py`: calls `StudentService.{search,count,get,update_status,change_student_id,update_name,get_history}` and `EnrollmentService.{change_classroom,promote_students}` (see [[wiki/apps/student-management-app|Student Management App]]).
- `apps/librarian_management_app/adapters/librarian_admin_adapter.py`: calls `StudentService.search` (see [[wiki/apps/librarian-management-app|Librarian Management App]]).
- `apps/booth_app/adapters/booth_adapter.py`: calls `StudentService.search` (see [[wiki/apps/booth-app|Booth App]]).
- `core/library/services/loan_service.py`: calls `StudentService.get_status`.
- `core/network/lan_server.py`: calls `StudentService.search` and injects `StudentService` into `LoanService` (see [[wiki/architecture/lan-protocol|LAN Protocol]]).

---

## 6. Known Caveats / Code Drift
- **`promote_students` bypasses repositories and `record_activity`**: `enrollment_service.py` executes raw SQL `executemany` directly into `enrollments`, `students`, and `activity_log` instead of delegating to `enrollment_repo`/`student_repo` or `core.shared.log_service.record_activity`.
- **Fallback graduation rule**: in `promote_students`, any `grade_level` not in `GRADE_MAP` (`ม.1`–`ม.5`) enters the `else:` branch and sets `status = 'graduated'`.
- **Unused / tests-only methods**: `EnrollmentService.{current_enrollment,enroll_next_period,get_class_roster,get_class_statistics}` have no production callers in `apps/`.
- **Minor unused imports**: `Student` in `student_service.py:5`; `re`, `Any`, `Dict`, and `student_repo` in `enrollment_service.py`. `Enrollment` dataclass has no imports in `core/`.
- **Prefix spacing in `update_name`**: `student_repo.update_name` formats `full_name` as `f"{prefix or ''}{first_name} {last_name}".strip()` (no space between prefix and first name, matching Thai naming convention).
- **Result API convention**: `StudentService` and `EnrollmentService` use `Result.success` / `Result.fail` (`.ok` / `.data`), unlike `student_sync_*` which use `Ok` / `Err` (`.is_err()` / `.unwrap()`).

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/database/schema|Database Schema]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/database/student-search-fts5|Student Search & FTS5]]
- [[wiki/services/excel-diff-importer|Excel Roster Parser & Diff Importer]]
- [[wiki/services/sync-service|Air-Gapped Sync & Unified Student Sync]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/architecture/result-type|Result Type & Error Handling]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/glossary|Domain Glossary]]
