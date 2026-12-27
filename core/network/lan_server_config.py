"""JSON configuration persistence for Librarian embedded LAN server settings."""

from typing import Any, Dict, Optional

from core.network.booth_config import (
    DEFAULT_BOOTH_TOKEN,
    DEFAULT_DISCOVERY_PORT,
    DEFAULT_LAN_PORT,
)
from core.network.config_io import (
    clean_token,
    load_json_config,
    parse_valid_port,
    save_json_config,
)


def default_lan_server_config() -> Dict[str, Any]:
    """Return a fresh default Librarian LAN server config dictionary."""
    return {
        "enabled": True,
        "port": DEFAULT_LAN_PORT,
        "discovery_port": DEFAULT_DISCOVERY_PORT,
        "token": DEFAULT_BOOTH_TOKEN,
    }


def _normalize_config(raw: Any) -> Dict[str, Any]:
    """Coerce parsed JSON mapping into a validated LAN server config dict."""
    cfg = default_lan_server_config()
    if not isinstance(raw, dict):
        return cfg
    if isinstance(raw.get("enabled"), bool):
        cfg["enabled"] = raw["enabled"]
    cfg["port"] = parse_valid_port(raw.get("port"), DEFAULT_LAN_PORT)
    cfg["discovery_port"] = parse_valid_port(raw.get("discovery_port"), DEFAULT_DISCOVERY_PORT)
    cfg["token"] = clean_token(raw.get("token"), DEFAULT_BOOTH_TOKEN)
    return cfg


def load_lan_server_config(path: Optional[str]) -> Dict[str, Any]:
    """Load Librarian LAN server config from JSON, falling back to defaults."""
    return load_json_config(path, _normalize_config, default_lan_server_config)


def save_lan_server_config(path: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Persist Librarian LAN server config as UTF-8 JSON and return normalized dict."""
    return save_json_config(path, cfg, _normalize_config)
