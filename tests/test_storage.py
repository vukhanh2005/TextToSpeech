from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from models.history_entry import HistoryEntry
from storage.history_manager import HistoryManager
from storage.settings_manager import SettingsManager


class StorageTests(unittest.TestCase):
    def test_history_round_trip_and_update(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manager = HistoryManager(Path(directory) / "history.json")
            entry = HistoryEntry.create("tts-1", 1.25, 12, "Đang xử lý")
            manager.add(entry)
            manager.update(entry.id, status="Đã lưu", file_path="audio.mp3")
            loaded = manager.list_entries()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].status, "Đã lưu")
            self.assertEqual(loaded[0].file_path, "audio.mp3")
            manager.clear()
            self.assertEqual(manager.list_entries(), [])

    def test_settings_and_env_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manager = SettingsManager(root / "settings.json", root / ".env")
            manager.save_value("speed", 1.5)
            manager.save_api_key("secret-value")
            self.assertEqual(manager.get("speed"), 1.5)
            self.assertEqual(manager.get_api_key(), "secret-value")


if __name__ == "__main__":
    unittest.main()

