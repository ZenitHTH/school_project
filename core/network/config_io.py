"""Shared JSON config persistence and validation helpers for LAN settings."""

import json
import os
from typing import Any, Callable, Dict, Optional


def parse_valid_port(raw: Any, default: int) -> int:
    """Return an integer port in 1..65535 (rejecting bool), falling back to default."""
    if isinstance(raw, bool):
        return default
    try:
        port = int(raw)
        return port if 1 <= port <= 65535 else default
    except (TypeError, ValueError):
        return default


def clean_token(raw: Any, default: str) -> str:
    """Return stripped non-empty token string, or default when blank/invalid."""
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped:
            return stripped
    return default


def load_json_config(
    path: Optional[str],
    normalize: Callable[[Any], Dict[str, Any]],
    default_factory: Callable[[], Dict[str, Any]],
) -> Dict[str, Any]:
    """Load JSON config from disk and normalize it, falling back to defaults."""
    if not path or not os.path.exists(path):
        return default_factory()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return normalize(json.load(fh))
    except (OSError, ValueError, TypeError):
        return default_factory()


def save_json_config(
    path: str,
    config: Dict[str, Any],
    normalize: Callable[[Any], Dict[str, Any]],
) -> Dict[str, Any]:
    """Normalize and persist config as UTF-8 JSON with owner-only permissions on POSIX."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    normalized = normalize(config)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(normalized, fh, indent=2, ensure_ascii=False)
    if os.name == "posix":
        os.chmod(path, 0o600)
    return normalized
