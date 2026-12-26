"""Tests for core.shared.db_transfer (manifest, hardened sqlite_io, backup, xlsx_io)."""

import os
import sqlite3
import zipfile

import pytest

from core.shared.db_transfer.backup import create_pre_import_backup
from core.shared.db_transfer.manifest import build_manifest, compute_tables_checksum, verify_manifest
from core.shared.db_transfer.sqlite_io import read_sqlite_bundle, write_sqlite_bundle
from core.shared.db_transfer.xlsx_io import read_xlsx_bundle, write_xlsx_bundle


def test_sqlite_bundle_roundtrip_and_checksum_verification(tmp_path):
    out = tmp_path / "books_bundle.sqlite"
    schemas = {"categories": "CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT NOT NULL)"}
    rows = {"categories": [(1, "วิทยาศาสตร์")]}
    manifest = build_manifest("books", schema_version=1, tables=rows)

    res = write_sqlite_bundle(str(out), manifest, schemas, rows)
    assert res.is_ok()

    read_res = read_sqlite_bundle(str(out), expected_domain="books", required_tables=["categories"])
    assert read_res.is_ok()
    meta, loaded = read_res.unwrap()
    assert meta["domain"] == "books"
    assert loaded["categories"] == [{"category_id": 1, "name": "วิทยาศาสตร์"}]


def test_read_sqlite_bundle_rejects_wrong_domain_tamper_and_views(tmp_path):
    bad = tmp_path / "malicious.sqlite"
    conn = sqlite3.connect(bad)
    conn.execute("CREATE TABLE transfer_manifest (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "CREATE VIEW categories AS WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM r) SELECT x FROM r"
    )
    conn.commit()
    conn.close()

    r_view = read_sqlite_bundle(str(bad), expected_domain="books", required_tables=["categories"])
    assert r_view.is_err() and "view" in (r_view.error or "").lower()

    # Reject triggers too
    trig = tmp_path / "trig.sqlite"
    schemas = {"categories": "CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT NOT NULL)"}
    rows = {"categories": [(1, "ศิลปะ")]}
    write_sqlite_bundle(str(trig), build_manifest("books", 1, rows), schemas, rows)
    tc = sqlite3.connect(trig)
    tc.execute("CREATE TRIGGER evil_t AFTER INSERT ON categories BEGIN SELECT 1; END;")
    tc.commit()
    tc.close()
    r_trig = read_sqlite_bundle(str(trig), expected_domain="books", required_tables=["categories"])
    assert r_trig.is_err() and "trigger" in (r_trig.error or "").lower()

    # Tampered row fails SHA-256 verification; wrong domain rejected
    good = tmp_path / "tampered.sqlite"
    write_sqlite_bundle(str(good), build_manifest("books", 1, rows), schemas, rows)
    r_dom = read_sqlite_bundle(str(good), expected_domain="students", required_tables=["categories"])
    assert r_dom.is_err() and "domain" in (r_dom.error or "").lower()

    c = sqlite3.connect(good)
    c.execute("UPDATE categories SET name = 'Tampered'")
    c.commit()
    c.close()
    r_chk = read_sqlite_bundle(str(good), expected_domain="books", required_tables=["categories"])
    assert r_chk.is_err() and "checksum" in (r_chk.error or "").lower()


def test_create_pre_import_backup_writes_valid_copy(tmp_path):
    db_file = tmp_path / "live.sqlite"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.commit()

    res = create_pre_import_backup(conn, str(db_file))
    assert res.is_ok()
    assert os.path.exists(res.unwrap())
    backup_conn = sqlite3.connect(res.unwrap())
    assert backup_conn.execute("SELECT id FROM t").fetchall() == [(42,)]
    backup_conn.close()
    conn.close()


def test_create_pre_import_backup_rotates_to_max_backups_and_prunes_salts(tmp_path):
    db_file = tmp_path / "library.sqlite"
    salt_file = tmp_path / "library.sqlite.salt"
    salt_file.write_bytes(b"salt1234")
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()

    created = []
    for _ in range(12):
        res = create_pre_import_backup(conn, str(db_file), max_backups=10)
        assert res.is_ok()
        created.append(res.unwrap())
    conn.close()

    backup_dir = tmp_path / "backups"
    kept_dbs = sorted(backup_dir.glob("library.pre_import_*.sqlite"))
    kept_salts = sorted(backup_dir.glob("library.pre_import_*.sqlite.salt"))
    assert len(kept_dbs) == 10
    assert len(kept_salts) == 10
    assert not os.path.exists(created[0])
    assert not os.path.exists(f"{created[0]}.salt")
    assert not os.path.exists(created[1])
    assert not os.path.exists(f"{created[1]}.salt")
    assert os.path.exists(created[-1])
    assert os.path.exists(f"{created[-1]}.salt")


def test_create_pre_import_backup_without_max_backups_keeps_all(tmp_path):
    db_file = tmp_path / "library.sqlite"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()

    for _ in range(11):
        assert create_pre_import_backup(conn, str(db_file)).is_ok()
    conn.close()

    backup_dir = tmp_path / "backups"
    assert len(list(backup_dir.glob("library.pre_import_*.sqlite"))) == 11


def test_xlsx_bundle_roundtrip_and_missing_sheet_rejection(tmp_path):
    out = tmp_path / "bundle.xlsx"
    sheets = [
        ("categories", ["category_id", "name"], [(1, "ภาษาไทย"), (2, None)]),
        ("books", ["book_id", "title", "isbn"], [(1, "วรรณคดีไทย", "978-616-0001")]),
    ]
    w_res = write_xlsx_bundle(str(out), sheets)
    assert w_res.is_ok()

    r_res = read_xlsx_bundle(str(out), required_sheets=["categories", "books"])
    assert r_res.is_ok()
    data = r_res.unwrap()
    assert data["categories"][0] == {"category_id": 1, "name": "ภาษาไทย"}
    assert data["categories"][1] == {"category_id": 2, "name": None}
    assert data["books"][0]["title"] == "วรรณคดีไทย"

    bad_res = read_xlsx_bundle(str(out), required_sheets=["categories", "missing_sheet"])
    assert bad_res.is_err()


def test_manifest_checksum_is_order_independent_for_table_keys():
    a = compute_tables_checksum({"b": [(1, "x")], "a": [(2, "y")]})
    b = compute_tables_checksum({"a": [[2, "y"]], "b": [[1, "x"]]})
    assert a == b
    m = build_manifest("books", 10, {"a": [(1,)]})
    assert verify_manifest(m, "books", {"a": [(1,)]}).is_ok()
    assert verify_manifest(m, "students", {"a": [(1,)]}).is_err()


@pytest.mark.xfail(strict=True, reason="Prod bug: sqlite_io.py:135 trusts manifest row_counts keys instead of verifying all required_tables")
def test_read_sqlite_bundle_rejects_manifest_omitting_required_table(tmp_path):
    out = tmp_path / "partial_manifest.sqlite"
    schemas = {
        "categories": "CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
        "books": "CREATE TABLE books (book_id INTEGER PRIMARY KEY, title TEXT NOT NULL)",
    }
    rows = {"categories": [(1, "วิทย์")], "books": [(1, "TamperedBook")]}
    # Manifest omits 'books' completely from row_counts / checksum
    manifest = build_manifest("books", 1, {"categories": rows["categories"]})
    assert write_sqlite_bundle(str(out), manifest, schemas, rows).is_ok()

    res = read_sqlite_bundle(str(out), expected_domain="books", required_tables=["categories", "books"])
    assert res.is_err()


@pytest.mark.xfail(strict=True, reason="Prod bug: xlsx_io.py:50 only caps xl/workbook.xml, not sheet*.xml uncompressed size")
def test_read_xlsx_bundle_rejects_sheet_xml_zip_bomb(tmp_path):
    bomb = tmp_path / "sheet_bomb.xlsx"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", b"<worksheet>" + (b" " * (11 * 1024 * 1024)) + b"</worksheet>")
    res = read_xlsx_bundle(str(bomb), required_sheets=["categories"])
    assert res.is_err() and ("limit" in (res.error or "").lower() or "size" in (res.error or "").lower())
