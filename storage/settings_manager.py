from __future__ import annotations

import json
import os
from pathlib import Path
from threading import RLock
from typing import Any

from dotenv import dotenv_values, set_key

from utils.paths import ENV_PATH, SETTINGS_PATH


class SettingsManager:
    DEFAULT_URL = "https://api.shopaikey.com/tts/openai/speech"

    def __init__(
        self,
        settings_path: Path = SETTINGS_PATH,
        env_path: Path = ENV_PATH,
    ) -> None:
        self.settings_path = settings_path
        self.env_path = env_path
        self._lock = RLock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            if not self.settings_path.exists():
                return {}
            try:
                value = json.loads(self.settings_path.read_text(encoding="utf-8"))
                return value if isinstance(value, dict) else {}
            except (OSError, json.JSONDecodeError):
                return {}

    def save_value(self, key: str, value: Any) -> None:
        with self._lock:
            data = self.load()
            data[key] = value
            self._atomic_write(data)

    def get(self, key: str, default: Any = None) -> Any:
        return self.load().get(key, default)

    def get_api_key(self) -> str:
        value = dotenv_values(self.env_path).get("API_KEY") if self.env_path.exists() else None
        return str(value or os.getenv("API_KEY", "")).strip()

    def save_api_key(self, api_key: str) -> None:
        self.env_path.touch(exist_ok=True)
        set_key(str(self.env_path), "API_KEY", api_key.strip(), quote_mode="never")

    def get_api_url(self) -> str:
        value = dotenv_values(self.env_path).get("URL") if self.env_path.exists() else None
        return str(value or os.getenv("URL") or self.DEFAULT_URL).strip()

    def _atomic_write(self, data: dict[str, Any]) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.settings_path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp_path.replace(self.settings_path)

