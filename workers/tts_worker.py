from __future__ import annotations

import logging
import traceback
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from models.audio_result import AudioResult
from services.tts_service import TtsService


class TtsWorker(QObject):
    status_changed = Signal(str)
    progress_changed = Signal(int, int)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, service: TtsService, arguments: dict[str, Any]) -> None:
        super().__init__()
        self.service = service
        self.arguments = arguments
        self.logger = logging.getLogger(__name__)

    @Slot()
    def run(self) -> None:
        try:
            result: AudioResult = self.service.generate(
                **self.arguments,
                status_callback=self.status_changed.emit,
                progress_callback=self.progress_changed.emit,
            )
            self.succeeded.emit(result)
        except Exception as exc:
            self.logger.error("TTS worker failed: %s\n%s", exc, traceback.format_exc())
            self.failed.emit(str(exc))
        finally:
            self.finished.emit()

