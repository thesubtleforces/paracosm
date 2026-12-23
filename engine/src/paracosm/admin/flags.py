"""Switches and feature flags.

Switches are the few global controls the launch runs on (open the doors, show offers,
take payments, pause free play). They ship off, live in the database so they can change
without a restart, and every change is written to the event log.

Flags are per-player values, used for early access and prompt tests.
"""

from __future__ import annotations

from collections.abc import Mapping

from paracosm.config import Config
from paracosm.events import EventLog
from paracosm.store.db import MainDB

SWITCHES: dict[str, str] = {
    "maintenance": "Everyone gets the stepped-away message; no turns run.",
    "offers_enabled": "Offers are shown at an ending and at an allowance.",
    "payments_enabled": "Purchases can complete.",
    "sales_stopped": "New purchases are refused (trips on its own in an outage).",
    "free_play_paused": "Free players cannot start new stories (trips on a spend alarm).",
    "media_paused": "No generated pictures, clips or voice (trips on a spend alarm).",
    "payment_test": "Every price is 1 Star and only the maker can buy. Ignored in production.",
    "founders_pick": "Founders choose, once a month, what comes next (/pick).",
    "world_jam": "Players put forward worlds of their own and vote (/jam).",
    "oneoffs_on_inspired": "One-off purchases are sold on stories built on a named property.",
    "apple_payments": "Plans can be bought in the iPhone app, through Apple.",
    "app_notifications": "Phones that asked are told when the maker answers, a chronicle "
    "is ready, or a story waits. Never any of a story's words.",
    "daily": "The Daily is open: one approved chapter a day, for everyone (/daily).",
    "app_devices": "Any install of the app, or a browser on the site, may sign in. Off: "
    "only installs already known here, or holding an invitation.",
    "walks": "A finished story's last place can be stepped into (a plan's scenes, or one "
    "bought on its own). Trips off when the vendor's count and the game's disagree.",
    "steered_clips": "In a chat, a cutscene is first tried as the longer kind, made at the "
    "video vendor in two beats. Any trouble, and the short kind is made instead.",
    "long_stories": "Epic and Without end are offered to the plans that have them. Off: "
    "nobody is offered either, and a saga already begun still goes on (paracosm gates long).",
}

_TRUE = "1"
_FALSE = "0"


class Switches:
    def __init__(self, db: MainDB, config: Config, events: EventLog | None = None) -> None:
        self.db = db
        self.config = config
        self.events = events

    def _default(self, name: str) -> bool:
        return bool(getattr(self.config, name, False))

    def get(self, name: str) -> bool:
        if name not in SWITCHES:
            raise KeyError(f"unknown switch: {name}")
        stored = self.db.kv_get(f"switch:{name}")
        return self._default(name) if stored is None else stored == _TRUE

    def set(self, name: str, value: bool, *, reason: str = "", by: str = "owner") -> None:
        if name not in SWITCHES:
            raise KeyError(f"unknown switch: {name}")
        before = self.get(name)
        self.db.kv_set(f"switch:{name}", _TRUE if value else _FALSE)
        if self.events is not None and before != value:
            self.events.log("ops.switch", switch=name, value=value, reason=reason, by=by)

    def all(self) -> dict[str, bool]:
        return {name: self.get(name) for name in SWITCHES}


class Flags:
    def __init__(self, db: MainDB, defaults: Mapping[str, str] | None = None) -> None:
        self.db = db
        self.defaults = dict(defaults or {})

    def get(self, player_id: str | None, flag: str) -> str | None:
        if player_id is not None:
            value = self.db.scalar(
                "SELECT value FROM player_flags WHERE player_id = ? AND flag = ?",
                (player_id, flag),
            )
            if value is not None:
                return str(value)
        return self.defaults.get(flag)

    def is_on(self, player_id: str | None, flag: str) -> bool:
        return (self.get(player_id, flag) or "").lower() in ("1", "true", "on", "yes")

    def set(self, player_id: str, flag: str, value: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO player_flags (player_id, flag, value) VALUES (?, ?, ?) "
                "ON CONFLICT(player_id, flag) DO UPDATE SET value = excluded.value",
                (player_id, flag, value),
            )

    def clear(self, player_id: str, flag: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "DELETE FROM player_flags WHERE player_id = ? AND flag = ?", (player_id, flag)
            )
