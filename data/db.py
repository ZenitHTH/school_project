import datetime
import hashlib
import hmac
import os
from pathlib import Path
import shutil
import time
from typing import Optional

# Try SQLCipher first, fallback to standard sqlite3
try:
    import sqlcipher3.dbapi2 as sqlite3  # type: ignore
    SQLCIPHER_AVAILABLE = True
except ImportError:
    try:
        import pysqlcipher3.dbapi2 as sqlite3  # type: ignore
        SQLCIPHER_AVAILABLE = True
    except ImportError:
        import sqlite3  # Standard fallback
        SQLCIPHER_AVAILABLE = False


def get_or_create_salt(db_path: str) -> bytes:
    """Return salt from <db_path>.salt or generate and save a 16-byte random salt."""
    if db_path == ":memory:":
        return b"memory_test_salt"
    salt_path = f"{db_path}.salt"
    if os.path.exists(salt_path):
        with open(salt_path, "rb") as f:
            return f.read()
    salt = os.urandom(16)
    with open(salt_path, "wb") as f:
        f.write(salt)
    return salt


def derive_key(pin: str, salt: bytes, iterations: int = 100_000) -> bytes:
    """Derive 256-bit encryption key from 6-digit PIN using PBKDF2-HMAC-SHA256."""
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)


def check_lockout(db_path: str, max_attempts: int = 3, lockout_seconds: int = 3) -> None:
    """Check failed attempt lockout counter."""
    if db_path == ":memory:":
        return
    lockout_file = f"{db_path}.lockout"
    if not os.path.exists(lockout_file):
        return
    try:
        with open(lockout_file, "r") as f:
            parts = f.read().strip().split(",")
            attempts = int(parts[0])
            last_failed = float(parts[1])
            if attempts >= max_attempts:
                elapsed = time.time() - last_failed
                if elapsed < lockout_seconds:
                    wait_time = int(lockout_seconds - elapsed) + 1
                    raise PermissionError(f"Too many failed attempts. Please wait {wait_time}s.")
    except (ValueError, IndexError):
        pass


def record_failed_attempt(db_path: str) -> None:
    """Record a failed PIN attempt."""
    if db_path == ":memory:":
        return
    lockout_file = f"{db_path}.lockout"
    attempts = 0
    if os.path.exists(lockout_file):
        try:
            with open(lockout_file, "r") as f:
                parts = f.read().strip().split(",")
                attempts = int(parts[0])
        except Exception:
            attempts = 0
    attempts += 1
    with open(lockout_file, "w") as f:
        f.write(f"{attempts},{time.time()}")


def reset_lockout(db_path: str) -> None:
    """Reset lockout counter upon successful unlock."""
    if db_path == ":memory:":
        return
    lockout_file = f"{db_path}.lockout"
    if os.path.exists(lockout_file):
        try:
            os.remove(lockout_file)
        except OSError:
            pass


def get_connection(
    db_path: str,
    pin: Optional[str] = None,
    enforce_foreign_keys: bool = True,
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    """
    Open connection to database with derived key and standard PRAGMAs.
    If SQLCipher is present and pin is provided, runs PRAGMA key.
    """
    if pin is not None:
        check_lockout(db_path)

    conn = (
        sqlite3.connect(db_path)
        if check_same_thread
        else sqlite3.connect(db_path, check_same_thread=False)
    )

    if pin is not None:
        salt = get_or_create_salt(db_path)
        derived = derive_key(pin, salt)
        if SQLCIPHER_AVAILABLE:
            conn.execute("PRAGMA key = ?;", (derived.hex(),))
        elif db_path != ":memory:":
            # When testing with stdlib sqlite3, verify PIN matching sidecar file
            pin_check_file = f"{db_path}.pin_hash"
            expected_hash = hashlib.sha256((pin + salt.hex()).encode()).hexdigest()
            if os.path.exists(db_path) and os.path.exists(pin_check_file):
                with open(pin_check_file, "r") as pf:
                    saved_hash = pf.read().strip()
                if not hmac.compare_digest(saved_hash, expected_hash):
                    record_failed_attempt(db_path)
                    conn.close()
                    raise sqlite3.DatabaseError("Invalid PIN (file encrypted)")
            elif not os.path.exists(pin_check_file):
                has_tables = conn.execute(
                    "SELECT count(*) FROM sqlite_master WHERE type='table';"
                ).fetchone()[0] > 0
                if has_tables:
                    record_failed_attempt(db_path)
                    conn.close()
                    raise sqlite3.DatabaseError("Missing PIN verification sidecar for existing database")
                with open(pin_check_file, "w") as pf:
                    pf.write(expected_hash)

    # Test query to verify key
    try:
        conn.execute("SELECT count(*) FROM sqlite_master;").fetchone()
    except sqlite3.DatabaseError:
        if pin is not None:
            record_failed_attempt(db_path)
        conn.close()
        raise sqlite3.DatabaseError("File is not a database or key is invalid.")

    if pin is not None:
        reset_lockout(db_path)

    if enforce_foreign_keys:
        conn.execute("PRAGMA foreign_keys = ON;")
    else:
        conn.execute("PRAGMA foreign_keys = OFF;")

    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA cache_size = -16000;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.row_factory = sqlite3.Row
    return conn


def _wal_checkpoint(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    except Exception:
        pass


def _resolve_backup_dir(db_p: Path, backup_dest_dir: Optional[str]) -> Path:
    dest_dir = db_p.parent / "backups" if backup_dest_dir is None else Path(backup_dest_dir).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    return dest_dir


def _copy_backup_sidecars(db_p: Path, dest_dir: Path, backup_db_path: Path) -> None:
    for ext in (".salt", ".pin_hash"):
        sidecar = Path(f"{db_p}{ext}")
        if sidecar.exists():
            shutil.copy2(sidecar, dest_dir / f"{backup_db_path.name}{ext}")


def _copy_backup_files(db_p: Path, dest_dir: Path, backup_db_path: Path) -> None:
    shutil.copy2(db_p, backup_db_path)
    _copy_backup_sidecars(db_p, dest_dir, backup_db_path)


def backup_database(
    conn: sqlite3.Connection,
    db_path: str,
    backup_dest_dir: Optional[str] = None,
) -> str:
    """Safely backup the database and matching timestamped sidecar files before migration or import."""
    if db_path == ":memory:":
        return ":memory:"

    _wal_checkpoint(conn)
    db_p = Path(db_path).resolve()
    dest_dir = _resolve_backup_dir(db_p, backup_dest_dir)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_db_path = dest_dir / f"{db_p.stem}_{timestamp}{db_p.suffix}"
    if not SQLCIPHER_AVAILABLE and hasattr(conn, "backup"):
        dst_conn = sqlite3.connect(str(backup_db_path))
        try:
            conn.backup(dst_conn)
        finally:
            dst_conn.close()
        _copy_backup_sidecars(db_p, dest_dir, backup_db_path)
    else:
        _copy_backup_files(db_p, dest_dir, backup_db_path)
    return str(backup_db_path)

