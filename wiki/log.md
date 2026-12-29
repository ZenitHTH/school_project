---
owners:
  - wiki/log.md
  - wiki/logs/archive-2026.md
last_synced: 3067d95
---

# Wiki Revision Log

Recent architectural updates, refactorings, and knowledge ingestions are tracked here.
Older entries (2026-10-01 through 2026-12-03, commit `b260b0c`) are preserved verbatim in [[wiki/logs/archive-2026|2026 Archive]].

## [2026-12-29] fix | Close Final xfail — Block `book_transfer` `replace` With Any History (`640 passed`)
- **`core/library/services/book_transfer_service.py`**: Tightened `_check_replace_blockers` to reject `replace` whenever **any** `loans` or `reservations` row exists (returned/fulfilled/cancelled included), guiding users to `merge` mode to preserve history.
- **`tests/test_book_transfer_service.py`**: Removed the last `@pytest.mark.xfail(strict=True)` (28/28 closed); updated `test_books_replace_blocked_with_active_loans` and replaced `test_books_replace_preserves_returned_loans` with `test_books_replace_preserves_returned_loans_and_reservations`.
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`640 passed in 68.50s`** (`0 failed`, `0 errors`, `0 xfailed`).

## [2026-12-28] fix | Book Registration, EditBookDialog & Duplicate-ISBN Hardening (`639 passed, 1 xfailed`)
- **Wave A (`data-shared`)**: `book_repo._normalize_isbn` returns `None` for sentinel hyphens (`"-"`, `"---"`, `" - "`), `_validate_new_isbn` never stores `"-"`, added `list_active_books_by_isbn` (`available_copies`, `ORDER BY book_id DESC`), and extracted transaction-free `update_book_in_tx`, `add_copies_in_tx`, `remove_excess_copies_in_tx` helpers (`__all__` re-exported).
- **Wave B (`library-network`)**: Added `CatalogService._clean_isbn_arg`, `list_active_books_by_isbn`, and atomic single-transaction `update_book_and_copies` (rejecting `target_total < 1`, duplicate active ISBN, and insufficient removable copies with full rollback).
- **Wave C (`apps-ui`)**: `catalog_mixin.checkBookByIsbn` returns `duplicate_count`+`matches`; added `updateBookAndCopies` slot; `EditBookDialog` adds `otherCopies` pill, distinct Thai status labels (`ว่าง/ยืม/หาย/ชำรุด/ยกเลิก/จำหน่าย`), strict `>= 1` copy input guard, legacy `isbn="-"` handling, and `barcodeConfirmDialog` on copy increase; `addBookDialog` adds category/shelf inputs, duplicate `addCopies()` routing + mismatched-title guard; `addCopiesDialog` surfaces errors via `addCopiesStatusText`; `BookRegistrationView` clears stale duplicate state on `chkNoIsbnGen`, warns/blocks legacy duplicate `> 1`, and matches No-ISBN by `title + author`; `Main.loadBooksForExistingSelector()` resets preview cache and preserves `inventorySearchInput.text`.
- **Verification**: Full suite **`.venv/bin/pytest tests/`** → **`639 passed, 1 xfailed in 70.35s`** (only xfail is deferred `test_books_replace_preserves_returned_loans`).

## [2026-12-27] test | Expand Student Search Coverage (`15 passed in 0.55s`)
- **`tests/test_search_algorithm.py`**: Added 6 synthetic regression tests covering SQL `LIKE` wildcard escaping (`%`, `_`, `\`) and literal `%`/`_` matching, FTS5 operator/punctuation safety (`AND`, `OR`, `NOT`, `^`, `:`, `*`, unclosed quotes), disjoint/complete pagination (`limit`/`offset`), students without enrollment (including `StudentAdminAdapter` null-role sanitization to `""`), concatenated/spaced Thai prefix names and grade/room edge formats (`ม.1`, `ม.1 2`, `(ม.1/2)`), and suffix-only ID matching.
- **Verification**: `.venv/bin/pytest tests/test_search_algorithm.py -v --tb=short` → **`15 passed in 0.55s`** (prior full suite `618 passed, 1 xfailed` → expected `+6` tests total).

## [2026-12-27] refactor | Remove Unused Fine / Billing / Payment System (`618 passed, 1 xfailed`)
- **Deleted**: `data/repositories/fine_repo.py`, `core/library/services/fine_service.py`, `apps/librarian_management_app/qml/views/FinesManagementView.qml`.
- **Updated**:
  - `data/repositories/__init__.py` & `loan_repo.py` (dropped `fine_repo` export and `LEFT JOIN fines` / `fine_amount` / `fine_paid` columns).
  - `core/library/policy.py` & `loan_service.py` (removed fee fields, `FineService` dependency, unpaid-fine checkout block, `_assess_overdue_fine`, and `"fine"` key from `return_book`).
  - `core/library/services/book_transfer_service.py` (removed `"fines"` from `_CIRC_TABLES`/`_TABLE_SPECS`/`_check_replace_blockers`; kept guarded `DELETE FROM fines` if table exists before `DELETE FROM loans` in `replace` for legacy DB FK safety).
  - `core/student/services/student_sync_service.py` (removed unpaid `fines` replace blocker).
  - `apps/librarian_management_app/`: removed `FineService` from `librarian_admin_adapter.py`, `listFines`/`payFine` from `circulation_mixin.py`, `fineList`/`fineModel`/`loadFines` from `Main.qml`, and `subTabFines`/`FinesManagementView` from `CirculationAndStatusView.qml`.
- **Backward Compatibility**: SQLite migrations `0001..0012` keep the legacy `fines` table schema untouched.
- **Verification**: Full suite **`.venv/bin/pytest tests/`** → **`618 passed, 1 xfailed in 58.10s`** (only xfail is deferred `test_books_replace_preserves_returned_loans`).

## [2026-12-27] fix | Real-Data Repair Wave (`623 passed, 1 xfailed`)
- **Importers (`student-importer`)**: Matched grade/aux sheet names using `.strip()` while indexing `wb[raw_name]` across `roster_parser.py`, `snapshot_extractor.py`, `xlsx_validator.py`, `build_db.py`, and `aux_sheet_parser.py`; collapsed internal whitespace in `roster_parser.split_name`.
- **Student Search & Book Repo (`data-shared`)**: Updated `student_repo._build_student_search_clauses` for multi-token queries (AND-joined escaped FTS5 trigram phrases for `>=3`-char tokens + `full_name LIKE` for `<3`-char tokens, matching legacy double-space rows); added `ORDER BY book_id DESC` to `book_repo.get_active_book_by_isbn` matching `IsbnLookupService._query_books_table`.
- **Book Transfer & ISBN Cache (`library-network`)**: Keyed `book_transfer_service._book_match_key` on `("isbn_title", (norm_isbn, _norm_text(title)))`, added `seen_keys` dedupe in `_compute_preview` (`preview == apply` in `merge` and `replace`), preserved `active=1` during `_upsert_books`, and returned `published_year` from `isbn_service._query_cache`.
- **Async ISBN & QML Guards (`apps-ui`)**: Added monotonic `_isbn_req_seq` + `"isbn"` payload checks in `librarian_admin_adapter.fetchIsbnMetadataAsync`; added mismatched-ISBN ignore, autofill-only clearing, title-mismatch duplicate guard in `BookRegistrationView.qml`, and `_preserveOnReopen` reset semantics in `BookActionDialogs.qml`.
- **Verification**: Full suite **`.venv/bin/pytest tests/`** → **`623 passed, 1 xfailed in 58.29s`** (only deferred `test_books_replace_preserves_returned_loans_and_paid_fines`). Real-data E2E passed (`2,818` students / `2,637` enrollments with untrimmed `'ม.1 '..'ม.6 '` sheets, `0` stored double spaces, `0/100` full-name search failures, `1234.sqlite` preview==apply `257` books / `501` copies, `active=1` preserved, `checkBookByIsbn == fetchIsbnMetadata`, `17/17` borrow/return checks).

## [2026-12-27] refactor | Wave 4.5 Shared QML Components & Wave 5 Clean Code (pytest count pending)
- **Wave 4.5 (`apps/common_qml/`)**: Added `StatusBadge.qml`, `SurfaceCard.qml`, `LabeledField.qml`, `EmptyStateView.qml`, `AppFileDialog.qml`, and `AdapterHelper.js` (`getActiveAdapter`, `safeParseJson`); registered in `qmldir` and `tests/test_qml_loads.py`. Eliminated all 20 empty `catch (e) {}` blocks in QML. Adopted across `SettingsView`, `SystemLogPanel`, `SettingsLanClientCard`, `StudentDetailView`, `LanSettingsDialog`, and both admin `Main.qml` files.
- **Wave 5 QML Renames & Dead Code**: Renamed `BarcodeGeneratorView.qml` → `BookRegistrationView.qml` and `CategoryManagementView.qml` → `BarcodePrintStudioView.qml` (preserving internal `objectName`s); removed unused `BundledFonts.qml`.
- **Wave 5 Data & Migrations**: Added idempotent `data/migrations/0012_isbn_cache.sql` (12 migrations total); split `data/repositories/book_repo.py` into `_book_categories.py`, `_book_copies.py`, `_book_queries.py` (100% `__all__` re-exports); removed dead `searchStudents` context prop in `apps/student_management_app/main.py` (`_parse_port` retained — used by tests & `lan_manager.py`).
- **Wave 5 Library, Adapters & Shared**: Split `isbn_providers.py` into `isbn_http.py`, `isbn_parsers.py`, `isbn_providers.py` (100% re-exports); reused shared A4/title constants from `label_service.py` in `label_qt_renderer.py`; split `LibrarianAdminAdapter` into `adapter_helpers.py`, `catalog_mixin.py`, `circulation_mixin.py`, `lan_config_mixin.py` (100% `@Slot`/`@Signal` parity); added `core/shared/qt_compat.py` with `mock_qt.py` kept as re-export shim; removed 7 dead `parse_*` functions from `core/importers/build_db.py` (`parse_grade_sheet` retained for rollback test coverage).
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`613 passed, 1 xfailed in 60.11s`** (down 1 test after removing dead `BundledFonts.qml` test). Only deferred `book_transfer_service.replace` remains `xfailed`.

## [2026-12-27] fix | Wave 4 QML & Adapter UX Fixes (`614 passed, 1 xfailed`)
- **Closed 3/3 Wave 4 strict `xfail`s** (27/28 total closed; only deferred `book_transfer_service.replace` remains):
  - `BarcodeGeneratorView.qml` & `BookActionDialogs.qml`: switched to async `fetchIsbnMetadataAsync` with `BusyIndicator` wired to `onIsbnLookupCompleted`.
  - `StudentDetailView.qml`: fixed `selectedStudent !== null` → `!root.selectedStudent` / `!!root.selectedStudent` (handles JS `undefined` from Python `None`).
  - `BulkPromotionView.qml`: dynamic BE source/target year & semester selectors defaulting from `getLatestEnrollmentTerm()`, BE→CE conversion, and red/green `isError` feedback.
- **Side Fixes**: extracted `core/shared/path_validation.py` (with explicit Thai `.xls` rejection); enforced `_sanitize_for_qml` via `_json_result`/`_json_list` and removed redundant `setAppFont` overrides in both admin adapters; delegated `returnByBarcode` to `loan_svc.return_by_barcode`; added `"graduated"` + dynamic default year in `StudentActionDialogs.qml`; cleaned `settings_adapter_mixin.py` (`@safe_slot_result`); logged exception in `apps/common_linux_env.py`.
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`614 passed, 1 xfailed in 60.17s`**.

## [2026-12-27] fix | Wave 3 LAN Error Surfacing & HMAC Discovery (`611 passed, 4 xfailed`)
- **Closed 4/4 Wave 3 strict `xfail`s** in `core/network/` and `tests/test_booth_lan.py` (24/28 total closed; `DEFAULT_BOOTH_TOKEN == "123456"` preserved for private Class C LAN):
  - `core/network/config_io.py` *(new)*: shared `parse_valid_port` (1..65535, rejects `bool`), `clean_token`, `load_json_config`, and `save_json_config` (`0o600` on POSIX), reused by `booth_config.py` and `lan_server_config.py`.
  - `core/network/lan_server.py`: `_list_payload` returns `{"ok": False, "data": [], "error": ...}` on service failure; `_send_list` responds HTTP `500`; `_return_by_barcode` delegates to `LoanService(self.conn).return_by_barcode`.
  - `core/network/lan_client.py`: `is_database_empty()` returns fail-safe `True` when `health()` is not `ok`; `_get_list()` raises `RuntimeError` on non-`ok` / non-list responses.
  - `core/network/lan_discovery.py`: ignores unsigned bare `DISCOVERY_MAGIC` when `self.token` is set (requires nonce + HMAC-SHA256 reply).
  - `tests/test_booth_lan.py`: removed 4 strict `xfail` decorators; added `test_booth_config_rejects_bool_port_and_whitespace_token`.
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`611 passed, 4 xfailed in 63.59s`**. Remaining 4 `xfail`s: Wave 4 QML (3), Deferred `book_transfer_service.replace` (1).

## [2026-12-26] fix | Wave 2b Student / Sync / Importers (`606 passed, 8 xfailed`)
- **Closed 6/6 Wave 2b strict `xfail`s** across `core/student/services/` and `core/importers/` (20/28 total closed):
  - `enrollment_service.py`: `promote_students` uses `elif curr_grade == "ม.6":` (rejects unexpected grades before mutation), catches `sqlite3.IntegrityError`, records activity via `record_activity()` inside the transaction.
  - `student_sync_apply.py`: `_refresh_aux_tables` only wipes/reloads aux tables for `source_type == "school_xlsx"`; `_apply_id_changes` uses two-phase negative sentinel rewrite for cycles/swaps/chains.
  - `student_sync_service.py`: `_diff_fields` covers full profile fields (incl. coalesce-aware `national_id`/`gender`); `_build_missing_items` reflects `replace` mode FK protection (`transferred_out` vs `None`).
  - `student_sync_loader.py`: imports `extract_workbook_snapshot` directly from `core.importers.snapshot_extractor`.
  - `build_db.py`: guards `import_roster` / `_run_import_transaction` against existing `loans`/`reservations`/`student_name_changes` before `FK=OFF` wipe; rejects missing/symlink/`.xls` paths; validates via `validate_xlsx_structure(..., require_grade_sheets=False, wb_sheet_names=...)`.
  - `xlsx_diff_importer.py`: deduplicates duplicate `student_id` rows with warning; logs real name diffs to `student_name_changes`; reuses `student_sync_loader.normalize_year_ce`.
  - `aux_sheet_parser.py`: parses retention sheet year dynamically (`^รายชื่อไม่ได้เลื่อนชั้นปี(\d{2})$` → `2500 + yy - 543`).
  - `xlsx_validator.py`: fixed `sheets_elem is not None`; added `require_grade_sheets` and `wb_sheet_names` options.
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`606 passed, 8 xfailed in 56.18s`**. Remaining 8 `xfail`s: Wave 3 LAN (4), Wave 4 QML (3), Deferred `book_transfer_service.replace` (1).

## [2026-12-26] fix | Wave 1 + Wave 2a + Real Window `StyledDialog.qml` (`600 passed, 14 xfailed`)
- **Closed 14/28 strict `xfail`s** across `data/`, `core/shared/`, and `core/library/`:
  - **Data / Security / Settings (`data-shared`, 11 + 1 bonus `XPASS`)**: fail-closed `.pin_hash` check (`hmac.compare_digest`, no re-mint on existing DB), online `conn.backup()` with timestamped sidecar copy (no shared `.salt` overwrite), `sqlite_io` `required_tables` + row-count verification, `xlsx_io` per-XML (10 MB) + total uncompressed (50 MB) zip-bomb caps, `settings_service` range validation (`font_size 8..48`, `ui_scale 0.5..3.0`, non-blank `font_family`), `book_repo.update_book` ISBN uniqueness + legacy `category` sync, `book_repo.get_copy_by_barcode` `b.active = 1` ISBN fallback, `student_repo.change_student_id` `rowcount == 1` check (also flipped `test_student_service::test_change_student_id_rejects_nonexistent_old_id`), `data/sync/export.py` atomic write + committed `sync.export` log + full enrollment history/`seq_no`, `data/sync/diff.py` `(academic_year DESC, semester DESC, id DESC)` ordering, shared `data/repositories/_sql_utils.py::escape_like`, `loan_repo` `str(loan_id)`, `0007_trigram_fts.sql` comment fix.
  - **Library Core (`library-network`, 2)**: `FineService.assess_lost_book` rejects returned loans, `CatalogService.mark_copy` enforces `disposed` as terminal, shared `policy.VALID_COPY_STATUSES`, `LoanService.return_by_barcode` + `smte.library.loan` warning logger, `book_transfer_service` validates copy statuses + uses public `isbn_providers.normalize_isbn`, `isbn_providers` deduplicated `_http_get_text` / `_fetch_with_retry`.
- **Native Movable OS Dialog Windows (`apps-ui`)**: Converted [[wiki/apps/common-qml|`StyledDialog.qml`]] from an immovable overlay `QtQuick.Controls.Dialog` (`anchors.centerIn: parent`) into a real native OS `Window` (`Qt.Dialog`, `Qt.WindowModal` scoped to `transientParent`, Escape shortcut, full Dialog API parity) across all 16 call sites in 7 QML files with zero QML warnings. Fixed `parent.width` -> `transientParent.width`/`root.width` in `FirstLaunchDialog.qml`, `LanSettingsDialog.qml`, `BookCatalogView.qml`, and `EditBookDialog.qml`.
- **Verification**: Full suite **`.venv/bin/pytest tests/ -q --tb=short -rx`** → **`600 passed, 14 xfailed in 60.10s`**. Remaining 14 `xfail`s: Wave 2b (6), Wave 3 LAN (4), Wave 4 QML (3), Deferred `book_transfer_service.replace` (1).

## [2026-12-26] test | 65/65 Test Audit, Hardening & Codebase Decisions (`b260b0c`, v1.3.3)
- **Full 65/65 Test Case Audit**: Line-by-line review (ignoring green `582 passed`) found `24 WRONG` (36.9%), `29 SUSPECT` (44.6%), and `12 CLEAN` (18.5%). Key flaws uncovered: 5 UI/settings tests mutating real `~/.school_project/settings.json`, 3 ISBN tests hitting live `https://www.naiin.com` (`_fetch_nain` unmocked), fake assertions (`test_spec_exclusions.py` testing a local copy, `or True`, 0-assert `test_ui_student.py:322`, `AlignHCenter (4)` accepted for `AlignVCenter (128)`), BE/CE fixture collisions (`2566` vs `2024`), and stale `StackLayout.currentIndex` masks.
- **Test Suite Overhaul (`tests/conftest.py` + 60 test files)**:
  - Added [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]] `tests/conftest.py` isolating `SettingsService` and `platformdirs.user_{data,log}_path` to `tmp_path`, defaulting `QT_QPA_PLATFORM=offscreen`, and blocking non-loopback TCP sockets.
  - Rewrote all `WRONG`/`SUSPECT` tests (zero production code edits) and recorded **28 `@pytest.mark.xfail(strict=True)`** executable bug checks. Verified full suite: **`585 passed, 28 xfailed in 59.65s`** (`~/.school_project/settings.json` `mtime` unchanged).
- **New Production Bug Discovered**: `StudentDetailView.qml` checks `selectedStudent !== null`, but Python `None` arrives in QML as `undefined` (`undefined !== null` evaluates to `true`). Logged in [[wiki/apps/student-management-app|Student Management App]].
- **Design Decisions Confirmed**:
  - **LAN Token**: School LAN is a trusted private Class C (`192.168.x.x`); keep `DEFAULT_BOOTH_TOKEN == "123456"` passing as intended (no mandatory random pairing token). Logged in [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]].
  - **Circulation History Wipe (`book_transfer_service.replace`)**: Local dev DB is dummy data; real production records live on another machine. Deferred policy decision until production refactor (`xfail` kept active so the wipe is never silently masked).

## [2026-12-26] refactor | Phases 1–3 LLM Wiki Overhaul (`b260b0c`, v1.3.3)
- **Structure & Graph Health**: Added YAML frontmatter (`owners`, `tests`, `last_synced: b260b0c`), inline cross-links, and `## Related Pages` footers converting the flat star wiki into an interlinked knowledge graph. Removed empty `wiki/infranodus/` directory.
- **New Pages (5)**:
  - [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]] (`core/network/*` endpoints, UDP HMAC discovery, `db_lock`, firewall rules)
  - [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]] (`launcher.py`, `scripts/*`, `requirements.txt`, `pytest.ini`, 65-file test map, historical `doc/` index)
  - [[wiki/database/repositories|Repositories & Data Layer]] (all 7 `data/repositories/*`, `db.py`, `migrate.py`, `paths.py`, `db_transfer/*`)
  - [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]] (5-provider ISBN chain, ChulaBook detector, stdlib PDF 1.4 + Qt `QPdfWriter` + `pythainlp`)
  - [[wiki/glossary|Domain Glossary & Shared Conventions]] (enums, barcode/CE-BE formats, Thai UI/error literals, Result API split)
- **Stale / Drift Fixes**:
  - Removed stale `ReportLab` reference from `AGENTS.md` and `CLAUDE.md`; updated maintenance rules for `last_synced` + bidirectional `[[wikilinks]]`.
  - Fixed `wiki/architecture/packaging.md` (`collect_data_files('pythainlp.corpus', includes=['words_th.txt'])` + `collect_submodules('pythainlp.tokenize')`, not `collect_all`), added `launcher.py`, Linux `EXCLUDE_BINARIES`, and 4-installer firewall table.
  - Updated `wiki/architecture/overview.md` with full layered Mermaid `flowchart TD` and `doc/` historical reference notice.
  - Rotated pre-overhaul `wiki/log.md` (622L, 82 KB) to [[wiki/logs/archive-2026|2026 Archive]].
  - Synced `wiki/database/*`, `wiki/services/*`, `wiki/apps/*`, and `wiki/architecture/{result-type,logging-and-diagnostics}.md` across swarm owners.

## Related Pages
- [[wiki/index|LLM Wiki Index]]
- [[wiki/logs/archive-2026|2026 Archive]]
- [[wiki/architecture/overview|System Architecture & Topology]]
