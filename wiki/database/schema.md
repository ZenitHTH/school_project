---
owners:
  - data/migrations/0001_initial.sql
  - data/migrations/0002_library_tables.sql
  - data/migrations/0003_student_fk_cascade_and_audit.sql
  - data/migrations/0004_search_fts.sql
  - data/migrations/0005_categories.sql
  - data/migrations/0006_activity_logging.sql
  - data/migrations/0007_trigram_fts.sql
  - data/migrations/0008_disposed_status_and_books_trigram.sql
  - data/migrations/0009_copies_book_status_idx.sql
  - data/migrations/0010_perf_indexes.sql
  - data/migrations/0011_active_class_stats_view.sql
  - data/migrations/0012_isbn_cache.sql
  - data/migrate.py
tests:
  - tests/test_migrations.py
  - tests/test_trigram_migration.py
  - tests/test_repositories.py
  - tests/test_barcode_and_disposed.py
last_synced: bff5f4a
---

# SQLite Database Schema & Migrations

All SQLite connections open via `get_connection(...)` in `data/db.py` (see [[wiki/database/repositories|Repositories & Data Layer]] and [[wiki/database/encryption-and-security|Encryption & Security]]). Schema versioning is tracked via **`PRAGMA user_version`** in `data/migrate.py` (current schema version: **`12`**).

---

## 1. Tables Overview

### Students & Enrollments
- **`students`**: Master student record.
  - `student_id` (`INTEGER PRIMARY KEY`): School student ID (e.g. `36582`). Referenced by child tables with `ON UPDATE CASCADE` (migration `0003`).
  - `national_id` (`TEXT`): 13-digit Thai national ID (strictly excluded from text search for privacy).
  - `prefix`, `first_name`, `last_name`, `full_name` (`TEXT`, `full_name NOT NULL`).
  - `gender` (`TEXT CHECK (gender IN ('M','F') OR gender IS NULL)`).
  - `status` (`TEXT NOT NULL DEFAULT 'active'`): Application-level values include `'active'`, `'on_leave'`, `'transferred_out'`, and `'graduated'` (no SQL `CHECK` constraint).
- **`students_fts`**: FTS5 virtual table (`content='students'`, `content_rowid='student_id'`, `tokenize='trigram'`) indexing `full_name` only as of migration `0007`, with `students_ai`/`students_ad`/`students_au` triggers. See [[wiki/database/student-search-fts5|Student Search & FTS5 Trigram]].
- **`enrollments`**: Classroom assignment history (`UNIQUE (student_id, academic_year, semester, grade_level, room)`).
  - `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `student_id` (`REFERENCES students(student_id) ON UPDATE CASCADE`), `academic_year` (`INTEGER`, CE e.g. `2025`, `2026`), `semester` (`INTEGER`), `grade_level` (`TEXT NOT NULL`), `room` (`INTEGER NOT NULL`), `track` (`TEXT`), `seq_no` (`INTEGER`).
- **Auxiliary & Audit Tables** (all `student_id` FKs carry `ON UPDATE CASCADE` except `student_id_changes`):
  - `room_changes` (`id`, `student_id`, `old_room`, `new_room`, `change_date`, `note`).
  - `transfers_out` (`id`, `student_id`, `room_at_transfer`, `destination_school`, `transfer_date`, `note`, `source_sheet`).
  - `transfers_in` (`id`, `student_id`, `old_student_id`, `previous_school`, `transfer_date`, `room`, `note`).
  - `leave_of_absence` (`id`, `student_id`, `grade_room_at_leave`, `leave_date`, `expected_return_date`, `note`).
  - `retentions` (`id`, `student_id`, `academic_year`, `old_class`, `new_class`, `entry_date`, `note`).
  - `student_id_changes` (`id`, `old_id`, `new_id`, `reason`, `changed_at`).
  - `student_name_changes` (`id`, `student_id`, `old_full_name`, `new_full_name`, `reason`, `changed_at`).

### Library Catalog & Circulation
- **`categories`** (migration `0005`): `category_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `name` (`TEXT NOT NULL UNIQUE`).
- **`books`** (migrations `0002`, `0005`):
  - `book_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `isbn`, `title` (`NOT NULL`), `author`, `publisher`, `category` *(legacy text column)*, `shelf_location`, `total_copies` (`INTEGER NOT NULL DEFAULT 1`), `active` (`INTEGER NOT NULL DEFAULT 1`), `category_id` (`INTEGER REFERENCES categories(category_id)`).
- **`books_fts`** (migrations `0004`, `0008`): FTS5 virtual table (`content='books'`, `content_rowid='book_id'`, `tokenize='trigram'`) indexing `(title, author, isbn)` with `books_ai`/`books_ad`/`books_au` triggers.
- **`book_copies`** (migrations `0002`, `0008`):
  - `copy_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `book_id` (`REFERENCES books(book_id)`), `barcode` (`TEXT UNIQUE`, e.g. `SMTE-00001-01`).
  - `status` (`TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available','on_loan','lost','damaged','retired','disposed'))`).
- **`loans`** (migrations `0002`, `0003`):
  - `loan_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `copy_id` (`REFERENCES book_copies(copy_id)`), `student_id` (`REFERENCES students(student_id) ON UPDATE CASCADE`), `borrowed_at` (`TEXT NOT NULL`), `due_at` (`TEXT NOT NULL`), `returned_at` (`TEXT`).
  - `status` (`TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','returned','overdue','lost'))`).
- **`reservations`** (migrations `0002`, `0003`):
  - `reservation_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `book_id` (`REFERENCES books(book_id)`), `student_id` (`REFERENCES students(student_id) ON UPDATE CASCADE`), `reserved_at` (`TEXT NOT NULL`).
  - `status` (`TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','ready','fulfilled','cancelled','expired'))`).
- **`fines`** *(legacy schema retained for backward compatibility; fine/billing/payment feature removed)* (migration `0002`):
  - `fine_id` (`INTEGER PRIMARY KEY AUTOINCREMENT`), `loan_id` (`REFERENCES loans(loan_id)`), `amount` (`REAL NOT NULL`), `reason` (`TEXT NOT NULL`), `paid` (`INTEGER NOT NULL DEFAULT 0`), `paid_at` (`TEXT`). Migrations `0001..0012` keep the table untouched so existing DBs remain compatible.

### Logging & Sync Metadata (Migration `0006`)
- **`book_copy_status_log`**: `id`, `copy_id` (`REFERENCES book_copies(copy_id)`), `old_status`, `new_status`, `reason`, `changed_at`.
- **`activity_log`** *(singular)*: `id`, `logged_at`, `actor`, `action`, `entity_type`, `entity_id` (`TEXT NOT NULL`), `detail`.
- **`sync_state`**: `key` (`TEXT PRIMARY KEY`), `value`, `updated_at` (stores `last_synced_at`, `snapshot_exported_at`, `first_launch_done`).

### Views
- **`v_class_statistics`** (recreated in migration `0011`): groups `enrollments` joined with `students` by `(academic_year, semester, grade_level, room, track)` returning `male_count`, `female_count`, `total`, filtered to **`WHERE s.status = 'active'`**.

### Caching & Transfer Bundle Tables
- **`isbn_cache`** (migrated in `0012_isbn_cache.sql`; idempotent `CREATE TABLE IF NOT EXISTS` retained in `IsbnLookupService._init_cache_table()` for unmigrated in-memory test DBs):
  ```sql
  CREATE TABLE IF NOT EXISTS isbn_cache (
      isbn TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      author TEXT,
      publisher TEXT,
      published_year TEXT,
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
  )
  ```
- **`transfer_manifest`** — created inside standalone `.sqlite` export bundles by `core/shared/db_transfer/sqlite_io.py`:
  `CREATE TABLE transfer_manifest (key TEXT PRIMARY KEY, value TEXT NOT NULL)`.

---

## 2. Indexes Summary

- **0001 / 0003**: `idx_enrollments_student`, `idx_enrollments_grade_room(academic_year, semester, grade_level, room)`, `idx_transfers_out_student`, `idx_transfers_in_student`, `idx_room_changes_student`, `idx_leave_student`, `idx_retentions_student`.
- **0002 / 0003 / 0008**: `idx_copies_book`, `idx_loans_student`, `idx_loans_copy`, `idx_reservations_book`, `idx_fines_loan`.
- **0006**: `idx_activity_log_entity(entity_type, entity_id)`, `idx_activity_log_time(logged_at)`.
- **0009**: `idx_copies_book_status(book_id, status)`.
- **0010**: `idx_loans_status_due(status, due_at)`, `idx_fines_paid_id(paid, fine_id DESC)`, `idx_reservations_book_status(book_id, status, reserved_at, reservation_id)`, `idx_reservations_status_reserved(status, reserved_at)`, `idx_books_active_cat_id(active, category_id, book_id DESC)`, plus **expression indexes**:
  - `idx_books_norm_isbn ON books(UPPER(REPLACE(REPLACE(isbn, '-', ''), ' ', '')))`
  - `idx_copies_norm_barcode ON book_copies(REPLACE(LOWER(barcode), '-', ''))`

---

## 3. Migration Catalog (`data/migrations/`)

| Version | File | Summary |
|---|---|---|
| `0001` | `0001_initial.sql` | Initial student tables (`students`, `enrollments`, 5 auxiliary tables), 7 indexes, `v_class_statistics`. |
| `0002` | `0002_library_tables.sql` | `books`, `book_copies`, `loans`, `reservations`, `fines`, 5 indexes. |
| `0003` | `0003_student_fk_cascade_and_audit.sql` | Rebuilds 8 child tables with `ON UPDATE CASCADE` on `students(student_id)`; adds `student_id_changes`, `student_name_changes`; recreates `v_class_statistics`. |
| `0004` | `0004_search_fts.sql` | Adds FTS5 `books_fts` and `students_fts` (`full_name`, `first_name`, `last_name`, `national_id`) + triggers + backfill. |
| `0005` | `0005_categories.sql` | Adds `categories`, `books.category_id`, migrates distinct textual `books.category` values. |
| `0006` | `0006_activity_logging.sql` | Adds `book_copy_status_log`, `activity_log` (+2 indexes), `sync_state`. |
| `0007` | `0007_trigram_fts.sql` | Rebuilds `students_fts` with `tokenize='trigram'` on `full_name` only (drops `first_name`, `last_name`, `national_id`). |
| `0008` | `0008_disposed_status_and_books_trigram.sql` | Rebuilds `book_copies` adding `'disposed'` status; rebuilds `books_fts` with `tokenize='trigram'`. |
| `0009` | `0009_copies_book_status_idx.sql` | Adds composite index `idx_copies_book_status(book_id, status)`. |
| `0010` | `0010_perf_indexes.sql` | Adds 5 composite indexes + 2 normalized expression indexes (`idx_books_norm_isbn`, `idx_copies_norm_barcode`). |
| `0011` | `0011_active_class_stats_view.sql` | Recreates `v_class_statistics` filtered to `WHERE s.status = 'active'`. |
| `0012` | `0012_isbn_cache.sql` | Moves `isbn_cache` table DDL into idempotent schema migrations. |

---

## Known Caveats / Code Drift
- `data/migrate.py` uses `PRAGMA user_version` (not a `schema_migrations` table).
- `books.category` (text) remains alongside `books.category_id` (now synced by `book_repo.update_book` as of Wave 1).
- `students.status` has no SQL `CHECK` constraint; legal transitions are enforced in `core/student/services/student_service.py`.

---

## Related Pages
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/database/encryption-and-security|Encryption & Security]]
- [[wiki/database/student-search-fts5|Student Search & FTS5 Trigram]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
- [[wiki/services/sync-service|Sync Service]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
