"""JSON configuration persistence for Booth LAN connection settings."""

from typing import Any, Dict

from core.network.config_io import (
    clean_token,
    load_json_config,
    parse_valid_port,
    save_json_config,
)

DEFAULT_LAN_PORT = 8765
DEFAULT_DISCOVERY_PORT = 8766
DEFAULT_BOOTH_TOKEN = "123456"


def _default_config() -> Dict[str, Any]:
    """Return a fresh default Booth LAN config dictionary."""
    return {
        "host": "",
        "port": DEFAULT_LAN_PORT,
        "token": DEFAULT_BOOTH_TOKEN,
    }


def _normalize_config(raw: Any) -> Dict[str, Any]:
    """Coerce parsed JSON mapping into a valid Booth LAN config dictionary."""
    cfg = _default_config()
    if not isinstance(raw, dict):
        return cfg
    if isinstance(raw.get("host"), str):
        cfg["host"] = raw["host"].strip()
    cfg["port"] = parse_valid_port(raw.get("port"), DEFAULT_LAN_PORT)
    cfg["token"] = clean_token(raw.get("token"), DEFAULT_BOOTH_TOKEN)
    return cfg


def load_booth_config(path: str) -> Dict[str, Any]:
    """Load Booth LAN config from JSON, falling back to defaults if missing or corrupt."""
    return load_json_config(path, _normalize_config, _default_config)


def save_booth_config(path: str, config: Dict[str, Any]) -> None:
    """Persist Booth LAN config as UTF-8 JSON, creating parent directories if needed."""
    save_json_config(path, config, _normalize_config)
