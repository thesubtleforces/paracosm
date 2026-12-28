"""Actions and replies: the only two things that cross between a platform and the game.

A platform adapter (Telegram, the API, the terminal) turns whatever arrived into an
``Action`` and turns the game's ``Reply`` back into messages or JSON. The game never sees
a chat id, a message id or a display name it did not ask for.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

ACTION_KINDS = ("start", "tap", "typed", "command", "system")


# The sign on anything that opens a scene to step into. Never a door: "step inside" is
# not set beside doors anywhere in the game (docs/design/BRAND.md says why).
WALK_EMOJI = "🌄"
# The button under a story's last decision: step inside, and do it with your own hands.
ACT_KEY = "wk:act"


@dataclass(frozen=True)
class Action:
    id: str  # unique per incoming update or client request; the de-duplication key
    platform: str  # telegram | app | terminal | system
    player_id: str
    table_id: str
    kind: str
    text: str = ""
    data: Mapping[str, Any] = field(default_factory=dict)
    received_at: float = 0.0
    # Where the reply should go on the platform. Never shown to a model.
    origin: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in ACTION_KINDS:
            raise ValueError(f"unknown action kind: {self.kind}")

    def to_json(self) -> dict[str, Any]:
        out = asdict(self)
        out["data"] = dict(self.data)
        out["origin"] = dict(self.origin)
        return out

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> Action:
        return cls(
            id=str(raw["id"]),
            platform=str(raw["platform"]),
            player_id=str(raw["player_id"]),
            table_id=str(raw["table_id"]),
            kind=str(raw["kind"]),
            text=str(raw.get("text", "")),
            data=dict(raw.get("data") or {}),
            received_at=float(raw.get("received_at", 0.0)),
            origin=dict(raw.get("origin") or {}),
        )


@dataclass(frozen=True)
class Choice:
    """One option under a scene. ``key`` is what a tap sends back."""

    key: str
    label: str
    emoji: str = ""  # what a chat shows beside it
    kind: str = ""  # what kind of thing the hero would be doing: what the app draws
    url: str = ""  # a choice that opens a link (a checkout) and sends nothing back
    chance: int | None = None  # the chance in a hundred that it works; None: no roll
    risk: str = ""  # what it costs if the roll goes against it, in the player's words
    decides: bool = False  # one of the story's deciding choices: an ending turns on it


@dataclass(frozen=True)
class Reply:
    """What the player is shown for one turn, before any platform formatting.

    ``kind`` tells the adapter how much ceremony to use: a scene gets the dice line, the
    status line and choices; a notice is a plain message.
    """

    kind: str  # scene | notice | card | ending | sheet | none (nothing to show)
    text: str
    dice_line: str = ""
    status_line: str = ""
    choices: tuple[Choice, ...] = ()
    free_text_hint: str = ""
    hint: str = ""
    pin: str = ""  # text to pin as the quest message, when it changed
    media: tuple[Mapping[str, Any], ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.text,
            "dice_line": self.dice_line,
            "status_line": self.status_line,
            "choices": [asdict(c) for c in self.choices],
            "free_text_hint": self.free_text_hint,
            "hint": self.hint,
            "pin": self.pin,
            "media": [dict(m) for m in self.media],
            "extra": dict(self.extra),
        }

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> Reply:
        return cls(
            kind=str(raw.get("kind", "notice")),
            text=str(raw.get("text", "")),
            dice_line=str(raw.get("dice_line", "")),
            status_line=str(raw.get("status_line", "")),
            choices=tuple(
                Choice(
                    key=str(c["key"]),
                    label=str(c["label"]),
                    emoji=str(c.get("emoji", "")),
                    kind=str(c.get("kind", "")),
                    url=str(c.get("url", "")),
                    chance=None if c.get("chance") is None else int(c["chance"]),
                    risk=str(c.get("risk", "")),
                    decides=bool(c.get("decides", False)),
                )
                for c in raw.get("choices", [])
            ),
            free_text_hint=str(raw.get("free_text_hint", "")),
            hint=str(raw.get("hint", "")),
            pin=str(raw.get("pin", "")),
            media=tuple(dict(m) for m in raw.get("media", [])),
            extra=dict(raw.get("extra") or {}),
        )


def amend(reply: Reply, **changes: Any) -> Reply:
    """A copy of a reply with some of its parts replaced."""
    data = reply.to_json()
    data.update({k: ([asdict(c) for c in v] if k == "choices" else v) for k, v in changes.items()})
    return Reply.from_json(data)


class Deliverer(Protocol):
    """A platform's way of putting a turn in front of the player.

    Every method must be safe to call again with the same arguments: after a timeout or a
    crash the engine repeats the last step it cannot prove finished.
    """

    def begin(self, action: Action, delivery: dict[str, Any]) -> dict[str, Any]:
        """Acknowledge the action and open a place for the reply. Returns delivery notes."""
        ...

    def progress(
        self, action: Action, delivery: dict[str, Any], text: str,
        roll: Mapping[str, Any] | None = None,
    ) -> None:  # fmt: skip
        """Show something while the turn is being written (the dice reveal). ``roll`` is
        the same roll as numbers, for a platform that can draw it."""
        ...

    def finish(
        self, action: Action, seq: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        """Put the finished reply in place. Returns updated delivery notes."""
        ...

    def stale(self, action: Action) -> None:
        """Tell the player a button they tapped belongs to a moment that has passed."""
        ...

    def origin(self, external_id: str) -> Mapping[str, Any]:
        """Where a reply goes when the game itself acts at a table (a round's time is up)
        and no player's message is there to answer. ``external_id`` is the platform's own
        id for the table."""
        ...


CALLBACK_PREFIX = "c"


def make_callback(rules_version: int, seq: int, key: str) -> str:
    """The data a button carries: the rules version, the turn that issued it, its key."""
    data = f"{CALLBACK_PREFIX}{rules_version}:{seq}:{key}"
    if len(data.encode("utf-8")) > 64:
        raise ValueError("button data is limited to 64 bytes")
    return data


START = "start:"


def start_key(world_id: str, who: int | None = None) -> str:
    """The key of a button that begins a story from the shelf. ``who`` is which of its
    ready heroes is played, counted from nought. Left out, nobody has been chosen: the
    story's own button on the shelf, which begins as the first of them or asks first."""
    return f"{START}{world_id}" if who is None else f"{START}{world_id}:{who}"


def start_of(key: str) -> tuple[str, int | None]:
    """Which story a start button begins, and who was chosen to be played in it. None
    when the button names nobody, and when what follows the story is not a number."""
    world_id, _, who = key[len(START) :].partition(":")
    return world_id, int(who) if who.isdigit() and len(who) < 3 else None


def parse_callback(data: str) -> tuple[int, int, str] | None:
    """Read button data back. Returns (rules version, issuing turn, key) or None."""
    if not data.startswith(CALLBACK_PREFIX):
        return None
    parts = data[len(CALLBACK_PREFIX) :].split(":", 2)
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit() or not parts[2]:
        return None
    return int(parts[0]), int(parts[1]), parts[2]
