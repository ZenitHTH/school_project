"""Embedded LAN server status & live configuration @Slot mixin for LibrarianAdminAdapter."""

import json
import logging
from typing import Any

from core.shared.qt_compat import Slot, _sanitize_for_qml
from core.shared.result_guards import safe_slot_dict, safe_slot_result

logger = logging.getLogger("smte.librarian")


class LanConfigAdapterMixin:
    """LAN server info, config read, and live reload slots."""

    @Slot(result=str)
    @safe_slot_dict(logger_name="smte.librarian")
    def getLanServerInfo(self) -> str:
        """Return JSON connection details for the embedded Booth LAN server."""
        server = self.lan_manager.lan_server if self.lan_manager is not None else self.lan_server
        if server is None:
            return json.dumps({"running": False, "ip": "", "port": 0, "token": ""})
        running = bool(
            server.running
            if hasattr(server, "running")
            else getattr(server, "_httpd", None) is not None
        )
        if not running:
            return json.dumps({"running": False, "ip": "", "port": 0, "token": ""})
        return json.dumps({
            "running": True,
            "ip": str(server.get_lan_ip()),
            "port": int(server.port),
            "token": str(server.token),
        })

    def _ensure_lan_manager(self) -> Any:
        """Return active LanServiceManager, creating one lazily when needed."""
        if self.lan_manager is None:
            from core.network.lan_manager import LanServiceManager

            self.lan_manager = LanServiceManager(
                self.conn, config_path=self.lan_config_path, lan_server=self.lan_server
            )
        return self.lan_manager

    @Slot(result=str)
    @safe_slot_dict(logger_name="smte.librarian")
    def getLanConfig(self) -> str:
        """Return JSON status and configuration of the Librarian LAN server."""
        try:
            return json.dumps(_sanitize_for_qml(self._ensure_lan_manager().status_dict()))
        except Exception as exc:
            logger.exception("Failed to read LAN config: %s", exc)
            return json.dumps({"ok": False, "error": str(exc)})

    @Slot(bool, int, int, str, result=str)
    @safe_slot_result(logger_name="smte.librarian")
    def saveAndApplyLanConfig(
        self, enabled: bool, port: int, discovery_port: int, token: str
    ) -> str:
        """Validate, persist, and live-apply Librarian LAN server settings."""
        try:
            mgr = self._ensure_lan_manager()
            result = mgr.apply_config(enabled, port, discovery_port, token)
            self.lan_server = mgr.lan_server
            return json.dumps(_sanitize_for_qml(result))
        except Exception as exc:
            logger.exception("Failed to save and apply LAN config: %s", exc)
            return json.dumps({"ok": False, "error": str(exc)})
