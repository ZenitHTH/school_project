---
owners:
  - launcher.py
  - requirements.txt
  - pytest.ini
  - scripts/bump_version.py
  - scripts/capture_ui.py
  - scripts/diagnose_chulabook.py
  - scripts/seed_demo.py
  - doc/
  - tests/
last_synced: b260b0c
---

# Tooling, Scripts, Testing & Historical Docs

## 1. Runtime Dependencies & Config
- **`requirements.txt`**:
  - `PySide6>=6.5.0` (Qt Quick/QML desktop UI + `QPdfWriter`/`QPainter` barcode renderer)
  - `openpyxl>=3.1.0` (streaming `.xlsx` roster import & transfer bundles)
  - `platformdirs>=3.0.0` (per-OS app data & log directory resolution in `data/paths.py`)
  - `pytest>=7.0.0` (test runner)
  - `pythainlp>=5.0.0` (Thai `newmm` word-boundary wrapping for barcode titles)
  - *Note*: No ReportLab, Pillow, `python-barcode`, or HTTP client packages are required — PDF 1.4, Code128-B, HTTP/1.1 LAN client/server, and UDP discovery are stdlib-only.
- **`pytest.ini`**: Sets `pythonpath = .`. Run headless with `.venv/bin/pytest tests/ -q --tb=short -rx`.
- **`tests/conftest.py`**: Autouse isolation guards added during the 65/65 test overhaul:
  - Defaults `QT_QPA_PLATFORM=offscreen` via `setdefault`.
  - Redirects `core.shared.settings_service.DEFAULT_STORAGE_PATH` and `platformdirs.user_{data,log}_path` into `tmp_path` so tests never touch `~/.school_project/settings.json` or OS app directories.
  - Blocks non-loopback TCP `socket.socket.connect` calls (permits loopback `127.0.0.1`/`::1`, `0.0.0.0`, `255.255.255.255`, and UDP) so live external sites (e.g. `naiin.com`) cannot be hit during tests.
- **`launcher.py`**: Dev/source unified app launcher (CLI: `python launcher.py student|librarian|booth`; GUI: Qt Widgets selector with console fallback if `PySide6` is missing).

---

## 2. Utility Scripts (`scripts/`)

| Script | Dependencies | Purpose |
|---|---|---|
| `scripts/bump_version.py` | `core.shared.version` | Bumps/sets `VERSION` and syncs `packaging/installers/windows/installer.iss` (`--dry-run`, `--force`); aborts on duplicate `v<ver>` git tags. See [[wiki/architecture/packaging|Packaging]]. |
| `scripts/diagnose_chulabook.py` | **Stdlib only** | Layer-by-layer probe for school PCs (proxy env vars -> DNS -> TLS/CA store -> `GET api.chulabook.com/products?search=<isbn>&limit=5`). See [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]. |
| `scripts/capture_ui.py` | `PySide6`, `data.{db,migrate}`, `book_repo`, `LibrarianAdminAdapter` | Offscreen screenshot harness saving PNGs to `ui_screenshots/`; drives `librarianStack` indices `0, 6, 1, 7` and invokes QML methods (`initGeneratorPage`, `updateGenPreview`, `executeGenerateAndSave`, `loadCategoriesList`, `openRenameCategoryDialog`, `requestDeleteCategory`). |
| `scripts/seed_demo.py` | `data.{db,migrate}` | **Smoke check only** — opens `:memory:`, applies migrations, inserts 3 sample students, prints them, and closes. Does **not** persist any database file. |

---

## 3. Test Suite Map (65 `tests/test_*.py` files)

| Category | Key Test Files |
|---|---|
| **Architecture & Crash Guards** | `test_result_type.py`, `test_safe_boundaries.py`, `test_service_crash_guards.py`, `test_adapter_crash_guards.py`, `test_crash_logging.py`, `test_app_logging_wiring.py` |
| **Security & Packaging** | `test_security_adapters.py`, `test_security_rce.py`, `test_spec_exclusions.py` (verifies PyInstaller QML glob coverage), `test_installer_firewall.py`, `test_linux_env.py`, `test_bundled_fonts.py`, `test_version_bump.py`, `test_file_locations.py`, `test_clean_and_memory_launch.py` |
| **Database, Migrations & Search** | `test_migrations.py`, `test_repositories.py`, `test_trigram_migration.py`, `test_search_algorithm.py`, `test_id_jump_repro.py` |
| **Student, Importers & Sync** | `test_student_service.py`, `test_importers.py`, `test_xlsx_diff_importer.py`, `test_student_sync_service.py`, `test_sync.py`, `test_sync_edge_cases.py` |
| **Library, ISBN & Barcode** | `test_loan_service.py`, `test_all_services_comprehensive.py`, `test_barcode_and_disposed.py`, `test_book_without_isbn.py`, `test_repro_catalog_edge_cases.py`, `test_isbn_service.py`, `test_isbn_logging.py`, `test_isbn_series_title_cleaning.py`, `test_isbn_duplicate_and_form_clear.py`, `test_chulabook_provider.py`, `test_chulabook_service.py`, `test_nain_provider.py` |
| **DB Transfer** | `test_db_transfer_core.py`, `test_book_transfer_service.py`, `test_book_transfer_adapter.py` |
| **LAN Protocol & Adapters** | `test_booth_lan.py`, `test_librarian_lan.py`, `test_booth_adapter_lan.py`, `test_adapters.py` |
| **QML UI & Typography Invariants** | `test_qml_loads.py`, `test_ui_student.py`, `test_ui_student_modernization.py`, `test_ui_librarian.py`, `test_ui_librarian_sidebar_redesign.py`, `test_ui_barcode_generator_fields.py`, `test_ui_isbn_scanning.py`, `test_ui_chulabook_detection.py`, `test_ui_db_transfer.py`, `test_ui_booth.py`, `test_booth_settings_and_switch_ui.py`, `test_librarian_lan_settings_ui.py`, `test_ui_settings_view.py`, `test_ui_system_logs.py`, `test_ui_text_and_dropdown_alignment.py`, `test_ui_overlap_and_layout.py`, `test_ui_responsive_delegates.py`, `test_ui_adversarial_scaling.py`, `test_placeholder_and_settings_persistence.py`, `test_adversarial_settings_and_placeholders.py` |

*(Test fixtures for remote ISBN providers live under `tests/fixtures/chulabook/` and `tests/fixtures/nain/`.)*

---

## 4. Historical Design Docs & Root Notes
- **`doc/` (superseded legacy specs — consult `wiki/` first)**:
  - `doc/design_doc.md` — original Student Manager vision
  - `doc/application_layer_design.md` — early domain/service split
  - `doc/database_layer_design.md` — early Library DB design
  - `doc/ui_layer_design.md` — early multi-app UI sketch
  - `doc/book_barcode_generation.md` — early barcode workflow spec
  - `doc/student_search_algorithm.md` — original Thai FTS5 search design
  - `doc/file_locations_design.md` — OS path matrix notes
- **`docs/superpowers/`**: dated implementation plans (`plans/`, 25 files) and design specs (`specs/`, 6 files).
- **`ubuntu-linuxmint-qt-problem.md`**: root-cause analysis behind Linux `EXCLUDE_BINARIES` and `apps/common_linux_env.py`.
- **`README.md`**, **`AGENTS.md`**, **`CLAUDE.md`**: repo entrypoints and AI agent invariants.

## Known Caveats / Code Drift
- **Strict `xfail` Bug Checklist (28 tests across `tests/`, baseline `585 passed, 28 xfailed`)**:
  - *DB / Transfer / Security (6)*: `data/db.py:175` duplicate `backups/<db>.salt` (`test_file_locations.py`); `data/db.py:127` `.pin_hash` re-minting (`test_migrations.py`); `sqlite_io.py:135` missing `required_tables` check (`test_db_transfer_core.py`); `xlsx_io.py:50` `sheet*.xml` zip-bomb gap (`test_db_transfer_core.py`); `settings_service.py` out-of-range `font_size`/`ui_scale` (`test_adversarial_settings_and_placeholders.py`); `book_transfer_service.py:234` `replace` wiping returned loans/paid fines — deferred policy decision (`test_book_transfer_service.py`).
  - *Repos / Student / Sync / Importers (13)*: `book_repo.update_book` missing ISBN uniqueness (`test_repositories.py`); `book_repo.get_copy_by_barcode` ISBN fallback missing `b.active = 1` (`test_repositories.py`); `student_repo.change_student_id` & `StudentService.change_student_id` phantom audit for missing `old_id` (`test_repositories.py`, `test_student_service.py`); `enrollment_service.promote_students` graduating unexpected grades (`test_student_service.py`); `student_sync_apply._refresh_aux_tables` wiping aux tables on SQLite replace (`test_student_sync_service.py`); `preview_student_sync` `target_status` mismatch for `keep` in replace mode (`test_student_sync_service.py`); `build_db.import_roster` `FK=OFF` orphaning active loans (`test_importers.py`); `xlsx_diff_importer` duplicate `student_id`s & missing `student_name_changes` audit (`test_xlsx_diff_importer.py`); `data/sync/export.py:123` uncommitted `sync.export` log (`test_sync.py`); `data/sync/diff.py` `max(id)` vs `(academic_year, semester, id)` ordering (`test_sync_edge_cases.py`); `data/sync/{export,apply}.py` dropping `seq_no` & historical enrollments (`test_sync_edge_cases.py`).
  - *Library / LAN (6)*: `fine_service.assess_lost_book` on returned loan (`test_all_services_comprehensive.py`); `catalog_service.mark_copy` un-disposing `disposed` (`test_barcode_and_disposed.py`); `BoothLanClient.is_database_empty()` returning `False` offline, `_list_payload` masking service failures as `200 ok=True []`, `_get_list` swallowing errors, and `LanDiscoveryResponder` serving unsigned bare replies when token is set (`test_booth_lan.py`).
  - *QML / UI (3)*: `BarcodeGeneratorView.qml:354` & `BookActionDialogs.qml:226` calling sync `fetchIsbnMetadata` (`test_ui_isbn_scanning.py`); `StudentDetailView.qml` `selectedStudent !== null` treating `undefined` as selected (`test_ui_student.py`); `BulkPromotionView.qml:44` hardcoded BE `2567->2568` (`test_ui_student.py`).
- `scripts/seed_demo.py` does not accept a DB path or persist data (only writes to `:memory:`).
- `scripts/capture_ui.py` directly invokes Librarian QML method names and stack indices; verify against `apps/librarian_management_app/qml/Main.qml` if run after UI refactors.
- `tests/test_ui_librarian.py` and `test_ui_student_modernization.py` require `QQmlComponent` standalone instantiation for Repeater/ListView delegate geometry checks under this PySide6 build.

## Related Pages
- [[wiki/index|LLM Wiki Index]]
- [[wiki/architecture/overview|System Architecture & Topology]]
- [[wiki/architecture/packaging|Cross-Platform Desktop Packaging]]
- [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]]
- [[wiki/architecture/logging-and-diagnostics|Logging, Crash Capture & System Diagnostics]]
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
