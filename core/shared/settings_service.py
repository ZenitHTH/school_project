import os
import json
from typing import Any, Dict, Optional, Union
from core.shared.result import Result, Ok
from core.shared.result_guards import catch_result

MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 48
MIN_UI_SCALE = 0.5
MAX_UI_SCALE = 3.0

DEFAULT_SETTINGS: Dict[str, Any] = {
    "font_family": "System Default",
    "font_size": 14,
    "ui_scale": 1.0,
}

DEFAULT_STORAGE_PATH = os.path.expanduser("~/.school_project/settings.json")


class SettingsService:
    """Service responsible for persisting and retrieving user visual settings."""

    def __init__(self, storage_path: Optional[str] = None) -> None:
        self.storage_path = storage_path or DEFAULT_STORAGE_PATH

    def _ensure_storage_dir(self) -> None:
        target_dir = os.path.dirname(self.storage_path)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)

    def _validate_and_build_payload(
        self,
        settings_or_family: Union[Dict[str, Any], str],
        font_size: Optional[Any] = None,
        ui_scale: Optional[Any] = None,
    ) -> Dict[str, Any]:
        if isinstance(settings_or_family, dict):
            payload = self.load_settings()
            payload.update(settings_or_family)
        else:
            payload = {
                "font_family": str(settings_or_family),
                "font_size": font_size if font_size is not None else 14,
                "ui_scale": ui_scale if ui_scale is not None else 1.0,
            }

        family = str(payload.get("font_family") or "").strip()
        if not family:
            raise ValueError("font_family must not be blank")
        payload["font_family"] = family

        try:
            payload["font_size"] = int(payload["font_size"])
        except (ValueError, TypeError) as e:
            raise ValueError(f"Invalid font_size: {payload.get('font_size')}") from e
        if not (MIN_FONT_SIZE <= payload["font_size"] <= MAX_FONT_SIZE):
            raise ValueError(
                f"font_size must be between {MIN_FONT_SIZE} and {MAX_FONT_SIZE}: {payload['font_size']}"
            )

        try:
            payload["ui_scale"] = float(payload["ui_scale"])
        except (ValueError, TypeError) as e:
            raise ValueError(f"Invalid ui_scale: {payload.get('ui_scale')}") from e
        if not (MIN_UI_SCALE <= payload["ui_scale"] <= MAX_UI_SCALE):
            raise ValueError(
                f"ui_scale must be between {MIN_UI_SCALE} and {MAX_UI_SCALE}: {payload['ui_scale']}"
            )

        return payload

    def load_settings(self) -> Dict[str, Any]:
        """Load persisted settings from JSON file, falling back to defaults."""
        defaults = dict(DEFAULT_SETTINGS)
        if not os.path.exists(self.storage_path):
            return defaults
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                defaults.update(loaded)
            return defaults
        except Exception:
            return defaults

    @catch_result(logger_name="smte.settings", default_error="Failed to persist settings")
    def save_settings(
        self,
        settings_or_family: Union[Dict[str, Any], str],
        font_size: Optional[Any] = None,
        ui_scale: Optional[Any] = None,
    ) -> Result[Dict[str, Any], str]:
        """Validate and save settings to disk storage."""
        payload = self._validate_and_build_payload(settings_or_family, font_size, ui_scale)
        self._ensure_storage_dir()
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        return Ok(payload)

    @catch_result(logger_name="smte.settings", default_error="Failed to reset settings")
    def reset_settings(self) -> Result[Dict[str, Any], str]:
        """Reset settings to default configuration and persist."""
        return self.save_settings(dict(DEFAULT_SETTINGS))
