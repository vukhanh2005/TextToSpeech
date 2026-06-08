from __future__ import annotations

import json
from pathlib import Path
from threading import RLock

from models.history_entry import HistoryEntry
from utils.paths import HISTORY_PATH


class HistoryManager:
    def __init__(self, path: Path = HISTORY_PATH) -> None:
        self.path = path
        self._lock = RLock()

    def list_entries(self) -> list[HistoryEntry]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, list):
                    return []
                return [
                    HistoryEntry.from_dict(item)
                    for item in raw
                    if isinstance(item, dict)
                ]
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                return []

    def add(self, entry: HistoryEntry) -> None:
        with self._lock:
            entries = self.list_entries()
            entries.insert(0, entry)
            self._write(entries)

    def update(self, entry_id: str, **changes: object) -> None:
        with self._lock:
            entries = self.list_entries()
            for entry in entries:
                if entry.id == entry_id:
                    for key, value in changes.items():
                        if hasattr(entry, key):
                            setattr(entry, key, value)
                    break
            self._write(entries)

    def clear(self) -> None:
        with self._lock:
            self._write([])

    def _write(self, entries: list[HistoryEntry]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(
                [entry.to_dict() for entry in entries],
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        temp_path.replace(self.path)

