---
owners:
  - core/student/models.py
  - core/library/policy.py
  - data/migrations/0001_initial.sql
  - data/migrations/0002_library_tables.sql
  - data/migrations/0003_student_fk_cascade_and_audit.sql
  - data/migrations/0008_disposed_status_and_books_trigram.sql
  - core/shared/result.py
  - core/shared/result_guards.py
last_synced: bff5f4a
---

# Domain Glossary & Shared Conventions

Quick reference for enums, formats, Thai UI/error literals, and cross-cutting naming conventions across the SMTE School Project.

---

## 1. Status Enums

| Entity | Allowed Values | Source / Constraint |
|---|---|---|
| **`students.status`** | `active`, `on_leave`, `transferred_out`, `graduated` | `LEGAL_STATUS_TRANSITIONS` in `core/student/models.py` (`active <-> on_leave`, `active -> transferred_out`, `active -> graduated`, `on_leave -> transferred_out`, `transferred_out -> active`). Only `active` may borrow books. |
| **`book_copies.status`** | `available`, `on_loan`, `lost`, `damaged`, `retired`, `disposed` | `CHECK` constraint in migration `0008_disposed_status_and_books_trigram.sql`. Marking `disposed` requires a non-empty `reason` (`CatalogService.mark_copy`). |
| **`loans.status`** | `active`, `returned`, `overdue`, `lost` | `CHECK` constraint in migrations `0002`/`0003`. |
| **`reservations.status`** | `waiting`, `ready`, `fulfilled`, `cancelled`, `expired` | `CHECK` constraint in migrations `0002`/`0003`. |
| **`fines.paid`** *(legacy table; unused)* | `0` (unpaid), `1` (paid) | Legacy schema retained in migrations `0001..0012` for backward compatibility; fine/billing/payment feature removed. |

---

## 2. Identifiers, Formats & Eras

| Term | Format / Rule | Example |
|---|---|---|
| **Copy Barcode** | `SMTE-{book_id:05d}-{seq:02d}` (`format_barcode` in `core/library/policy.py`) | `SMTE-00001-01` |
| **Student ID** | Integer PK `students.student_id`; cascades across child tables (`ON UPDATE CASCADE`, migration `0003`). Never matches `national_id` in search. | `36582` |
| **National ID** | 13-digit Thai ID (`students.national_id`); **excluded from search** and **stripped** from LAN `/api/students` responses. | — |
| **ISBN (`books.isbn`)** | Normalized digits (hyphens/spaces stripped for lookup/uniqueness). **Nullable**; empty/No-ISBN books store `NULL`, never `'-'`. | `9786169444541` |
| **Academic Year (CE vs BE)** | Stored in **Common Era (CE)** in SQLite (inputs `> 2400` normalized via `year - 543`). UI displays **Buddhist Era (BE = CE + 543)** where applicable. | DB `2026` / UI `2569` |
| **App Log Names (`log_app_name`)** | `SMTE-StudentManagement`, `SMTE-LibrarianManagement`, `SMTE-Booth` — passed to `setup_app_logging()` and `SettingsAdapterMixin` to resolve OS log dirs. | `~/Library/Logs/SMTE-Booth/app.log` |
| **Sync Source Types** | `school_xlsx`, `db_transfer_sqlite`, `snapshot_sqlite` (`student_sync_loader.py`). | `school_xlsx` |
| **Sync Modes / Missing Policy** | `mode`: `"merge"` \| `"replace"`; `missing_policy`: `"mark_transferred_out"` \| `"keep"`. | `"merge"` |

---

## 3. Thai UI & Error Phrases (Code-Significant)
- **`ลืมเปลี่ยนภาษา`** ("forgot to switch keyboard layout"): returned by `IsbnLookupService` / QML ISBN handlers when `is_arabic_isbn()` detects Thai Kedmanee keys or Thai digits (`๑-๙`). Skipped when the No-ISBN checkbox is checked.
- **`เกิดข้อผิดพลาดภายในระบบ`**: default fallback message for `@catch_result` / `@safe_slot_result` in `core/shared/result_guards.py`.
- **`ย้ายออกอัตโนมัติ (แนะนำ)` / `คงสถานะเดิม`**: UI labels for `missing_policy` `"mark_transferred_out"` / `"keep"` in `StudentSyncView.qml`.
- **`ไม่มี ISBN (No ISBN)`**: checkbox (`chkNoIsbnAdd` / `chkNoIsbnEdit` / `chkNoIsbnGen`) that locks the input with visual `-` while submitting `""` -> SQL `NULL`.
- **`บันทึกข้อผิดพลาดระบบ` / `ประวัติกิจกรรม (Audit)`**: the two tabs in `AuditLogView.qml` (`app.log`/`crash.log` vs SQLite `activity_log`).
- **`ม.1` .. `ม.6`**: Thai secondary grade levels (Mattayom 1–6); grade shorthand like `ม.1/2`, `1/2`, `m.1/2` parses to `grade_level="ม.1", room=2`.

---

## 4. Coding & API Conventions
- **Result API Split**: Older services (`CatalogService`, `LoanService`, `ReservationService`, `StudentService`, `EnrollmentService`) use `Result.success()` / `Result.fail()` (`.ok` / `.data` / `.error`); newer modules (`isbn_service`, `chulabook_service`, `book_transfer_service`, `student_sync_*`, `db_transfer/*`) use `Ok()` / `Err()` (`.is_ok()` / `.is_err()` / `.unwrap()`). Both construct the same `Result[T, E]` dataclass — see [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]].
- **Qt `@Slot` Guard Placement**: `@safe_slot_*` must sit **directly beneath `@Slot(...)`** so PySide6 registers the guarded wrapper.
- **QML `objectName` Convention**: Tests locate controls via `findChild(QObject, "<objectName>")` (e.g., `btnExportPdfSheet`, `tabSystemLogs`, `chkErrorsOnly`). Repeater/ListView delegates are tested via standalone `QQmlComponent` instantiation.
- **QML Alignment Rule (AGENTS #7)**: `TextInput.AlignLeft` / `Text.AlignLeft` (`1`) and `AlignVCenter` (`128`, **not** `4` which is `AlignHCenter`), with `leftPadding >= 12`.
- **QML Height Rule (AGENTS #6)**: Dynamic `implicitHeight: Math.max(minH, Math.round(content.implicitHeight + pad))` and `height: implicitHeight`; no hardcoded heights on buttons, badges, headers, or delegates.

## Known Caveats / Code Drift
- In `data/migrations/`, `students.status` has no SQL `CHECK` constraint enforcing `graduated` — transitions are enforced solely in Python (`LEGAL_STATUS_TRANSITIONS` and `EnrollmentService`).
- Default LAN ports (`8765/tcp`, `8766/udp`) and default shared token (`"123456"`) live in `core/network/booth_config.py` and `core/network/lan_server_config.py` — see [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]].

## Related Pages
- [[wiki/index|LLM Wiki Index]]
- [[wiki/architecture/overview|System Architecture & Topology]]
- [[wiki/architecture/result-type|Rust-Style Result Type & Crash Guards]]
- [[wiki/architecture/lan-protocol|LAN Client/Server Protocol]]
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/services/library-services|Catalog, Loans & Reservations Services]]
- [[wiki/services/isbn-and-barcode|ISBN & Barcode Label Services]]
- [[wiki/apps/common-qml|Common QML Components Library]]
