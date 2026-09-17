"""Local agent state: poll cursor and suppression timestamps.

A small JSON file so a restarted agent resumes where it stopped instead of
re-notifying everything still in the trigger table.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AgentState:
    cursor: int = 0
    suppressor: dict[str, Any] = field(default_factory=dict)
    processed_total: int = 0

    @classmethod
    def load(cls, path: Path) -> AgentState:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("alert agent state at %s is unreadable (%s); starting fresh", path, exc)
            return cls()
        return cls(
            cursor=int(data.get("cursor", 0)),
            suppressor=dict(data.get("suppressor") or {}),
            processed_total=int(data.get("processed_total", 0)),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"cursor": self.cursor, "suppressor": self.suppressor, "processed_total": self.processed_total},
            indent=2,
        )
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
