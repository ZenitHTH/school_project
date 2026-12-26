---
owners:
  - data/db.py
  - data/sync/diff.py
  - core/shared/db_transfer/sqlite_io.py
  - core/shared/db_transfer/manifest.py
  - core/shared/db_transfer/xlsx_io.py
tests:
  - tests/test_migrations.py
  - tests/test_security_adapters.py
  - tests/test_security_rce.py
  - tests/test_db_transfer_core.py
last_synced: b260b0c
---

# Encryption & Security Architecture

The data and transfer layers combine optional SQLCipher database encryption, PBKDF2 key derivation, brute-force lockout protection, and strict hardening against untrusted SQLite/XLSX imports.

---

## 1. Key Derivation & SQLCipher (`data/db.py`)

- **Driver Detection (`SQLCIPHER_AVAILABLE`)**: Probes `sqlcipher3.dbapi2`, then `pysqlcipher3.dbapi2`, else falls back to Python stdlib `sqlite3`.
- **Salt Generation (`get_or_create_salt`)**: Generates a 16-byte random salt via `os.urandom(16)` stored at `<db_path>.salt` (`:memory:` uses fixed `b"memory_test_salt"`).
- **PBKDF2 Derivation (`derive_key`)**: `hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations=100_000)` producing a 256-bit key.
- **SQLCipher Key Application**: In `get_connection`, when `SQLCIPHER_AVAILABLE` is `True` and `pin is not None`, runs parameterized `conn.execute("PRAGMA key = ?;", (derived.hex(),))` and verifies access via `SELECT count(*) FROM sqlite_master;`.

### Stdlib `sqlite3` Fallback (`.pin_hash` Sidecar)
When SQLCipher C-extensions are unavailable (`SQLCIPHER_AVAILABLE == False`) and `db_path != ":memory:"`:
- **Database file is NOT encrypted at rest.**
- To preserve PIN gating in tests/fallback environments, `get_connection` writes and compares `<db_path>.pin_hash` containing `sha256((pin + salt.hex()).encode()).hexdigest()` (single SHA-256 hash, distinct from the PBKDF2-derived key).
- On mismatch, calls `record_failed_attempt(db_path)`, closes the connection, and raises `sqlite3.DatabaseError("Invalid PIN (file encrypted)")`.

---

## 2. Brute-Force Lockout (`data/db.py`)

- **Tracking File**: `<db_path>.lockout` stores `<attempts>,<last_failed_timestamp>` (skipped for `:memory:`).
- **`check_lockout(db_path, max_attempts=3, lockout_seconds=3)`**: Fixed **3-second** cooldown after **3 consecutive** failed attempts; raises `PermissionError("Too many failed attempts. Please wait <N>s.")`.
- **`record_failed_attempt(db_path)`**: Increments counter on PIN mismatch or `sqlite3.DatabaseError` during key verification.
- **`reset_lockout(db_path)`**: Deletes `<db_path>.lockout` after a successful unlock.

---

## 3. Untrusted Import & Bundle Guards

- **Read-Only + `trusted_schema = OFF`**: Both `data/sync/diff.py:load_snapshot_data` and `core/shared/db_transfer/sqlite_io.py:read_sqlite_bundle`:
  1. Open incoming `.sqlite` files via SQLite URI `file:<percent-encoded-path>?mode=ro`.
  2. Execute `PRAGMA trusted_schema = OFF;` immediately.
  3. Reject any `view`, `trigger`, or `CREATE VIRTUAL TABLE` object in `sqlite_master` to prevent malicious SQL/extension execution.
  4. Validate all required tables are regular tables.
- **Path & Identifier Validation (`sqlite_io.py`, `xlsx_io.py`)**: Rejects empty paths, NUL bytes (`\x00`), directories, and symlinks (`os.path.islink`); normalizes `file://` URLs via `normalize_file_path`. Table names are checked against `^[A-Za-z_][A-Za-z0-9_]*$`.
- **Integrity Verification (`manifest.py`)**: `read_sqlite_bundle` checks `transfer_manifest` domain and deterministic SHA-256 checksum over sorted table rows (`verify_manifest`).
- **XLSX Zip/Row Bounds (`xlsx_io.py`)**: Rejects `xl/workbook.xml` larger than `10 MB` and sheets exceeding `100,000` rows.

---

## Known Caveats / Code Drift
- Lockout is a **fixed** 3-second window (not exponential backoff) and uses `<db_path>.lockout`, which resets via `reset_lockout` (not `clear_lockout`).
- Stdlib fallback mode provides UI/API PIN gating via `.pin_hash` only — it does **not** encrypt SQLite bytes on disk.
- Default PIN in GUI launchers (`apps/student_management_app/main.py`, `apps/librarian_management_app/main.py`) falls back to `"123456"` when env vars `STUDENT_DB_PIN` / `LIBRARY_DB_PIN` are unset.

---

## Related Pages
- [[wiki/database/repositories|Repositories & Data Layer]]
- [[wiki/database/schema|SQLite Schema & Migrations]]
- [[wiki/services/sync-service|Sync Service]]
- [[wiki/architecture/lan-protocol|LAN Protocol]]
- [[wiki/architecture/overview|System Overview]]
