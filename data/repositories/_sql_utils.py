"""Shared SQL helper utilities for repository modules."""


def escape_like(val: str) -> str:
    """Escape SQL LIKE wildcards (%, _) and backslash escape character."""
    return val.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
