---
owners:
  - wiki/logs/archive-2026.md
last_synced: b260b0c
---

> Archived 2026 revision log entries rotated from [[wiki/log|Wiki Revision Log]].

# Wiki Revision Log

All architectural updates, refactorings, and knowledge ingestions are tracked here.

## [2026-10-01] init | Wiki created
- Scaffolding of LLM Wiki for School Project.
- Cataloged modular QML components (`apps/common_qml`).
- Documented Rust-style `Result[T, E]` type and warning propagation in core importers/adapters.
- Documented SQLite schema, FTS5 trigram search, and air-gapped snapshot sync.

## [2026-10-01] fix | QML Dialog Centering & Modal Bounds
- Fixed dialog centering in `apps/librarian_management_app/qml/dialogs/` (`BookActionDialogs.qml`, `CategoryActionDialogs.qml`) and `StudentActionDialogs.qml` by adding `anchors.fill: parent` to root items.
- Added `modal: true`, `closePolicy: Popup.CloseOnEscape`, and responsive width constraints across all modal dialogs.
- Verified 0 undefined-to-bool warnings across all apps.

## [2026-10-02] feat | Multi-Platform Setup Installers (.deb, .rpm, setup.exe, .dmg)
- Added Debian package generator (`packaging/installers/deb/build_deb.sh`) using native `dpkg-deb` with dynamic arch detection and desktop entry.
- Added RPM package generator (`packaging/installers/rpm/build_rpm.sh`) using `rpmbuild` with containerized build.
- Added Inno Setup Windows template (`packaging/installers/windows/installer.iss`) for `setup.exe` generation with Start Menu & Desktop shortcuts.
- Added macOS Apple disk image builder (`packaging/installers/macos/create_dmg.sh`) using native `hdiutil` UDZO compression.
- Verified `.deb` and `.rpm` build, install, launch, and uninstall across Ubuntu 22.04, Ubuntu 24.04, Ubuntu Devel (26.04), and Fedora 44 in Podman containers.
- Updated `.github/workflows/build.yml` to package and publish installers alongside portable distributions.

## [2026-10-02] audit | Wiki Health Audit & Gap Resolution
- Ran full link verification audit across `wiki/index.md`.
- Authored missing documentation pages:
  - `wiki/database/encryption-and-security.md`: PBKDF2 PIN hashing, 16-byte salt, lockout threshold, and SQLCipher fallback.
  - `wiki/services/student-service.md`: StudentService, EnrollmentService, search parser, and legal status state transitions.
  - `wiki/services/library-services.md`: CatalogService, LoanService, FineService, ReservationService, LibraryPolicy rules, and ReportLab A4 barcode generator.
- 100% of wiki index link targets are now valid and reachable.

## [2026-10-02] fix | Linux Software Rendering Fallback for Legacy Intel iGPUs
- Updated `apps/common_linux_env.py` to auto-configure `LIBGL_ALWAYS_SOFTWARE="1"`, `QT_QUICK_BACKEND="software"`, and `QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)`.
- Guarantees immediate launch on Linux machines with legacy Intel iGPUs lacking modern OpenGL/GLX drivers without manual terminal exports.
- Verified test suite passes 185/185 tests in `tests/test_linux_env.py`.

## [2026-10-02] fix | RPM Packaging Script Path Resolution
- Resolved `rpmbuild` failure in Fedora container where `%install` could not resolve relative `dist/LibrarianManagement`.
- Updated `packaging/installers/rpm/build_rpm.sh` to resolve and inject absolute binary path (`ABS_DIST_BIN_PATH`).
- Added unit test in `tests/test_spec_exclusions.py`.

## [2026-10-02] fix | Windows Inno Setup Installer Path Resolution
- Fixed Inno Setup build failure in `.github/workflows/build.yml` where relative `dist/StudentManagement.exe` was evaluated relative to `packaging/installers/windows/`.
## [2026-11-04] fix | UI Invariants & Typography Double-Scaling Resolution (Audit Remediation)
- **Typography Double-Scaling Elimination**:
  - `apps/common_qml/Typography.js`: Added baseline normalization (`extractBaselineSize` & `recordBaseHeight`) to divide active scale factor (`obj.font.pixelSize / currentFactor`) upon recording defaults for lazily created QML delegate items. Prevents double-multiplication (1.5 * 1.5 = 2.25x) and ensures exact restoration on 100% reset.
- **Rule 6 Responsive QML Heights & Delegate Lifecycle**:
  - `StudentSearchView.qml`: Converted hardcoded table header and delegate heights to dynamic `implicitHeight` with `height: implicitHeight`, bound font sizes to `window.fontScale`, added `Component.onCompleted: Typography.applyToItem(this)`.
  - `ActiveLoansView.qml`: Replaced hardcoded height with dynamic `implicitHeight: Math.max(54, Math.round(rowContent.implicitHeight + 16))`, added text elision and delegate lifecycle hook.
  - `FinesManagementView.qml`: Replaced hardcoded height with dynamic `implicitHeight: Math.max(54, Math.round(rowContent.implicitHeight + 16))`, added Typography lifecycle hook.
  - `AuditLogView.qml`: Converted delegate to dynamic `implicitHeight: Math.max(48, Math.round(rowContent.implicitHeight + 14))`, added Typography hook.
  - `BookActionDialogs.qml`: Converted barcode confirmation delegate to dynamic `implicitHeight: Math.max(30, Math.round(row.implicitHeight + 8))`.
  - `ExcelImportView.qml`: Converted diff items delegate to dynamic `implicitHeight: Math.max(36, Math.round(diffRowContent.implicitHeight + 10))`.
  - `BookInventoryRightPane.qml`: Set category item minimum touch targets to ≥ 24x24 px, made `incomingBookPreviewCard` dynamic height (`Math.max(185, previewCol.implicitHeight + 24)`), and updated `inventorySummaryBadge` to dynamic implicitHeight.
- **Accessibility & Contrast**:
  - `EditBookDialog.qml`: Updated strikethrough/delete tag text color on `#fee2e2` background from `#ef4444` to `#991b1b` (WCAG AA > 6:1 contrast ratio) and removed fixed button height.
- **Layout Overflow Resiliency**:
  - `CirculationDeskView.qml`: Added `wrapMode: Text.Wrap` and `Layout.fillWidth: true` to `deskStatusText`.
  - `CategoryManagementView.qml`: Replaced fixed heights on metric cards, toolbar, and PDF banner with dynamic `implicitHeight` bound to content; widened filter combo for high font scales.
  - `StudentManagement Main.qml`: Bound sidebar width reactively to `(settingsView ? (settingsView.currentFontSize / 14.0) * settingsView.currentUiScale : 1.0)`.
  - `SettingsView.qml`: Converted status preview badge to dynamic `implicitHeight: Math.max(28, Math.round(badgeTxt.implicitHeight + 8))`.
- **Testing**: Added `tests/test_ui_responsive_delegates.py`. 100% test pass rate (291/291 passed).

## [2026-11-04] fix | Reactive Table & Delegate Typography Scaling (Lazy Delegate Lifecycle Fix)
- Resolved issue where inventory and printable books tables remained at default tiny sizes (10-12px font, 44-48px rows) when fonts were scaled to 18-24px:
  - Root Cause: Qt Quick `ListView` instantiates delegate instances lazily/asynchronously upon model population (`model.append(...)`), which bypassed initial tree traversal.
  - `apps/librarian_management_app/qml/Main.qml` & `apps/student_management_app/qml/Main.qml`:
    - Exposed reactive typography properties on root window: `fontScale`, `appFontFamily`, `appFontSize`.
  - `apps/common_qml/Typography.js`:
    - Added module-level `currentConfig` caching and exported `applyToItem(item)` and `scale(basePx)` functions for live delegate lifecycle attachment.
  - `BookInventoryRightPane.qml`:
    - Re-anchored table header to dynamic line-height: `implicitHeight: Math.max(28, Math.round(invHeaderRow.implicitHeight + 8))` and bound header text sizes to `window.fontScale`.
    - Added `Component.onCompleted: Typography.applyToItem(this)` and dynamic `implicitHeight: Math.max(48, Math.round(invRowContent.implicitHeight + 14))` to row delegate.
    - Added `onCountChanged` synchronization hook to `inventoryBooksList`.
  - `CategoryManagementView.qml`:
    - Re-anchored table header to dynamic line-height: `implicitHeight: Math.max(32, Math.round(catHeaderRow.implicitHeight + 8))` and bound header texts to `window.fontScale`.
    - Added `Component.onCompleted: Typography.applyToItem(this)` and dynamic `implicitHeight: Math.max(50, Math.round(barcodesRow.implicitHeight + 14))` to row delegate.
    - Added `onCountChanged` synchronization hook to `genBarcodesList`.
  - `BookCatalogView.qml`:
    - Converted row delegate to dynamic `implicitHeight: Math.max(64, Math.round(catalogRowLayout.implicitHeight + 20))` with `Component.onCompleted: Typography.applyToItem(this)` and `window.fontScale` bindings.
    - Added `onCountChanged` synchronization hook to `catalogList`.
  - `tests/test_ui_overlap_and_layout.py`:
    - Added automated unit tests `test_inventory_books_list_delegate_scales_with_font_size` and `test_category_management_delegate_scales_with_font_size`.
- All 287 tests passing across the workspace.

## [2026-11-04] fix | Typography Scaling Layout Bounds & Text Elision Across Navigation and Tables
- Resolved text and button/pill overflow and collisions under dynamic typography scaling (18-24px, 125%-150% UI scale):
  - `apps/librarian_management_app/qml/Main.qml`:
    - Responsive sidebar width: `Layout.preferredWidth: Math.max(260, Math.min(340, Math.round(260 * Math.max(1.0, (settingsView ? (settingsView.currentFontSize / 14.0) * settingsView.currentUiScale : 1.0)))))`.
    - `NavBtn`: Added `rightPadding: 12`, `elide: Text.ElideRight`, and `clip: true` to prevent labels spilling out of button pill borders.
  - `apps/student_management_app/qml/Main.qml`:
    - Responsive sidebar width: `Layout.preferredWidth: Math.max(260, Math.min(340, Math.round(260 * Math.max(1.0, (baseFontSize / 14.0) * (settingsView ? settingsView.currentUiScale : 1.0)))))`.
    - Navigation Repeater delegate: Added `elide: Text.ElideRight`, `clip: true`, and `Layout.fillWidth: true`.
  - `apps/librarian_management_app/qml/views/BookInventoryRightPane.qml`:
    - Re-anchored header row with `Layout.fillWidth: true`, `elide: Text.ElideRight` on title, and `Layout.alignment: Qt.AlignRight` on `btnGoToPrintPage` to keep the button inside card boundaries.
    - Staged book copy count badge: dynamic `implicitHeight: Math.max(22, Math.round(incomingCopyCountText.implicitHeight + 4))` and `implicitWidth: Math.round(incomingCopyCountText.implicitWidth + 12)` with `Layout.preferred*` bindings.
    - Category tag delegate: dynamic `implicitHeight: Math.max(28, Math.round(catRow.implicitHeight + 6))` and `implicitWidth: Math.round(catRow.implicitWidth + 12)`.
  - `apps/librarian_management_app/qml/views/CategoryManagementView.qml`:
    - Category & copy count pills: dynamic `implicitHeight: Math.max(24, Math.round(pillText.implicitHeight + 6))` with explicit parent width bounds (`width: parent.width - 8`), `horizontalAlignment: Text.AlignHCenter`, and `elide: Text.ElideRight`.
    - `+ เล่ม` button: dynamic `implicitHeight: Math.max(28, Math.round(font.pixelSize + 14))` replacing hardcoded 26px height.
  - `tests/test_ui_overlap_and_layout.py`:
    - Expanded test suite to 8 tests covering sidebar width expansion, text elision, right-pane print button card bounding, category/copy count pill heights, and student sidebar bounds.
- All 285 tests passing across the workspace.

## [2026-11-04] fix | Sidebar NavBtn Height Bounding & Active Border Pill Clipping
- Fixed layout collapse in `apps/librarian_management_app/qml/Main.qml` where sidebar `NavBtn` components were rendered with an 8px tall active border pill clipping through button text:
  - Re-anchored `component NavBtn` with `implicitHeight: Math.max(38, Math.round(navText.implicitHeight + 18))` and `Layout.preferredHeight: implicitHeight`, ensuring Qt Quick `ColumnLayout` properly allocates vertical bounds (>= 38px) rather than collapsing to default 8px padding.
  - Linked `background: Rectangle` to `implicitHeight: navBtnRoot.implicitHeight` to bound the rounded pill border around the entire label.
  - Adjusted sidebar `ColumnLayout` spacing from 12 to 8 to maintain balanced vertical rhythm.
  - Added automated layout regression test `test_librarian_sidebar_nav_btn_height_and_bounds` to `tests/test_ui_overlap_and_layout.py` (5/5 passing).
- All 282 tests passing across the workspace.

## [2026-11-04] fix | High-Scale Typography Layout Resiliency & Text-Button Overlap Prevention
- Resolved text and button/textbox collision issues occurring at higher font sizes (18-24px) or UI scaling factors (125%-150%):
  - `BookInventoryRightPane.qml`: Re-architected inventory header area into a 2-row layout separating the title/badge row from the search textbox and refresh button row, guaranteeing zero horizontal collisions regardless of title text length.
  - `CirculationDeskView.qml`: Moved `checkoutStudentName` to its own dedicated row below `studentLookupInput` and `btnLookupStudent`, and replaced fixed 120px/140px card heights with dynamic `implicitHeight` to prevent text pushing into and overlapping the input box and buttons.
  - `EditBookDialog.qml`: Decomposed copy adjustment stepper into a 2-row column separating the label from stepper `-`/`+` and quick delta chips with responsive `preferredHeight` and `preferredWidth`. Made feedback banner dynamically adapt to text content height with `wrapMode: Text.Wrap`.
  - `StyledSearchField.qml`: Replaced hardcoded 38px height with dynamic `Math.max(38, Math.round((font.pixelSize || 14) * 2.2))` ensuring text glyphs never clip borders.
  - `SettingsView.qml`: Replaced rigid 200px label widths with responsive `minimumWidth: 160`, `preferredWidth: Math.max(180, implicitWidth)`, and `wrapMode: Text.Wrap` preventing labels from spilling over dropdowns and sliders.
  - `Typography.js`: Added safe control height scaling (`applyHeightScale`) that adjusts `implicitHeight` proportionally for buttons and text inputs during live tree traversal.
- Added regression test suite `tests/test_ui_overlap_and_layout.py` (4/4 passing). All 281 tests passing.

## [2026-11-04] feat | Built-in Font Assets Bundling & Runtime Registration
- Bundled full font binary assets into `apps/common_qml/fonts/`:
  - `NotoSansThai-Regular.ttf` & `NotoSansThai-Bold.ttf`
  - `THSarabunNew.ttf` & `THSarabunNew-Bold.ttf`
  - `THSarabun.ttf` & `THSarabun-Bold.ttf`
  - `Tahoma.ttf` & `Tahoma-Bold.ttf`
  - `SukhumvitSet.ttc`
- Implemented `get_bundled_fonts_dir()` and `register_bundled_fonts()` in `core/shared/mock_qt.py`:
  - Dynamically registers font files via `QFontDatabase.addApplicationFont`.
  - Configures `QFont.insertSubstitution` so `"Noto Sans"` automatically aliases to `"Noto Sans Thai"` and `"Sarabun"` to `"TH Sarabun New"`.
  - Integrated into application entry points (`apps/librarian_management_app/main.py`, `apps/student_management_app/main.py`, `apps/booth_app/main.py`) and `apply_qt_app_font`.
- Created `apps/common_qml/BundledFonts.qml` with `FontLoader` declarations and registered in `apps/common_qml/qmldir`.
- Updated PyInstaller spec files (`packaging/librarian_management.spec`, `packaging/student_management.spec`, `packaging/booth_app.spec`) to include `apps/common_qml/fonts/*` and `apps/common_qml/*.js`.
- Added test suite `tests/test_bundled_fonts.py` (4/4 passing) and verified all 277 tests pass.

## [2026-11-04] feat | Visual System Settings Menu & Global Typography Traversal (Noto Sans)
- Created shared `SettingsView.qml` in `apps/common_qml/` providing runtime UI customization:
  - Added `"Noto Sans"` along with Thai & system font presets (`System Default`, `Noto Sans`, `Sarabun`, `TH Sarabun New`, `Segoe UI`, `Sukhumvit Set`, `Tahoma`).
  - Font size adjustment slider and steppers constrained between 10px and 24px (default 14px).
  - UI scaling sliding bar restricted to 50% - 150% (0.5x - 1.5x) with preset chips (75%, 100%, 125%, 150%).
  - Live preview card rendering sample headings, paragraph, metadata, and badge tags reacting immediately to slider/combo adjustments.
  - Reset to factory defaults button (`resetToDefaults()`).
- Created `apps/common_qml/Typography.js` (.pragma library) to record baseline fonts and recursively traverse QML component trees, dynamically applying user-selected font family and scale factors to all labels, inputs, and buttons while preserving monospace elements.
- Implemented `setAppFont` slots in `LibrarianAdminAdapter` and `StudentAdminAdapter` via `core.shared.mock_qt.apply_qt_app_font` to propagate active typography to `QGuiApplication.instance().setFont(...)` so newly instantiated delegates inherit active styles.
- Wired `targetWindow: window` and `onCurrentIndexChanged` synchronization hooks in both Librarian and Student `Main.qml`.
- Followed Robert C. Martin's Clean Code principles: all files strictly under 200 lines (`Typography.js` 77 lines, `SettingsView.qml` 189 lines, `student_admin_adapter.py` 196 lines, `test_ui_settings_view.py` 192 lines), all functions under 20 lines, max 3 arguments, max 2 levels of nesting, and zero unhandled exceptions.
- Authored test suite `tests/test_ui_settings_view.py` (7/7 passing) and verified entire test suite (273/273 passing).

## [2026-11-03] feat | ISBN Duplicate Detection & Registration Form Auto-Clear
- Added `CatalogService.get_active_book_by_isbn` and `LibrarianAdminAdapter.checkBookByIsbn` to query existing active books by normalized ISBN.
- Implemented real-time duplicate ISBN detection in `BarcodeGeneratorView.qml` and `BookActionDialogs.qml` to prevent unique constraint failures and warn librarians before duplicate book creation.
- Enhanced `BarcodeGeneratorView.qml` to auto-clear registration fields (`clearRegistrationForm`) and refocus the ISBN scanner input on save, enabling continuous barcode gun scanning.
- Modularized QML preview and execution logic into small, single-responsibility functions adhering to Robert C. Martin's Clean Code principles.
- Added comprehensive unit and UI tests in `tests/test_isbn_duplicate_and_form_clear.py` and `tests/test_ui_isbn_scanning.py` (266/266 passing).

## [2026-11-03] fix | Catalog Layout Truncation, Row Factory Resiliency & Add Copies Debounce
- Fixed delegate text horizontal layout explosion in `BookCatalogView.qml` with responsive width (`fillWidth: true`, min: 280, pref: 380), `elide: Text.ElideRight`, and `maximumLineCount: 1`.
- Made `book_repo.get_book_copy_breakdown` resilient to arbitrary row factories (supporting both `sqlite3.Row`/dict and standard `tuple` rows) via `_extract_copy_item`.
- Added `isSubmitting` debounce flag and disabled state to `addCopiesDialog` in `BookActionDialogs.qml` to prevent duplicate submissions on rapid Enter key dispatch.
- Added regression test suite in `tests/test_repro_catalog_edge_cases.py` (248/248 passing).

## [2026-10-15] fix | Pure-Stdlib Code128 PDF Generator & Barcode Lookup
- Replaced external `python-barcode`/`reportlab` dependencies in `label_service.py` with pure-stdlib ISO/IEC 15417 Code128-B + PDF 1.4 vector generator.
- Escaped PDF text delimiters `(`, `)`, `\` and mapped out-of-range non-ASCII chars without crash.
- Defaulted empty `barcodes_csv` to 1 copy in `LibrarianAdminAdapter.addBook` and supported int/str in `addCopies`.
- Implemented case/dash-insensitive barcode lookup and ISBN fallback in `book_repo.get_copy_by_barcode`.
- Fixed argument binding order in `BarcodeGeneratorView.qml`.

## [2026-10-15] chore | Repo Cleanup: Removed Dead Files, Duplicate Docs & Unused Specs
- Removed 4 duplicate root docs (`application_layer_design.md`, `database_layer_design.md`, `design_doc.md`, `ui_layer_design.md`).
- Removed 2 unused root scripts (`query_lm_studio.py`, `seed_sample_students.py`).
- Removed 3 unused `packaging/*_windows.spec` files superseded by unified cross-platform specs.
- Removed zero-import dead modules `core/library/models.py` and `core/shared/errors.py`.
- Added exclusion regression test in `tests/test_spec_exclusions.py`.

## [2026-10-15] refactor | Centralized QML Sanitizer & File URL Normalizer
- Extracted shared `NUMERIC_KEYS`, `_sanitize_for_qml`, and `normalize_file_path` into `core/shared/mock_qt.py`.
- Fixed boolean preservation in `_sanitize_for_qml` to prevent `bool` values being coerced to integers.
- Supported percent-encoded Thai `file://` URLs in `normalize_file_path`.
- Cleaned up duplicate implementations across `StudentAdminAdapter`, `LibrarianAdminAdapter`, and `BoothAdapter`.

## [2026-10-15] perf | Single-Pass Student Search Join & FTS5 Query Optimization
- Replaced correlated per-row `max(e2.id)` enrollment subqueries in `student_repo.py` with single-pass `latest_e` join.
- Replaced triple FTS5 `MATCH` queries per student row with single `LEFT JOIN` on `students_fts`.
- Fixed parameter alignment when combining search query with `grade_level` and `room` filters.
- Guaranteed only latest semester enrollment is matched during student search.

## [2026-10-15] perf | Batched Snapshot Sync & Composite Book Copy Index
- Added migration `0009_copies_book_status_idx.sql` creating composite index `idx_copies_book_status` on `book_copies(book_id, status)`.
- Batched student and enrollment upserts in `apply_sync` using `local_cur.executemany` instead of row-by-row loops.
- Sorted `student_id_changes` by `id ASC` to preserve chronological renumbering order during snapshot synchronization with active loans.

## [2026-10-15] fix | Post-Review Path Normalization, QML Slots & Search DRY
- Fixed DB path resolution in `booth_app/main.py` to target canonical `SMTE-LibrarianManagement` without creating misspelled ghost directories.
- Normalized `file://` URLs in `LibrarianAdminAdapter.exportLabelsPdf` and added fallback to system temp dir when `/tmp` is missing.
- Aligned `BookActionDialogs.qml` slot calls and explicit `@Slot(int, str)` / `@Slot(int, int)` overloads in `LibrarianAdminAdapter.addCopies`.
- Deduplicated student search and count SQL query construction into shared `_build_student_search_clauses` in `data/repositories/student_repo.py`.

## [2026-10-16] ci | Standard CI & Tag-Driven Release Pipeline
- Replaced monolithic push-to-main `build.yml` with fast test-only `ci.yml` (on main pushes/PRs) and tag-driven `release.yml` (`v*.*.*` and `workflow_dispatch`).
- Added test gate requiring pytest suite pass before triggering 4-OS installer builds.
- Dynamically propagates semantic version from tag (`${GITHUB_REF_NAME#v}`) to all installer scripts.
- Preserved macOS `.app` framework symlinks via `ditto -c -k --sequesterRsrc --keepParent`.
- Isolated Windows Inno Setup `AppId` per application name to prevent uninstall key overwriting.
- Sanitized RPM pre-release version hyphens with tildes (`${VERSION//-/\~}`).
- Automated generation of `SHA256SUMS.txt` and GitHub Releases with release notes.

## [2026-10-16] feat | Book Registration Split View & Dedicated Barcode Printout Page
- Repurposed Tab 6 (`BarcodeGeneratorView.qml`) into 2-column split view combining book registration (auto-saving deterministic barcodes to SQLite) and category grouping management with live combo sync.
- Repurposed Tab 7 (`CategoryManagementView.qml`) into dedicated Barcode Printout Generator supporting search, individual book selection, and Print All A4 PDF export.
- Added `book_repo.list_books_with_barcodes` and `LibrarianAdminAdapter.getBooksWithBarcodes` excluding retired/disposed copies.
- Maintained 100% test coverage with automated UI verification for split view and selectable printing.

## [2026-10-16] fix | Multi-Copy Barcode Registration, Edit Copy Sync & Printout Row Action
- Resolved Mode 1 existing book combo index reset and size collapse on Page 6 by preserving selection and adding implicitHeight constraints.
- Enabled top-up copy count adjustment in Mode 0 and added `+5` stepper smart increment (`1 -> 5`).
- Added `editBookCopiesInput` to `editBookDialog` in `BookActionDialogs.qml` allowing total copies adjustment directly from Catalog Edit.
- Replaced static grey `Code128` text on printout rows with direct `+ เพิ่มเล่ม` button and multi-barcode list display.
- Verified 5-copy book PDF export produces all 5 physical barcodes in output PDF.

## [2026-10-16] ci | Dev vs Main Branch CI/CD Separation
- Configured `.github/workflows/ci.yml` to run fast test suite only on `dev` pushes and PRs (`main`, `dev`) without building desktop packages.
- Configured `.github/workflows/release.yml` to build and publish all desktop packages (`.exe`, `Setup.exe`, `.dmg`, `.deb`, `.rpm`, `.tar.gz`, `SHA256SUMS.txt`) when pushing/merging to `main`, pushing `v*.*.*` tags, or via `workflow_dispatch`.
- Organized git branches with dedicated `dev` branch for active development and `main` for release builds.

## [2026-10-23] fix | Audit Critical Bug Fixes & Code Quality Hardening
- Fixed offset-naive vs offset-aware return timestamp comparison crash in `LoanService.return_book`.
- Added `("active", "graduated")` transition in `core/student/models.py` and updated `EnrollmentService.promote_students` to graduate Grade 6 seniors.
- Added LIKE fallback for <3 char search terms in `book_repo.search_books` to bypass FTS5 trigram 0-result bug.
- Ensured deterministic `out_conn.close()` in `data/sync/export.py` on export failures.
- Closed OpenPyXL workbooks with `try...finally: wb.close()` across XLSX importers.
- Sanitized dictionary returns across all UI adapters (`BoothAdapter`, `LibrarianAdminAdapter`, `StudentAdminAdapter`) using `_sanitize_for_qml` to prevent QML null property crashes.
- Centralized `format_barcode` in `core/library/policy.py` and eliminated N+1 query in `book_repo.list_books_with_barcodes` with single batched `IN (...)` query.
- Timestamped backup salt file to match backup DB filename in `data/db.py:backup_database`.
- Cleaned up SQLite connection fixtures and open file handles across test suite to eliminate all `ResourceWarning` leaks under Python 3.14.

## [2026-10-29] ci | Canonical Setup Version (1.1.0) & Clean Versioned GitHub Releases
- Added canonical `VERSION` (`1.1.0`) and `core/shared/version.py` (`APP_VERSION`), wired into `installer.iss`, `build_deb.sh`, `build_rpm.sh`, `create_dmg.sh`, PyInstaller `.spec` files, and `QGuiApplication.setApplicationVersion`.
- Refactored `.github/workflows/release.yml` to resolve `version` and `tag` (`v<VERSION>`) once in the `test` job, publish only clean native OS installers (`Setup.exe`, `.dmg`, `.deb`, `.rpm` + `SHA256SUMS.txt`), delete stale `latest` pre-release clutter, and generate a structured Markdown download table.

## [2026-10-29] feat | Live Book Entry Preview, Inventory Grid Table & Dedicated Barcode Print Studio
- Modularized Tab 6 right pane into `BookInventoryRightPane.qml`:
  - Added live preview card (`incomingBookPreviewCard`) dynamically updating title, author, ISBN, category, shelf, copy count, and preview barcodes (`SMTE-xxxxx-01`...) as user types on the left pane.
  - Added bordered inventory stock grid table (`inventoryBooksList` / `inventoryBooksModel`) displaying current library books with search filtering and direct inline actions (`+ เพิ่มเล่ม`, `✏️ แก้ไข`, `🗑️ ลบ`).
  - Added direct navigation button `btnGoToPrintPage` to jump to dedicated barcode print studio.
- Upgraded Tab 7 (`CategoryManagementView.qml`) into Dedicated Barcode Print Studio:
  - Added live print queue summary cards (`selectedBooksCountText`, `selectedStickersCountText`, and `estimatedPagesText` calculating required A4 3x8 sheets).
  - Added category filter combobox (`barcodeCategoryFilterCombo`) and selection checkboxes per row.
  - Added catalog navigation button `btnOpenPrintPage` from Tab 0.
- Maintained 100% test coverage with automated UI verification in `tests/test_ui_librarian.py` (213/213 passed, 0 warnings).

## [2026-10-29] feat | Modern Edit Book Studio & Copy Count Corrections
- Extracted and redesigned `EditBookDialog.qml` with high-aesthetic styling:
  - Two structured visual cards for bibliographic metadata and copy inventory adjustments.
  - Added live copy status pills (Available, On Loan, Total).
  - Added interactive steppers (`[-]`, `[+]`, `+1`, `+5`, `-1`) and dynamic feedback banners for increasing or reducing copies.
  - Added live barcode tray with real-time deletion strikethrough previews.
- Implemented copy reduction and inventory adjustment in backend:
  - Added `book_repo.get_book_copy_breakdown` and `book_repo.remove_excess_copies` to safely prune unloaned available copies when entered by mistake.
  - Added `CatalogService.adjust_total_copies` with guardrails preventing reductions below active on-loan counts.
  - Exposed `LibrarianAdminAdapter.adjustBookCopies` and `LibrarianAdminAdapter.getBookCopiesDetail` with QML sanitization.
- Maintained 100% test coverage with 217 passing unit and UI tests.

## [2026-10-29] ci | Release v1.1.1 & Single-Command Version Bump CLI
- Bumped project version to `1.1.1` via single-command workflow (`python scripts/bump_version.py patch`).
- Introduced `scripts/bump_version.py` and `python -m core.shared.version`:
  - Added duplicate tag collision check querying `git tag --list` to strictly prevent releasing existing tags (e.g. `v1.1.0`).
  - Added automatic SemVer calculations (`patch`, `minor`, `major`) and explicit version targets.
  - Automatically synchronizes `VERSION` and `packaging/installers/windows/installer.iss` (`#define AppVersion`).
- Decoupled packaging shell scripts (`build_deb.sh`, `build_rpm.sh`, `create_dmg.sh`) and PyInstaller `.spec` files from hardcoded version literals.
- Maintained 100% test coverage with 224 unit and UI tests.

## [2026-11-02] feat | ISBN Metadata Lookup & Non-Overwriting Auto-fill
- Implemented `IsbnLookupService` (`core/library/services/isbn_service.py`) supporting ISBN-10/13 normalization, validation, SQLite cache (`isbn_cache` and `books` table fallback), and National Library of Thailand (NLT) web scraping using pure standard library (`urllib.request` + `html.parser`).
- Exposed `LibrarianAdminAdapter.fetchIsbnMetadata` slot returning sanitized JSON results.
- Added `[🔍 ดึงข้อมูล]` action buttons in `BarcodeGeneratorView.qml` (Tab 6) and `BookActionDialogs.qml` (`addBookDialog`) with non-overwriting autofill (preserves existing user-typed Title/Author).
- Added comprehensive unit tests in `tests/test_isbn_service.py` and UI tests in `tests/test_ui_librarian.py`.

## [2026-11-02] feat | ISBN Autofill Overwrite on Match & Auto-Fetch on Scan
- Updated autofill policy in `BarcodeGeneratorView.qml` and `BookActionDialogs.qml` to overwrite existing Title/Author when matching database metadata is retrieved, while safely preserving existing text on lookup failure.
- Added "ค้นหาอัตโนมัติเมื่อสแกน (Auto-fetch on scan)" toggle checkbox (`chkAutoFetchIsbn` and `chkDialogAutoFetchIsbn`, checked by default).
- Added barcode scanner enter (`onAccepted`) trigger and 13-digit debounce timer (300ms) while retaining manual `[🔍 ดึงข้อมูล]` action buttons.
- Updated UI test assertions in `tests/test_ui_librarian.py` covering match overwrite, failure text preservation, and auto-fetch controls.
- Maintained 100% test coverage across all services and adapters.

## [2026-11-02] ci | Release v1.2.0 & ISBN Lookup Integration
- Bumped project version to `1.2.0` via `scripts/bump_version.py minor`.
- Synchronized `VERSION` and Inno Setup Windows installer (`installer.iss`).
- Shipped 3-provider ISBN lookup pipeline (NLT Primo VE -> SE-ED Web-BFF -> Open Library), auto-fetch on scan, and match overwrite into release build.
- Maintained 100% test coverage across 238 unit and UI tests.

## [2026-11-02] ci | Restrict Builds to Main & Fix Linux Runner Exit Code 134
- Removed `.github/workflows/ci.yml` so GitHub Actions never trigger on `dev` branch pushes, reserving packaging and CI strictly for `main`.
- Upgraded `release.yml` runner Python version from 3.11 to 3.12 across all jobs (`test`, `build-windows`, `build-macos`, `build-ubuntu`). This prevents upstream Shiboken6 / PySide6 refcount leaks on `None` (`none_dealloc: deallocating None`, exit code 134) via Python 3.12 PEP 683 immortal objects.
- Guarded `QCoreApplication.instance() is not None` in `isbn_service.py` before pumping events.
- Added timer stop guards in `BarcodeGeneratorView.qml` and `BookActionDialogs.qml` (`Component.onDestruction` and `fetch*` invocations) to prevent stray timer executions during test teardown.
- Flushed `qapp.processEvents()` in UI test fixtures before and after `engine.deleteLater()`.
- Updated `tests/test_spec_exclusions.py` verifying `ci.yml` absence and `release.yml` triggers and Python 3.12 configuration.
- 100% test pass (238/238 passed).

## [2026-11-03] feat | Arabic Digit Filtering & "ลืมเปลี่ยนภาษา" Warning for ISBN Lookup
- Added `is_arabic_isbn` validator in `core/library/services/isbn_providers.py` to ensure only Arabic digits (0-9, hyphens/spaces, and ISBN-10 check digit X) trigger ISBN searches.
- Extracted `core/library/services/seed_detail_parser.py` helper module adhering to Clean Code file length standard (< 200 lines).
- Added early guard clause in `IsbnLookupService.lookup` returning `Err("ลืมเปลี่ยนภาษา")` when non-Arabic/Thai characters or Thai numerals (`๑-๙`) are supplied.
- Updated `BarcodeGeneratorView.qml` and `BookActionDialogs.qml` with `isArabicIsbn` validation:
  - On `onTextChanged`, immediately shows `"✗ ลืมเปลี่ยนภาษา"` when Thai keyboard layout input is detected without firing debounce fetch timers.
  - On `fetchIsbnAndAutofill` / `fetchDialogIsbnAndAutofill`, skips remote fetch and retains `"✗ ลืมเปลี่ยนภาษา"`.
  - Clears warning automatically when text is cleared or corrected.
- Added comprehensive unit and UI tests in `tests/test_isbn_service.py` and `tests/test_ui_librarian.py`.
- 100% test pass across full test suite (242/242 passed).

## [2026-11-03] fix | Duplicate ISBN Rejection, Accidental Book Purge & Sequence Recycling
- Added `get_book_by_isbn` and `get_active_book_by_isbn` in `data/repositories/book_repo.py` with hyphen/whitespace normalization and enforced active ISBN uniqueness check in `add_book` (`ValueError("Active book with this ISBN already exists")`).
- Enforced duplicate active ISBN check in `CatalogService.add_book` returning `Result.fail("Active book with this ISBN already exists")`.
- Updated `retire_book` in `data/repositories/book_repo.py` to check for loans AND reservations (`_book_has_history`):
  - Books with zero history (accidental entries) are hard-deleted along with their copies and status logs, and `sqlite_sequence` is rewound to the maximum remaining IDs for `books` and `book_copies`, eliminating barcode skips and ID jumps.
  - Books with loan or reservation history remain soft-deleted (`active = 0`), preserving foreign key integrity and audit logs.
- Extracted `_record_copy_retirement_logs` in `book_repo.py` ensuring functions remain strictly under 20 lines.
- Updated `remove_excess_copies` in `data/repositories/book_repo.py` to rewind `book_copies` sequence upon copy deletion.
- Updated `LibrarianAdminAdapter.previewBarcodes` to resolve next `book_id` by querying `sqlite_sequence` with fallback to `MAX(book_id)`, ensuring preview barcodes match SQLite allocation.
- Updated `BarcodeGeneratorView.qml` to prioritize matching existing books by normalized ISBN and title, routing double-scanned books to `addCopies` instead of creating duplicate book records.
- Added comprehensive unit and regression tests in `tests/test_id_jump_repro.py` covering sequence rewind, reservation soft-delete preservation, and real adapter double-scan behavior.
- 100% test pass across all 253 tests.


## [2026-11-04] ci(release) | Release v1.2.3: Dynamic Typography, Responsive QML Layouts & Accessibility
- Bumped version to 1.2.3 across `VERSION` and `packaging/installers/windows/installer.iss`.
- Normalized `Typography.js` baseline size extraction to prevent double-scaling during asynchronous delegate creation.
- Converted hardcoded heights on buttons, badges, table headers, and ListView delegates across Student and Librarian apps to dynamic `implicitHeight` (Rule 6).
- Fixed WCAG AA contrast ratio (> 6:1) in `EditBookDialog.qml` and expanded touch targets in `BookInventoryRightPane.qml`.
- Added automated and adversarial test suites: `tests/test_ui_responsive_delegates.py` and `tests/test_ui_adversarial_scaling.py`.
- 100% test pass across full test suite (301/301 passed).

## [2026-11-04] feat | Settings Persistence & Dialog Placeholder Sizing Invariants
- **Settings Persistence**:
  - Implemented `core/shared/settings_service.py` (`SettingsService`) persisting `font_family`, `font_size`, `ui_scale` to `~/.school_project/settings.json` with fallback defaults using `Result[T, E]`.
  - Exposed `@Slot` methods `saveSettings`, `loadSettings`, and `resetSettings` in `StudentAdminAdapter` and `LibrarianAdminAdapter`.
  - Updated `SettingsView.qml` to auto-load persisted settings on `Component.onCompleted` and added "💾 บันทึกการตั้งค่า (Save Settings)" (`btnSaveSettings`).
  - Extracted `apps/common_qml/SettingsPreviewCard.qml` to keep `SettingsView.qml` modular and strictly under 200 lines.
- **Placeholder & Input Sizing Invariants**:
  - Updated `apps/common_qml/StyledSearchField.qml` with minimum dimensions (`implicitWidth >= 180`, `implicitHeight >= 38`), padding (12px), and vertical alignment to prevent placeholder text truncation under extreme downscaling.
  - Enforced `Layout.fillWidth: true` and `implicitHeight: Math.max(36, Math.round(font.pixelSize * 2.2 || 36))` across all input fields in `StudentActionDialogs.qml` and `BookActionDialogs.qml`.
- Extracted `apps/student_management_app/adapters/roster_import_helper.py` to keep `StudentAdminAdapter` under 200 lines and all functions under 20 lines.
- 100% test pass across full test suite (309/309 passed).

## [2026-11-04] fix | NLT Primo Parallel Title Cleaning & Series Title Prepending
- Extracted `core/library/services/primo_title_cleaner.py` (`compose_primo_title`, `clean_parallel_title`, `clean_series_title`) to keep all files under 200 lines and functions under 20 lines.
- Updated `parse_nlt_primo_json` in `core/library/services/isbn_providers.py`:
  - Strips parallel / English titles matching `\s*=\s*.*$`.
  - Extracts series title from `addata.seriestitle` and `display.series`.
  - Cleans MARC subfield identifiers (`$$Q...`) and prepends series title when not already present at start of title.
- Verified ISBN 9786160443536 resolves to `"เก่งวิทย์ด้วยตัวเองจนคุณครูตกใจ แรงโน้มถ่วง"`.
- 100% test pass across all 320 tests.


## [2026-11-04] ci(release) | Release v1.2.4: Settings Persistence, Dialog Sizing & ISBN Title Series Extraction
- Bumped version to 1.2.4 across `VERSION` and `packaging/installers/windows/installer.iss`.
- Shipped persistent visual settings (`SettingsService`, `SettingsAdapterMixin`, and modular `SettingsView`).
- Shipped WCAG AA contrast `#64748b` in `StyledSearchField` and responsive dialog layout bounds.
- Shipped NLT Primo series title prepending and parallel title cleaning (`primo_title_cleaner.py`).
- 100% test pass across full test suite (323/323 passed).

## [2026-11-04] fix | Library Views & Dialogs Squashed Input Fields & Typography Invariants
- Enforced uniform height (`implicitHeight >= 36-38px`), padding (`10-12px`), vertical centering (`TextInput.AlignVCenter`), and WCAG AA contrast (`#64748b`) across all inputs in:
  - `apps/librarian_management_app/qml/views/BarcodeGeneratorView.qml` (`genBookTitle`, `genBookAuthor`, `genBookIsbn`, `genShelfLocation`, `genCopyCountInput`).
  - `apps/librarian_management_app/qml/views/BookInventoryRightPane.qml` (`inventorySearchInput`, `categoryNameInput`).
  - `apps/librarian_management_app/qml/views/BookCatalogView.qml` (`catalogSearchInput`).
  - `apps/librarian_management_app/qml/views/CirculationDeskView.qml` (`studentLookupInput`, `barcodeInput`).
  - `apps/librarian_management_app/qml/dialogs/EditBookDialog.qml` (`titleInput`, `authorInput`, `isbnInput`, `shelfInput`, `copiesInput`).
  - `apps/librarian_management_app/qml/views/CategoryManagementView.qml` (`barcodePrintSearchInput`).
  - `apps/student_management_app/qml/views/StudentDetailView.qml` (`directIdInput`).
  - `apps/librarian_management_app/qml/views/StudentSyncView.qml` (`snapshotPathInput`).
- Updated `apps/common_qml/Typography.js`: automatically enforces `verticalAlignment = TextInput.AlignVCenter`, default contrast `#64748b`, and minimum `implicitHeight >= 36px` on any QML item with `placeholderText`.
- 100% test pass across all 327 tests.

## [2026-11-04] refactor | StyledTextInput Component Extraction & Sizing Polish
- Created reusable `StyledTextInput.qml` in `apps/common_qml/` (24 lines) registered in `apps/common_qml/qmldir`.
- Refactored `Typography.js`: defined `ALIGN_VCENTER = 4` module constant and extracted `applyPlaceholderDefaults(obj)` helper (<20 lines/function).
- Aligned `btnFetchIsbn`, `genCategoryCombo`, and stepper buttons (`-1`, `+1`, `+5`) in `BarcodeGeneratorView.qml` to match input heights and 6px border radii.
- Upgraded `EditBookDialog.qml` and `BookInventoryRightPane.qml` input controls, refresh button, and combo boxes to the unified 38px height and 12px padding standard.
- 100% test pass across full suite (331/331 passed).


## [2026-11-04] ci(release) | Release v1.2.5: Standardized 38px Input Controls & StyledTextInput
- Bumped version to 1.2.5 across `VERSION` and `packaging/installers/windows/installer.iss`.
- Extracted canonical `StyledTextInput.qml` in `apps/common_qml/` (38px height, 12px padding, WCAG AA `#64748b` contrast).
- Fixed squashed paper-thin input fields in `BarcodeGeneratorView.qml`, `BookInventoryRightPane.qml`, `EditBookDialog.qml`, `CirculationDeskView.qml`, and `BookCatalogView.qml`.
- Harmonized buttons, combo boxes, and steppers to uniform 38px heights.
- Enforced 38px global fallback in `Typography.js`.
- 100% test pass across full test suite (331/331 passed).

## [2026-11-04] fix | Text Input Left Alignment, VCenter Alignment Constant & Dropdown Alignment
- Fixed `Typography.js` alignment constants: corrected `ALIGN_VCENTER = 128` (was 4, which was `AlignHCenter`) and added `ALIGN_LEFT = 1`.
- Added explicit `horizontalAlignment: TextInput.AlignLeft` and `verticalAlignment: TextInput.AlignVCenter` to `StyledTextInput.qml` and `StyledSearchField.qml`.
- Standardized `fontFamilyCombo` in `SettingsControlsCard.qml` with 12px left padding, left/vcenter text alignment, and custom `ItemDelegate` dropdown styling.
- Standardized text input and combo box alignment (`leftPadding: 12`, `horizontalAlignment: Text.AlignLeft`, `verticalAlignment: Text.AlignVCenter`) in `BarcodeGeneratorView.qml` and `EditBookDialog.qml`.
- 100% test pass across 335 tests.

## [2026-11-05] feat | Theme.js — single theme-token source ("global.css") for shared QML
- Added `apps/common_qml/Theme.js` (`.pragma library`) with 25 color tokens covering surfaces, borders, text, accent, success, and error palettes.
- Replaced all hardcoded hex color values across the 11 shared `common_qml` components (StyledSearchField, StyledTextInput, ActionFeedbackBanner, AuditLogView, PaginationBar, FirstLaunchDialog, SettingsView, SettingsPreviewCard, SettingsControlsCard, SettingsHeader, SettingsFooter) with `Theme.*` token references — zero visual change, one-file retheme.
- 100% test pass across 336 tests.

## [2026-11-05] feat | Shared StyledButton & StyledComboBox; full view migration to common_qml components
- Added `apps/common_qml/StyledButton.qml` (variant enum Primary/Neutral/Danger/Ghost, Theme tokens) and `apps/common_qml/StyledComboBox.qml` (Rule-7 alignment baked into contentItem + dropdown delegate); both registered in `qmldir` and smoke-tested in `tests/test_qml_loads.py`.
- Migrated all app views/dialogs: 76 raw `Button` -> `StyledButton`, 35 raw `TextField` -> `StyledTextInput`, 6 raw `ComboBox` -> `StyledComboBox`; deleted the duplicated background/contentItem/popup styling blocks (net -318 lines) while preserving ids, objectNames, handlers, and non-standard custom backgrounds as pass-throughs.
- 100% test pass across 336 tests.

## [2026-11-05] feat | StyledDialog — global popup/window style component; full dialog migration
- Added `apps/common_qml/StyledDialog.qml`: global dialog chrome (Theme-token background/border, themed header, themed OK/Cancel footer wired to accepted()/rejected(), modal/CloseOnEscape/centerIn defaults); registered in `qmldir`, smoke-tested (footer wiring incl. NoButton hiding) in `tests/test_qml_loads.py`.
- Migrated all 13 app popups (StudentActionDialogs ×5, BookActionDialogs ×4, CategoryActionDialogs ×3, EditBookDialog ×1) and the `FirstLaunchDialog` shared component to `StyledDialog`; FileDialog (OS-native) excluded.
- 100% test pass across 336 tests.


## [2026-11-06] feat | Catalog barcode-sticker search + category filter combo
- `book_repo.search_books` now also matches the query against normalized `book_copies.barcode` (lowercase, dash-insensitive `EXISTS` subquery — no row fan-out; `# shortcut` full-scan, trigram index at ~10k+ copies).
- `LibrarianAdminAdapter.searchBooks` slot is now `@Slot(str, int)` with `category_id=0` (all); all QML call sites updated to pass both args (strict Qt arity).
- Tab 0 of Librarian Management gains a shared `StyledComboBox` (`catalogCategoryCombo`, `-- ทุกหมวดหมู่ --` first) between the search field and the search button; search placeholder mentions barcode; `loadCategories()` refresh hook added.
- Spec + plan: `docs/superpowers/specs/2026-11-06-catalog-barcode-search-design.md`, `docs/superpowers/plans/2026-11-06-catalog-barcode-search-plan.md`.
- 100% test pass across 339 tests.

## [2026-11-06] feat | Dash-less ISBN search in catalog & inventory search bars
- `book_repo.search_books` now also matches dash-less ISBN input (raw scanned/pasted digits) via normalized substring `REPLACE(LOWER(b.isbn), '-', '') LIKE ?` in the same OR group as the barcode clause (`# shortcut` full scan).
- Add-book page right-pane inventory search bar (`BookInventoryRightPane.inventorySearchInput`) placeholder now mentions ISBN; it already routes through `searchBooks`, so the new matching applies with no QML logic change.
- 100% test pass across 341 tests.

## [2026-11-11] feat | No-ISBN checkbox in add/edit/generator dialogs
- `ไม่มี ISBN (No ISBN)` checkbox added to the add-book dialog, edit-book dialog, and barcode generator. Checked → ISBN field locks and shows `-`; submit sends empty ISBN → `books.isbn` `NULL` (write paths store ISBNs as typed, so the sentinel `-` is never persisted).
- Edit dialog auto-checks the box and shows `-` when opened on a `NULL`-ISBN book; lists continue rendering `model.isbn || '-'`.
- Pinned no-ISBN backend contract (`tests/test_book_without_isbn.py`) and UI lock behavior (`tests/test_ui_barcode_generator_fields.py::test_no_isbn_checkbox_locks_field`).
- 100% test pass across 346 tests.
- Plan: `docs/superpowers/plans/2026-11-11-books-without-isbn.md`.

## [2026-11-12] fix | No-ISBN checkbox: visible labels + no false language warning
- Fixed invisible `CheckBox` labels: `Typography.js` `recordBaseHeight` pinned `implicitHeight` baselines captured before layout settled (startup `applyToTree` pass), squashing plain template-sized controls (plain CheckBox label height → 0, Slider → 13px). Baselines under 24px (the app's smallest stable control height) are now skipped. Regression: `tests/test_ui_librarian.py::test_checkbox_labels_survive_startup_typography`.
- While the No-ISBN box is checked, ISBN `onTextChanged` handlers (add dialog + generator) skip the `✗ ลืมเปลี่ยนภาษา` language detection and clear any active warning, so the sentinel `-` no longer trips it.
- Hardened `tests/test_ui_overlap_and_layout.py::test_settings_view_labels_positive_spacing` with a bounded settle-wait, and gave the two settings `Slider`s an explicit `Layout.minimumHeight: 24` (pre-existing load flake: the plain Fusion slider's steady implicit height is ~13px, so the old `>= 24` expectation only held when the Typography pin happened to capture a settled baseline first).
- 100% test pass across 347 tests.

## [2026-11-06] fix | Category dropdown (StyledComboBox) renders no options
- Root cause: `apps/common_qml/StyledComboBox.qml` overrode the `ComboBox` `popup` with a bare `Popup` that had no `contentItem: ListView`. In Qt Quick Controls 2 the options list belongs to the style's popup, so the override silently dropped every option row — the dropdown opened as an empty 0px box (affects every `StyledComboBox` in all apps, e.g. the category dropdown on the add-book page).
- Fix: the popup now declares its own options `ListView` (`model: control.delegateModel`, `implicitHeight: contentHeight`, `clip: true`, vertical `ScrollBar`), mirroring the Fusion/Basic style internals, and sizes via `implicitHeight: Math.min(implicitContentHeight + padding * 2, 240)` (240px cap, scrolls beyond).
- Regression test: `tests/test_ui_librarian.py::test_category_dropdown_renders_options` (real click opens the dropdown, the options `ListView` renders rows, a real row click selects the option). Verified end-to-end in the librarian app (Fusion) including selection.

## [2026-11-06] fix | StyledComboBox option rows render with empty text
- Follow-up to the popup/ListView fix: rows now appear but their text is empty. Root cause: the `StyledComboBox` `delegate` never declared `required property var model`/`required property int index` nor bound `text: model[control.textRole]` — the ComboBox/ListView machinery injects row data into the delegate's declared `model` property, so with no declaration nothing was injected and `text` stayed empty (verified: `typeof model === 'undefined'` on the delegate).
- Fix: `apps/common_qml/StyledComboBox.qml` delegate now mirrors the Basic-style delegate contract (`required property var model`, `required property int index`, `text: model[control.textRole]`). Verified for both object models (role via `textRole`) and plain string models (rows arrive wrapped as `QQmlDM*AccessorData` objects).
- Regression test extended: `test_category_dropdown_renders_options` now also asserts a row item's bound text via `QQmlExpression(..., "itemAt(x, y)")` (delegates are not reachable through `findChildren` — QML scene-graph parents differ from the QObject child tree).
- 100% test pass across 342 tests.

## [2026-11-06] fix | StyledComboBox option rows still blank — contentItem text binding
- Third layer of the dropdown bug, found after the row-text fix: rows still rendered blank in the live app while the delegate's `text` property held the correct value. Root cause: the delegate's `contentItem: Text { text: text }` — the bare `text` on the right-hand side does **not** resolve to the delegate's `text` property (verified live via debug logging: delegate text correct, contentItem text `""`, `parent.text` correct). No binding-loop or reference error is emitted, so the failure is silent.
- Fix: delegate now has `id: comboRow` and the contentItem binds `text: comboRow.text` — the same id-reference pattern Qt's Basic style uses (`text: control.text`).
- The earlier regression test was green because it asserted the **delegate's** `text` (the layer that worked), not the contentItem's rendered `text` (the broken layer). Test now also asserts `contentItem.property("text") == cat_name`.
- Debugging note: offscreen property dumps reproduce this exactly — the bug is in QML binding resolution, not in GPU rendering.
- 100% test pass across 342 tests.

## [2026-11-09] refactor | Clean-code pass on library services (behavior-preserving)
- Readability refactor of the two least-readable production functions (Uncle Bob / Clean Code: small single-purpose functions, descriptive names, orchestration methods that read top-to-bottom).
- `core/library/services/label_service.py`: the 148-line `export_label_sheet_pdf` is now a ~50-line orchestrator over three private helpers — `_prepare_barcode_items`, `_render_label_cell`, `_assemble_pdf_document`. **Proof**: generated PDFs are SHA-256-identical to the pre-refactor output (single-page and multi-page samples).
- `core/library/services/loan_service.py`: `checkout` (was 82 lines) is now a thin pipeline over `_check_student_eligibility` (steps 1–3) and `_resolve_checkout_copy` (step 4); `return_book` delegates fine assessment to `_assess_overdue_fine` (same internal error-swallow + `[WARN]` stderr); `import sys` moved to module top. All `Result` shapes and error messages unchanged.
- Deliberately left alone: `book_repo.py` (already cleanly decomposed despite its size) and the `data/sync` trio (ordering-critical air-gapped sync pipeline — high refactor risk, not worth the readability gain this round).
- 100% test pass across 342 tests.


## [2026-11-10] feat | Chulabook 4th ISBN provider + catalog detection + Librarian UI
- `isbn_providers.py`: Chulabook store API (`api.chulabook.com/products?search=`, `/products/<id>`) added as the LAST provider in the fetch chain; `_fetch_json` gained `extra_headers` (Origin/Referer); exact normalized-barcode matching only. Existing `[🔍 ดึงข้อมูล]` autofill now resolves Chulabook-only ISBNs with no UI change.
- `chulabook_service.py` (new): `detect_chulabook_books` flags books found in Chulabook but in no standard ISBN database (NLT/SE-ED/OpenLibrary/isbn_cache), 8-thread, `Result`-typed.
- `librarian_admin_adapter.py`: `detectChulabookBooks()` slot + `chulabookCheckStarted/Completed` signals (sanitized JSON).
- QML: `📕 ตรวจ Chulabook` button + status line + results dialog in `BookCatalogView.qml`, wired in `Main.qml` (`window.detectChulabook()`).
- Python 3.15 compatibility: explicit `ThreadPoolExecutor` import in `isbn_service.py` (lazy module attr not callable on 3.15) + builtin `TimeoutError` raises in tests.
- Tests: `test_chulabook_provider.py`, `test_chulabook_service.py`, `test_ui_chulabook_detection.py`, adapter payload tests; real API fixtures in `tests/fixtures/chulabook/`.
## [2026-11-10] fix | Chulabook fetch timeout/retry for slow networks + Mint diagnostic
- `isbn_providers.py`: Chulabook per-request timeout raised 2.5 s → 5 s (spec §4.6) + one automatic retry per request (0.5 s backoff) — fixes "chulabook still cannot fetch on Linux Mint" (cold TLS handshake on slow school links exceeded the old step).
- `scripts/diagnose_chulabook.py` (new, stdlib-only): per-machine layer-by-layer diagnostic (proxy env → DNS → TLS/CA → HTTP with app headers) with interpretation hints; verified green on macOS.
- Tests: retry-then-succeed, give-up-after-retry (exactly 2 attempts), 5 s cap assertion.
## [2026-11-10] feat | Detailed fetch logging (rotating file + per-provider trail)
- `core/shared/app_logging.py` (new): `setup_app_logging(app_name)` — rotating `app.log` (1 MB × 3) in the OS log dir (`data.paths.get_app_log_dir`) + stderr WARNING handler; idempotent; wired in Librarian `main.py`.
- `isbn_providers.py`: `fetch_remote_providers` now a logged loop — per-provider INFO `miss at <name> after Ns` / `HIT at <name> ... title=...` / final `not found by any remote provider`; `_fetch_json` logs every request at DEBUG (URL, status, elapsed) and failures at WARNING (elapsed + exception); each provider logs its miss reason (no docs / no product / no record / no exact barcode match).
- `isbn_service.py`: `lookup()` logs raw→normalized input, rejection reasons (Thai/Arabic keyboard layout, invalid ISBN), local hit, remote hit (saved to cache) / no-provider-hit, with elapsed times.
- `chulabook_service.py`: detect logs start/summary (`detect start: N books`, `detect done: X flagged of N in Ts`) + per-book skip reasons at DEBUG (not in chulabook / in isbn_cache / in standard providers) — this is what would have diagnosed the Linux Mint fetch failure instantly.
- Tests: `tests/test_isbn_logging.py` (8 tests: chain trail, all-miss, HTTP failure line, lookup local/remote/invalid, detect reasons+summary, setup idempotency + file write).
## [2026-11-12] refactor | Student Management UI modernization (Librarian reference alignment)
- Parity pass bringing the Student Management app up to the Librarian Management reference patterns (invariants #6/#7): `main.py` now wires `setup_app_logging("SMTE-StudentManagement")`; `Main.qml` forces the light `palette.*` block (dark-mode guard) and scales sidebar title/wizard/status fonts via `window.fontScale`.
- Fixed hardcoded pixel heights across the app: sidebar nav delegates (42 → dynamic `Math.max(38, text+12)`), detail empty-state/info cards (180/140 → content-driven), status badge (26), feedback bar (44), three colored action-button backgrounds (42), Excel import file card (100) + four diff badges (34) — all now `implicitHeight: Math.max(min, content.implicitHeight + pad); height: implicitHeight` with scale-based fonts.
- All static fonts in `StudentDetailView` / `BulkPromotionView` / `LineSyncExportView` / `ExcelImportView` / sidebar now use `Math.max(min, Math.round(base * (window.fontScale || 1.0)))`; detail info card gets a `Typography.applyToItem` pass.
- New objectNames for test discovery (`sidebarTitleText`, `sidebarNavRepeater`, `infoCard`, `detailStatusBadge`, `newBadgeBox`, `promoBadgeBox`, `missingBadgeBox`, `conflictBadgeBox`); `StudentSearchView`/`StudentActionDialogs` were already modern — untouched.
- Tests: `tests/test_ui_student_modernization.py` (6 new: logging wiring, light-palette contract, dynamic nav-delegate height via standalone `QQmlComponent` instance, sidebar typography scaling, detail card/badge heights, import badges + font scaling). Full suite: 390 passed.
- Environment note: this Qt/PySide6 build does not expose `objectName` on Repeater/ListView delegate instances via `findChild` — delegate geometry tests must create a standalone instance from the delegate's `QQmlComponent` (pattern from `test_ui_overlap_and_layout.py`).
## [2026-11-12] feat | Nain Book (นายอินทร์) as 5th ISBN provider
- Research: naiin.com is a Vue SPA behind Cloudflare; API endpoints (`/api/v1/...`) and the search page are reachable with browser-like headers. The SSR search page (`/search-result?title=<isbn>`) embeds a product JSON array in `<product-list :items='[...]' :default-error='null'>` (no ISBN field), and product pages (`/product/detail/<id>`) carry a schema.org Product/Book JSON-LD block with ISBN/title/author/publisher/price.
- `isbn_providers.py`: new `_fetch_text` (HTML fetch helper with the same logging trail as `_fetch_json`), `parse_nain_search_items` (entity-unescaped embedded array), `parse_nain_product_ld` (JSON-LD block, exact normalized-ISBN match via `isbn`/`gtin13`/`sku`), and `_fetch_nain` (two-step search → detail, up to 3 candidates, 5 s/request + one retry — same policy as Chulabook). Chain is now `NLT Primo → SE-ED → Open Library → Chulabook → Nain Book`; the `[🔍 ดึงข้อมูล]` autofill resolves Nain-only ISBNs with no UI change.
- Verified live: ISBN 9786161894856 → `{title: 'Money Monster A Guide Through Crisis รอดได้ รวยด้วย', author: 'ทราย Money Monster', publisher: 'อมรินทร์ How to'}` fetched from the real site; full `IsbnLookupService.lookup` chain e2e green.
- Tests: `tests/test_nain_provider.py` (14 tests: parsers on trimmed live fixtures in `tests/fixtures/nain/`, entity-escaped apostrophes, ISBN mismatch/normalization, author-list shape, two-step fetch happy/empty/mismatch paths, retry-once network failure, `_fetch_text` failure logging, chain last-fallback ordering). Full suite: 404 passed.
## [2026-11-12] refactor | Core & Data critical fixes and boundary hygiene
- `data/repositories/book_repo.py`: moved dash-less `b.isbn` `LIKE` clause outside `EXISTS (SELECT 1 FROM book_copies ...)` so ISBN search works even with zero copies, whitelisted `_ALLOWED_SEQUENCE_TARGETS` in `_rewind_sequence`, extracted search helpers (`<=20L`), and removed dead `get_book_by_isbn`.
- `core/library/services/loan_service.py`: enforced `LibraryPolicy.max_renewals` via `loan_repo.get_renewal_count` (counted from `activity_log` `loan.renew`, preserving schema v9), moved ready-reservation SQL to `reservation_repo.get_ready_reservation_id` + `ReservationService.fulfill_ready_for_student`, and removed dead `now`/unused imports.
- `core/library/services/isbn_service.py`: removed `PySide6.QtCore` (`QCoreApplication.processEvents()`) re-entrancy in favor of bounded pure-Python polling and logged unexpected remote fetch exceptions.
- `core/importers/`: extracted shared `roster_parser.py` (`<=20L` helpers), deduplicated grade-sheet parsing between `build_db.py` and `xlsx_diff_importer.py`, and switched `build_db.import_roster` to `read_only=True` streaming with `wb.close()`.
- `data/sync/` & `data/paths.py`: extracted `load_snapshot_data` / `diff_snapshot_data` in `data/sync/diff.py` so `apply_sync` opens `snapshot.sqlite` once with `<=20L` helpers; simplified `data/paths.py` with `platformdirs` Path APIs + deduplicated fallback helper.
- Plan: `docs/superpowers/plans/2026-11-12-core-data-critical-fixes-and-hygiene.md`. Full suite: 412 passed.
## [2026-11-25] feat | Booth Thin LAN Client & Embedded Librarian LAN Server
- Replaced local `library.sqlite` assumption in `apps/booth_app` with a 100% Python stdlib LAN client/server architecture (`core/network/`):
  - `core/network/booth_config.py`: JSON `{host, port, token}` config persistence (`DEFAULT_LAN_PORT = 8765`, `DEFAULT_DISCOVERY_PORT = 8766`, `DEFAULT_BOOTH_TOKEN = "123456"`).
  - `core/network/lan_server.py`: `BoothLanServer` (`ThreadingHTTPServer`, HTTP/1.1 keep-alive, `Content-Length`, `X-Booth-Token` verified via `hmac.compare_digest`, single `threading.Lock` around SQLite) serving `/api/health`, `/api/students`, `/api/copies/<barcode>`, `/api/checkout`, `/api/return`.
  - `core/network/lan_client.py`: keep-alive `BoothLanClient` with automatic 1-retry reconnect and graceful offline error dicts.
  - `core/network/lan_discovery.py`: UDP broadcast `LanDiscoveryResponder` & `discover_librarian()`.
- `data/db.py`: added optional `check_same_thread: bool = True` to `get_connection` so `BoothLanServer` worker threads share the Librarian connection safely.
- `apps/librarian_management_app/`: `main.py` starts/stops `BoothLanServer` + `LanDiscoveryResponder` on GUI launch (disable via `LIBRARIAN_LAN_DISABLED=1` or `--cli`; configurable via `LIBRARIAN_LAN_PORT` / `BOOTH_SERVER_TOKEN`), and `LibrarianAdminAdapter.getLanServerInfo()` exposes `{running, ip, port, token}`.
- `apps/booth_app/`: operates as a thin LAN client (`BoothAdapter(client=...)`, `getConnectionStatus`, `configureConnection`, `discoverServer`, LAN status bar & settings dialog) while keeping `BoothAdapter(conn)` for tests.
- Updated `wiki/apps/booth-app.md` and `wiki/architecture/overview.md`; added `tests/test_booth_lan.py` and `tests/test_librarian_lan.py`.

## [2026-11-25] feat | Zero-Click LAN Install, Booth Auto-Rediscovery & Vector App Icons
- **Installer Firewall Automation (`LibrarianManagement` only)**:
  - `packaging/installers/deb/build_deb.sh`: emits `0755` `DEBIAN/postinst` (`ufw`/`firewall-cmd` allow `8765/tcp` and `8766/udp`, `|| true`) and `DEBIAN/prerm` (`remove|purge` guard only).
  - `packaging/installers/rpm/build_rpm.sh`: emits `%post` and `%postun` (`if [ "$1" -eq 0 ]` upgrade guard).
  - `packaging/installers/windows/installer.iss` & `.github/workflows/release.yml`: passes `/DEnableLanFirewall=1` exclusively for `LibrarianManagement`, enabling `PrivilegesRequired=admin` and `[Run]`/`[UninstallRun]` `netsh advfirewall` rules (`profile=private,domain`). `StudentManagement` and `BoothApp` stay `PrivilegesRequired=lowest`.
- **Booth Auto-Rediscovery**: `BoothAdapter(..., auto_discover=True)` probes `discover_librarian(timeout=0.4)` on failed `health()`, swaps to a healthy server, and persists `{host, port}` to `booth_config.json`; `apps/booth_app/qml/Main.qml` adds `lanReconnectTimer` (`interval: 5000`, active only when disconnected and settings dialog closed).
- **Generated Vector App Icons**: Added `assets/icons/{boothapp,librarianmanagement,studentmanagement}.{svg,png,ico,icns}`, `core/shared/mock_qt.py` `apply_app_icon()`, entrypoint calls across all 3 apps, PyInstaller `.spec` (`datas`/`EXE`/`BUNDLE`), `.deb`/`.rpm` hicolor icons, and Windows `SetupIconFile`.
- Added `tests/test_installer_firewall.py`; updated `wiki/architecture/packaging.md` and `wiki/apps/booth-app.md`.

## [2026-11-25] ci | Test-Only GitHub Actions Workflow on `dev`
- Added `.github/workflows/ci.yml` (`CI (Test & Build)`) triggering on `push` (`dev`), `pull_request` (`dev`, `main`), and `workflow_dispatch` with `contents: read` and no release publishing.
- Includes `test` (`ubuntu-24.04` headless `pytest -q`) gating `build-windows` (with live silent install/uninstall verification of `netsh` LAN firewall rules), `build-linux` (`.deb` `dpkg -I`/`dpkg -c` verification), and `build-macos` (`.dmg`), retaining artifacts for 7 days.
- Extended `tests/test_installer_firewall.py` and updated `wiki/architecture/packaging.md`.

## [2026-11-25] feat | Plain-Paper Barcode Label Book Titles & Thai Word-Wrap Renderer
- `core/library/services/label_service.py`: extended `export_label_sheet_pdf` normalization (`_prepare_barcode_items`) for `(copy_id, barcode, title)` tuples and `{"barcode", "title"}` dicts, routed non-ASCII titles via `_has_non_ascii_title` to `label_qt_renderer.export_label_sheet_qt_pdf`, and aligned ASCII wrapping (`_wrap_ascii_title`: 1–4 lines stepping `7.5/6.5/6.0/5.5 pt` with `...` elision, centered in a `32.0 pt` title zone with fixed Code128 bar position and height).
- `core/library/services/label_qt_renderer.py`: Qt `QPdfWriter` + `QPainter` A4 PDF renderer with `pythainlp` `newmm` word-boundary wrapping (1–4 lines stepping `7.5/6.5/6.0/5.5 pt`, `Qt.ElideRight`), vertically centered `32.0 pt` title zone, and uniform Code128-B bar geometry.
- `apps/librarian_management_app/adapters/librarian_admin_adapter.py`: added `_attach_book_titles` in `exportLabelsPdf` to resolve missing book titles from `book_copies` joined with `books`.
- `packaging/librarian_management.spec` & `requirements.txt`: added `pythainlp>=5.0.0` and PyInstaller `collect_all` bundling for `pythainlp` corpus data.
- Updated `wiki/services/library-services.md` (§6).

## [2026-11-25] feat | Librarian LAN Server Status & Live Configuration Settings UI
- `core/network/lan_server_config.py`: added JSON persistence (`default_lan_server_config`, `load_lan_server_config`, `save_lan_server_config`) to `SMTE-LibrarianManagement/lan_server_config.json` with validation/normalization and default fallbacks.
- `core/network/lan_manager.py`: added `LanServiceManager` managing `BoothLanServer` + `LanDiscoveryResponder` lifecycle, env overrides, `OSError` cleanup, and live `apply_config()` restart without leaving partial servers.
- `apps/librarian_management_app/`: `main.py` initializes `LanServiceManager` via `_create_lan_manager()` and stops it on exit; `LibrarianAdminAdapter` adds `getLanConfig()` and `saveAndApplyLanConfig()` while preserving the 4-key `getLanServerInfo()` contract.
- `apps/common_qml/`: added `SettingsLanServerCard.qml` (`qmldir` + `SettingsView.showLanServerCard`, `true` only in Librarian `Main.qml`, `false` in Student Management).
- Updated `wiki/apps/common-qml.md`, `wiki/apps/librarian-management-app.md`, and `wiki/apps/booth-app.md`; added `tests/test_librarian_lan_settings_ui.py` and updated `tests/test_qml_loads.py`.

## [2026-11-25] feat | Booth App System Settings & Connect/Switch Server UI
- `apps/booth_app/adapters/booth_adapter.py`: mixed in `SettingsAdapterMixin` with `SettingsService` injection for `loadSettings()`, `saveSettings()`, `resetSettings()`, and `setAppFont()`.
- `apps/common_qml/`: added `SettingsLanClientCard.qml` (`qmldir`, `SettingsView.showLanClientCard`, `lanConnectionUpdated` signal, `refreshLanClientInfo()`) for inspecting, UDP auto-discovering, and connecting/switching Booth LAN server endpoints.
- `apps/booth_app/qml/Main.qml`: wrapped kiosk UI in `kioskStack` (`StackLayout`) with `btnOpenBoothSettings`, `btnBackToKiosk`, and `boothSettingsView` (`SettingsView` with `showLanClientCard: true`).
- Updated `wiki/apps/common-qml.md`, `wiki/apps/booth-app.md`, `tests/test_qml_loads.py`, and added `tests/test_booth_settings_and_switch_ui.py`.

## [2026-11-25] ci(release) & lint | Release v1.3.0 & LLM Wiki Lint Sync
- Released `v1.3.0` (`debed28`, bumped `1.2.10 -> 1.3.0` via `scripts/bump_version.py 1.3.0` across `VERSION` and `packaging/installers/windows/installer.iss`, cancelled prior `2.0.0` runs, published GitHub Release `SMTE School System v1.3.0`).
- **Wiki Lint & Sync**:
  - Updated `wiki/index.md` summaries for `common-qml`, `librarian-management-app`, and `booth-app` to reflect `SettingsView`, `SettingsLanServerCard`, `SettingsLanClientCard`, LAN architecture, and barcode book titles.
  - Updated `wiki/architecture/overview.md` (`LanServiceManager`, `SettingsLanServerCard.qml`, `SettingsLanClientCard.qml`, `SettingsAdapterMixin`, `getLanConfig()`, `saveAndApplyLanConfig()`).
  - Normalized duplicate/out-of-order section numbering (`1.8`–`1.13`) and documented `SettingsHeader`/`SettingsControlsCard`/`SettingsFooter` sub-components in `wiki/apps/common-qml.md`.

## [2026-11-25] feat | Booth Self-Service Book Search & Shelf Locator
- `core/network/lan_server.py` & `core/network/lan_client.py`: added read-only `GET /api/categories` and `GET /api/books` (with safe `_parse_optional_int` / `_parse_clamped_int` query parsing) plus `BoothLanClient.list_categories()` and `search_books()` returning `[]` safely offline (`861341d`).
- `apps/booth_app/adapters/booth_adapter.py`: added `listCategories()` and `searchBooks(query, category_id=0, limit=50, offset=0)` Qt slots supporting both LAN client and local SQLite `CatalogService` with `_sanitize_for_qml` (`b09f64d`).
- `apps/booth_app/qml/BookSearchView.qml` & `apps/booth_app/qml/Main.qml`: added self-service book search and shelf locator page at `kioskStack` index `2` (`btnOpenBookSearch`, `boothBookSearchView`, `boothBookSearchInput`, `boothCategoryFilter`, `boothBookResultsList`) with responsive card heights, `Typography.applyToItem`, fallback category/shelf badges, and copy availability indicators (`44bd603`).
- Updated `wiki/apps/booth-app.md` and `wiki/log.md`; verified full suite (`465 passed` across `tests/test_booth_lan.py`, `tests/test_booth_adapter_lan.py`, `tests/test_ui_booth.py`, and all existing tests).

## [2026-11-27] feat | Book Database Export & Import System (SQLite + XLSX)
- **`core/shared/db_transfer/`** (new shared primitives):
  - `manifest.py`: canonical JSON SHA-256 digest (`compute_tables_checksum`), `build_manifest`, and `verify_manifest`.
  - `sqlite_io.py`: atomic temp+`os.replace` `write_sqlite_bundle` and hardened `read_sqlite_bundle` (`file:...?mode=ro`, `PRAGMA trusted_schema = OFF;`, `VIEW`/`TRIGGER`/`VIRTUAL TABLE` rejection, domain & SHA-256 verification).
  - `xlsx_io.py`: streaming `write_xlsx_bundle` and bounded `read_xlsx_bundle` (`<= 10 MB` `xl/workbook.xml` zip-bomb check, `read_only=True`).
  - `backup.py`: `create_pre_import_backup` using SQLite online `conn.backup()` (plus `.salt` copy).
- **`core/library/services/book_transfer_service.py`** (new): `export_books_db`, `preview_books_import`, and `apply_books_import` supporting `.sqlite`/`.xlsx` round-trips, `merge` (preserving `on_loan` copies) and guarded `replace` (blocked on active loans, unpaid fines, or active reservations), active-DB/symlink rejection, pre-import backup, and `activity_log` audit recording.
- **Adapter & UI**: `LibrarianAdminAdapter` transfer slots (`exportBooksDatabase`, `previewBooksImport`, `applyBooksImport`), reusable `apps/common_qml/DatabaseTransferCard.qml` (`qmldir`), `SettingsView.showBookTransferCard`, and Librarian `Main.qml` wiring/refresh.
- Updated `wiki/services/library-services.md` (§9) and `wiki/log.md`.

## [2026-12-03] feat | Unified Student Sync Remake, Parser/Precedence Fixes & 10-File Rotating Backup
- **`core/shared/db_transfer/backup.py`**: Added optional `max_backups: Optional[int] = None` and `_prune_old_backups` to `create_pre_import_backup` so callers can retain only the newest `N` pre-import `.sqlite` backups and `.salt` sidecars (existing `max_backups=None` callers unchanged).
- **`core/importers/` (`roster_parser.py`, `aux_sheet_parser.py`, `snapshot_extractor.py`, `build_db.py`, `xlsx_diff_importer.py`)**:
  - Extended `roster_parser.py`: `to_int` for string/float IDs, `"น.ส."` prefix support, `"เด้กหญิง"`/`"เด้กชาย"` typo normalization, `track` cleanup (`"รายชื่อนักเรียน"` and `ม.<g>/<r>` stripping), and Excel/Buddhist-era date normalization.
  - Extracted `extract_workbook_snapshot(wb)` (`snapshot_extractor.py` + `aux_sheet_parser.py`) enforcing authoritative status precedence (`active` latest-term grade sheet > `transfers_out` > `leave_of_absence` unless newer-dated post-term leave/transfer applies; `transferred_out` > `on_leave` unless newer `leave_date`), protecting `full_name` from auxiliary overwrites, preserving `national_id` via `COALESCE`, and emitting warnings for duplicate student IDs, national ID anomalies, and ID-less `ย้ายห้อง` rows.
  - Normalized `academic_year` to CE (`year - 543` if `> 2400`) in `xlsx_diff_importer.py` and `StudentActionDialogs.qml`, and ordered latest enrollments by `(academic_year DESC, semester DESC, id DESC)` in `student_repo.py` and `data/sync/export.py`.
- **`data/migrations/0011_active_class_stats_view.sql`**: Recreated `v_class_statistics` with `WHERE s.status = 'active'` so transferred-out and on-leave students are excluded.
- **`core/student/services/` (`student_sync_service.py`, `student_sync_loader.py`, `student_sync_apply.py`)**: Added unified `preview_student_sync` and `apply_student_sync` supporting `.xlsx`, `snapshot.sqlite`, and `db_transfer` `.sqlite`/`.db` bundles, `"merge"` / `"replace"` modes (with active loan/unpaid fine/active reservation blockers), `"mark_transferred_out"` / `"keep"` missing-student policies, `.xls`/symlink/active-DB guards, and 10-file rotating pre-import backups.
- **Adapter & UI (`LibrarianAdminAdapter`, `Main.qml`, `StudentSyncView.qml`)**: Added `previewStudentSync`/`applyStudentSync` (keeping backward-compatible `previewSync`/`applySync`), remade `StudentSyncView.qml` with `FileDialog`, `missingPolicyCombo`, category filter chips (`ทั้งหมด`, `เปลี่ยนสถานะ`, `ย้ายห้อง-อัปเดต`, `นักเรียนใหม่`, `ไม่มีในไฟล์`), preview invalidation on input/policy changes, and `ActionFeedbackBanner` backup path + anomaly warnings.
- Updated `wiki/services/sync-service.md`, `wiki/services/excel-diff-importer.md`, `wiki/apps/librarian-management-app.md`, `wiki/database/schema.md`, and `wiki/log.md`.

## [2026-12-03] ui | Compact Resizable Dropdown Sidebar & Wrapped Librarian Views
- **Modular Collapsible/Resizable Sidebar (`apps/librarian_management_app/qml/components/`)**: Extracted `SidebarNav.qml`, `SidebarGroup.qml`, and `SidebarNavItem.qml` with compact `236px` default width, drag-to-resize edge handle (`sidebarResizeHandle`, `196px`–`380px`, double-click reset), `btnToggleSidebar` slim icon rail (`~60px`) with hover tooltips, and two accordion dropdown groups (**จัดการหนังสือ** & **ตั้งค่าระบบ**) with auto-expand on child navigation.
- **Wrapped Circulation & Book Status Page (`CirculationAndStatusView.qml`, stack `1`)**: Unified `CirculationDeskView`, `ActiveLoansView`, and `FinesManagementView` into one segmented-tab page (`subTabDesk`, `subTabLoans`, `subTabFines`) with live count badges.
- **Focused Setting Pages & Student Snapshot Export**: Split **Font Settings** (`SettingsView`, stack `8`), **LAN Server Settings** (`LanServerSettingsView`, stack `2`), **Database Export/Import** (`BookTransferSettingsView`, stack `4`), **Student Export/Import/Sync** (`StudentSyncView`, stack `3` + `LibrarianAdminAdapter.exportStudentSnapshot`), and **Audit Log** (`AuditLogView`, stack `5`).
- Added `tests/test_ui_librarian_sidebar_redesign.py` and updated `wiki/apps/librarian-management-app.md` and `wiki/log.md`.

## [2026-12-03] feat | Crash, Qt/QML & Error Logging Upgrade (`35ea98e`, `bee82c7`, `588c952`)
- **Core Logging, Crash Hooks & Diagnostics (`35ea98e`)**:
  - `core/shared/app_logging.py`: configures rotating `app.log` (`1 MB`, `3` backups) on `smte` and `apps`/`core`/`data` namespaces, guards `sys.stderr is None` in frozen builds, and adds `install_qt_logging(engine)` and `log_exception()`.
  - `core/shared/crash_hooks.py`: adds `enable_faulthandler()` (`crash.log`), `install_exception_hooks()` (`sys.excepthook` & `threading.excepthook` -> `smte.crash`), `install_qt_message_handler()` (`qInstallMessageHandler`), and `connect_qml_engine_warnings()` (`QQmlEngine.warnings` -> `smte.qt`).
  - `core/shared/log_diagnostics.py`: adds cross-platform `read_diagnostic_logs()` (`app.log` tail + `crash.log` excerpt), `get_log_paths()`, and `open_log_folder()` (`os.startfile` / `open` / `xdg-open` with `QDesktopServices` fallback).
- **App Wiring, Diagnostic Slots & Adapter/LAN Logging (`bee82c7`)**:
  - Wired `setup_app_logging` and `install_qt_logging(engine)` across `SMTE-LibrarianManagement`, `SMTE-StudentManagement`, and `SMTE-Booth` (`apps/*/main.py`).
  - Extended `core/shared/settings_adapter_mixin.py` with `getLogInfo()`, `getSystemLogs(maxLines=200, errorsOnly=False)`, and `openLogFolder()`, setting `log_app_name` on `LibrarianAdminAdapter`, `StudentAdminAdapter`, and `BoothAdapter`.
  - Added `smte.librarian`, `smte.student`, `smte.student.importer`, `smte.booth`, and `smte.lan` exception/warning logging, including HTTP `500` unhandled exception capture in `core/network/lan_server.py` (`do_GET` / `do_POST`).
- **In-App System/Crash Log Viewer & Settings Diagnostics Card (`588c952`)**:
  - `apps/common_qml/`: added `SystemLogPanel.qml` (`qmldir`, `crashAlertBanner` / `crashExcerptText`, `severityBadge`, `chkErrorsOnly`, `btnRefreshSystemLogs`, `btnOpenLogFolder`), integrated into tabbed `AuditLogView.qml` (`tabAuditLogs` / `tabSystemLogs`), and added `settingsDiagnosticsCard` (`settingsLogPathText`, `btnSettingsOpenLogFolder`) to `SettingsView.qml`.
- **Verification & Wiki**: Added `tests/test_crash_logging.py`, `tests/test_app_logging_wiring.py`, and `tests/test_ui_system_logs.py` (full suite verified on `dev`: `548 passed in 60.01s`); updated `wiki/apps/common-qml.md`, `wiki/apps/booth-app.md`, `wiki/apps/librarian-management-app.md`, `wiki/apps/student-management-app.md`, and `wiki/log.md`.

## [2026-12-03] feat | Rust-Style Result & Qt `@Slot` Crash Guards (`a3a9f7a`, `7df1900`, `3bb7938`)
- **Boundary Guard Primitives (`a3a9f7a`)**: Added `core/shared/result_guards.py` providing `@catch_result` (converts unexpected service exceptions into logged `Result.fail(...)` and emits `WARNING` on `Err`), Qt slot guards `@safe_slot_result`, `@safe_slot_list`, `@safe_slot_dict`, `@safe_slot_bool`, `@safe_slot_int`, `@safe_slot_void` (`safe_slot_value`), and `inspect_qt_slot_safety` MRO/decorator-order checker.
- **Service-Layer `@catch_result` Coverage (`7df1900`)**: Guarded **55/55** public `Result`-returning functions/methods across `core/library/services/`, `core/student/services/`, and `core/shared/settings_service.py`.
- **Qt Adapter `@safe_slot_*` Coverage (`3bb7938`)**: Guarded **85/85** Qt `@Slot` methods directly beneath `@Slot(...)` across `SettingsAdapterMixin` (7), `LibrarianAdminAdapter` (50), `StudentAdminAdapter` (17), and `BoothAdapter` (11) so QML never receives silent crash `undefined` or unhandled C++/Qt exceptions.
- **Verification & Wiki**: Added `tests/test_safe_boundaries.py`, `tests/test_service_crash_guards.py`, and `tests/test_adapter_crash_guards.py` (full suite verified on `dev`: `580 passed in 59.15s`); updated `wiki/architecture/result-type.md`, `wiki/apps/librarian-management-app.md`, `wiki/apps/student-management-app.md`, `wiki/apps/booth-app.md`, and `wiki/log.md`.

## [2026-12-03] docs | LLM Wiki Consolidation for Logging, Diagnostics & Crash Guards
- Added `wiki/architecture/logging-and-diagnostics.md` consolidating per-app OS log directories, `app.log`/`crash.log` lifecycle, `sys/threading.excepthook`, `faulthandler`, `qInstallMessageHandler`/`QQmlEngine.warnings`, `SettingsAdapterMixin` slots, and `SystemLogPanel`/`SettingsView` UI controls.
- Updated `wiki/index.md`, `wiki/architecture/overview.md`, `wiki/services/library-services.md`, `wiki/services/student-service.md`, and `wiki/log.md` to index `logging-and-diagnostics.md`, `SystemLogPanel`, `@catch_result`/`@safe_slot_*` crash-boundary invariants, plus the collapsible/resizable sidebar and unified Student Sync in `wiki/index.md`.

## [2026-12-03] ci(release) | Release v1.3.3
- Bumped version `1.3.2 -> 1.3.3` via `scripts/bump_version.py 1.3.3` (`VERSION` and `packaging/installers/windows/installer.iss`), verified full suite (`580 passed in 74.82s`), committed on `dev`, pushed `dev`, and merged into `main` to trigger `.github/workflows/release.yml` for `v1.3.3`.

## [2026-12-03] fix(packaging) | Bundle Librarian QML `components/` in PyInstaller Spec
- Diagnosed Linux v1.3.3 `app.log` launch failure (`Main.qml:6:1: "components": no such directory`) captured by the new `smte.qt` / `smte.librarian` crash hooks.
- Added `('../apps/librarian_management_app/qml/components/*.qml', 'apps/librarian_management_app/qml/components')` to `packaging/librarian_management.spec` and added `test_pyinstaller_specs_bundle_all_qml_assets()` in `tests/test_spec_exclusions.py` verifying every `.qml`/`.js`/`qmldir` file across all 3 apps matches its spec's `datas` globs.
- Updated `wiki/architecture/packaging.md` and `wiki/log.md`.

## [2026-12-03] fix(export) | Auto-Append Missing Save Extension on Export
- Diagnosed Linux v1.3.3 `app.log` `13:31–13:32` (`LibrarianAdminAdapter.exportBooksDatabase returned error: Unsupported output extension`): GTK/Qt `SaveFile` `FileDialog` returned extensionless paths when users omitted `.sqlite`/`.xlsx`.
- Set `defaultSuffix` on `DatabaseTransferCard.qml` (`exportFileDialog`) and `StudentSyncView.qml` (`exportStudentDialog`), normalized extensionless `acceptExportPath` inputs in QML, and auto-appended `allowed_exts[0]` for extensionless non-dir/non-symlink paths in `_validate_output_path` (`librarian_admin_adapter.py`, `student_admin_adapter.py`) while keeping wrong extensions (`.txt`, `.sh`) rejected.
