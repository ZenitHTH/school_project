---
owners:
  - apps/librarian_management_app/
tests:
  - tests/test_ui_librarian.py
  - tests/test_ui_librarian_sidebar_redesign.py
  - tests/test_ui_barcode_generator_fields.py
  - tests/test_ui_isbn_scanning.py
  - tests/test_ui_chulabook_detection.py
  - tests/test_ui_db_transfer.py
  - tests/test_librarian_lan.py
  - tests/test_librarian_lan_settings_ui.py
  - tests/test_book_transfer_adapter.py
  - tests/test_book_without_isbn.py
  - tests/test_barcode_and_disposed.py
  - tests/test_adapter_crash_guards.py
  - tests/test_security_adapters.py
  - tests/test_app_logging_wiring.py
  - tests/test_qml_loads.py
last_synced: 9455b80
---

# Librarian Management App Architecture (`apps/librarian_management_app/`)

Desktop library administration app providing catalog management, ISBN autofill, deterministic barcode generation & A4 PDF label printing, circulation desk (checkout/return), unified student sync, book DB transfer, and the embedded HTTP/UDP LAN server for [[wiki/apps/booth-app|Self-Service Booth]]. *(Fine/billing/payment system removed.)*

---

## 1. Directory Structure
```
apps/librarian_management_app/
├── main.py                              # Entrypoint (SMTE-LibrarianManagement), LanServiceManager lifecycle
├── adapters/
│   ├── librarian_admin_adapter.py       # LibrarianAdminAdapter facade (463L; inherits mixins + SettingsAdapterMixin)
│   ├── adapter_helpers.py               # _json_result, _json_list, sync/transfer serializers, _IsbnWorkerSignals
│   ├── catalog_mixin.py                 # CatalogAdapterMixin (catalog/category/barcode/label PDF slots)
│   ├── circulation_mixin.py             # CirculationAdapterMixin (loan/return/renew/history slots)
│   └── lan_config_mixin.py              # LanConfigAdapterMixin (LAN info/config/live-apply slots)
└── qml/
    ├── Main.qml                         # SidebarNav + StackLayout (0..8) + orchestration helpers
    ├── components/
    │   ├── SidebarNav.qml               # Collapsible/resizable accordion navigation sidebar
    │   ├── SidebarGroup.qml             # Expandable group header + active dot
    │   └── SidebarNavItem.qml           # Icon + label row button (expanded or slim icon rail)
    ├── views/
    │   ├── BookCatalogView.qml          # Stack 0: Catalog search, category filter, ChulaBook check
    │   ├── CirculationAndStatusView.qml # Stack 1: Segmented wrapper for Desk / Loans
    │   ├── CirculationDeskView.qml      # Sub-tab 0: Checkout & Return by barcode
    │   ├── ActiveLoansView.qml          # Sub-tab 1: Active borrowed books
    │   ├── LanServerSettingsView.qml    # Stack 2: Wraps SettingsLanServerCard
    │   ├── StudentSyncView.qml          # Stack 3: Student import/sync (.xlsx/.sqlite) + snapshot export
    │   ├── BookTransferSettingsView.qml # Stack 4: Wraps DatabaseTransferCard
    │   ├── BookRegistrationView.qml     # Stack 6: Add Book / Category CRUD / Inventory (formerly BarcodeGeneratorView.qml)
    │   ├── BookInventoryRightPane.qml   # Right pane embedded in BookRegistrationView (preview, grid, categories)
    │   └── BarcodePrintStudioView.qml   # Stack 7: Printable Barcode PDF Sheet Studio (formerly CategoryManagementView.qml)
    └── dialogs/
        ├── BookActionDialogs.qml        # addBook, addCopies, barcodeConfirm, deleteBook (+ wraps EditBookDialog)
        ├── EditBookDialog.qml           # Metadata editing + copy count steppers/adjustments
        └── CategoryActionDialogs.qml    # renameCategory, reassignCategory, simpleDeleteCategory
```

*(Stack 5 `AuditLogView` and Stack 8 `SettingsView` are mounted directly from [[wiki/apps/common-qml|common_qml]].)*

---

## 2. Startup Sequence (`main.py`)
1. Adds `PROJECT_ROOT` to `sys.path` and calls `setup_app_logging("SMTE-LibrarianManagement")`.
2. Opens `LIBRARY_DB_PATH` (default `get_default_db_path("SMTE-LibrarianManagement", "library.sqlite")`) with `LIBRARY_DB_PIN` (default `"123456"`) and `check_same_thread=is_cli`; runs `apply_migrations(conn, db_path=db_path)`.
3. In CLI mode (`--cli` or no PySide6), runs `_run_cli_mode()` with optional `run_cli_first_launch()`.
4. In GUI mode: calls `setup_linux_runtime_env()`, starts `LanServiceManager(conn, config_path=LIBRARIAN_LAN_CONFIG_PATH or lan_server_config.json, db_lock=threading.Lock()).start_with_env_overrides()`, creates `LibrarianAdminAdapter(conn, lan_server=..., lan_manager=...)`, sets `QQuickStyle.setStyle("Fusion")`, applies icon (`librarianmanagement`) and bundled fonts (`register_startup_fonts()`), registers `"librarianAdmin"` context property, adds `common_qml` import paths, calls `install_qt_logging(engine)`, and loads `Main.qml`. Stops `lan_manager` and closes `conn` in `finally`.

---

## 3. Navigation, Views & Workflows

### 3.1 Book Catalog & Copy Editing (`BookCatalogView.qml`, `EditBookDialog.qml`, Stack 0)
- Single search bar (`catalogSearchInput`) matches title/author/ISBN (FTS5 trigram with `<3`-char LIKE fallback) and dash-insensitive `book_copies.barcode` / normalized `books.isbn`.
- Migration `0010` backs normalized lookups with expression indexes `idx_books_norm_isbn` and `idx_copies_norm_barcode` (plus `idx_books_active_cat_id`).
- Category filter `StyledComboBox` (`catalogCategoryCombo`) passes both args to `librarianAdmin.searchBooks(query, category_id)` (`0` = all categories).
- `detectChulabook()` calls `librarianAdmin.detectChulabookBooks()` to flag catalog books found only in ChulaBook.
- `EditBookDialog.qml` edits metadata and supports atomic copy count adjustments via `librarianAdmin.updateBookAndCopies(...)` (single SQLite transaction):
  - Displays `otherCopies` pill when `other_copies > 0`, syncs `currentTotalCopies`/`copiesInput` from DB truth in `loadCopiesBreakdown`, and enforces strict `>= 1` copy input (`parsedTargetCopies()` / `isInvalidCopyInput()` rejects `"0"`/non-numeric with `"จำนวนเล่มต้องมีอย่างน้อย 1 เล่ม"` and disables Save).
  - Renders distinct Thai status badges and colors via `copyStatusLabel()` (`available` → `"ว่าง"`, `on_loan` → `"ยืม"`, `lost` → `"หาย"`, `damaged` → `"ชำรุด"`, `retired` → `"ยกเลิก"`, `disposed` → `"จำหน่าย"`).
  - Detects empty or hyphen-only legacy ISBN (`"-"`) to auto-check `chkNoIsbnEdit`.
  - When copy counts increase, `submitEditBook` opens `barcodeConfirmDialog` with the newly generated barcodes (`window.lastGeneratedBarcodes`).
- `BookActionDialogs.qml` (`addBookDialog` & `addCopiesDialog`):
  - `addBookDialog` includes `StyledComboBox` (`newBookCategoryCombo`/`newBookCategoryModel`) and `StyledTextInput` (`newBookShelfLocation`), tracks `dialogDuplicateCount` (`checkBookByIsbn` returns `duplicate_count` + `matches`), clears stale duplicate state on `clean.length < 10` or `chkNoIsbnAdd` check, warns & blocks blind merge when `duplicate_count > 1`, routes matching/blank-title duplicates to `addCopies()` + `barcodeConfirmDialog`, and preserves mismatched-title rejection (`"Active book with this ISBN already exists"`).
  - `addCopiesDialog` surfaces `!res.ok` errors via `addCopiesStatusText` instead of failing silently.

### 3.2 Circulation Desk & Active Loans (`CirculationAndStatusView.qml`, Stack 1)
- Consolidates two sub-tabs under a segmented pill bar with live count badges (`subTabFines` / `FinesManagementView.qml` removed):
  - `subTabDesk` (`CirculationDeskView.qml`): `searchStudents`, `checkout`, `returnByBarcode`.
  - `subTabLoans` (`ActiveLoansView.qml`): `getActiveLoans`.
- Checkout blocks non-`active` students and max concurrent loans (see [[wiki/services/library-services|Library Services]]).

### 3.3 Book Registration, Live Preview & Inventory (`BookRegistrationView.qml` + `BookInventoryRightPane.qml`, Stack 6)
- Renamed from `BarcodeGeneratorView.qml` in Wave 5 (all internal `objectName`s preserved):
  - **Left card**: Register new book or add copies to existing book (`previewBarcodes`, `checkBookByIsbn` returning `duplicate_count`/`matches`, async `fetchIsbnMetadataAsync` with `isbnBusyIndicator` and `_isbn_req_seq` / `isbn` stale-response guards, autofill-only clearing on ISBN change, title-mismatch guard before `saveExistingBookCopies`, `addBook`, `addCopies`). Checking `chkNoIsbnGen` clears stale duplicate state (`duplicateBook = null`, `duplicateIsbnCount = 0`). Warns & blocks blind merge when legacy active ISBN `duplicate_count > 1`. No-ISBN matching in `findExistingBookCandidate(isbn, title, author)` requires matching `author` as well as `title` (`cIsbn === ""`). Updates `window.lastGeneratedBarcodes` on save success, and `Main.loadBooksForExistingSelector()` resets `_cachedPreviewBookId`/`_lastPreviewBookId` while preserving the `inventorySearchInput.text` filter. Clears form and returns focus to ISBN field after save for continuous barcode-gun scanning. (`addBookDialog.onAboutToShow` in `BookActionDialogs.qml` resets fields after lookup `✗` errors while using `_preserveOnReopen` on save-failure retries.)
  - **Right pane (`BookInventoryRightPane.qml`)**: Live incoming book & barcode sequence preview (`incomingBookPreviewCard`), searchable stock inventory grid (`inventoryBooksList` with inline add/edit/delete triggers), compact category CRUD strip (`addCategory` + `CategoryActionDialogs`), and `btnGoToPrintPage` jump to Stack 7.

### 3.4 Printable Barcode PDF Studio (`BarcodePrintStudioView.qml`, Stack 7)
- Renamed from `CategoryManagementView.qml` in Wave 5 (all internal `objectName`s preserved):
  - Search books and filter by category (`listCategories`, `getBooksWithBarcodes`).
  - Live metrics: `selectedBooksCountText`, `selectedStickersCountText`, `estimatedPagesText` (24 stickers per A4 sheet, 3×8).
  - Exports selective or full A4 PDF sheets via `exportLabelsPdf(barcodes_json, "")` (`_attach_book_titles` attaches titles from SQLite; excludes `retired`/`disposed` copies) and opens the PDF with `openLocalFile()`. See [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]].

### 3.5 Unified Student Sync & Snapshot Export (`StudentSyncView.qml`, Stack 3)
- Imports `.xlsx`, `snapshot.sqlite`, or `db_transfer` `.sqlite`/`.db` bundles via `previewStudentSync(path, missing_policy)` and `applyStudentSync(path, "merge", missing_policy, "LIBRARIAN")`.
- Supports missing-student policies (`mark_transferred_out` / `keep`), category filter chips, CE→BE display conversion, anomaly warnings, and 10-file rotating backups ([[wiki/services/sync-service|Unified Sync Service]]).
- Exports `snapshot.sqlite` via `exportStudentSnapshot(path)`. `exportStudentDialog` sets **`defaultSuffix: "sqlite"`** (`b260b0c`), backed by `_validate_output_path()` auto-appending `.sqlite` if omitted.

### 3.6 Book Database Transfer (`BookTransferSettingsView.qml`, Stack 4)
- Wraps `DatabaseTransferCard.qml` (`common_qml`, with `defaultSuffix` handling from `b260b0c`).
- Wired in `Main.qml` to `exportBooksDatabase(path, fmt, includeCirculation)`, `previewBooksImport(path, mode)`, and `applyBooksImport(path, mode, "Librarian")`, then calls `refreshAfterBookTransfer()`.

### 3.7 Books without ISBN (No-ISBN Checkbox)
- `books.isbn` is nullable (`0002`); empty ISBN stores as `NULL`, never `-`.
- `newBookIsbn`, `editBookIsbnInput`, and `genBookIsbn` each have a `ไม่มี ISBN (No ISBN)` checkbox (`chkNoIsbnAdd` / `chkNoIsbnEdit` / `chkNoIsbnGen`) that disables the field, displays `-`, skips `✗ ลืมเปลี่ยนภาษา` validation, and submits `""` (`NULL` in SQLite).
- Opening `EditBookDialog` on a `NULL`-ISBN book auto-checks the box.

### 3.8 Collapsible Sidebar & Settings (`SidebarNav.qml`, `LanServerSettingsView.qml`, `SettingsView.qml`)
- `SidebarNav.qml`: default expanded width `236px` (drag-resizable `196px–380px`, double-click reset) or slim icon rail via `btnToggleSidebar`.
  - **`groupBookMgmt`**: ค้นหาหนังสือ (`0`), เพิ่มหนังสือ / หมวดหมู่ (`6`), บาร์โค้ดหนังสือ (`7`), ยืม-คืน และสถานะ (`1`).
  - **`groupSettings`**: ตั้งค่าฟอนต์และขนาด (`8`), ตั้งค่าเซิร์ฟเวอร์ LAN (`2`), ส่งออก / นำเข้าฐานข้อมูล (`4`), ส่งออก / นำเข้า / ซิงค์นักเรียน (`3`), ประวัติกิจกรรม (`5`).
- `LanServerSettingsView.qml` (Stack 2) wraps `SettingsLanServerCard.qml` calling `getLanConfig()` and `saveAndApplyLanConfig()`. See [[wiki/architecture/lan-protocol|LAN Protocol]].
- `SettingsView.qml` (Stack 8) disables `showLanServerCard` and `showBookTransferCard` because both have dedicated sidebar pages.
- `AuditLogView.qml` (Stack 5) shows Activity Log (`getActivityLogs`) and System/Crash Logs (`SystemLogPanel`).

### 3.9 Adapter, Crash Guards & Logging (`LibrarianAdminAdapter`)
- Facade in `librarian_admin_adapter.py` (463L) inheriting `SettingsAdapterMixin` (`log_app_name = "SMTE-LibrarianManagement"`), `CatalogAdapterMixin` (`catalog_mixin.py`), `CirculationAdapterMixin` (`circulation_mixin.py`), and `LanConfigAdapterMixin` (`lan_config_mixin.py`), backed by `adapter_helpers.py`. Preserves **100% `@Slot`/`@Signal` parity**, all wrapped with `@safe_slot_*` (verified by `tests/test_adapter_crash_guards.py`). No `@Property` declarations.
- **Signals**: `isbnLookupStarted()`, `isbnLookupCompleted(str)`, `chulabookCheckStarted()`, `chulabookCheckCompleted(str)`.
- **Path guards & QML serialization**: Reuses `core.shared.path_validation` (`active_db_realpath`, `validate_input_path`, `validate_output_path` with explicit Thai `.xls` rejection); `_json_result`/`_json_list` enforce `_sanitize_for_qml` (`core.shared.qt_compat`). `openLocalFile` restricts opening to validated `.pdf` files via `QDesktopServices.openUrl(QUrl.fromLocalFile(...))`.
- **Logging**: `smte.librarian` (app/adapter), `smte.lan` (LAN server/manager), `smte.qt` (Qt/QML warnings), `smte.crash` (unhandled exceptions & `faulthandler`).

---

## Known Caveats / Code Drift
- **`ReservationService` has zero adapter/QML slots**: Instantiated in `LibrarianAdminAdapter.__init__` and injected into `LoanService`, but no reservation UI or slots exist.
- **Unused QML slots** (tests/CLI/API only): `getBook`, `markCopy`, `getCopyByBarcode`, `returnBook`, `renewLoan`, `getStudentBorrowHistory`, `getCopyBorrowHistory`, `previewSync`, `getLanServerInfo`.
- **Unused helpers in `main.py`**: `_start_lan_services` and `_stop_lan_services` are unused (superseded by `_create_lan_manager`). `_parse_port` is still retained because `tests/test_librarian_lan.py` and `core/network/lan_manager.py` reference it.
- **Signals without QML handlers**: `isbnLookupStarted`, `chulabookCheckStarted`, and `chulabookCheckCompleted` have zero QML handlers (`onIsbnLookupCompleted` is wired in `BookRegistrationView.qml` and `BookActionDialogs.qml`).

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/apps/common-qml|Common QML Library]]
- [[wiki/apps/student-management-app|Student Management App]]
- [[wiki/apps/booth-app|Self-Service Booth App]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
- [[wiki/services/sync-service|Unified Sync Service]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/database/schema|Database Schema]]
- [[wiki/glossary|Domain Glossary]]
