"""What handling one action produced, before it is saved and shown."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from paracosm.core.actions import Reply


@dataclass
class TurnOutcome:
    reply: Reply
    campaign_id: str | None = None
    state: dict[str, Any] | None = None
    journal: dict[str, Any] | None = None
    outbox: list[dict[str, Any]] = field(default_factory=list)
    status: str | None = None
