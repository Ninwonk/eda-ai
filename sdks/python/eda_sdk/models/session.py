"""Session lifecycle types returned by EdaService.connect()."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SessionInfo:
    """Describes an established E132 session."""

    session_id: str
    equipment_name: str
    principal_id: str
    established_at: datetime


@dataclass(frozen=True)
class EquipmentInfo:
    """Basic equipment identity returned by E132 GetEquipmentInformation."""

    equipment_name: str
    salt: bytes
