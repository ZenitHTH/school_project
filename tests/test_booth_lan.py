import http.client
import json
import sqlite3
import threading

import pytest

from core.network.booth_config import (
    DEFAULT_BOOTH_TOKEN,
    DEFAULT_DISCOVERY_PORT,
    DEFAULT_LAN_PORT,
    load_booth_config,
    save_booth_config,
)
from data.migrate import apply_migrations
from data.repositories import book_repo


def _make_seeded_conn():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    apply_migrations(conn)
    conn.execute(
        "INSERT INTO students (student_id, national_id, full_name, status) VALUES "
        "(3001, '1234567890123', 'นักเรียน ทดสอบ', 'active')"
    )
    conn.commit()
    book_id = book_repo.add_book(conn, title="คู่มือ LAN", author="ผู้แต่ง", isbn="978-001")
    book_repo.add_copies(conn, book_id, barcodes=["BK-001"])
    return conn


def _raw_request(port, method, path, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        return resp.status, dict(resp.getheaders()), json.loads(raw)
    finally:
        conn.close()


def test_booth_config_defaults_and_roundtrip(tmp_path):
    cfg_path = str(tmp_path / "nested" / "booth_config.json")
    assert DEFAULT_DISCOVERY_PORT == 8766
    assert load_booth_config(cfg_path) == {
        "host": "",
        "port": DEFAULT_LAN_PORT,
        "token": DEFAULT_BOOTH_TOKEN,
    }
    save_booth_config(cfg_path, {"host": "192.168.1.50", "port": 9000, "token": "secret"})
    assert load_booth_config(cfg_path) == {
        "host": "192.168.1.50",
        "port": 9000,
        "token": "secret",
    }


def test_booth_config_handles_corrupt_json(tmp_path):
    cfg_path = tmp_path / "booth_config.json"
    cfg_path.write_text("{not valid json", encoding="utf-8")
    assert load_booth_config(str(cfg_path)) == {
        "host": "",
        "port": DEFAULT_LAN_PORT,
        "token": DEFAULT_BOOTH_TOKEN,
    }


def test_lan_server_rejects_missing_or_wrong_token():
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    conn.close()  # Must return 401 without touching SQLite
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="secret-tok")
    server.start()
    try:
        status, headers, data = _raw_request(server.port, "GET", "/api/health")
        assert status == 401
        assert "Content-Length" in headers
        assert data == {"ok": False, "error": "Unauthorized"}

        status2, _, data2 = _raw_request(
            server.port, "GET", "/api/health", headers={"X-Booth-Token": "wrong"}
        )
        assert status2 == 401
        assert data2 == {"ok": False, "error": "Unauthorized"}
    finally:
        server.stop()


def test_lan_server_health_students_copy_checkout_return():
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    hdrs = {"X-Booth-Token": "tok", "Content-Type": "application/json"}
    try:
        assert isinstance(server.get_lan_ip(), str)

        st, resp_hdrs, health = _raw_request(server.port, "GET", "/api/health", headers=hdrs)
        assert st == 200
        assert "Content-Length" in resp_hdrs
        assert health["ok"] is True
        assert health["empty"] is False
        assert isinstance(health["version"], str) and health["version"]

        st, _, students = _raw_request(server.port, "GET", "/api/students?q=3001", headers=hdrs)
        assert st == 200 and students["ok"] is True
        assert len(students["data"]) == 1
        assert students["data"][0]["student_id"] == 3001
        assert "national_id" not in students["data"][0], "PII national_id must be stripped over LAN"

        st, _, copy_res = _raw_request(server.port, "GET", "/api/copies/BK-001", headers=hdrs)
        assert st == 200 and copy_res["ok"] is True
        assert copy_res["data"]["barcode"] == "BK-001"

        co_body = json.dumps({"student_id": 3001, "barcode": "BK-001"})
        st, _, co = _raw_request(server.port, "POST", "/api/checkout", headers=hdrs, body=co_body)
        assert st == 200 and co["ok"] is True
        assert "loan_id" in co["data"]

        ret_body = json.dumps({"barcode": "BK-001"})
        st, _, ret = _raw_request(server.port, "POST", "/api/return", headers=hdrs, body=ret_body)
        assert st == 200 and ret["ok"] is True
        assert ret["data"]["loan_id"] == co["data"]["loan_id"]

        st, _, missing = _raw_request(server.port, "GET", "/api/unknown", headers=hdrs)
        assert st == 404 and missing["ok"] is False
    finally:
        server.stop()
        conn.close()


def test_lan_server_bad_json_returns_400():
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    hdrs = {"X-Booth-Token": "tok", "Content-Type": "application/json"}
    try:
        st, _, data = _raw_request(server.port, "POST", "/api/checkout", headers=hdrs, body="{bad")
        assert st == 400 and data["ok"] is False

        st, _, data = _raw_request(
            server.port, "POST", "/api/checkout", headers=hdrs, body=json.dumps({"student_id": "x"})
        )
        assert st == 400 and data["ok"] is False

        st, _, data = _raw_request(
            server.port, "POST", "/api/return", headers=hdrs, body=json.dumps({})
        )
        assert st == 400 and data["ok"] is False
    finally:
        server.stop()
        conn.close()


def test_lan_client_keep_alive_and_operations():
    from core.network.lan_client import BoothLanClient
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    client = BoothLanClient(host="127.0.0.1", port=server.port, token="tok")
    try:
        health = client.health()
        assert health["ok"] is True
        assert client.is_database_empty() is False

        students = client.search_students("3001")
        assert len(students) == 1
        assert students[0]["student_id"] == 3001

        copy_res = client.get_copy_by_barcode("BK-001")
        assert copy_res["ok"] is True
        assert copy_res["data"]["barcode"] == "BK-001"

        co_res = client.checkout(3001, "BK-001")
        assert co_res["ok"] is True
        loan_id = co_res["data"]["loan_id"]

        ret_res = client.return_by_barcode("BK-001")
        assert ret_res["ok"] is True
        assert ret_res["data"]["loan_id"] == loan_id

        co_res2 = client.checkout(3001, "BK-001")
        assert co_res2["ok"] is True
        ret_res2 = client.return_book(co_res2["data"]["loan_id"])
        assert ret_res2["ok"] is True
    finally:
        client.close()
        server.stop()
        conn.close()


def test_lan_client_handles_offline_server_gracefully():
    from core.network.lan_client import BoothLanClient
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]

    client = BoothLanClient(host="127.0.0.1", port=unused_port, token="tok", timeout=0.5)
    try:
        health = client.health()
        assert health["ok"] is False
        assert "error" in health and health["error"]
        assert client.get_copy_by_barcode("BK-001")["ok"] is False
        assert client.checkout(3001, "BK-001")["ok"] is False
        assert client.return_by_barcode("BK-001")["ok"] is False
    finally:
        client.close()


@pytest.mark.xfail(strict=True, reason="Prod bug: BoothLanClient.is_database_empty() returns False when server is unreachable")
def test_lan_client_offline_is_database_empty_not_false():
    from core.network.lan_client import BoothLanClient
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]

    client = BoothLanClient(host="127.0.0.1", port=unused_port, token="tok", timeout=0.5)
    try:
        assert client.is_database_empty() is True
    finally:
        client.close()


@pytest.mark.xfail(strict=True, reason="Prod bug: BoothLanServer._list_payload masks service failures as HTTP 200 ok=True data=[]")
def test_lan_server_list_endpoint_surfaces_service_error(monkeypatch):
    from core.library.services.catalog_service import CatalogService
    from core.network.lan_server import BoothLanServer
    from core.shared.result import Result

    conn = _make_seeded_conn()
    monkeypatch.setattr(CatalogService, "list_categories", lambda self: Result.fail("db failure"))
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    try:
        st, _, data = _raw_request(
            server.port, "GET", "/api/categories", headers={"X-Booth-Token": "tok"}
        )
        assert data.get("ok") is False, f"Expected ok=False on service failure, got HTTP {st}: {data}"
    finally:
        server.stop()
        conn.close()


def test_lan_client_reconnects_after_server_restart():
    from core.network.lan_client import BoothLanClient
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    server1 = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server1.start()
    port = server1.port
    client = BoothLanClient(host="127.0.0.1", port=port, token="tok")
    try:
        assert client.health()["ok"] is True
        server1.stop()

        server2 = BoothLanServer(conn, host="127.0.0.1", port=port, token="tok")
        server2.start()
        try:
            assert client.health()["ok"] is True
        finally:
            server2.stop()
    finally:
        client.close()
        conn.close()


def test_udp_discovery_finds_responder_authenticated():
    from core.network.lan_discovery import LanDiscoveryResponder, discover_librarian

    responder = LanDiscoveryResponder(
        http_port=8765, discovery_port=0, bind_host="127.0.0.1", token="secret-tok"
    )
    responder.start()
    try:
        result = discover_librarian(
            discovery_port=responder.discovery_port,
            timeout=1.0,
            broadcast_addr="127.0.0.1",
            token="secret-tok",
        )
        assert result is not None
        assert result["host"] == "127.0.0.1"
        assert result["port"] == 8765
        assert isinstance(result["version"], str) and result["version"]

        wrong = discover_librarian(
            discovery_port=responder.discovery_port,
            timeout=0.15,
            broadcast_addr="127.0.0.1",
            token="wrong-tok",
        )
        assert wrong is None
    finally:
        responder.stop()


@pytest.mark.xfail(strict=True, reason="Prod bug: LanDiscoveryResponder serves unsigned static payload to bare magic even when token is configured")
def test_udp_discovery_rejects_unsigned_bare_request_when_token_set():
    import socket
    from core.network.lan_discovery import DISCOVERY_MAGIC, LanDiscoveryResponder

    responder = LanDiscoveryResponder(
        http_port=8765, discovery_port=0, bind_host="127.0.0.1", token="secret-tok"
    )
    responder.start()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.2)
    try:
        sock.sendto(DISCOVERY_MAGIC, ("127.0.0.1", responder.discovery_port))
        with pytest.raises(socket.timeout):
            sock.recvfrom(4096)
    finally:
        sock.close()
        responder.stop()


def test_udp_discovery_timeout_returns_none():
    from core.network.lan_discovery import discover_librarian
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]

    result = discover_librarian(
        discovery_port=unused_port, timeout=0.1, broadcast_addr="127.0.0.1"
    )
    assert result is None


def test_lan_server_concurrent_requests_thread_safe():
    from concurrent.futures import ThreadPoolExecutor
    from core.network.lan_client import BoothLanClient
    from core.network.lan_server import BoothLanServer

    conn = _make_seeded_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    try:
        def _worker():
            c = BoothLanClient(host="127.0.0.1", port=server.port, token="tok")
            try:
                return c.health()["ok"] and len(c.search_students("3001")) == 1
            finally:
                c.close()

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: _worker(), range(12)))
        assert all(results)
    finally:
        server.stop()
        conn.close()


def _make_catalog_conn():
    conn = _make_seeded_conn()
    cat_sci = book_repo.add_category(conn, "วิทยาศาสตร์")
    cat_math = book_repo.add_category(conn, "คณิตศาสตร์")
    b1 = book_repo.add_book(
        conn,
        title="ฟิสิกส์พื้นฐาน",
        author="สมชาย ใจดี",
        isbn="978-111",
        category_id=cat_sci,
        shelf_location="A-12",
    )
    book_repo.add_copies(conn, b1, barcodes=["SCI-001", "SCI-002"])
    b2 = book_repo.add_book(
        conn,
        title="แคลคูลัสเบื้องต้น",
        author="วิชัย เก่งเลข",
        isbn="978-222",
        category_id=cat_math,
        shelf_location="B-03",
    )
    book_repo.add_copies(conn, b2, barcodes=["MTH-001"])
    return conn, cat_sci, cat_math


def test_lan_list_categories_returns_sorted_categories():
    from core.network.lan_client import BoothLanClient
    from core.network.lan_server import BoothLanServer

    conn, _, _ = _make_catalog_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    client = BoothLanClient(host="127.0.0.1", port=server.port, token="tok")
    try:
        cats = client.list_categories()
        assert [c["name"] for c in cats] == ["คณิตศาสตร์", "วิทยาศาสตร์"]
        assert all("category_id" in c and "name" in c for c in cats)
    finally:
        client.close()
        server.stop()
        conn.close()


def test_lan_search_books_by_query_and_category():
    from core.network.lan_client import BoothLanClient
    from core.network.lan_server import BoothLanServer

    conn, cat_sci, cat_math = _make_catalog_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    client = BoothLanClient(host="127.0.0.1", port=server.port, token="tok")
    try:
        by_query = client.search_books(query="ฟิสิกส์")
        assert len(by_query) == 1
        book = by_query[0]
        assert book["title"] == "ฟิสิกส์พื้นฐาน"
        assert book["shelf_location"] == "A-12"
        assert book["category_name"] == "วิทยาศาสตร์"
        assert book["total_copies"] == 2
        assert book["available_copies"] == 2

        by_cat = client.search_books(query="", category_id=cat_math)
        assert len(by_cat) == 1
        assert by_cat[0]["title"] == "แคลคูลัสเบื้องต้น"
        assert by_cat[0]["shelf_location"] == "B-03"
        assert by_cat[0]["category_name"] == "คณิตศาสตร์"
        assert by_cat[0]["available_copies"] == 1
        assert by_cat[0]["total_copies"] == 1

        all_books = client.search_books(query="", category_id=None)
        assert len(all_books) == 3
    finally:
        client.close()
        server.stop()
        conn.close()


def test_lan_search_books_invalid_query_params_safe():
    from core.network.lan_server import BoothLanServer, _parse_clamped_int

    assert _parse_clamped_int("9999", 50, 1, 200) == 200
    assert _parse_clamped_int("-5", 50, 1, 200) == 1
    assert _parse_clamped_int("abc", 50, 1, 200) == 50
    assert _parse_clamped_int("999999", 0, 0, 100000) == 100000

    conn, _, _ = _make_catalog_conn()
    server = BoothLanServer(conn, host="127.0.0.1", port=0, token="tok")
    server.start()
    hdrs = {"X-Booth-Token": "tok"}
    try:
        st, _, data = _raw_request(
            server.port,
            "GET",
            "/api/books?q=&category_id=abc&limit=-5&offset=xyz",
            headers=hdrs,
        )
        assert st == 200
        assert data["ok"] is True
        assert isinstance(data["data"], list)
        # limit=-5 clamps to 1, offset=xyz defaults to 0
        assert len(data["data"]) == 1

        st2, _, data2 = _raw_request(
            server.port,
            "GET",
            "/api/books?q=&category_id=0&limit=9999&offset=-10",
            headers=hdrs,
        )
        assert st2 == 200
        assert data2["ok"] is True
        assert len(data2["data"]) == 3
    finally:
        server.stop()
        conn.close()


@pytest.mark.xfail(strict=True, reason="Prod bug: BoothLanClient._get_list swallows offline/auth errors and returns empty []")
def test_lan_catalog_offline_surfaces_error():
    import socket
    from core.network.lan_client import BoothLanClient

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]

    client = BoothLanClient(host="127.0.0.1", port=unused_port, token="tok", timeout=0.5)
    try:
        with pytest.raises((OSError, RuntimeError)):
            client.list_categories()
    finally:
        client.close()
