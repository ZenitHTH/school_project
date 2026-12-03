# SQLite Database Schema & Migrations

All SQLite database connections use `get_connection(...)` from `data/db.py`, which supports PIN-based encryption and automatic schema migrations.

---

## 1. Tables Overview

### Students & Enrollments
- **`students`**: Master student record.
  - `student_id` (INTEGER PRIMARY KEY): School student ID (e.g. 36582). Referenced by child tables with `ON UPDATE CASCADE` (migration `0003`).
  - `national_id` (TEXT): 13-digit Thai national ID (strictly excluded from text search algorithms for privacy).
  - `prefix`, `first_name`, `last_name`, `full_name` (TEXT).
  - `gender` (TEXT: `'M'` or `'F'`, or `NULL`).
  - `status` (TEXT: `'active'`, `'on_leave'`, `'transferred_out'`).
- **`students_fts`**: FTS5 Virtual Table using trigram tokenizer on `full_name`.
- **`enrollments`**: Historical record of student classroom assignments per term (`UNIQUE (student_id, academic_year, semester, grade_level, room)`).
  - `id` (INTEGER PRIMARY KEY AUTOINCREMENT).
  - `student_id` (INTEGER REFERENCES `students(student_id)` ON UPDATE CASCADE).
  - `academic_year` (INTEGER, stored in Common Era e.g. `2025`, `2026`; Buddhist-era inputs `> 2400` are normalized via `year - 543`).
  - `semester` (INTEGER: `1` or `2`).
  - `grade_level` (TEXT: e.g. `'ม.1'`).
  - `room` (INTEGER).
  - `track` (TEXT: e.g. `'วิทย์-คณิต'`).
  - `seq_no` (INTEGER).
  - Latest-enrollment queries order by `(academic_year DESC, semester DESC, id DESC)`.
- **Auxiliary & Audit Tables** (migration `0001` & `0003`, all `student_id` FKs `ON UPDATE CASCADE` except `student_id_changes`):
  - `room_changes` (`student_id`, `old_room`, `new_room`, `change_date`, `note`).
  - `transfers_out` (`student_id`, `room_at_transfer`, `destination_school`, `transfer_date`, `note`, `source_sheet`).
  - `transfers_in` (`student_id`, `old_student_id`, `previous_school`, `transfer_date`, `room`, `note`).
  - `leave_of_absence` (`student_id`, `grade_room_at_leave`, `leave_date`, `expected_return_date`, `note`).
  - `retentions` (`student_id`, `academic_year`, `old_class`, `new_class`, `entry_date`, `note`).
  - `student_id_changes` (`old_id`, `new_id`, `reason`, `changed_at`).
  - `student_name_changes` (`student_id`, `old_full_name`, `new_full_name`, `reason`, `changed_at`).

### Views
- **`v_class_statistics`** (updated in migration `0011_active_class_stats_view.sql`):
  - Aggregates `enrollments` joined with `students` by `(academic_year, semester, grade_level, room, track)` into `male_count`, `female_count`, and `total`.
  - Filters `WHERE s.status = 'active'` so transferred-out and on-leave students are excluded from active class statistics.

### Library Catalog & Circulation
- **`books`**: Title-level book catalog.
  - `book_id` (INTEGER PRIMARY KEY AUTOINCREMENT).
  - `title`, `author`, `publisher`, `isbn`, `shelf_location` (TEXT).
  - `category_id` (INTEGER REFERENCES categories(category_id)).
- **`book_copies`**: Individual physical copies.
  - `copy_id` (INTEGER PRIMARY KEY AUTOINCREMENT).
  - `book_id` (INTEGER REFERENCES books(book_id)).
  - `barcode` (TEXT UNIQUE): E.g. `SMTE-00001-01`.
  - `status` (TEXT: `'available'`, `'borrowed'`, `'reserved'`, `'lost'`, `'disposed'`).
  - Index `idx_copies_book_status ON book_copies(book_id, status)` for fast copy availability checks.
- **`loans`**: Borrow / return transactions.
  - `loan_id` (INTEGER PRIMARY KEY AUTOINCREMENT).
  - `copy_id`, `student_id`.
  - `borrowed_at`, `due_date`, `returned_at`.
- **`fines`**: Overdue fines ledger.
  - `fine_id` (INTEGER PRIMARY KEY AUTOINCREMENT).
  - `loan_id`, `student_id`, `amount`, `status` (`'unpaid'`, `'paid'`).
- **`isbn_cache`**: Cached book metadata scraped from National Library of Thailand (NLT) or local catalog.
  - `isbn` (TEXT PRIMARY KEY): Normalized 10 or 13-digit ISBN string.
  - `title` (TEXT NOT NULL): Scraped or entered title.
  - `author` (TEXT): Author name or editorial committee.
  - `publisher` (TEXT): Publishing house or organization.
  - `published_year` (TEXT): Year of publication if available.
  - `created_at` (TIMESTAMP DEFAULT CURRENT_TIMESTAMP).
- **`categories`**: Book classifications.
- **`activity_logs`**: System audit trail.
- **`sync_state`**: Key-value store for sync versioning, hashes, and first-launch status.

---

## 2. Migrations System (`data/migrate.py`)
- Incremental migrations recorded in `schema_migrations` table (`version`, `applied_at`).
- Supports zero-downtime upgrades, index creation, and automatic FTS5 rebuilds.
