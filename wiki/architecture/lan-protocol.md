---
owners:
  - core/network/__init__.py
  - core/network/booth_config.py
  - core/network/lan_server_config.py
  - core/network/lan_manager.py
  - core/network/lan_server.py
  - core/network/lan_discovery.py
  - core/network/lan_client.py
tests:
  - tests/test_librarian_lan.py
  - tests/test_librarian_lan_settings_ui.py
  - tests/test_booth_lan.py
  - tests/test_booth_adapter_lan.py
  - tests/test_booth_settings_and_switch_ui.py
  - tests/test_ui_booth.py
last_synced: d995b7f
---

# LAN Protocol (`core/network/`)

Complete wire contract and lifecycle reference for Booth-to-Librarian communication over local networks. Uses Python stdlib only (`http.server.ThreadingHTTPServer`, `http.client`, `socket`, `hmac`, `hashlib`, `secrets`). For UI wiring, see [[wiki/apps/librarian-management-app|Librarian Management App]] and [[wiki/apps/booth-app|Booth Kiosk App]].

---

## 1. Architecture & Protocol Flow

```mermaid
sequenceDiagram
    participant Booth as BoothLanClient / discover_librarian
    participant Disc as LanDiscoveryResponder (UDP 8766)
    participant HTTP as BoothLanServer (TCP 8765)
    participant Core as StudentService / CatalogService / LoanService

    Booth->>Disc: UDP broadcast "SMTE_DISCOVER_LIBRARIAN <16-byte hex nonce>"
    Disc-->>Booth: JSON {"service":"smte-librarian","port":8765,"version":APP_VERSION,"nonce":...,"hmac":HMAC-SHA256}
    Note over Booth: Verifies nonce match & hmac.compare_digest(token, "smte-librarian:{port}:{nonce}")

    Booth->>HTTP: HTTP/1.1 keep-alive + header "X-Booth-Token: <token>"
    Note over HTTP: hmac.compare_digest on EVERY route (incl. /api/health)
    HTTP->>Core: Acquire db_lock -> invoke service
    Core-->>HTTP: Result
    HTTP-->>Booth: JSON {"ok": true|false, "data": ..., "error": ...}
```

---

## 2. Module Map (`core/network/`)

| Module | Key Exports | Responsibility |
| --- | --- | --- |
| `__init__.py` | Re-exports `BoothLanClient`, `BoothLanServer`, `LanDiscoveryResponder`, `discover_librarian`, `DISCOVERY_MAGIC`, `DEFAULT_*`, `{load,save}_booth_config` | Public package facade. |
| `booth_config.py` | `DEFAULT_LAN_PORT=8765`, `DEFAULT_DISCOVERY_PORT=8766`, `DEFAULT_BOOTH_TOKEN="123456"`, `load_booth_config`, `save_booth_config` | Client JSON config persistence (`{host, port, token}`), POSIX `chmod 0o600`. |
| `lan_server_config.py` | `default_lan_server_config`, `load_lan_server_config`, `save_lan_server_config` | Server JSON config persistence (`{enabled, port, discovery_port, token}`), POSIX `chmod 0o600`. |
| `lan_manager.py` | `LanServiceManager`, `_parse_port`, `_validate_gui_config` | Orchestrates `BoothLanServer` + `LanDiscoveryResponder` startup, rollback on `OSError`, env overrides, status snapshots, and live reload. |
| `lan_server.py` | `BoothLanServer`, `_LanHTTPServer`, `_LanRequestHandler` | Embedded multi-threaded HTTP/1.1 keep-alive server with `db_lock`, auth check, payload cap, and JSON serialization via `_sanitize_for_qml`. |
| `lan_discovery.py` | `DISCOVERY_MAGIC`, `LanDiscoveryResponder`, `discover_librarian` | Background UDP responder and broadcast client with optional nonce + HMAC-SHA256 verification. |
| `lan_client.py` | `BoothLanClient` | Thread-safe (`threading.Lock`) HTTP/1.1 keep-alive client with 1 automatic retry on `_RETRYABLE_ERRORS` (`RemoteDisconnected`, `BadStatusLine`, `CannotSendRequest`, `ResponseNotReady`, `BrokenPipeError`, `ConnectionResetError`, `ConnectionAbortedError`). |

---

## 3. HTTP Endpoints (`BoothLanServer`)

**Global rules**:
- **Authentication**: Every `GET` and `POST` request (including `/api/health`) checks `X-Booth-Token` against `ctx.token` via `hmac.compare_digest`. Missing/invalid token returns `401 {"ok": false, "error": "Unauthorized"}`.
- **Body Limit**: `POST` bodies enforce `_MAX_BODY_BYTES = 65536` (`413` if exceeded, `400` for empty/invalid JSON or non-object payload).
- **Concurrency**: All SQLite queries and service calls run inside `with self.db_lock:`.
- **Serialization**: Outputs pass through `core.shared.qt_compat._sanitize_for_qml` (re-exported via `core.shared.mock_qt`).
- **Status Codes**: Protocol/auth/routing/body-validation errors return `400`/`401`/`404`/`413`/`500`. Business-logic errors (e.g., copy not found, checkout refused) return HTTP **`200`** with `{"ok": false, "data": {}, "error": "..."}`.
- **List Wrapper (`_list_payload`)**: List endpoints always return `{"ok": true, "data": [...]}` (on internal service failure, logs a warning and returns `[]`).

| Method & Path | Query / Body | Handler → Service Mapping | Response / Special Behavior |
| --- | --- | --- | --- |
| `GET /api/health` | — | `handle_health` → SQL `EXISTS` on `students` & `books` | `{"ok": true, "empty": bool, "version": APP_VERSION}` |
| `GET /api/students` | `q=<str>` | `handle_students` → `StudentService.search(query=q)` | `{"ok": true, "data": [...]}` (**strips `national_id`** from every row) |
| `GET /api/categories` | — | `handle_categories` → `CatalogService.list_categories()` | `{"ok": true, "data": [...]}` |
| `GET /api/books` | `q`, `category_id` (`>0` optional), `limit` (clamped `1..200`, default `50`), `offset` (clamped `0..100000`, default `0`) | `handle_books` → `CatalogService.search(...)` | `{"ok": true, "data": [...]}` |
| `GET /api/copies/<barcode>` | URL-decoded path segment | `handle_copy` → `CatalogService.get_copy_by_barcode(barcode)` | `{"ok": bool, "data": {...}, "error": ...}` |
| `POST /api/checkout` | `{"student_id": int, "barcode": str}` (`bool` rejected by `_is_int`) | `handle_checkout` → `LoanService.checkout(student_id, barcode=..., actor="Booth:{student_id}")` | `400` if missing/invalid types; else `200 {"ok": bool, "data": ..., "error": ...}` |
| `POST /api/return` | `{"loan_id": int}` **or** `{"barcode": str}` | `handle_return` → `_return_by_loan_id` or `_return_by_barcode` (SQL lookup `status IN ('active', 'overdue')` by `copy_id`) → `LoanService.return_book(..., actor="Booth:Return")` | `400` if neither valid `loan_id` nor non-empty `barcode`; else `200` |

Corresponding client methods on `BoothLanClient`: `health()`, `is_database_empty()`, `search_students(q)`, `list_categories()`, `search_books(q, category_id, limit, offset)`, `get_copy_by_barcode(barcode)`, `checkout(student_id, barcode)`, `return_book(loan_id)`, `return_by_barcode(barcode)`.

---

## 4. UDP Auto-Discovery Protocol (`lan_discovery.py`)

- **Magic Prefix**: `DISCOVERY_MAGIC = b"SMTE_DISCOVER_LIBRARIAN"`
- **Service Name**: `_SERVICE_NAME = "smte-librarian"`
- **Default Port**: `8766/udp` (`DEFAULT_DISCOVERY_PORT`)
- **Request Packets**:
  - Authenticated mode (`token` non-empty on client): `SMTE_DISCOVER_LIBRARIAN <nonce>` where `nonce = secrets.token_hex(16)` (validated on server as `1..64` alphanumeric ASCII chars).
  - Legacy bare mode (`token` empty): `SMTE_DISCOVER_LIBRARIAN`.
- **Reply Packet** (UTF-8 JSON):
  - Always includes `{"service": "smte-librarian", "port": <http_port>, "version": APP_VERSION}`.
  - When server has `token` and request contained a valid `nonce`, also includes `"nonce"` and `"hmac" = HMAC-SHA256(token, "smte-librarian:{port}:{nonce}").hexdigest()`.
- **Client Verification (`_parse_reply`)**: Checks `service == "smte-librarian"` and integer port in `1..65535` (rejecting `bool`). When `token` is set, requires exact `nonce` echo and constant-time `hmac.compare_digest` verification. Returns `{"host": sender_ip, "port": port, "version": ...}` or `None`.

---

## 5. Configuration, Environment Overrides & Firewall Ports

| Setting / Port | Default | Notes |
| --- | --- | --- |
| HTTP Server Port (`TCP`) | `8765` | Configured via `lan_server_config.json` or `LIBRARIAN_LAN_PORT`. Inbound firewall rule required (`8765/tcp`). |
| UDP Discovery Port (`UDP`) | `8766` | Configured via `lan_server_config.json` or `LIBRARIAN_DISCOVERY_PORT`. Inbound firewall rule required (`8766/udp`). |
| Shared Auth Token | `"123456"` | Override via `BOOTH_SERVER_TOKEN` or GUI settings. Both `booth_config.py` and `lan_server_config.py` apply `chmod 0o600` on POSIX. |
| Disable Flag | `enabled: true` | Set env `LIBRARIAN_LAN_DISABLED=1` to skip starting both HTTP and UDP services. |

- **Port Validation Difference**: `LanServiceManager._parse_port` (startup/env overrides) accepts `0..65535` so tests and scripts can bind ephemeral port `0`. By contrast, `_validate_gui_config` (GUI `apply_config`) enforces `1..65535`, rejects `bool`, requires `port != discovery_port`, and rejects blank tokens.
- **Installer Firewall Rules**: Windows/Linux installer scripts open `8765/tcp` and `8766/udp` — see [[wiki/architecture/packaging|Packaging & Distribution]].

---

## 6. Known Caveats / Code Drift

- **Unsigned Bare Discovery Replies**: When `LanDiscoveryResponder` receives bare `SMTE_DISCOVER_LIBRARIAN` without a nonce, it still sends the unsigned `static_payload` (`service`, `port`, `version`). Clients that pass a non-empty `token` to `discover_librarian` reject unsigned replies.
- **Default Shared Token (Accepted for Private Class C LAN)**: Both `booth_config.py` and `lan_server_config.py` default to `"123456"`. Per project decision (`2026-12-26`), the school LAN is a trusted private Class C network (`192.168.x.x`), so mandatory random pairing tokens are **not** required and `tests/test_librarian_lan.py` keeps the default token check passing.
- **Plain HTTP Transport**: Traffic is unencrypted HTTP/1.1 with shared-token header auth; intended strictly for trusted local school networks.
- **Masked List Errors**: `_list_payload` returns `{"ok": true, "data": []}` when `StudentService.search` or `CatalogService` list/search calls return an error `Result`, making transient DB failures indistinguishable from empty results to `BoothLanClient` callers.
- **No TLS / Certificate Pinning**: `BoothLanClient` uses `http.client.HTTPConnection` directly.

---

## Related Pages

- [[wiki/apps/librarian-management-app|Librarian Management App]]
- [[wiki/apps/booth-app|Booth Kiosk App]]
- [[wiki/services/library-services|Library Services]]
- [[wiki/services/student-service|Student & Enrollment Services]]
- [[wiki/database/encryption-and-security|Encryption & Security]]
- [[wiki/architecture/packaging|Packaging & Distribution]]
- [[wiki/architecture/overview|System Architecture Overview]]
- [[wiki/glossary|Domain Glossary]]
