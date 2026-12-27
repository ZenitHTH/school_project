---
owners:
  - core/library/policy.py
  - core/library/services/catalog_service.py
  - core/library/services/loan_service.py
  - core/library/services/fine_service.py
  - core/library/services/reservation_service.py
  - core/library/services/book_transfer_service.py
tests:
  - tests/test_loan_service.py
  - tests/test_barcode_and_disposed.py
  - tests/test_book_without_isbn.py
  - tests/test_repro_catalog_edge_cases.py
  - tests/test_book_transfer_service.py
  - tests/test_book_transfer_adapter.py
  - tests/test_db_transfer_core.py
  - tests/test_ui_db_transfer.py
last_synced: 19061d9
---

# Library Services (`core/library/`)

Domain services for book cataloging, physical copy lifecycle, circulation desk rules (checkout, return, renew), fines, reservations, and book database export/import.

> For the 5-provider ISBN lookup chain, Chulabook detection, and Code128-B barcode PDF generation, see [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]. For remote kiosk access over HTTP/UDP, see [[wiki/architecture/lan-protocol|LAN Protocol]].

---

## 1. Library Policy (`core/library/policy.py`)

`LibraryPolicy` dataclass (`DEFAULT_POLICY`) defines configurable borrowing rules:

| Field / Helper | Default / Format | Role |
| --- | --- | --- |
| `loan_duration_days` | `14` | Loan window and renewal extension length. |
| `max_active_loans` | `3` | Maximum concurrent active loans per student. |
| `max_renewals` | `1` | Maximum renewals per loan (counted via `activity_log` `loan.renew` entries). |
| `overdue_fine_per_day` | `5.0` THB | Daily overdue charge rate. |
| `max_overdue_fine` | `200.0` THB | Cap per overdue loan. |
| `unpaid_fines_threshold` | `50.0` THB | Strict `>` check: unpaid balance above 50 THB blocks checkout. |
| `lost_book_fee` | `150.0` THB | Default replacement charge in `FineService.assess_lost_book`. |
| `BARCODE_PREFIX` | `"SMTE"` | Standard copy barcode prefix. |
| `format_barcode(book_id, seq)` | `SMTE-{book_id:05d}-{seq:02d}` | Canonical barcode formatter (e.g. `SMTE-00001-01`). |

---

## 2. Catalog Service (`core/library/services/catalog_service.py`)

Manages categories, book records, and physical copies via `data.repositories.book_repo` (see [[wiki/database/repositories|Repositories & Data Layer]]).

- **Categories**: `list_categories()`, `add_category(name)`, `rename_category(category_id, new_name)`, `get_books_in_category(category_id)`, `delete_category(category_id, reassign_to_id=None)`.
- **Book CRUD & Lookup**:
  - `add_book(title, isbn=None, author=None, publisher=None, category_id=None, shelf_location=None, barcodes=None, copy_count=0, actor=None)`: validates non-empty title and rejects active duplicate ISBNs (`book_repo.get_active_book_by_isbn`), inserts book, then calls `_prepare_barcodes` (`format_barcode(book_id, 1..copy_count)` or explicit barcode list) and `book_repo.add_copies`.
  - `update_book(...)`: validates non-empty title and updates metadata.
  - `retire_book(book_id, actor=None)`: delegates to `book_repo.retire_book` (hard-deletes zero-history accidental entries and rewinds `sqlite_sequence`, or soft-deletes `active = 0` when loan/reservation history exists).
  - `get_book(book_id)` (joins `copies`), `get_active_book_by_isbn(isbn)`, `search(query, category_id=None, limit=50, offset=0)` (FTS5 trigram + optional category filter; see [[wiki/database/schema|Database Schema]]), `get_copy_by_barcode(barcode)`.
- **Copy Lifecycle & Barcodes**:
  - `add_copies(book_id, barcodes=None, additional_count=0, actor=None)`: when `additional_count > 0`, queries `book_repo.count_copies_ever(book_id)` and generates `existing + 1 .. existing + additional_count` to avoid barcode collisions after removals; catches `sqlite3.IntegrityError`.
  - `get_book_copies_summary(book_id)`: returns `book_repo.get_book_copy_breakdown`.
  - `adjust_total_copies(book_id, target_total, actor=None)`: rejects `< 1`; scales up via `add_copies` or down via `_reduce_copies` (checks `can_remove` count before calling `book_repo.remove_excess_copies`).
  - `mark_copy(copy_id, status, reason=None, actor=None)`: validates `status` in **`{"available", "on_loan", "lost", "damaged", "retired", "disposed"}`**. Setting `disposed` **requires a non-empty `reason`**.

---

## 3. Loan Service (`core/library/services/loan_service.py`)

Orchestrates checkout, return, renew, and loan history queries using `FineService`, `ReservationService`, `StudentService` (see [[wiki/services/student-service|Student & Enrollment Services]]), `book_repo`, and `loan_repo`.

### Checkout (`checkout(student_id, book_id=None, barcode=None, actor=None)`)
1. **`_check_student_eligibility(student_id)`**:
   - `student_service.get_status(student_id)` must equal `"active"` (missing or non-active refuses checkout).
   - `fine_service.get_unpaid_total(student_id) > policy.unpaid_fines_threshold` blocks checkout (strict `>`).
   - `loan_repo.get_active_loans_count(student_id) >= policy.max_active_loans` blocks checkout.
2. **`_resolve_checkout_copy(book_id, barcode)`**:
   - If `barcode` given: `book_repo.get_copy_by_barcode` must exist, have `active` truthy, and `status == "available"`.
   - Else if `book_id` given: `book_repo.get_available_copy(book_id)`.
3. **`_issue_loan(student_id, copy, actor)`**:
   - Calls `reservation_service.fulfill_ready_for_student(copy["book_id"], student_id, actor=actor)`.
   - Computes UTC `borrowed_at` and `due_at = now + timedelta(days=policy.loan_duration_days)` and persists via `loan_repo.create_loan`.

### Return (`return_book(loan_id, returned_at=None, actor=None)`)
1. Fetches `loan_repo.get_loan(loan_id)`; fails if missing or already `"returned"`.
2. Calls `loan_repo.return_loan(loan_id, returned_at, actor)`.
3. **`_assess_overdue_fine`**: UTC-normalizes naive/aware ISO timestamps; if `ret_dt > due_dt` and `(ret_dt.date() - due_dt.date()).days > 0`, calls `fine_service.assess_overdue(loan_id, days_late, actor=actor)`. Exceptions are logged as `[WARN]` to `stderr` and swallowed (`fine_info = None`).
4. Calls `reservation_service.promote_next(loan["book_id"], actor=actor)` to advance the next waiting reservation.

### Renew & Queries
- **`renew(loan_id, actor=None)`**: Requires loan `status == "active"`, `loan_repo.get_renewal_count(loan_id) < policy.max_renewals`, and `not reservation_service.has_waiting(loan["book_id"])`. Extends `due_at` by `policy.loan_duration_days` via `loan_repo.renew_loan`.
- **Read queries**: `get_active_loans()`, `get_overdue_loans()`, `get_student_history(student_id)`, `get_copy_history(copy_id)`.

---

## 4. Fine Service & Reservation Service

### Fine Service (`core/library/services/fine_service.py`)
Wraps `data.repositories.fine_repo`:
- `assess_overdue(loan_id, days_overdue, actor=None)`: returns `None` if `days_overdue <= 0`; otherwise caps `days_overdue * policy.overdue_fine_per_day` at `policy.max_overdue_fine`.
- `assess_lost_book(loan_id, custom_amount=None, actor=None)`: uses `custom_amount` if given, else `policy.lost_book_fee`.
- `record_payment(fine_id, actor=None)`: stamps UTC ISO `paid_at` and marks fine paid.
- `get_unpaid_total(student_id) -> float`: unwrapped total for `LoanService` eligibility checks.
- `list_fines(paid=None)`: lists fines filtered optionally by paid flag.

### Reservation Service (`core/library/services/reservation_service.py`)
Wraps `data.repositories.{book_repo, reservation_repo}`:
- `reserve(student_id, book_id, actor=None)`: requires book exists & `active`, and **no** physical copy is currently available (`book_repo.get_available_copy` is `None`).
- `cancel(reservation_id, actor=None)`, `promote_next(book_id, actor=None)`, `fulfill(reservation_id, actor=None)`, `fulfill_ready_for_student(book_id, student_id, actor=None)`, `has_waiting(book_id)`, `list_reservations(status=None)`.

---

## 5. Book Transfer Service (`core/library/services/book_transfer_service.py`)

Orchestrates checksummed `.sqlite` and `.xlsx` export, non-mutating diff preview, and atomic `merge`/`replace` import on top of `core.shared.db_transfer` (see [[wiki/database/repositories|Repositories & Data Layer]] and [[wiki/services/sync-service|Unified Sync Service]]).

- **`export_books_db(conn, output_path, fmt, include_circulation=False)`**:
  - Rejects overwriting the active DB (`_reject_active_db_target` via `PRAGMA database_list` + `os.path.realpath`).
  - Exports `_CORE_TABLES` (`categories`, `books`, `book_copies`) plus optional `_CIRC_TABLES` (`loans`, `reservations`, `fines`, `book_copy_status_log`).
  - Writes `.sqlite` bundle (`build_manifest("books", 10, rows_by_table)`) or `.xlsx` workbook.
- **`preview_books_import(conn, input_path, mode="merge")`**:
  - Loads `.sqlite`/`.db` (`read_sqlite_bundle(expected_domain="books")`) or `.xlsx` (`read_xlsx_bundle`).
  - `_book_match_key` matches by `("isbn_title", (norm_isbn, _norm_text(title)))` when `norm_isbn` is non-empty, else `("title_author", (_norm_text(title), _norm_text(author)))`, keeping distinct titles sharing an ISBN separate.
  - `_compute_preview` tracks `seen_keys` in both `merge` (seeded from `local_books`) and `replace` (seeded empty) so intra-bundle duplicates count as `updated_books` and `preview.new_books == apply.added_books`.
  - In `replace` mode: checks `_check_replace_blockers` (active/overdue `loans`, unpaid `fines`, `waiting`/`ready` `reservations`).
- **`apply_books_import(conn, input_path, mode="merge", db_path="", actor="ADMIN")`**:
  - Runs `_check_replace_blockers` if `replace`, then creates a pre-import backup (`create_pre_import_backup`) when file-backed.
  - Inside `with conn:`: if `replace`, deletes all 7 tables (`fines`, `loans`, `reservations`, `book_copy_status_log`, `book_copies`, `books`, `categories`); then runs `_resolve_categories`, `_upsert_books` (tracking `(book_id, active)` per key and preserving `active=1` via `merged_active = 1 if (existing_active == 1 or incoming_active == 1) else 0` so `active=0` never disables an active book), and `_upsert_copies` (coerces imported `on_loan` copies to `available`, never overwrites local `on_loan` copies, recomputes `books.total_copies`), and logs `library.import_<mode>` via `record_activity`.
- **Save-dialog extension guard (`b260b0c`)**: `apps/common_qml/DatabaseTransferCard.qml` sets `defaultSuffix` and appends `.xlsx`/`.sqlite` in `acceptExportPath`, and `LibrarianAdminAdapter._validate_output_path` auto-appends `allowed_exts[0]` when a filename has no extension. See [[wiki/apps/common-qml|Common QML Components]].

---

## 6. Known Caveats / Code Drift

- **`Result` API Split**: `catalog_service.py`, `loan_service.py`, `fine_service.py`, and `reservation_service.py` construct/inspect results via `Result.success`/`Result.fail` (`.ok`/`.data`), whereas `book_transfer_service.py`, `isbn_service.py`, and `chulabook_service.py` use `Ok`/`Err` (`.is_err()`/`.unwrap()`). See [[wiki/architecture/result-type|Result Type]].
- **Circulation Tables Not Re-Imported**: Even if exported with `include_circulation=True`, `apply_books_import` only resolves/upserts `categories`, `books`, and `book_copies` — `loans`, `reservations`, `fines`, and `book_copy_status_log` are never inserted during import (and are wiped in `replace` mode when no blockers exist).
- **`ReservationService` Has Zero QML Slots**: `LibrarianAdminAdapter` instantiates `self.res_svc = ReservationService(conn)` (`librarian_admin_adapter.py:140`), but exposes no `@Slot` methods to create, cancel, or list reservations from QML. See [[wiki/apps/librarian-management-app|Librarian Management App]].
- **No Partial Fine Payments / Cancellation**: `FineService` supports full `record_payment` only; partial payment and fine cancellation methods are not implemented.
- **Swallowed Overdue-Fine Exceptions**: `LoanService._assess_overdue_fine` prints `[WARN]` to `stderr` and returns `None` rather than failing `return_book` or routing through `smte.library.loan` logger.

---

## Related Pages

- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/sync-service|Unified Sync Service]]
- [[wiki/database/schema|Database Schema]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/architecture/result-type|Result Type]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/apps/common-qml|Common QML Components]]
- [[wiki/glossary|Domain Glossary]]
