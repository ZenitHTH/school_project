---
owners:
  - apps/student_management_app/main.py
  - apps/librarian_management_app/main.py
  - apps/booth_app/main.py
  - launcher.py
  - core/shared/result.py
  - core/shared/result_guards.py
last_synced: d995b7f
---

# School Project Architecture Overview

## 1. System Topology
The system consists of three independent desktop GUI applications written in **Python 3.14** (CI test runner: Python 3.12) and **PySide6 (Qt Quick / QML)**, backed by local **SQLite** databases:

```mermaid
flowchart TD
    subgraph UI["QML Presentation Layer"]
        SM_UI["Student Management App\n(apps/student_management_app/qml)"]
        LM_UI["Librarian Management App\n(apps/librarian_management_app/qml)"]
        BA_UI["Booth Kiosk App\n(apps/booth_app/qml)"]
        CQ["apps/common_qml/\n(Shared Widgets, Theme.js,\nTypography.js, AdapterHelper.js)"]
    end

    subgraph AD["UI Adapters Layer (Qt @Slot / @safe_slot_*)"]
        SM_AD["StudentAdminAdapter\n(+ roster_import_helper)"]
        LM_AD["LibrarianAdminAdapter\n(+ catalog/circulation/lan_config mixins)"]
        BA_AD["BoothAdapter\n(LAN client or legacy SQLite)"]
        MIX["SettingsAdapterMixin\n(settings + diagnostics slots)"]
    end

    subgraph NET["LAN Transport Layer (core/network/)"]
        LAN_C["BoothLanClient +\ndiscover_librarian (UDP 8766)"]
        LAN_S["LanServiceManager +\nBoothLanServer (HTTP 8765) +\nLanDiscoveryResponder"]
    end

    subgraph CORE["Core Services & Importers (@catch_result)"]
        STU["core/student/\n(StudentService, EnrollmentService,\nstudent_sync_*)"]
        IMP["core/importers/\n(xlsx_validator, roster_parser,\nsnapshot_extractor, xlsx_diff_importer, build_db)"]
        LIB["core/library/\n(CatalogService, LoanService, FineService,\nReservationService, book_transfer_service)"]
        ISBN["ISBN & Labels\n(IsbnLookupService, isbn_{http,parsers,providers},\nchulabook_service, label_service, label_qt_renderer)"]
    end

    subgraph SHARED["Shared Infrastructure (core/shared/)"]
        RES["result.py + result_guards.py +\npath_validation.py"]
        LOG["app_logging.py + crash_hooks.py +\nlog_diagnostics.py + log_service.py"]
        SET["settings_service.py + version.py +\nqt_compat.py (mock_qt shim)"]
        DBT["db_transfer/\n(manifest, sqlite_io, xlsx_io, backup)"]
    end

    subgraph DATA["Data & Persistence Layer (data/)"]
        REPOS["data/repositories/* (book_repo split) +\ndata/sync/{export,diff,apply}.py"]
        DB["data/db.py + data/migrate.py +\ndata/paths.py (migrations 0001..0012)"]
        SDB[("student.sqlite")]
        SNAP[("snapshot.sqlite /\n.xlsx / db_transfer")]
        LDB[("library.sqlite\n(check_same_thread=False + db_lock)")]
    end

    SM_UI --> CQ
    LM_UI --> CQ
    BA_UI --> CQ
    SM_UI --> SM_AD
    LM_UI --> LM_AD
    BA_UI --> BA_AD
    SM_AD --> MIX
    LM_AD --> MIX
    BA_AD --> MIX

    BA_AD -->|"LAN mode (default)"| LAN_C
    LAN_C -->|"HTTP/1.1 + X-Booth-Token\nUDP HMAC discovery"| LAN_S
    LAN_S --> LIB
    LAN_S --> STU

    SM_AD --> STU
    SM_AD --> IMP
    LM_AD --> LIB
    LM_AD --> ISBN
    LM_AD --> STU
    BA_AD -.->|"legacy conn mode (tests)"| LIB

    STU --> SHARED
    IMP --> DBT
    LIB --> DBT
    MIX --> SET
    MIX --> LOG
    CORE --> RES

    STU --> REPOS
    IMP --> REPOS
    LIB --> REPOS
    REPOS --> DB
    DB --> SDB
    DB --> LDB
    SM_AD -->|"Air-gapped export"| SNAP
    SNAP -->|"USB / LINE import"| LM_AD
```

### The Three Applications
1. **[[wiki/apps/student-management-app|Student Management App]] (`apps/student_management_app`)**:
   - Manages student records, enrollments, classroom assignments, yearly promotions, and Excel imports.
   - Authoritative source for student identities.
   - Exports `snapshot.sqlite` for air-gapped transfer to the library system.
2. **[[wiki/apps/librarian-management-app|Librarian Management App]] (`apps/librarian_management_app`)**:
   - Manages book catalog, barcode printing (A4 PDF label sheets), active loans, overdue fines, and categories.
   - Ingests student snapshot diffs (`snapshot.sqlite`, `db_transfer` bundles) and monthly `.xlsx` rosters.
   - Hosts an embedded stdlib HTTP/1.1 keep-alive server (`BoothLanServer`, default port `8765`) and UDP discovery responder (`LanDiscoveryResponder`, default port `8766`) managed by `LanServiceManager` on a `check_same_thread=False` SQLite connection guarded by a `threading.Lock` — see [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]].
3. **[[wiki/apps/booth-app|Self-Service Kiosk Booth App]] (`apps/booth_app`)**:
   - High-speed student checkout/return station and self-service book search.
   - Operates as a zero-dependency thin LAN client (`BoothLanClient` + `discover_librarian()` + `booth_config.json`) with no local SQLite DB in LAN mode (`BoothAdapter(conn)` preserved for tests).

---

## 2. Key Design Principles
1. **Single Source of Truth**: Student master data originates in Student Management and syncs to Library via [[wiki/services/sync-service|Unified Student Sync & Snapshot Export]].
2. **Crash-Proof QML**: Adapters sanitize database rows with `_sanitize_for_qml` (`core/shared/qt_compat.py`, re-exported via `core/shared/mock_qt.py`) to prevent null-role crashes and undefined bindings in QML.
3. **Rust-Style `Result[T, E]` & Crash Guards**: Public `Result` service functions use `@catch_result` (55/55) and Qt adapter `@Slot`s use `@safe_slot_*` (85/85) via `core/shared/result_guards.py` — see [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]].
4. **Offline-First & Air-Gapped**: Core registry, circulation, and student sync work 100% offline; remote ISBN metadata providers fail softly when offline — see [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]].
5. **Cross-App Observability**: Rotating `app.log`, `faulthandler` `crash.log`, Qt/QML hooks, and in-app diagnostics panels across all three apps — see [[wiki/architecture/logging-and-diagnostics|Logging, Crash Capture & System Diagnostics]].

---

## 3. Historical Specifications (`doc/`)
The root `doc/` directory holds 7 earlier design documents (`design_doc.md`, `application_layer_design.md`, `database_layer_design.md`, `ui_layer_design.md`, `book_barcode_generation.md`, `student_search_algorithm.md`, `file_locations_design.md`). They are **superseded historical references**; always treat `wiki/` and source code as authoritative. See [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]] for the full index.

## Related Pages
- [[wiki/index|LLM Wiki Index]]
- [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]]
- [[wiki/architecture/logging-and-diagnostics|Logging, Crash Capture & System Diagnostics]]
- [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]]
- [[wiki/architecture/packaging|Cross-Platform Desktop Packaging]]
- [[wiki/architecture/tooling-and-testing|Tooling, Scripts & Testing]]
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/glossary|Domain Glossary]]
