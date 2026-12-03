# Librarian Management App Architecture (`apps/librarian_management_app/`)

## 1. Directory Structure
```
apps/librarian_management_app/
├── main.py
├── adapters/
│   └── librarian_admin_adapter.py
└── qml/
    ├── Main.qml
    ├── components/
    │   ├── SidebarNav.qml            # Collapsible/resizable accordion navigation sidebar
    │   ├── SidebarGroup.qml          # Expandable dropdown group header + active dot
    │   └── SidebarNavItem.qml        # Icon + label row button (expands or slim icon rail)
    ├── views/
    │   ├── BookCatalogView.qml       # Stack 0: Searching Book (Catalog & Copy Status)
    │   ├── CirculationAndStatusView.qml # Stack 1: Wrapped Checkout/Return + Active Loans + Fines
    │   ├── CirculationDeskView.qml   # Sub-tab 0: Checkouts & Returns
    │   ├── ActiveLoansView.qml       # Sub-tab 1: Currently Loaned Out Books
    │   ├── FinesManagementView.qml   # Sub-tab 2: Unpaid / Paid Fines Ledger
    │   ├── LanServerSettingsView.qml # Stack 2: LAN Server Settings Page
    │   ├── StudentSyncView.qml       # Stack 3: Export / Import / Sync Student Snapshot & XLSX
    │   ├── BookTransferSettingsView.qml # Stack 4: Book Database Export & Import Page
    │   ├── BarcodeGeneratorView.qml  # Stack 6: Book Registration & Grouping Management
    │   └── CategoryManagementView.qml# Stack 7: Dedicated Barcode Printout Generator
    └── dialogs/
        ├── BookActionDialogs.qml     # addBook, addCopies, barcodeConfirm, deleteBook
        ├── EditBookDialog.qml        # Dedicated modern edit dialog with copy count corrections
        └── CategoryActionDialogs.qml # renameCategory, reassignCategory, simpleDeleteCategory
```

---

## 2. Key Modules & Workflows

### 2.1 Book Catalog & Copies (`BookCatalogView.qml` & `EditBookDialog.qml`)
- Books are classified under categories. Each book can have multiple copies (`SMTE-00001-01`, `SMTE-00001-02`).
- **Catalog Search (Tab 0)**: The single search field (`catalogSearchInput`) matches title/author/ISBN (FTS5 trigram, LIKE fallback <3 chars) **and** barcode stickers — the query is also compared against normalized `book_copies.barcode` (lowercase, dash-insensitive, via `EXISTS` subquery in `book_repo.search_books`; full scan, `# shortcut` — upgrade to trigram index at ~10k+ copies). Dash-less ISBN input (raw scanned/pasted digits) matches via normalized substring against `books.isbn` (same `search_books` path, so the add-book page's right-pane inventory search bar (`inventorySearchInput`) supports it too). The category `StyledComboBox` (`catalogCategoryCombo`, first option `-- ทุกหมวดหมู่ --`) filters results via `LibrarianAdminAdapter.searchBooks(query, category_id)` (Qt slot `@Slot(str, int)`; `0` = all categories). All QML call sites pass both args (strict Qt arity).
- **Book Metadata & Copy Correction Studio (`EditBookDialog.qml`)**:
  - Modal card supporting simultaneous metadata updates (Title, Author, ISBN, Category, Shelf) and copy adjustments.
  - **Copy Count Corrections ("เมื่อกรอกผิด")**:
    - Supports adjusting total copies upward (automatically generating subsequent barcodes) or downward (safely removing unloaned available copies).
    - Blocks reductions below current on-loan copy count with visual error prevention.
    - Interactive steppers (`[-]`, `[+]`, `+1`, `+5`, `-1`) and real-time barcode tray preview with deletion strikethrough badges.
- Deleting a book checks if copies have active loans; if so, deletion is blocked.

### 2.2 Circulation Desk (`CirculationDeskView.qml`)
- Streamlines librarian checkout and returns.
- Prevents checkout if:
  1. Student status is not `'active'` (e.g., `'transferred_out'`).
  2. Student has unpaid overdue fines exceeding policy threshold.
  3. Student has reached max concurrent book limit.

### 2.3 Book Registration, Live Preview & Inventory Grid (`BarcodeGeneratorView.qml` & `BookInventoryRightPane.qml`, Tab 6)
- 2-column split screen:
  - **Left Card (Book Registration)**: Register new book or add copies to an existing book. Immediately commits deterministic `SMTE-xxxxx-xx` barcodes to `book_copies` in SQLite upon save. Auto-selects existing books upon switching to mode 1 and supports topping up copies to a target count.
  - **Duplicate ISBN Detection (`checkBookByIsbn`)**: Scans/inputs trigger duplicate checks against active catalog. If a matching book exists, alerts librarian with existing copy count and routes save operation to append copies to the existing title rather than failing database unique constraints.
  - **Form Auto-Clear & Continuous Scanning**: Clearing of input fields upon successful save (`clearRegistrationForm`), immediately returning focus to the ISBN input field for rapid barcode gun scanning.
  - **Right Card (Live Incoming Preview & Inventory Grid Table)**:
    - **Top Bordered Table Box**: Displays real-time live preview of the book currently being entered/modified (`incomingBookPreviewCard`), including Title, Author, ISBN, Category, Shelf Location, Copy Count, and deterministic barcode sequence preview (`SMTE-xxxxx-01` ...).
    - **Middle Bordered Table Box**: Structured inventory table (`inventoryBooksList` / `inventoryBooksModel`) showing all books currently in library stock with search filter, copy count badges, and inline actions (`+ เพิ่มเล่ม`, `✏️ แก้ไข`, `🗑️ ลบ`).
    - **Bottom Compact Category Strip**: Quick addition, editing, and deletion of classification categories.
    - **Direct Navigation Button**: `btnGoToPrintPage` to jump directly to the Dedicated Barcode Print Studio (Tab 7).

### 2.4 Dedicated Barcode Print Studio (`CategoryManagementView.qml`, Tab 7)
- Staff can search books and filter by category (`barcodeCategoryFilterCombo`).
- Live Print Queue Metrics display:
  - Selected books count (`selectedBooksCountText`)
  - Total barcode stickers count (`selectedStickersCountText`)
  - Estimated A4 sticker sheets (`estimatedPagesText`, 24 stickers/sheet at 3 columns x 8 rows).
- Clickable bordered table rows with checkboxes for selective printing (`exportSelectedBooksPdf`) or full printout (`exportAllBooksPdf` / `btnExportPdfSheet`).
- Includes direct per-row `+ เล่ม` action button to top up physical copies without leaving the page.
- Automatically excludes retired and disposed copies (`status NOT IN ('retired', 'disposed')`).
- Exported A4 PDF sheets automatically render each book's title above its barcode (resolved by `LibrarianAdminAdapter._attach_book_titles`, 1–4 line Thai `newmm` / ASCII word-wrapping, fixed barcode size).

### 2.5 Unified Student Sync (`StudentSyncView.qml` & `LibrarianAdminAdapter`)
- **Supported Sources**: Accepts school Excel rosters (`.xlsx`), `snapshot.sqlite`, and `db_transfer` SQLite bundles (`.sqlite` / `.db`) via `FileDialog` (`syncFileDialog`) or `snapshotPathInput`. Legacy `.xls` files, symlinks, and the active application database path are rejected.
- **Missing-Student Policy (`missingPolicyCombo`)**: Lets the librarian choose between `"mark_transferred_out"` (`ย้ายออกอัตโนมัติ (แนะนำ)`) and `"keep"` (`คงสถานะเดิม`). Changing `snapshotPathInput.text` or `missingPolicyCombo` immediately calls `clearPreview()` and disables `applySyncBtn` until a fresh preview succeeds.
- **Diff Preview & Filter Chips**: `previewStudentSync(file_path, missing_policy)` populates `allDiffItems` and filter buttons (`filterAllBtn`, `filterStatusBtn`, `filterUpdatedBtn`, `filterNewBtn`, `filterMissingBtn`) with category counts (`countAll`, `countStatus`, `countUpdated`, `countNew`, `countMissing`), renders CE `detected_year` as Buddhist Era in `diffSummaryText`, and displays source anomaly warnings (`⚠️ คำเตือนไฟล์ต้นฉบับ`) or replace-blocker messages in `ActionFeedbackBanner` (`syncStatusBanner`).
- **Apply & 10-File Rotating Backup**: `applyStudentSync(file_path, mode, missing_policy, actor)` creates a rotating SQLite backup (`max_backups=10`) via `core.student.services.student_sync_service`, applies updates atomically, marks `first_launch_done`, and reports the resulting `backup_path` and warnings in `syncStatusBanner`.
- **Backward Compatibility**: `LibrarianAdminAdapter` retains `previewSync(snapshot_path)` and `applySync(snapshot_path)` for `.sqlite`/`.db` snapshots (`mode="merge"`, `missing_policy="keep"`).
- **Responsive QML Layout**: Uses dynamic `implicitHeight` on control containers and `diffDetailsList` delegates, `Typography.applyToItem(this)` plus `uiScale` scaling on delegates, and explicit left-aligned vertically centered text.

### 2.6 System Settings & Collapsible Accordion Sidebar (`Main.qml`, `SidebarNav.qml`, `SettingsView.qml`)
- **Collapsible & Resizable Dropdown Sidebar (`components/SidebarNav.qml`)**:
  - Compact default expanded width (`236px`, drag-resizable `196px`–`380px` via `sidebarResizeHandle` on the right edge, double-click to reset) and toggles to a slim icon-only rail (`collapsedRailWidth`, ~`60px`, hover tooltips) via `btnToggleSidebar` (`«`/`»`).
  - Organizes navigation into two expandable dropdown groups (`SidebarGroup.qml`):
    1. **จัดการหนังสือ (`groupBookMgmt`)**: ค้นหาหนังสือ (`navBtnCatalog`, stack `0`), เพิ่มหนังสือ/หมวดหมู่ (`navBtnGenerator`, stack `6`), บาร์โค้ดหนังสือ (`navBtnCategories`, stack `7`), และ ยืม-คืน และสถานะ (`navBtnCirculation`, stack `1`).
    2. **ตั้งค่าระบบ (`groupSettings`)**: ตั้งค่าฟอนต์และขนาด (`navBtnSettings`, stack `8`), ตั้งค่าเซิร์ฟเวอร์ LAN (`navBtnLanSettings`, stack `2`), ส่งออก / นำเข้าฐานข้อมูล (`navBtnDbTransfer`, stack `4`), ส่งออก / นำเข้า / ซิงค์นักเรียน (`navBtnStudentSync`, stack `3`), และ ประวัติกิจกรรม (`navBtnLogs`, stack `5`).
  - Wrapped Circulation Page (`CirculationAndStatusView.qml`, stack `1`) consolidates Checkouts/Returns (`subTabDesk`), Active Loans (`subTabLoans`), and Fines (`subTabFines`) via a segmented pill bar on one page with count badges.
- **Focused Setting Pages**:
  - Stack `8` (`SettingsView.qml`): Font family, font size (`10–24px`), UI scale (`50%–150%`), and Diagnostics card (`settingsDiagnosticsCard` -> `btnSettingsOpenLogFolder`).
  - Stack `2` (`LanServerSettingsView.qml`): Wraps `SettingsLanServerCard.qml` (`lanServerCard`).
  - Stack `4` (`BookTransferSettingsView.qml`): Wraps `DatabaseTransferCard.qml` (`bookTransferCard`).
  - Stack `3` (`StudentSyncView.qml`): Adds `btnExportStudentSnapshot` wired to `LibrarianAdminAdapter.exportStudentSnapshot` (`data/sync/export.py`) alongside Excel/Snapshot preview & sync.
  - Stack `5` (`AuditLogView.qml`): Tabbed Activity Audit (`tabAuditLogs`) and System/Crash Logs (`tabSystemLogs` -> `SystemLogPanel.qml`).

### 2.8 LAN Server Status & Live Configuration (`SettingsLanServerCard.qml` & `LanServiceManager`)
- **Persistence (`core/network/lan_server_config.py`)**: Stores `{enabled, port, discovery_port, token}` in `SMTE-LibrarianManagement/lan_server_config.json` (overridable via `LIBRARIAN_LAN_CONFIG_PATH`), falling back to defaults (`enabled=True`, `port=8765`, `discovery_port=8766`, `token="123456"`) on missing or corrupt JSON and normalizing out-of-range/bool ports or empty tokens.
- **Lifecycle Manager (`core/network/lan_manager.py`, `LanServiceManager`)**: Starts/stops `BoothLanServer` and `LanDiscoveryResponder`, applies `LIBRARIAN_LAN_DISABLED=1`, `LIBRARIAN_LAN_PORT`, `LIBRARIAN_DISCOVERY_PORT`, and `BOOTH_SERVER_TOKEN` overrides at startup, catches `OSError` cleanly without leaving partial servers, and validates live GUI updates (`1..65535`, `port != discovery_port`, non-empty `token`) before restarting services.
- **Adapter Slots (`LibrarianAdminAdapter`)**:
  - `getLanServerInfo()`: Preserves the strict 4-key contract `{"running", "ip", "port", "token"}`.
  - `getLanConfig()`: Returns `{ok, running, enabled, ip, port, discovery_port, token, error}`.
  - `saveAndApplyLanConfig(enabled, port, discovery_port, token)`: Validates, persists to `lan_server_config.json`, and live-restarts the LAN server & discovery responder without restarting the app.
- **UI (`apps/common_qml/SettingsLanServerCard.qml`)**: Enabled via `SettingsView { showLanServerCard: true }` in `Main.qml` (Student Management keeps `showLanServerCard: false`). Displays live status badge, LAN IP, Endpoint URL, and inline editing/save/reset controls.

### 2.7 Books without ISBN (No-ISBN checkbox)
- A book may exist without an ISBN: `books.isbn` is nullable (migration `0002`) and an empty ISBN stores as `NULL` — never a sentinel like `-` (repo write paths store the ISBN exactly as submitted, with no normalization on write).
- All three ISBN inputs — add-book dialog `newBookIsbn`, edit dialog `editBookIsbnInput`, barcode generator `genBookIsbn` — carry a `ไม่มี ISBN (No ISBN)` checkbox (`chkNoIsbnAdd` / `chkNoIsbnEdit` / `chkNoIsbnGen`).
- Checked → the ISBN field disables (`enabled: !chk.checked`) and shows `-`; unchecked → editable and the `-` is cleared (only when the field text is exactly `-`).
- Every submit path sends `''` when the box is checked (`chk.checked ? "" : field.text`), so `books.isbn` becomes `NULL`; the database never stores the hyphen.
- Opening the edit dialog on a `NULL`-ISBN book auto-checks the box and shows `-` (`openEditBookDialog` in `BookActionDialogs.qml`).
- Catalog lists already render `model.isbn || '-'` for missing ISBNs (`BookCatalogView.qml:136`); ISBN auto-fetch and duplicate checks run only for non-empty ISBNs; lending keys off the copy barcode (`SMTE-{book_id:05d}-{seq:02d}`), never the ISBN.
- Contract pinned in `tests/test_book_without_isbn.py`; checkbox lock behavior in `tests/test_ui_barcode_generator_fields.py::test_no_isbn_checkbox_locks_field`.
- While the No-ISBN box is checked, the ISBN fields' `onTextChanged` handlers skip the `✗ ลืมเปลี่ยนภาษา` (forgot to switch language) detection and clear any active warning, so the sentinel `-` never trips it (add dialog + generator).
- Labels on plain `CheckBox` controls were rendered at height 0 (invisible): `Typography.js` pinned `implicitHeight` baselines captured before layout settled (the startup `applyToTree` pass). `recordBaseHeight` now skips controls under 24px (the app's smallest stable control height) so template-sized controls (plain CheckBox, Slider) keep their live height bindings. Regression: `tests/test_ui_librarian.py::test_checkbox_labels_survive_startup_typography`.

### 2.9 Crash, Qt/QML & System Diagnostics Logging
- **Startup Bootstrap (`apps/librarian_management_app/main.py`)**: Calls `setup_app_logging("SMTE-LibrarianManagement")` (`core/shared/app_logging.py`) to configure rotating `app.log` (`1 MB`, `3` backups) and attach `core/shared/crash_hooks.py` (`faulthandler` -> `crash.log`, `sys.excepthook` & `threading.excepthook` -> `smte.crash`, with `sys.stderr is None` frozen-mode guard), then calls `install_qt_logging(engine)` before `engine.load(...)` to route `qInstallMessageHandler` and `QQmlEngine.warnings` to `smte.qt`.
- **Exception & LAN Logging**:
  - `main.py` and `LibrarianAdminAdapter` log fatal startup errors and adapter failures under `smte.librarian`.
  - `core/network/lan_manager.py` and `core/network/lan_server.py` log under `smte.lan`, including unhandled HTTP `do_GET` / `do_POST` exceptions (returning HTTP `500` JSON `{"ok": false, "error": "Internal server error"}` with full traceback), malformed payloads, unauthorized requests, and server start/stop failures.
- **Diagnostic Slots & In-App Viewer**: `LibrarianAdminAdapter` inherits `SettingsAdapterMixin` (`log_app_name = "SMTE-LibrarianManagement"`) exposing `getLogInfo()`, `getSystemLogs(maxLines=200, errorsOnly=False)`, and `openLogFolder()` (`core/shared/log_diagnostics.py`), powering `AuditLogView.qml` (`tabSystemLogs` / `SystemLogPanel`) and `SettingsView.qml` (`settingsDiagnosticsCard`).
- **Qt `@Slot` Crash Guards (`core/shared/result_guards.py`)**: All **50** `@Slot` methods on `LibrarianAdminAdapter` (`logger_name="smte.librarian"`) and **7** inherited `@Slot` methods on `SettingsAdapterMixin` (`logger_name="smte.adapter"`) are wrapped directly beneath `@Slot(...)` with `@safe_slot_result`, `@safe_slot_list`, `@safe_slot_dict`, `@safe_slot_bool`, or `@safe_slot_void` so QML never receives silent crash `undefined` or unhandled C++/Qt exceptions (verified by `inspect_qt_slot_safety(LibrarianAdminAdapter)` in `tests/test_adapter_crash_guards.py`).

