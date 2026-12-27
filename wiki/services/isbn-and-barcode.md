---
owners:
  - core/library/services/isbn_service.py
  - core/library/services/isbn_providers.py
  - core/library/services/isbn_http.py
  - core/library/services/isbn_parsers.py
  - core/library/services/primo_title_cleaner.py
  - core/library/services/seed_detail_parser.py
  - core/library/services/chulabook_service.py
  - core/library/services/label_service.py
  - core/library/services/label_qt_renderer.py
tests:
  - tests/test_isbn_service.py
  - tests/test_isbn_logging.py
  - tests/test_isbn_series_title_cleaning.py
  - tests/test_isbn_duplicate_and_form_clear.py
  - tests/test_chulabook_provider.py
  - tests/test_chulabook_service.py
  - tests/test_nain_provider.py
  - tests/test_barcode_and_disposed.py
  - tests/test_ui_isbn_scanning.py
  - tests/test_ui_chulabook_detection.py
  - tests/test_ui_barcode_generator_fields.py
last_synced: 19061d9
---

# ISBN Lookup & Barcode Label Services

Detailed reference for the metadata lookup pipeline (`isbn_service`, `isbn_providers`, `primo_title_cleaner`, `seed_detail_parser`, `chulabook_service`) and A4 Code128-B PDF barcode label rendering (`label_service`, `label_qt_renderer`). For catalog, loan, fine, reservation, and book-transfer services, see [[wiki/services/library-services|Library Services]].

---

## 1. ISBN Lookup Pipeline (`IsbnLookupService`)

`core/library/services/isbn_service.py` coordinates keyboard-layout validation, two-tier local lookup, bounded background execution, and SQLite caching.

```mermaid
flowchart TD
    In["Raw ISBN input"] --> Arabic{"is_arabic_isbn(raw)?"}
    Arabic -- "No (Thai layout / numerals)" --> ErrLang["Err('ลืมเปลี่ยนภาษา')"]
    Arabic -- "Yes" --> Norm["normalize_isbn + is_valid_isbn (10 or 13 ASCII)"]
    Norm -- "Invalid" --> ErrFail["Err('cannot fetch data')"]
    Norm -- "Valid" --> Books["Query books table (active DESC, book_id DESC)"]
    Books -- "Hit" --> OkLocal["Ok(metadata)"]
    Books -- "Miss" --> Cache["Query isbn_cache table (0012)"]
    Cache -- "Hit" --> OkLocal
    Cache -- "Miss" --> Pool["ThreadPoolExecutor(max_workers=2) + _wait_for_future"]
    Pool --> P1["1. NLT Primo VE (<=2.5s)"]
    P1 -- "Miss" --> P2["2. SE-ED Web-BFF (<=2.5s)"]
    P2 -- "Miss" --> P3["3. Open Library (timeout)"]
    P3 -- "Miss" --> P4["4. Chulabook API (<=5.0s, 1 retry)"]
    P4 -- "Miss" --> P5["5. Nain Book SSR/JSON-LD (<=5.0s, 1 retry)"]
    P1 -- "Hit" --> Save["INSERT OR REPLACE INTO isbn_cache"]
    P2 -- "Hit" --> Save
    P3 -- "Hit" --> Save
    P4 -- "Hit" --> Save
    P5 -- "Hit" --> Save
    Save --> OkRemote["Ok(metadata)"]
    P5 -- "Miss" --> ErrFail
```

### Local Lookup & `isbn_cache` (Migration `0012`)
- **`_init_cache_table()`**: `isbn_cache` DDL is now tracked in `data/migrations/0012_isbn_cache.sql` (see [[wiki/database/schema|Database Schema]]). `IsbnLookupService.__init__` keeps an idempotent `CREATE TABLE IF NOT EXISTS isbn_cache (...)` fallback for unmigrated in-memory test DBs.
- **`_lookup_local(isbn)`**:
  1. `_query_books_table(isbn)` checks the authoritative `books` table first (`UPPER(REPLACE(REPLACE(isbn, '-', ''), ' ', '')) = ? AND title IS NOT NULL AND title != '' ORDER BY active DESC, book_id DESC LIMIT 1`) so librarian edits are never shadowed by stale cache entries (aligned with `book_repo.get_active_book_by_isbn` `ORDER BY book_id DESC`).
  2. `_query_cache(isbn)` falls back to `isbn_cache` and returns `title`, `author`, `publisher`, and `published_year`.
- **`_fetch_remote(isbn)`**: Submits `fetch_remote_providers(isbn, timeout=self.timeout)` to a class-level `ThreadPoolExecutor(max_workers=2)` and polls via `_wait_for_future` (pure Python `future.result(timeout=...)` + `time.sleep(0.005)`, zero `QCoreApplication.processEvents()` calls).
- **Result API**: Uses `Ok`/`Err` from [[wiki/architecture/result-type|Result Type]] wrapped by `@catch_result(logger_name="smte.isbn", default_error="ISBN lookup failed")`.
- **Logging**: Every lookup rejection, provider `miss`/`HIT`, elapsed time, HTTP failure, and retry warning logs to `smte.isbn` (see [[wiki/architecture/logging-and-diagnostics|Logging & System Diagnostics]]).

---

## 2. Remote Providers & Parsers (`isbn_providers.py`, `isbn_http.py`, `isbn_parsers.py`)

In Wave 5, `isbn_providers.py` (277L) was split into focused modules while preserving **100% `__all__` public re-exports** and monkeypatch-safe module globals:
- **`core/library/services/isbn_http.py`** (156L): HTTP transport (`_http_get_text`, `_fetch_json`, `_fetch_text`, `_fetch_with_retry`), SSRF `_NoRedirectHandler`, `_MAX_HTTP_BYTES` cap, `_validate_provider_id`, and ISBN validators (`is_arabic_isbn`, `is_valid_isbn`, `normalize_isbn`).
- **`core/library/services/isbn_parsers.py`** (180L): Pure response parsers (`parse_nlt_primo_json`, `parse_seed_product`, `parse_openlibrary_json`, `parse_chulabook_products`, `parse_chulabook_detail`, `parse_nain_search_items`, `parse_nain_product_ld`).
- **`core/library/services/isbn_providers.py`** (277L): Chains five providers in `fetch_remote_providers(isbn, timeout=5.0)`:

| # | Provider | Endpoint & Budget | Parser / Helper | Notes |
| --- | --- | --- | --- | --- |
| 1 | **NLT Primo VE** | `nlt.primo.exlibrisgroup.com/primaws/rest/pub/pnxs` (`min(timeout, 2.5s)`) | `parse_nlt_primo_json` → `primo_title_cleaner.compose_primo_title` | Queries `vid=66NLT_INST:66NLT&q=isbn,exact,<isbn>&lang=th`. Strips MARC `$$` subfields and ` = ...` parallel titles; prepends cleaned series if absent. |
| 2 | **SE-ED Web-BFF** | `mp-api.se-ed.com/web-bff/search-product` + `/physical-product/<id>` (`min(timeout, 2.5s)`) | `parse_seed_product` → `seed_detail_parser._extract_seed_detail` | Verifies SKU match in `physicalProduct.variants` (`_match_seed_sku`), strips `[...] ` title prefix, drops `UNKNOWN_PUBS` (`-ไม่ปรากฏสำนักพิมพ์`, `ไม่ปรากฏสำนักพิมพ์`, `ม.ป.พ.`, `ม.ป.ท.`). |
| 3 | **Open Library** | `openlibrary.org/api/books?bibkeys=ISBN:<isbn>&format=json&jscmd=data` (`timeout`) | `parse_openlibrary_json` | International / English titles; joins `authors[].name` and `publishers[].name`. |
| 4 | **Chulabook API** | `api.chulabook.com/products?search=<isbn>&limit=5` + `/products/<id>` (`min(timeout, 5.0s)`, 1 retry / `0.5s` sleep) | `parse_chulabook_products`, `parse_chulabook_detail` | Public REST API (bypasses Sucuri challenge on `www.chulabook.com`). Requires exact normalized `barcode` match. Sends `Origin`/`Referer: https://www.chulabook.com`. **No publisher-name field** in API (`publisher=""`). |
| 5 | **Nain Book (นายอินทร์)** | `www.naiin.com/search-result?title=<isbn>` + `/product/detail/<ProductID>` (`min(timeout, 5.0s)`, 1 retry / `0.5s` sleep) | `parse_nain_search_items`, `parse_nain_product_ld` | Uses `_fetch_text` with browser `User-Agent`/`Accept`/`Referer`. Extracts `<product-list :items='...'>` SSR JSON array (no ISBN field), fetches up to 3 candidate detail pages, matches schema.org `Book`/`Product` JSON-LD against normalized `isbn`/`gtin13`/`sku`. Falls back to search row `AuthorName`/`PublisherName`. |

### HTTP Security Guards
- **Redirect Blocking (SSRF)**: `_NoRedirectHandler` raises `HTTPError` on any HTTP `30x` redirect via `_NO_REDIRECT_OPENER` (bypassed only when `urllib.request.urlopen` is monkeypatched in tests).
- **Response Size Cap**: `_read_capped` reads at most `_MAX_HTTP_BYTES = 2_000_000` bytes and raises `ValueError` if exceeded.
- **Provider ID Validation**: `_validate_provider_id` enforces `_SAFE_PROVIDER_ID_RE = ^[A-Za-z0-9_-]+$` and URL-encodes IDs before substituting into Chulabook, SE-ED, or Nain detail URLs.
- **SSL Verification**: Uses `ssl.create_default_context()` (`_SSL_CONTEXT`).

### Title Cleaner (`primo_title_cleaner.py`) & SE-ED Lexical AST Parser (`seed_detail_parser.py`)
- **`primo_title_cleaner.py`**: `clean_parallel_title` strips `\s*=\s*.*$`; `clean_series_title` cuts at `$$` and strips parallel titles; `compose_primo_title` prepends cleaned series when the title does not already start with it.
- **`seed_detail_parser.py`**: Recursively walks SE-ED's `physicalProduct.detail` Lexical JSON AST (`_collect_lexical_texts`). Stops on `:`-suffixed tokens or `DISALLOWED_PREFIXES` (`ผู้เขียน`, `สำนักพิมพ์`, `ISBN`, `ขนาด`, `ราคา`, etc.). Extracts `ผู้เขียน` with `_find_multi_text` (comma-joined) and `สำนักพิมพ์` with `_find_single_text`.

---

## 3. Chulabook-Only Catalog Detection (`chulabook_service.py`)

`detect_chulabook_books(conn, timeout=5.0, workers=8) -> Result[list[dict], str]` scans the `books` table for rows with non-empty ISBNs and flags books that resolve **only** on Chulabook:
- Uses `ThreadPoolExecutor(max_workers=workers)` over `_classify(row, cache, timeout)`.
- A row is flagged (`{book_id, isbn, title, author}`) iff:
  1. Normalized ISBN passes `is_valid_isbn`.
  2. Normalized ISBN is **not** in `isbn_cache`.
  3. `_fetch_chulabook(isbn, timeout)` succeeds.
  4. `_fetch_primo(isbn, step)`, `_fetch_seed(isbn, step)`, and `_fetch_openlibrary(isbn, timeout)` all return `None` (`step = min(timeout, 2.0)`).
- Per-row exceptions are logged as warnings and skipped. Returns `Err("books table missing")` only if `books` cannot be queried.
- Exposed in [[wiki/apps/librarian-management-app|Librarian Management App]] via `LibrarianAdminAdapter.detectChulabookBooks()`. For network troubleshooting on school machines, use `scripts/diagnose_chulabook.py` (see [[wiki/architecture/tooling-and-testing|Tooling & Testing]]).

---

## 4. Barcode Label PDF Rendering (`label_service.py` & `label_qt_renderer.py`)

`export_label_sheet_pdf(copies, output_path, cols=3, rows=8)` renders printable A4 sheets (`595.28 × 841.89 pt`, `24.0 pt` margins, `4.0 pt` cell padding; default 24 labels/page) with dashed cut guides, optional book titles, ISO/IEC 15417 Code128-B bars, and human-readable barcode text.

- **Input normalization (`_prepare_barcode_items`)**: Accepts barcode strings, `(copy_id, barcode)` 2-tuples, `(copy_id, barcode, title)` 3-tuples, or `{"barcode", "title"}` dicts.
- **ASCII / Pure-Stdlib Path (`label_service.py`)**:
  - Zero external dependencies (no `python-barcode`, `Pillow`, or `ReportLab`).
  - `_encode_code128_b_bits(text)`: Start-B (`104`), ASCII 32–126 (non-printable mapped to `?`), mod-103 checksum, stop pattern (`106`).
  - `_wrap_ascii_title`: fits 1–4 lines stepping `(7.5, 1)`, `(6.5, 2)`, `(6.0, 3)`, `(5.5, 4)` pt using `_HELVETICA_BOLD_WIDTHS`, truncating overflow with `...` inside a fixed `32.0 pt` top title zone.
  - `_render_label_cell` + `_assemble_pdf_document`: emits vector PDF 1.4 rectangles (`re f`), dashed cut lines (`[3 3] 0 d`), escaped literals (`_escape_pdf_literal`), Helvetica-Bold `/F1`, xref table, and trailer.
- **Unicode / Thai Path (`label_qt_renderer.py`)**:
  - Imports and reuses the shared A4/title sizing constants (`PAGE_WIDTH_PT`, `PAGE_HEIGHT_PT`, `PAGE_MARGIN_PT`, `CELL_PADDING_PT`, `TITLE_ZONE_H_PT`, `TITLE_LINE_GAP_PT`, `TITLE_SIZE_SPECS`) from `label_service.py` (Wave 5).
  - Triggered automatically whenever `_has_non_ascii_title(items)` finds any `ord(ch) > 126` in a title.
  - Delegates to `export_label_sheet_qt_pdf(items, output_path, cols, rows, _encode_code128_b_bits)`.
  - `_ensure_qt_app()` creates an offscreen `QGuiApplication` (`QT_QPA_PLATFORM=offscreen`) when running headless.
  - Uses `QPdfWriter` (72 DPI, A4 portrait) + `QPainter`.
  - `_tokenize_title` (`@lru_cache(maxsize=512)`) segments Thai/mixed text via `pythainlp.tokenize.word_tokenize(title, engine="newmm")` with character-list fallback if PyThaiNLP is unavailable.
  - `_fit_title_lines` / `_wrap_tokens` step `(7.5, 1)`, `(6.5, 2)`, `(6.0, 3)`, `(5.5, 4)` pt and elide the final line with `QFontMetricsF.elidedText(..., Qt.ElideRight, max_w)`.
  - Draws inside the same fixed `32.0 pt` top zone so `_draw_code128_bars` stays uniformly positioned above the `8.5 pt` bold barcode text.
- **Packaging Note**: PyInstaller specs bundle `pythainlp` corpus data (`words_th.txt`) and `pythainlp.tokenize` submodules for Thai wrapping — see [[wiki/architecture/packaging|Packaging & Distribution]].

---

## 5. Known Caveats / Code Drift

- **Chulabook Missing Publisher**: `api.chulabook.com` returns `pbls_code` with no publisher name, so `parse_chulabook_detail` intentionally emits `publisher: ""`.
- **Result API Split**: `isbn_service.py` and `chulabook_service.py` return `Ok`/`Err` (`.is_err()`/`.unwrap()`), whereas `catalog_service.py`, `loan_service.py`, `fine_service.py`, and `reservation_service.py` use `Result.success`/`Result.fail` (`.ok`/`.data`).
- *(Resolved in Wave 4 / Wave 5 / Real-Data Repair: `BookRegistrationView.qml` and `BookActionDialogs.qml` invoke async `fetchIsbnMetadataAsync` with monotonic `_isbn_req_seq` stale-response dropping and `"isbn"` payload checks, autofill-only clearing on ISBN change, title-mismatch guard before `saveExistingBookCopies`, and `_preserveOnReopen` reset semantics in `addBookDialog.onAboutToShow`; `isbn_cache` DDL moved into `data/migrations/0012_isbn_cache.sql` and `_query_cache` returns `published_year`.)*

---

## Related Pages

- [[wiki/services/library-services|Library Services]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/database/schema|Database Schema]]
- [[wiki/architecture/result-type|Result Type]]
- [[wiki/architecture/logging-and-diagnostics|Logging & System Diagnostics]]
- [[wiki/architecture/packaging|Packaging & Distribution]]
- [[wiki/architecture/tooling-and-testing|Tooling & Testing]]
- [[wiki/glossary|Domain Glossary]]
