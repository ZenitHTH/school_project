---
owners:
  - wiki/
  - AGENTS.md
  - CLAUDE.md
last_synced: 9455b80
---

# LLM Wiki Index — School Project (SMTE)

Welcome to the internal, persistent knowledge base for the **School Project (SMTE)**.
This wiki synthesizes all architecture, database schemas, core business logic, UI adapters, shared components, and developer tooling into concise, interlinked pages. Consult these pages first before scanning raw source files.

> **Version**: `1.3.3` (`VERSION`) | **Baseline**: branch `dev`, HEAD `9455b80` (+ Book Registration / Edit / Duplicate-ISBN fixes synced)

---

## 🏛️ Architecture & Cross-Cutting Infrastructure
- [[wiki/architecture/overview|System Architecture & Topology]] — Full layered flowchart linking `apps` -> `network` -> `core` -> `shared` -> `data` -> SQLite.
- [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]] — `core/network/` HTTP/1.1 keep-alive endpoints, UDP HMAC discovery, `X-Booth-Token` auth, `db_lock`, config files, env overrides, and firewall ports (`8765/tcp`, `8766/udp`).
- [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]] — `Result[T, E]`, `Result.success/fail` vs `Ok/Err` split, `@catch_result` (55/55 services), and `@safe_slot_*` (85/85 Qt slots).
- [[wiki/architecture/logging-and-diagnostics|Logging, Crash Capture & System Diagnostics]] — Rotating `app.log`, `crash.log` (`faulthandler`), Qt/QML hooks, `smte.*` namespaces, and `SystemLogPanel` diagnostics.
- [[wiki/architecture/packaging|Cross-Platform Desktop Packaging]] — PyInstaller specs, `launcher.py`, Linux `EXCLUDE_BINARIES`, `pythainlp` data bundling, 4 native OS installers, LAN firewall rules, CI/CD workflows, and `scripts/bump_version.py`.
- [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]] — `requirements.txt`, `pytest.ini`, `launcher.py`, `scripts/*` (incl. `seed_demo.py` `:memory:` caveat), grouped map of all 65 `tests/test_*.py` files, and historical `doc/` index.

---

## 🗄️ Database & Data Layer
- [[wiki/database/schema|SQLite Schema & Migrations]] — Verified tables, FTS5 trigram virtual tables, `v_class_statistics` (`0011`), indexes (`0009`/`0010`), full `0001..0012` migration catalog (incl. `0012_isbn_cache.sql`), plus bundle `transfer_manifest`.
- [[wiki/database/repositories|Repositories & Data Layer]] — `data/repositories/*` (incl. `book_repo.py` split into `_book_{categories,copies,queries}.py`), `data/db.py`, `data/migrate.py`, `data/paths.py`, `core/shared/db_transfer/*`, and backup helper comparison.
- [[wiki/database/encryption-and-security|Encryption & Security]] — SQLCipher / stdlib fallback, PBKDF2 PIN hashing & `.pin_hash`/`.salt` sidecars, brute-force lockout, and read-only `trusted_schema = OFF` bundle guards.
- [[wiki/database/student-search-fts5|FTS5 Trigram Search Algorithm]] — Trigram tokenization on full names, grade/room shorthand, ID suffix matching, and national ID exclusion.

---

## ⚙️ Services & Business Logic
- [[wiki/services/student-service|Student & Enrollment Services]] — Status transition state machine (`LEGAL_STATUS_TRANSITIONS`), class promotions, ID renumbering with cascade, and `search_parser`.
- [[wiki/services/library-services|Catalog, Loans & Reservations Services]] — `LibraryPolicy`, `CatalogService`, `LoanService`, `ReservationService`, and `book_transfer_service` *(fine/billing/payment system removed)*.
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]] — 5-provider ISBN fallback chain (`isbn_http`, `isbn_parsers`, `isbn_providers`), ChulaBook detector, security guards, stdlib PDF 1.4 Code128-B, and Qt `QPdfWriter` + `pythainlp` `newmm` renderer.
- [[wiki/services/excel-diff-importer|Excel Diff Roster Importer]] — `xlsx_validator`, `roster_parser`, `aux_sheet_parser`, `snapshot_extractor`, `xlsx_diff_importer`, and `build_db`.
- [[wiki/services/sync-service|Air-Gapped Sync, Unified Student Sync & Snapshot Export]] — Unified `.xlsx` / `snapshot.sqlite` / `db_transfer` sync, 10-file rotating backups, hash verification, and legacy `data/sync/*`.

---

## 🖥️ Applications & QML UI Layer
- [[wiki/apps/common-qml|Common QML Components Library]] — Shared components (`Styled*`, `StatusBadge`, `SurfaceCard`, `LabeledField`, `EmptyStateView`, `AppFileDialog`, `PaginationBar`, `AuditLogView`, `SystemLogPanel`, `ActionFeedbackBanner`, `FirstLaunchDialog`, `SettingsView`, `SettingsLanServerCard`, `SettingsLanClientCard`, `DatabaseTransferCard`), `AdapterHelper.js`, `Theme.js`, `Typography.js`.
- [[wiki/apps/student-management-app|Student Management App]] — Tab 0–6 views, dialogs, `StudentAdminAdapter`, `roster_import_helper.py`, and `path_validation`.
- [[wiki/apps/librarian-management-app|Librarian Management App]] — Collapsible/resizable sidebar (`SidebarNav`), wrapped `CirculationAndStatusView`, `BookRegistrationView` & `BarcodePrintStudioView`, `StudentSyncView`, LAN server settings, and `LibrarianAdminAdapter` (split into `adapter_helpers` + 3 mixins).
- [[wiki/apps/booth-app|Self-Service Kiosk Booth App]] — Dual-mode `BoothAdapter` (thin LAN client + legacy SQLite test mode), `BookSearchView`, `LanSettingsDialog`, `SettingsLanClientCard`, and auto-rediscovery.

---

## 📖 Reference & Maintenance
- [[wiki/glossary|Domain Glossary & Shared Conventions]] — Status enums, barcode/ISBN/CE-BE formats, Thai UI/error literals (`ลืมเปลี่ยนภาษา`), `log_app_name`, `objectName`, and Result API split.
- [[wiki/log|Wiki Revision Log]] — Recent maintenance entries (older 2026 entries rotated to [[wiki/logs/archive-2026|2026 Archive]]).
- **Historical Design Docs (`doc/`)**: Older superseded specs (`design_doc.md`, `application_layer_design.md`, `database_layer_design.md`, `ui_layer_design.md`, `book_barcode_generation.md`, `student_search_algorithm.md`, `file_locations_design.md`). Consult `wiki/` first.
