from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import uuid4


@dataclass(slots=True)
class HistoryEntry:
    id: str
    created_at: str
    model: str
    speed: float
    character_count: int
    status: str
    file_path: str

    @classmethod
    def create(
        cls,
        model: str,
        speed: float,
        character_count: int,
        status: str,
        file_path: str = "",
    ) -> "HistoryEntry":
        return cls(
            id=uuid4().hex,
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            model=model,
            speed=speed,
            character_count=character_count,
            status=status,
            file_path=file_path,
        )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "HistoryEntry":
        return cls(
            id=str(data.get("id") or uuid4().hex),
            created_at=str(data.get("created_at", "")),
            model=str(data.get("model", "")),
            speed=float(data.get("speed", 1.0)),
            character_count=int(data.get("character_count", 0)),
            status=str(data.get("status", "")),
            file_path=str(data.get("file_path", "")),
        )

