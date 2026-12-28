---
owners:
  - data/db.py
  - data/migrate.py
  - data/paths.py
  - data/repositories/__init__.py
  - data/repositories/book_repo.py
  - data/repositories/_book_categories.py
  - data/repositories/_book_copies.py
  - data/repositories/_book_queries.py
  - data/repositories/enrollment_repo.py
  - data/repositories/loan_repo.py
  - data/repositories/log_repo.py
  - data/repositories/reservation_repo.py
  - data/repositories/student_repo.py
  - core/shared/db_transfer/__init__.py
  - core/shared/db_transfer/backup.py
  - core/shared/db_transfer/manifest.py
  - core/shared/db_transfer/sqlite_io.py
  - core/shared/db_transfer/xlsx_io.py
tests:
  - tests/test_repositories.py
  - tests/test_migrations.py
  - tests/test_db_transfer_core.py
  - tests/test_file_locations.py
  - tests/test_search_algorithm.py
  - tests/test_barcode_and_disposed.py
last_synced: 9455b80
---

# Repositories & Data Layer

This page maps the connection, migration, OS path, repository, and DB-transfer primitives backing all SMTE services. See [[wiki/database/schema|SQLite Schema & Migrations]] for table DDL and [[wiki/database/encryption-and-security|Encryption & Security]] for PIN/SQLCipher internals.

---

## 1. Core Data Infrastructure

### `data/db.py`
- **`SQLCIPHER_AVAILABLE`**: probed in order `sqlcipher3.dbapi2` → `pysqlcipher3.dbapi2` → stdlib `sqlite3`.
- **Key & Lockout**: `get_or_create_salt`, `derive_key` (PBKDF2-HMAC-SHA256, 100,000 iterations), `check_lockout` (3 attempts / 3s fixed window), `record_failed_attempt`, `reset_lockout`.
- **`get_connection(db_path, pin=None, enforce_foreign_keys=True, check_same_thread=True)`**: verifies lockout and key (running `SELECT count(*) FROM sqlite_master;`), resets lockout, sets `foreign_keys`, `journal_mode=WAL` + `synchronous=NORMAL` (file DBs only), `cache_size=-16000`, `temp_store=MEMORY`, and `row_factory=sqlite3.Row`.
- **`backup_database(conn, db_path, backup_dest_dir=None)`**: runs `PRAGMA wal_checkpoint(TRUNCATE)`, copies DB into `<parent>/backups/<stem>_<YYYYMMDD_HHMMSS><suffix>`, and copies `<db>.salt` sidecar if present. Returns `":memory:"` for in-memory DBs.

### `data/migrate.py`
- Uses **`PRAGMA user_version`** (not a `schema_migrations` table): `get_migrations` (regex `^(\d{4})_.*\.sql$`), `get_current_version`, `set_version`, `apply_migrations(conn, migrations_dir=None, db_path=None)`.
- Resolves frozen migrations via `sys._MEIPASS/data/migrations`. Calls `data.db.backup_database` before applying pending scripts when `db_path` is provided and not `":memory:"`.
- Includes CLI entrypoint: `python3 -m data.migrate <path/to/database.sqlite> [pin]`.

### `data/paths.py`
- Wraps `platformdirs` with stdlib Win/macOS/XDG fallbacks (`_fallback_app_dir`).
- Functions: `get_app_data_dir`, `get_app_log_dir`, `get_default_db_path`, `get_default_documents_dir`, `get_default_download_dir` *(unused in prod)*.

---

## 2. Repositories (`data/repositories/`)

All repository modules except `log_repo.py` import `record_activity` from `core/shared/log_service.py` and write audit rows inside the caller's transaction (`with conn:`). Re-exported via `data/repositories/__init__.py`.

| Module | Public Functions | Side Effects & SQL Invariants |
|---|---|---|
| `student_repo.py` | `search_students`, `count_students`, `get_student_status`, `student_exists`, `get_student`, `update_status`, `change_student_id`, `update_name`, `get_student_history` | Search excludes `national_id`; digits → suffix `LIKE`; single `<3`-char token → `full_name LIKE`; single `>=3`-char token → `students_fts` trigram join (`fts.rank ASC`); multi-token queries AND escaped FTS5 trigram phrases (`>=3` chars) with `full_name LIKE` (`<3` chars) so single-space queries match legacy double-space rows. `update_status` appends `leave_of_absence` / `transfers_out` / `transfers_in` or updates `expected_return_date`. `change_student_id` relies on FK `ON UPDATE CASCADE` (migration `0003`) and inserts `student_id_changes`. `update_name` recomputes `full_name` and logs `student_name_changes`. |
| `enrollment_repo.py` | `get_current_enrollment`, `change_classroom`, `enroll_next_period`, `get_class_roster`, `get_class_statistics` | Latest enrollment ordered by `(academic_year DESC, semester DESC, id DESC)`. `change_classroom` updates `enrollments.room` and inserts `room_changes`. `get_class_statistics` reads `v_class_statistics` (active students only as of migration `0011`). |
| `book_repo.py` *(facade, 251L)* + `_book_categories.py` (54L), `_book_copies.py` (289L), `_book_queries.py` (105L) | Categories (`_book_categories`): `list_categories`, `add_category`, `rename_category`, `get_books_by_category`, `delete_category`. Books (`book_repo`): `list_active_books_by_isbn`, `get_active_book_by_isbn`, `add_book`, `update_book`, `update_book_in_tx`, `retire_book`. Queries (`_book_queries`): `get_book`, `search_books`, `list_books_with_barcodes`. Copies (`_book_copies`): `add_copies`, `add_copies_in_tx`, `get_book_copy_breakdown`, `remove_excess_copies`, `remove_excess_copies_in_tx`, `mark_copy`, `get_available_copy`, `get_copy_by_barcode`, `get_copies_for_book`, `count_copies_ever`, `insert_copy` *(unused in prod)*. | Re-exports 100% of public symbols + `_rewind_sequence`/`_rewind_catalog_sequences` + `*_in_tx` helpers via `__all__` in `book_repo.py`. `_normalize_isbn` returns `None` for sentinel hyphens (`"-"`, `"---"`, `" - "`), and `_validate_new_isbn` never stores literal `"-"`. `list_active_books_by_isbn` returns all active matches with `available_copies`, ordered `b.book_id DESC` (`get_active_book_by_isbn` delegates to `rows[0] if rows else None`). `add_book` and `update_book` validate normalized ISBN uniqueness against active books (`update_book` excludes self `book_id` and syncs legacy `books.category`). `update_book_in_tx`, `add_copies_in_tx`, and `remove_excess_copies_in_tx` omit inner `with conn:` so callers can compose atomic multi-step transactions. `retire_book` hard-deletes zero-history entries (rewinding `sqlite_sequence` via allowlist) or soft-deletes (`active=0`, marks copies `retired`). `search_books` uses `books_fts` trigram `UNION` normalized ISBN/barcode expressions (`0010`). `get_copy_by_barcode` tries exact → case/dash-insensitive → ISBN fallback (`AND b.active = 1`). `list_books_with_barcodes` excludes `retired` and `disposed` copies (limit 500 books). Shared `escape_like()` lives in `_sql_utils.py`. |
| `loan_repo.py` | `create_loan`, `return_loan`, `renew_loan`, `get_renewal_count`, `get_loan`, `get_active_loans_count`, `get_active_loans`, `get_overdue_loans`, `get_student_loan_history`, `get_book_copy_loan_history` | `create_loan` sets copy status to `on_loan`; `return_loan` sets loan `returned` + `returned_at` and copy `available`. `get_renewal_count` counts `activity_log` rows where `action='loan.renew'`. `get_active_loans` / `get_active_loans_count` include `('active', 'overdue')`; `get_overdue_loans` filters `status='active' AND due_at < ?`. |
| `reservation_repo.py` | `create_reservation`, `cancel_reservation`, `promote_next_reservation`, `fulfill_reservation`, `has_waiting_reservation`, `get_ready_reservation_id`, `list_reservations` | `promote_next_reservation` promotes oldest `waiting` reservation by `(reserved_at ASC, reservation_id ASC)` to `ready`. `has_waiting_reservation` checks `status IN ('waiting', 'ready')`. |
| `log_repo.py` | `get_activity_logs` | Paginated query on `activity_log` ordered by `id DESC` with optional `entity_type`, `entity_id` (cast to `str`), `action`, and LIKE-escaped `detail` filter. |

*(Legacy `fine_repo.py` was removed when the unused fine/billing/payment system was retired; SQLite migrations `0001..0012` keep the `fines` table schema untouched for backward compatibility.)*

---

## 3. Shared Transfer Primitives (`core/shared/db_transfer/`)

Re-exported via `core/shared/db_transfer/__init__.py` and consumed by [[wiki/services/library-services|Library Services]] (`book_transfer_service.py`) and [[wiki/services/sync-service|Sync Service]] (`student_sync_service.py`, `student_sync_loader.py`). All functions return [[wiki/architecture/result-type|`Result` (`Ok`/`Err`)]].

- **`backup.py`**: `create_pre_import_backup(conn, db_path, max_backups=None)` uses SQLite's online `conn.backup(dst_conn)` API, saves `<parent>/backups/<stem>.pre_import_<YYYYMMDD_HHMMSS_ffffff><suffix>` + `.salt` sidecar, and prunes older backups via `_prune_old_backups`.
- **`manifest.py`**: `compute_tables_checksum` (deterministic sorted-key compact JSON SHA-256), `build_manifest(domain, schema_version, tables)`, `verify_manifest` (verifies `domain` and SHA-256).
- **`sqlite_io.py`**:
  - `write_sqlite_bundle`: validates output path (rejects NUL, dirs, symlinks), validates table identifiers (`^[A-Za-z_][A-Za-z0-9_]*$`), writes `transfer_manifest` + domain tables to tempfile, atomically replaces via `os.replace`.
  - `read_sqlite_bundle`: opens `?mode=ro` URI, runs `PRAGMA trusted_schema = OFF;`, rejects views/triggers/virtual tables, reads `transfer_manifest`, and verifies domain + checksum via `verify_manifest`.
- **`xlsx_io.py`**:
  - `write_xlsx_bundle`: atomic `openpyxl` `write_only=True` workbook (truncates sheet titles to 31 chars) + `os.replace`.
  - `read_xlsx_bundle`: validates archive zip (`xl/workbook.xml <= 10 MB`), streams `read_only=True, data_only=True`, enforces `max_rows_per_sheet=100_000`.

### Backup Helper Comparison

| Helper | Mechanism | Filename Pattern | `.salt` Handling | Pruning | Callers |
|---|---|---|---|---|---|
| `data.db.backup_database` | `PRAGMA wal_checkpoint(TRUNCATE)` + `shutil.copy2` | `<stem>_<YYYYMMDD_HHMMSS><suffix>` | Copies **twice**: `<backup>.salt` and overwrites `backups/<db>.salt` | No | `data/migrate.py:apply_migrations` |
| `core.shared.db_transfer.backup.create_pre_import_backup` | SQLite online `conn.backup()` | `<stem>.pre_import_<YYYYMMDD_HHMMSS_ffffff><suffix>` | Copies once: `<backup>.salt` | Optional `max_backups` | `book_transfer_service.py`, `student_sync_service.py` |

---

## 4. Unused / Test-Only Helpers

The following public functions in `data/` and `core/shared/` have no production callers (covered by tests only):
- `data.sync.diff.compute_diff` (superseded by `load_snapshot_data` + `diff_snapshot_data`)
- `data.paths.get_default_download_dir`
- `data.repositories.book_repo.insert_copy` (`add_copies` is used instead)
- `core.shared.result_guards.inspect_qt_slot_safety` (test-time boundary enforcement gate)
- `core.shared.app_logging.log_exception`

---

## Known Caveats / Code Drift
- **`data.migrate.apply_migrations`** wraps `conn.executescript()` in `with conn:`, though SQLite's `executescript()` implicitly commits any pending transaction before running.
- *(Resolved in Wave 1 / Wave 5: `book_repo.update_book` validates ISBN uniqueness & syncs legacy `books.category`; `get_copy_by_barcode` filters `b.active = 1`; `mark_copy` docstring mentions `'disposed'`; `book_transfer_service.py` uses public `isbn_providers.normalize_isbn`; `student_repo.change_student_id` verifies `cur.rowcount == 1`; `loan_repo.get_renewal_count` casts `str(loan_id)`; `book_repo.py` split into `_book_{categories,copies,queries}.py` with 100% `__all__` re-exports.)*

---

## Related Pages
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/database/encryption-and-security|Encryption & Security]]
- [[wiki/database/student-search-fts5|Student Search & FTS5 Trigram]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/services/sync-service|Sync Service]]
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
