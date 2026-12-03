# School Project Architecture Overview

## 1. System Topology
The system consists of three independent desktop GUI applications written in **Python 3.14** and **PySide6 (Qt Quick / QML)**, backed by local **SQLite** databases:

```mermaid
graph TD
    SM[Student Management App] -->|Exports Snapshot| SS[(snapshot.sqlite)]
    SS -->|Air-Gapped Import via USB/LINE| LM[Librarian Management App]
    LM -->|Embedded HTTP/1.1 LAN API + UDP Discovery| BA[Self-Service Booth Kiosk App]
    SM -->|Local DB| SDB[(student.sqlite)]
    LM -->|Local DB + threading.Lock| LDB[(library.sqlite)]
```

### The Three Applications:
1. **Student Management App (`apps/student_management_app`)**:
   - Manages student records, enrollments, classroom assignments, yearly promotions, and Excel imports.
   - Authoritative source for student identities.
   - Exports signed/checksummed `snapshot.sqlite` for the library system.
2. **Librarian Management App (`apps/librarian_management_app`)**:
   - Manages book catalog, barcode printing (A4 PDF label sheets), active loans, overdue fines, and categories.
   - Ingests student snapshot diffs from Student Management and monthly `.xlsx` rosters.
   - Hosts an embedded stdlib HTTP/1.1 keep-alive server (`BoothLanServer`, default port `8765`) and UDP discovery responder (`LanDiscoveryResponder`, default port `8766`) managed by `LanServiceManager` (`lan_server_config.json`) on a `check_same_thread=False` SQLite connection guarded by a `threading.Lock`, exposing `getLanServerInfo()`, `getLanConfig()`, and `saveAndApplyLanConfig()` via `LibrarianAdminAdapter` (live UI in `SettingsLanServerCard.qml`).
3. **Self-Service Booth Kiosk (`apps/booth_app`)**:
   - High-speed student checkout and return station.
   - Designed for barcode scanner inputs and touch screens on separate LAN PCs.
   - Operates as a zero-dependency thin LAN client (`BoothLanClient` + `discover_librarian()` + `booth_config.json`) communicating with `Librarian Management App` (no local SQLite DB in LAN mode; `BoothAdapter(conn)` preserved for tests), with `SettingsAdapterMixin` visual settings and `SettingsView` (`SettingsLanClientCard.qml`) + `LanSettingsDialog.qml` for switching/reconnecting servers.

---

## 2. Layered Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   QML Presentation Layer                 │
│  - Main.qml                                              │
│  - apps/common_qml/ (SettingsView, StyledDialog/Button/Inputs)│
│  - apps/<app>/qml/views/ (Modular Views)                 │
│  - apps/<app>/qml/dialogs/ (Action Dialogs)              │
└────────────────────────────┬─────────────────────────────┘
                             │ PySide6 @Slot / Signal
┌────────────────────────────▼─────────────────────────────┐
│                     UI Adapters Layer                    │
│  - StudentAdminAdapter, LibrarianAdminAdapter, BoothAdapter│
│  - @safe_slot_* crash guards, JSON & _sanitize_for_qml   │
└────────────────────────────┬─────────────────────────────┘
                             │ Returns Result[T, E] (@catch_result)
┌────────────────────────────▼─────────────────────────────┐
│                    Core Services & Network                 │
│  - StudentService, EnrollmentService                     │
│  - CatalogService, LoanService, FineService              │
│  - core/network/: BoothLanServer, BoothLanClient, Manager│
│  - xlsx_diff_importer, build_db, roster_parser           │
└────────────────────────────┬─────────────────────────────┘
                             │ SQL Queries / Transactions
┌────────────────────────────▼─────────────────────────────┐
│                   Data & Persistence Layer               │
│  - student_repo, book_repo, loan_repo, log_repo          │
│  - SQLite with FTS5 trigram + PRAGMA encryption          │
└──────────────────────────────────────────────────────────┘
```

---

## 3. Key Design Principles
1. **Single Source of Truth**: Student master data originates in Student Management and syncs to Library via snapshot diffs.
2. **Crash-Proof QML**: Adapters sanitize all database rows with `_sanitize_for_qml` to prevent null-role crashes and undefined type mismatches in QML bindings.
3. **Rust-Style `Result[T, E]` & Crash Guards**: Public `Result` service functions use `@catch_result` (55/55) and Qt adapter `@Slot`s use `@safe_slot_*` (85/85) via `core/shared/result_guards.py` alongside `app.log`/`crash.log`/Qt message hooks (`core/shared/app_logging.py`, `crash_hooks.py`).
4. **Offline-First & Air-Gapped**: Core registry, circulation, and student sync work 100% offline with zero cloud dependencies; optional remote ISBN metadata providers fail softly when offline.
