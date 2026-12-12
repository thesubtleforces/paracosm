"""The shape of a campaign's state.

State is plain data owned by code. A model never writes it: the narrator proposes a few
bounded changes and code decides which of them happen.
"""

from __future__ import annotations

import dataclasses
import types
import typing
from dataclasses import dataclass, field
from typing import Any, TypeVar, get_args, get_origin, get_type_hints

STATE_VERSION = 1

STATS: tuple[str, ...] = ("might", "agility", "wits", "presence", "spirit")
STAT_EMOJI = {"might": "💪", "agility": "🤸", "wits": "🧠", "presence": "🗣", "spirit": "🕯"}

# The fixed difficulty scale. A model picks a step by name; only code turns it into a
# number, so difficulty does not drift when the model behind the narrator changes.
DIFFICULTIES: tuple[str, ...] = ("easy", "routine", "hard", "heroic", "legendary")
DC: dict[str, int] = {"easy": 8, "routine": 11, "hard": 14, "heroic": 17, "legendary": 20}
DIFFICULTY_LABEL = {
    "easy": "Easy",
    "routine": "Routine",
    "hard": "Hard",
    "heroic": "Heroic",
    "legendary": "Legendary",
}

# What a failed attempt can cost, decided before the die is rolled.
RISKS: tuple[str, ...] = ("none", "harm", "heavy_harm", "time", "trouble")
ROLL_MODES: tuple[str, ...] = ("normal", "advantage", "disadvantage")
OUTCOMES: tuple[str, ...] = (
    "critical",
    "strong",
    "success",
    "failure",
    "hard_failure",
    "fumble",
)
SUCCESSES = frozenset({"critical", "strong", "success"})

RATINGS: tuple[str, ...] = ("PG", "PG-13", "R")
FORMS: tuple[str, ...] = ("short", "full", "feature", "epic", "infinite")
CONDITIONS: tuple[str, ...] = ("wounded", "dazed", "pinned", "frightened", "scarred")

THREAT_TIERS: dict[str, dict[str, int]] = {
    "mook": {"defense": 10, "hp": 4, "die": 4},
    "tough": {"defense": 13, "hp": 12, "die": 6},
    "boss": {"defense": 16, "hp": 25, "die": 10},
}

MAX_INVENTORY = 12
MAX_ITEM_NAME = 40


@dataclass
class Character:
    seat: str
    name: str
    concept: str = ""
    player_id: str | None = None
    stats: dict[str, int] = field(default_factory=lambda: dict.fromkeys(STATS, 0))
    hp: int = 10
    hp_max: int = 10
    conditions: list[str] = field(default_factory=list)
    inventory: list[str] = field(default_factory=list)
    look: str = ""  # fixed visual description, used only in art prompts
    dead: bool = False

    def modifier(self, stat: str) -> int:
        return int(self.stats.get(stat, 0))


@dataclass
class Objective:
    id: str
    label: str  # shown in the status line, for example "bell clues"
    total: int = 1
    done: int = 0
    counted: bool = False  # the label reads after a count, even if only one step is left

    @property
    def complete(self) -> bool:
        return self.done >= self.total


@dataclass
class Chapter:
    title: str
    objectives: list[Objective] = field(default_factory=list)
    turn_limit: int = 8
    turns_used: int = 0
    closed: bool = False

    @property
    def complete(self) -> bool:
        return all(o.complete for o in self.objectives)

    def open_objectives(self) -> list[Objective]:
        return [o for o in self.objectives if not o.complete]


@dataclass
class Clock:
    """A visible countdown, for example "2 days to the festival"."""

    unit: str  # "days", "hours", "bells"
    until: str  # "the festival"
    left: int
    every_turns: int = 6  # one step is spent each time this many turns pass
    turns_into_step: int = 0


@dataclass
class Threat:
    name: str
    tier: str
    defense: int
    hp: int
    die: int


@dataclass
class PendingChoice:
    """A choice shown under the last scene, with its check committed in advance."""

    key: str
    label: str
    emoji: str = ""
    stat: str | None = None  # None means no roll: the outcome is certain
    difficulty: str | None = None
    risk: str = "none"
    objective: str | None = None  # the objective this choice works toward
    sets_flag: str | None = None
    attack: bool = False


@dataclass
class Scene:
    location: str = ""
    summary: str = ""  # one or two sentences: where things stand right now
    last_narration: str = ""
    threat: Threat | None = None


@dataclass
class Tally:
    rolls: int = 0
    best_total: int | None = None
    worst_total: int | None = None
    started_at: float = 0.0
    fourth_wall: int = 0
    refusals: int = 0


@dataclass
class Settings:
    rating: str = "PG-13"
    dice_shown: bool = True
    permadeath: bool = False
    pictures: str = "normal"  # off | fewer | normal | more


@dataclass
class CampaignState:
    title: str
    goal: str
    stakes: str = ""
    world_id: str = ""
    form: str = "short"
    tone: str = ""
    style: str = ""  # art style, fixed for the campaign
    version: int = STATE_VERSION
    settings: Settings = field(default_factory=Settings)
    seats: list[Character] = field(default_factory=list)
    chapters: list[Chapter] = field(default_factory=list)
    chapter: int = 0
    clock: Clock | None = None
    scene: Scene = field(default_factory=Scene)
    flags: dict[str, bool] = field(default_factory=dict)  # tracked choices
    notes: dict[str, int] = field(default_factory=dict)  # small counters owned by code
    recap: str = ""
    turn: int = 0
    turns_since_progress: int = 0
    pending: list[PendingChoice] = field(default_factory=list)
    pending_seq: int = 0  # the turn that issued the pending choices
    retry: dict[str, Any] | None = None  # an action waiting for "try again"
    tally: Tally = field(default_factory=Tally)
    ended: bool = False
    ending_id: str | None = None

    # -- lookups -------------------------------------------------------------------

    def seat_of(self, player_id: str) -> Character | None:
        for seat in self.seats:
            if seat.player_id == player_id:
                return seat
        return None

    def current_chapter(self) -> Chapter | None:
        if 0 <= self.chapter < len(self.chapters):
            return self.chapters[self.chapter]
        return None

    def open_objectives(self) -> list[Objective]:
        chapter = self.current_chapter()
        return chapter.open_objectives() if chapter else []

    def objective(self, objective_id: str | None) -> Objective | None:
        if not objective_id:
            return None
        for objective in self.open_objectives():
            if objective.id == objective_id:
                return objective
        return None

    def pending_choice(self, key: str) -> PendingChoice | None:
        for choice in self.pending:
            if choice.key == key:
                return choice
        return None


T = TypeVar("T")


def to_json(value: Any) -> Any:
    """Turn state into plain JSON-ready data."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_json(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, list | tuple):
        return [to_json(v) for v in value]
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    return value


def _build(tp: Any, raw: Any) -> Any:
    if raw is None:
        return None
    origin = get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        options = [a for a in get_args(tp) if a is not type(None)]
        return _build(options[0], raw) if len(options) == 1 else raw
    if dataclasses.is_dataclass(tp) and isinstance(tp, type):
        return from_json(tp, raw)
    if origin in (list, tuple):
        (inner,) = get_args(tp)[:1] or (Any,)
        items = [_build(inner, item) for item in raw]
        return tuple(items) if origin is tuple else items
    if origin is dict:
        args = get_args(tp)
        inner = args[1] if len(args) == 2 else Any
        return {str(k): _build(inner, v) for k, v in raw.items()}
    return raw


def from_json(cls: type[T], raw: dict[str, Any]) -> T:
    """Rebuild a state object, ignoring fields this version does not know."""
    hints = get_type_hints(cls)
    kwargs: dict[str, Any] = {}
    for f in dataclasses.fields(cls):  # type: ignore[arg-type]
        if f.name in raw:
            kwargs[f.name] = _build(hints[f.name], raw[f.name])
    return cls(**kwargs)


def load_state(raw: dict[str, Any]) -> CampaignState:
    return from_json(CampaignState, raw)


def dump_state(state: CampaignState) -> dict[str, Any]:
    out = to_json(state)
    assert isinstance(out, dict)
    return out
