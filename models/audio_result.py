from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class AudioResult:
    temp_path: Path
    extension: str
    content_type: str
    source_kind: str
    metadata: dict[str, Any] = field(default_factory=dict)

