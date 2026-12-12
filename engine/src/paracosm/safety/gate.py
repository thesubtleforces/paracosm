"""The gate every action passes before it reaches a table.

The gate answers one question, in code: may this player act at this table right now? A
refusal names a line in the text catalogue, so the player always gets an answer.
"""

from __future__ import annotations

from dataclasses import dataclass

from paracosm.admin.flags import Switches
from paracosm.config import Config
from paracosm.store.identities import Identities, Player


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""  # a catalogue key when refused
    event: str = ""  # the event to log when refused

    @classmethod
    def ok(cls) -> Verdict:
        return cls(True)

    @classmethod
    def no(cls, reason: str, event: str = "access.denied") -> Verdict:
        return cls(False, reason, event)


class Gate:
    def __init__(self, config: Config, identities: Identities, switches: Switches) -> None:
        self.config = config
        self.identities = identities
        self.switches = switches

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
            return Verdict.no("access.restricted")
        if self.config.access_mode == "allowlist" and not owner:
            ids = [x for x in (user_external_id, chat_external_id) if x is not None]
            if not self.identities.is_allowed(platform, ids):
                return Verdict.no("access.closed")
        return Verdict.ok()
