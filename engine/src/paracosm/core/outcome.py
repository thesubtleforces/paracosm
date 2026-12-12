"""What handling one action produced, and the few names every part of a turn shares."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from paracosm.core.actions import Reply

REFEREE_SECONDS = 6.0
NARRATOR_SECONDS = 16.0

HELD_ROLL = "held_roll"  # table note: the turn whose dice are waiting to be narrated
TURN_3 = 3  # by this turn a player should be able to say what they are after
PENDING_PROMPT = "pending_prompt"  # table note: a world idea waiting for its player to confirm


class NarrationRefused(Exception):
    """The narrator declined. The turn ends with a redirect; no other model is asked."""


class NarrationFailed(Exception):
    """No usable scene inside the time budget. The player is asked to tap again."""


class DeliveryPending(Exception):
    """The reply is saved but could not be delivered yet. It will be delivered later."""


@dataclass
class TurnOutcome:
    reply: Reply
    campaign_id: str | None = None
    state: dict[str, Any] | None = None
    journal: dict[str, Any] | None = None
    outbox: list[dict[str, Any]] = field(default_factory=list)
    status: str | None = None
