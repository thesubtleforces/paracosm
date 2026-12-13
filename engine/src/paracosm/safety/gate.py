"""The gate every action passes before it reaches a table.

The gate answers one question, in code: may this player act at this table right now? A
refusal names a line in the text catalogue, so the player always gets an answer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from paracosm.admin.flags import Flags, Switches
from paracosm.config import Config
from paracosm.safety.limits import Admissions
from paracosm.store.identities import Identities, Player


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""  # a catalogue key when refused
    event: str = ""  # the event to log when refused
    values: Mapping[str, Any] = field(default_factory=dict)  # what the refusal's words need

    @classmethod
    def ok(cls) -> Verdict:
        return cls(True)

    @classmethod
    def no(cls, reason: str, event: str = "access.denied", **values: Any) -> Verdict:
        return cls(False, reason, event, values)


class Gate:
    def __init__(
        self,
        config: Config,
        identities: Identities,
        switches: Switches,
        admissions: Admissions | None = None,
        flags: Flags | None = None,
    ) -> None:
        self.config = config
        self.identities = identities
        self.switches = switches
        self.admissions = admissions
        self.flags = flags

    def is_owner(self, platform: str, user_external_id: str | int | None) -> bool:
        owner = self.config.owner_telegram_id
        return (
            platform == "telegram"
            and owner is not None
            and user_external_id is not None
            and str(user_external_id) == str(owner)
        )

    def admit(
        self,
        *,
        platform: str,
        player: Player,
        user_external_id: str | int | None,
        chat_external_id: str | int | None,
    ) -> Verdict:
        owner = self.is_owner(platform, user_external_id)
        if player.status == "blocked":
            return Verdict.no("access.blocked")
        if self.switches.get("maintenance") and not owner:
            return Verdict.no("system.maintenance")
        if player.status == "restricted":
            why = self.flags.get(player.id, "restricted_for") if self.flags else None
            # An account stopped because its holder is under 18 is not "being looked at".
            return Verdict.no("access.adults_only" if why == "minor" else "access.restricted")
        if owner:
            return Verdict.ok()
        ids = [x for x in (user_external_id, chat_external_id) if x is not None]
        invited = self.identities.is_allowed(platform, ids)
        if self.config.access_mode == "allowlist":
            return Verdict.ok() if invited else Verdict.no("access.closed")
        if self.admissions is None or self.admissions.admitted(player.id):
            return Verdict.ok()
        if invited or player.age_confirmed:
            # They were playing before the doors opened: they take nobody's place.
            self.admissions.admit(player.id, counts=False)
            return Verdict.ok()
        room = not self.switches.get("free_play_paused")
        place = self.admissions.request(player.id, room=room)
        if place == 0:
            return Verdict.ok()
        return Verdict.no("access.waitlisted", "access.waitlisted", place=place)
