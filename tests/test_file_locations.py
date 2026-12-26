import os
from pathlib import Path
import pytest
from data.paths import (
    get_app_data_dir,
    get_app_log_dir,
    get_default_db_path,
    get_default_download_dir,
    get_default_documents_dir,
)
from data.db import get_connection, backup_database
from data.migrate import apply_migrations


def test_paths_resolution(tmp_path, monkeypatch):
    import data.paths as dp

    if dp.platformdirs is not None:
        monkeypatch.setattr(dp.platformdirs, "user_downloads_path", lambda: tmp_path / "Downloads")
        monkeypatch.setattr(dp.platformdirs, "user_documents_path", lambda: tmp_path / "Documents")
    else:
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

    data_dir = get_app_data_dir("SMTE-StudentManagement")
    log_dir = get_app_log_dir("SMTE-StudentManagement")
    db_path = get_default_db_path("SMTE-StudentManagement", "student.sqlite")

    assert "SMTE-StudentManagement" in str(data_dir)
    assert "SMTE-StudentManagement" in str(log_dir)
    assert db_path.name == "student.sqlite"
    assert db_path.parent == data_dir
    assert isinstance(get_default_download_dir(), Path)
    assert get_default_download_dir().name == "Downloads"
    assert isinstance(get_default_documents_dir(), Path)
    assert get_default_documents_dir().name == "Documents"


def test_backup_database_with_wal(tmp_path):
    db_file = tmp_path / "test.sqlite"
    conn = get_connection(str(db_file), pin="123456")
    try:
        apply_migrations(conn)

        # Insert a dummy record to make WAL dirty
        with conn:
            conn.execute("INSERT INTO sync_state (key, value, updated_at) VALUES ('test_key', 'val', '2026-09-28');")

        backup_path = backup_database(conn, str(db_file))
        assert os.path.exists(backup_path)
        assert os.path.exists(f"{db_file}.salt")
        assert os.path.exists(f"{backup_path}.salt")

        # Verify backup is a valid database
        backup_conn = get_connection(backup_path, pin="123456")
        try:
            row = backup_conn.execute("SELECT value FROM sync_state WHERE key = 'test_key';").fetchone()
            assert row[0] == "val"
        finally:
            backup_conn.close()
    finally:
        conn.close()


@pytest.mark.xfail(strict=True, reason="Prod bug: data/db.py:175 writes duplicate un-timestamped backups/<db>.salt")
def test_backup_database_does_not_overwrite_shared_salt(tmp_path):
    db_file = tmp_path / "test.sqlite"
    conn = get_connection(str(db_file), pin="123456")
    try:
        backup_path = backup_database(conn, str(db_file))
        assert Path(f"{backup_path}.salt").exists()
        assert not (db_file.parent / "backups" / "test.sqlite.salt").exists()
    finally:
        conn.close()


def test_apply_migrations_auto_backup(tmp_path):
    db_file = tmp_path / "migration_test.sqlite"
    conn = get_connection(str(db_file), pin="123456")
    try:
        applied = apply_migrations(conn, db_path=str(db_file))
        assert applied == 11

        backups_dir = db_file.parent / "backups"
        assert backups_dir.exists()
        assert len(list(backups_dir.glob("*.sqlite"))) == 1
    finally:
        conn.close()


def test_booth_resolves_lan_config(tmp_path, monkeypatch):
    import data.paths as dp
    import apps.booth_app.main as booth_main

    monkeypatch.setattr(dp, "get_app_data_dir", lambda app_name: tmp_path / app_name)
    monkeypatch.setattr(booth_main, "discover_librarian", lambda: None)
    monkeypatch.delenv("BOOTH_SERVER_HOST", raising=False)
    monkeypatch.delenv("BOOTH_SERVER_PORT", raising=False)
    monkeypatch.delenv("BOOTH_SERVER_TOKEN", raising=False)

    cfg_path = booth_main.get_default_db_path("SMTE-Booth", "booth_config.json")
    assert cfg_path == tmp_path / "SMTE-Booth" / "booth_config.json"

    cfg = booth_main.resolve_booth_lan_config(str(cfg_path))
    assert cfg == {"host": "", "port": 8765, "token": "123456"}

    monkeypatch.setenv("BOOTH_SERVER_HOST", "192.168.1.50")
    monkeypatch.setenv("BOOTH_SERVER_PORT", "9001")
    monkeypatch.setenv("BOOTH_SERVER_TOKEN", "custom-tok")
    cfg_env = booth_main.resolve_booth_lan_config(str(cfg_path))
    assert cfg_env == {"host": "192.168.1.50", "port": 9001, "token": "custom-tok"}

