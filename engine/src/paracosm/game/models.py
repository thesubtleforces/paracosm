"""The shape of a campaign's state.

State is plain data owned by code. A model never writes it: the narrator proposes a few
bounded changes and code decides which of them happen.
"""

from __future__ import annotations

import dataclasses
import re
import types
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar, get_args, get_origin, get_type_hints

STATE_VERSION = 1

STATS: tuple[str, ...] = ("might", "agility", "wits", "presence", "spirit")


def best_stat(stats: Mapping[str, int]) -> str:
    """What someone does best: the highest of their strengths, the first named on a tie."""
    return max(STATS, key=lambda stat: int(stats.get(stat, 0)))


def strongest_first(stats: Mapping[str, int]) -> list[str]:
    """The five strengths, what comes most easily first. Equal ones keep their order."""
    return sorted(STATS, key=lambda stat: -int(stats.get(stat, 0)))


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
    "narrow",  # a near miss: it works, and what was at risk is paid all the same
    "failure",
    "hard_failure",
    "fumble",
)
SUCCESSES = frozenset({"critical", "strong", "success", "narrow"})
# How far short of its mark a roll may fall and still work, at a cost. The scale above is
# the classic edition's, on which an ordinary task was close to an even chance: played for
# real, 46 rolls in 100 failed and a story could go nine turns with nothing gained. Easier
# numbers would have fixed the failing and taken the bite out of the clock and of wounds.
# A near miss keeps both: the story moves, and the cost lands as often as it did.
NEAR_MISS = 3

RATINGS: tuple[str, ...] = ("PG", "PG-13", "R")
FORMS: tuple[str, ...] = ("short", "full", "table", "daily", "feature", "epic", "infinite")
CONDITIONS: tuple[str, ...] = ("wounded", "dazed", "pinned", "frightened", "scarred")


def cap_rating(rating: str, ceiling: str) -> str:
    """The milder of a rating and a ceiling."""
    if rating not in RATINGS:
        return ceiling
    return rating if RATINGS.index(rating) <= RATINGS.index(ceiling) else ceiling


THREAT_TIERS: dict[str, dict[str, int]] = {
    "mook": {"defense": 10, "hp": 4, "die": 4},
    "tough": {"defense": 13, "hp": 12, "die": 6},
    "boss": {"defense": 16, "hp": 25, "die": 10},
}

MAX_INVENTORY = 12
TRIED_KEPT = 12  # the moves of a chapter that are remembered, newest last
# A note kept for a tracked choice that was put to the player before the finale and has had
# its answer, one way or the other (``pacing``): it is not open any more.
SETTLED = "settled:"
MAX_ITEM_NAME = 40

# Words that say nothing of which thing is meant: "my lamp" is "the storm lamp".
_LITTLE_WORDS = frozenset(
    ["a", "an", "the", "my", "your", "his", "her", "their", "its", "our", "of", "own", "old", "s"]
)


def item_words(text: str) -> frozenset[str]:
    """The words that say which thing is meant, whatever the case or the punctuation."""
    return frozenset(re.findall(r"[a-z0-9]+", text.lower())) - _LITTLE_WORDS


# Words that join an action's parts, or belong to its verb ("look at", "pick up").
_JOINING_WORDS = frozenset(
    ["and", "or", "at", "to", "up", "out", "in", "into", "on", "with", "for", "then"]
)


def _said(action: str) -> list[str]:
    """An action's words that say what it is, in order: the verb first, then the thing it
    is at. One of a thing and several of it are the same word here."""
    found = re.findall(r"[a-z0-9]+", action.lower())
    kept = [w for w in found if w not in _LITTLE_WORDS and w not in _JOINING_WORDS]
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in kept]


def been_at(way: str, moves: Sequence[str]) -> bool:
    """Whether one of a hero's moves was already at the thing an action points at: a move
    that names all of that thing. "Check the loose stair tread behind you" has been at
    "Check the loose stair tread", and "Study the keeper's logbook" at "Read the keeper's
    logbook". One word is too little to tell a thing by ("the hatch" is in "Find the
    hatch key"), so a thing of one word wants the same verb as well."""
    verb, *thing = _said(way) or [""]
    if not thing:
        return False
    for move in moves:
        said = _said(move)
        if set(thing) <= set(said) and (len(thing) > 1 or said[:1] == [verb]):
            return True
    return False


def carried_as(named: str, inventory: Sequence[str]) -> list[str]:
    """The things a hero carries that a few words could mean: the one of that very name,
    or else every one whose name holds those words or is held in them.

    A player says "the logbook" of "the keeper's logbook" and "my lamp" of "storm lamp", and
    the referee is asked to name a thing as the player did. Matched letter for letter, a
    hero was told three times running that turning a key they were holding "cannot happen
    in this world" (a real story, 24 December 2026)."""
    plain = " ".join(named.lower().split())
    exact = [item for item in inventory if " ".join(item.lower().split()) == plain]
    if exact:
        return exact[:1]
    words = item_words(named)
    if not words:
        return []
    return [
        item for item in inventory
        if (theirs := item_words(item)) and (words <= theirs or theirs <= words)
    ]  # fmt: skip


def one_thing(named: str) -> str:
    """The first thing of a list of things. A scene earns one thing at most, and a narrator
    that wrote two into the one place ("brass lamp key, coil of rope") left a hero
    carrying a single thing of that name, which no words for either half could find."""
    return re.split(r"\s*[,;]\s*", named.strip(), maxsplit=1)[0].strip()


# A table of several players. A round closes this long after its first move, or at once
# when everyone present has moved.
PACES: dict[str, float] = {"live": 90.0, "relaxed": 900.0, "post": 86_400.0}
DEFAULT_PACE = "relaxed"
SEAT_LETTERS = "abcdef"
MAX_SEATS = len(SEAT_LETTERS)
AWAY_AFTER = 2  # rounds in a row without a move before the table stops waiting for a seat
TABLE_MAX_RATING = "PG-13"  # a group can hold people who never asked for an R-rated story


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
    held: int = 0  # at a table: rounds in a row this seat has let pass without a move
    # A player's own hero, made as someone who preys on people. Played in private at R
    # only (the maker's choice, 24 December 2026): ``core/heroes.py`` says where.
    preys: bool = False

    def modifier(self, stat: str) -> int:
        return int(self.stats.get(stat, 0))


@dataclass
class Objective:
    id: str
    label: str  # shown in the status line, for example "bell clues"
    total: int = 1
    done: int = 0
    counted: bool = False  # the label reads after a count, even if only one step is left
    # Closed by events with its work not done. The story's clockwork is finished with it,
    # and it is never shown as done: a gate was driven in under a line that read "2 of 2
    # breaches held" (seen by an independent reader in two real stories).
    lost: bool = False

    @property
    def complete(self) -> bool:
        return self.done >= self.total or self.lost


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
    emoji: str = ""  # what a chat shows: the kind's own (game/kinds.py)
    kind: str = ""  # what kind of thing it is; "" in a story begun before there were kinds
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
    softened: bool = False  # someone at the table asked for this beat to be toned down
    # The narrator's own note of where people and things are, carried from scene to scene.
    # No player is ever shown it: it may name people they have not met.
    whereabouts: str = ""


@dataclass
class Declaration:
    """One player's move for the round, with its check committed when it was declared."""

    seat: str
    label: str  # what the table is shown: the choice, or the referee's reading of typed words
    check: dict[str, Any] = field(default_factory=dict)
    at: float = 0.0


@dataclass
class Round:
    """A round at a table of several players: everyone declares, then it resolves once."""

    number: int = 1
    take: int = 0  # raised when a round is thrown out and asked for again
    declared: list[Declaration] = field(default_factory=list)
    opened_at: float = 0.0  # when the first move came in; 0 while nobody has moved
    closes_at: float = 0.0
    arrived: list[str] = field(default_factory=list)  # seats that joined since the last scene


@dataclass
class Tally:
    rolls: int = 0
    started_at: float = 0.0
    fourth_wall: int = 0
    refusals: int = 0


@dataclass
class Settings:
    rating: str = "PG-13"
    dice_shown: bool = True
    permadeath: bool = False
    pictures: str = "normal"  # off | fewer | normal | more
    voice: str = "off"  # off | on: scenes read aloud, while the plan's voice lasts
    pace: str = DEFAULT_PACE  # at a table: live | relaxed | post


@dataclass
class Faction:
    """Someone in a world without end who wants something, and gets closer to it."""

    name: str
    wants: str
    clock: int = 0  # how far along they are
    of: int = 4  # and how far is far enough


@dataclass
class Known:
    """Someone a saga has met, as the arcs after carry them: so that a name keeps its
    face and its place in the world from one arc to the next. ``who`` and ``look`` are
    the plan's own words for them from the arc that first met them."""

    name: str
    who: str = ""
    look: str = ""
    arc: int = 0  # the arc they were last part of


@dataclass
class Saga:
    """A story made of stories: an Epic's arcs, or the seasons of a world without end.

    Each arc is a story of its own, with its own plan and its own ending. What carries
    from one to the next is kept here, and kept short, so that the hundredth turn costs
    what the tenth did.
    """

    kind: str  # epic | infinite
    title: str  # the saga's name: the title of its first arc
    aim: str  # what the whole of it is about
    arc: int = 1  # which arc or season this story is
    arcs: int = 0  # how many there are in all; 0 for a saga with no end
    summaries: list[str] = field(default_factory=list)  # the arcs before this one, oldest first
    factions: list[Faction] = field(default_factory=list)
    # The people of the arcs before this one, newest first. A saga begun before they were
    # kept has none, and its next arc is planned as arcs were then.
    cast: list[Known] = field(default_factory=list)


@dataclass
class Met:
    """Where and when someone was first met: the place, the chapter counted from one, and
    their place among those met (what is saved keeps no order of its own)."""

    place: str = ""
    chapter: int = 0
    order: int = 0


@dataclass
class CampaignState:
    title: str
    goal: str
    stakes: str = ""
    world_id: str = ""
    form: str = "short"
    tone: str = ""
    style: str = ""  # art style, fixed for the campaign
    # The story's own colours, as the app wears them. Empty: the quiet look, which is
    # also what a story begun before stories had colours wears.
    look: dict[str, str] = field(default_factory=dict)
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
    party: bool = False  # a table of several players, played in rounds
    round: Round | None = None
    saga: Saga | None = None  # set when this story is one arc of a longer one
    places: list[str] = field(default_factory=list)  # where the story has been, newest last
    # Who the player has met, and who each is, in the narrator's own words: so that a
    # name, a face and a manner stay the same from one scene to the next.
    people: dict[str, str] = field(default_factory=dict)
    # Where each of them was met, for the page that gathers them. A story begun before
    # this was kept has none, and its people are shown without it.
    met_at: dict[str, Met] = field(default_factory=dict)
    # What the hero has tried in the chapter being played, in the words each move was
    # shown in, newest last. It is how a way on that the game adds is kept from being one
    # they have already taken (``SpineObjective.way_on``).
    tried: list[str] = field(default_factory=list)

    # -- lookups -------------------------------------------------------------------

    def seat(self, letter: str) -> Character | None:
        for seat in self.seats:
            if seat.seat == letter:
                return seat
        return None

    def players(self) -> list[Character]:
        """The characters someone is playing and who are still alive."""
        return [seat for seat in self.seats if seat.player_id and not seat.dead]

    def present(self) -> list[Character]:
        """The players a round waits for: those who have moved lately."""
        return [seat for seat in self.players() if seat.held < AWAY_AFTER]

    def declared(self, letter: str) -> Declaration | None:
        if self.round is None:
            return None
        return next((d for d in self.round.declared if d.seat == letter), None)

    def waiting(self) -> list[Character]:
        """The present players who have not moved yet this round."""
        return [seat for seat in self.present() if self.declared(seat.seat) is None]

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

    def settled(self, key: str) -> bool:
        """Whether a tracked choice that was put early has had its answer. Taken or turned
        down, it is closed: no scene offers it again, and the finale does not put it."""
        return bool(self.notes.get(SETTLED + key))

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
