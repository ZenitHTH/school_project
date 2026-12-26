---
owners:
  - apps/booth_app/
tests:
  - tests/test_ui_booth.py
  - tests/test_booth_adapter_lan.py
  - tests/test_booth_lan.py
  - tests/test_booth_settings_and_switch_ui.py
  - tests/test_adapter_crash_guards.py
  - tests/test_app_logging_wiring.py
  - tests/test_qml_loads.py
last_synced: b260b0c
---

# Self-Service Kiosk Booth App Architecture (`apps/booth_app/`)

Lightweight self-service kiosk for library entrance stations where students identify themselves, search the catalog, and check out or return books over LAN against [[wiki/apps/librarian-management-app|Librarian Management]].

---

## 1. Directory Structure
```
apps/booth_app/
├── main.py                       # Entrypoint (SMTE-Booth), no local DB, config + env overrides
├── adapters/
│   └── booth_adapter.py          # Dual-mode BoothAdapter (LAN BoothLanClient or local SQLite conn)
└── qml/
    ├── Main.qml                  # 3-page StackLayout (kioskHomePage, boothSettingsPage, BookSearchView)
    ├── BookSearchView.qml        # Self-service book search, category filter & shelf locator
    └── LanSettingsDialog.qml     # Modal host/port/token & UDP auto-discover dialog
```

---

## 2. Startup & Dual-Mode Architecture
1. `main.py` initializes `setup_app_logging("SMTE-Booth")` ([[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]) with no local SQLite file.
2. `resolve_booth_lan_config(config_path, discover=is_cli)` loads `SMTE-Booth/booth_config.json`, applies env overrides (`BOOTH_SERVER_HOST`, `BOOTH_SERVER_PORT`, `BOOTH_SERVER_TOKEN`), and runs `discover_librarian()` **only when `discover=is_cli` and `host` is empty**.
3. Instantiates `BoothLanClient` → `BoothAdapter(client=client, config_path=config_path)` and binds it as QML context property `"boothAdapter"`.
4. **Dual-mode `BoothAdapter`**:
   - **LAN mode** (`client` passed — production entrypoint): delegates all operations to `BoothLanClient` HTTP/1.1 keep-alive endpoints (see [[wiki/architecture/lan-protocol|LAN Protocol]]).
   - **Local SQLite mode** (`conn` passed — tests/legacy): instantiates local `CatalogService`, `StudentService`, and `LoanService` directly.
5. **Auto-rediscovery**: Inside `getConnectionStatus()`, if `client.health()` fails and `auto_discover=True`, `_try_rediscover()` probes `discover_librarian(timeout=0.4)`, verifies the candidate server with `probe.health()`, swaps `self.client`, and persists `{host, port, token}` to `booth_config.json`.
6. Closes `adapter.close()` in `finally`.

---

## 3. UI Hierarchy & Adapter Wiring

```
ApplicationWindow (boothWindow)
├── StackLayout (kioskStack)
│   ├── [0] kioskHomePage
│   │   ├── lanStatusBanner (btnOpenBookSearch, btnLanSettings, btnOpenBoothSettings)
│   │   ├── emptyDbWarningBanner (isDatabaseEmpty)
│   │   ├── Student Card (studentIdInput, btnIdentify -> searchStudents)
│   │   ├── Book Scan Card (bookBarcodeInput, btnCheckout -> checkout, btnReturn -> returnByBarcode)
│   │   └── feedbackBanner (ActionFeedbackBanner) + btnLogout
│   ├── [1] boothSettingsPage (btnBackToKiosk + SettingsView { showLanClientCard: true })
│   │   └── SettingsLanClientCard (getConnectionStatus, discoverServer, configureConnection)
│   └── [2] BookSearchView (boothBookSearchView: listCategories, searchBooks)
├── LanSettingsDialog (lanSettingsDialog: discoverServer, configureConnection)
└── Timer (lanReconnectTimer, 5000ms: active when mode==="lan" && !connected && !lanSettingsDialog.visible)
```

- **`BookSearchView.qml`**: Category filter (`StyledComboBox` prepending `"ทุกหมวดหมู่"`), `StyledSearchField`, paginated `ListView` (`pageSize=50`, `"โหลดเพิ่ม"` footer calling `searchBooks(query, category_id, pageSize+1, offset)`), availability badges, shelf location badges, and `Typography.applyToItem`.
- **`SettingsView` integration**: Mounted with `showLanClientCard: true`, exposing `SettingsLanClientCard`, typography controls, and `settingsDiagnosticsCard` (`getLogInfo`, `openLogFolder`).

---

## 4. Adapter Slots & Crash Guards (`BoothAdapter`)
- **No `@Property` declarations**; all responses return JSON strings sanitized via `_sanitize_for_qml`.
- Inherits `SettingsAdapterMixin` (`log_app_name = "SMTE-Booth"`): **11** own `@Slot`s (`logger_name="smte.booth"`) + **7** mixin `@Slot`s (`logger_name="smte.adapter"`), all guarded with `@safe_slot_*` (verified in `tests/test_adapter_crash_guards.py`).
  - **LAN & Config**: `getConnectionStatus()`, `configureConnection(host, port, token)`, `discoverServer()`.
  - **Kiosk & Search**: `isDatabaseEmpty()`, `searchStudents(query)`, `listCategories()`, `searchBooks(query, category_id=0, limit=50, offset=0)` (limit clamped `1..200`), `getCopyByBarcode(barcode)`, `checkout(student_id, barcode)`, `returnBook(loan_id)`, `returnByBarcode(barcode)`.

---

## Known Caveats / Code Drift
- **GUI startup skips UDP auto-discovery**: `main.py:106` calls `resolve_booth_lan_config(config_path, discover=is_cli)`. On first GUI launch with empty `booth_config.json`, startup does not broadcast UDP discovery; the UI relies on `_try_rediscover()` inside `getConnectionStatus()` (when `auto_discover=True`) or manual discovery via `LanSettingsDialog` / `SettingsLanClientCard`.
- **Unused QML slots**: `getCopyByBarcode` and `returnBook` are implemented on `BoothAdapter` (and tested) but never invoked from any Booth QML file (kiosk returns by barcode via `returnByBarcode`).
- **Dual discovery UI**: LAN connection settings can be edited in both `LanSettingsDialog` (modal from home banner) and `SettingsLanClientCard` (embedded in `boothSettingsPage`), invoking the same `discoverServer` / `configureConnection` slots.

## Related Pages
- [[wiki/index|Wiki Index]]
- [[wiki/apps/common-qml|Common QML Library]]
- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/architecture/logging-and-diagnostics|Logging & Diagnostics]]
- [[wiki/architecture/result-type|Result Type & Crash Guards]]
- [[wiki/glossary|Domain Glossary]]
