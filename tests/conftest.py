"""Shared pytest isolation guards for the SMTE test suite."""

import ipaddress
import os
import socket
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ALLOWED_HOSTS = {"", "localhost", "127.0.0.1", "::1", "0.0.0.0", "255.255.255.255"}
_ORIG_SOCKET_CONNECT = socket.socket.connect


def _is_local_host(host: Any) -> bool:
    if not isinstance(host, str):
        return False
    if host in _ALLOWED_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _guarded_connect(self: socket.socket, address: Any) -> Any:
    if self.type == socket.SOCK_STREAM and isinstance(address, tuple) and address:
        host = address[0]
        if not _is_local_host(host):
            raise RuntimeError(f"Live external network connection blocked in pytest: {host!r}")
    return _ORIG_SOCKET_CONNECT(self, address)


@pytest.fixture(autouse=True)
def _isolate_settings_storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Prevent any test from mutating ~/.school_project/settings.json."""
    from core.shared import settings_service

    monkeypatch.setattr(
        settings_service,
        "DEFAULT_STORAGE_PATH",
        str(tmp_path / "settings.json"),
    )


@pytest.fixture(autouse=True)
def _isolate_platform_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Redirect platformdirs data/log writes into tmp_path when installed."""
    from data import paths

    if paths.platformdirs is None:
        return

    def _fake_data_path(appname: str = "app", appauthor: Any = False, ensure_exists: bool = False) -> Path:
        target = tmp_path / "app_data" / str(appname)
        if ensure_exists:
            target.mkdir(parents=True, exist_ok=True)
        return target

    def _fake_log_path(appname: str = "app", appauthor: Any = False, ensure_exists: bool = False) -> Path:
        target = tmp_path / "app_logs" / str(appname)
        if ensure_exists:
            target.mkdir(parents=True, exist_ok=True)
        return target

    monkeypatch.setattr(paths.platformdirs, "user_data_path", _fake_data_path)
    monkeypatch.setattr(paths.platformdirs, "user_log_path", _fake_log_path)


@pytest.fixture(autouse=True)
def _block_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Allow loopback/LAN-local sockets while blocking live internet TCP connections."""
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
