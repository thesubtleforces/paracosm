"""The spine: the plan of a story, made before or during its first chapter.

A spine answers the pilot players' complaint in data. It holds the goal, the stakes, a
clock, chapters with objectives that can be checked off, a finale, and endings keyed to
choices the engine tracks. The player sees the goal, the stakes, the clock and their
progress. The rest is hidden: it lives with the campaign and is never shown or committed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import product
from typing import Any

from paracosm.game.models import (
    Chapter,
    Clock,
    Objective,
    been_at,
    from_json,
    to_json,
)

SPINE_VERSION = 1
# The kinds of story a plan may be. The last two were added for the two kinds most people
# come to a game like this for: a quest (something won from a guarded place and carried
# back), and a romance (a story whose endings turn on whom the hero lets close).
SHAPES: tuple[str, ...] = (
    "mystery", "heist", "escape", "siege", "journey", "rescue", "quest", "romance",
)  # fmt: skip
# Where a place lies on its story's map: nine cells, each by the middle of it, as shares
# of the picture's width and height from its top left corner.
CELLS: dict[str, tuple[float, float]] = {
    "top left": (1 / 6, 1 / 6), "top": (1 / 2, 1 / 6), "top right": (5 / 6, 1 / 6),
    "left": (1 / 6, 1 / 2), "middle": (1 / 2, 1 / 2), "right": (5 / 6, 1 / 2),
    "bottom left": (1 / 6, 5 / 6), "bottom": (1 / 2, 5 / 6), "bottom right": (5 / 6, 5 / 6),
}  # fmt: skip
MAX_MAP_PLACES = 6
MIN_MAP_PLACES = 3  # fewer, and there is nothing a map would show: the story has none


@dataclass
class SpineObjective:
    id: str
    label: str  # shown to the player in the status line ("bell clues")
    total: int = 1
    lead: str = ""  # an action that works toward it, offered if the narrator offers none
    hidden: str = ""  # what the steps really are
    counted: bool = False  # planned as several steps, so its label reads after a count
    # Of several steps: an action toward each, in their order. A plan written before
    # these were asked for has none. (A short story asks for fewer steps than its plan
    # wrote, and the ways on past them stay: other ways to the same end.)
    leads: list[str] = field(default_factory=list)

    def way_on(self, done: int, tried: Sequence[str] = ()) -> str:
        """The action to put on offer toward the step that comes after ``done`` of them:
        that step's own, or the objective's one lead while nothing has been done. Nothing,
        where the plan has no words for that step: its one lead is for its first step,
        and offered again after that it read as the thing the hero had just done (a
        third of the ways on that code added, in 910 scenes played on real models).

        Its steps are counted and not told apart, and a player takes them in any order.
        So a step's way on is passed over where the hero has already been at what it
        points at (``tried``: their moves in this chapter), for the next step's, and so
        round to the earlier ones. (Played on real models: a player who took the second
        step first was told, as the thing to try next, to do what they had just done.)
        Where they have been at all of them, the step's own stands."""
        if 0 <= done < len(self.leads):
            ways = [*self.leads[done:], *self.leads[:done]]
            return next((way for way in ways if not been_at(way, tried)), self.leads[done])
        return self.lead if done <= 0 else ""


@dataclass
class SpineChapter:
    title: str
    premise: str = ""  # hidden: what this chapter is really about
    objectives: list[SpineObjective] = field(default_factory=list)
    exit: str = ""  # hidden: the beat that closes the chapter
    push: str = ""  # hidden: what the world does if the player stalls
    turn_limit: int = 8


@dataclass
class FlagSpec:
    """A choice the story tracks. ``chapter`` is the chapter at whose close it is put to
    the player, counted from 1; 0 is the finale. One put early is lived with: ``taken``
    and ``refused`` say, hidden, what is different from then on, a sentence each way. A
    plan written before choices were put early has every one of them in the finale."""

    key: str
    meaning: str
    lead: str = ""  # the choice as a button label, so that code can always put it on offer
    chapter: int = 0
    taken: str = ""
    refused: str = ""


@dataclass
class SpinePlace:
    """Somewhere the story goes. ``name`` is what a scene there is headed with. ``look``
    is what is seen of it from high above, which is what the story's map is drawn from.
    ``at`` is where it lies on that map: one of ``CELLS``."""

    name: str
    look: str = ""
    at: str = ""


@dataclass
class Ending:
    id: str
    title: str
    when: dict[str, bool] = field(default_factory=dict)  # flag values this ending needs
    sketch: str = ""  # hidden: how it plays out


@dataclass
class SpinePerson:
    """Someone who matters in a story. ``role`` is who they are in a phrase the narrator
    can use before the player has learned the name ("the vault-keeper"). ``look`` is what
    anyone sees of them on meeting them: the narrator describes them by it, and their
    face is drawn from it. A plan written before it was asked for has none."""

    name: str
    role: str = ""
    wants: str = ""
    look: str = ""


@dataclass
class ClockSpec:
    unit: str
    until: str
    steps: int
    every_turns: int = 6


@dataclass
class Spine:
    goal: str
    stakes: str = ""
    truth: str = ""  # hidden: what is really going on
    shape: str = "mystery"
    chapters: list[SpineChapter] = field(default_factory=list)
    finale: str = ""  # hidden: the confrontation the story builds to
    flags: list[FlagSpec] = field(default_factory=list)
    endings: list[Ending] = field(default_factory=list)  # first match wins; last is the default
    clock: ClockSpec | None = None
    version: int = SPINE_VERSION
    # Hidden: the people who matter. A plan written before this was asked for has none.
    people: list[SpinePerson] = field(default_factory=list)
    # The places the story goes, the first being where it opens: what its map is drawn
    # from. A plan written before this was asked for has none, and its story has no map.
    places: list[SpinePlace] = field(default_factory=list)

    # -- building visible state ---------------------------------------------------------

    def visible_chapters(self) -> list[Chapter]:
        return [
            Chapter(
                title=c.title,
                objectives=[
                    Objective(id=o.id, label=o.label, total=max(1, o.total), counted=o.counted)
                    for o in c.objectives
                ],
                turn_limit=c.turn_limit,
            )
            for c in self.chapters
        ]

    def visible_clock(self) -> Clock | None:
        if self.clock is None:
            return None
        return Clock(
            unit=self.clock.unit,
            until=self.clock.until,
            left=max(1, self.clock.steps),
            every_turns=max(1, self.clock.every_turns),
        )

    def initial_flags(self) -> dict[str, bool]:
        return {f.key: False for f in self.flags}

    # -- lookups ------------------------------------------------------------------------

    def chapter(self, index: int) -> SpineChapter | None:
        return self.chapters[index] if 0 <= index < len(self.chapters) else None

    def objective(self, objective_id: str) -> SpineObjective | None:
        for chapter in self.chapters:
            for objective in chapter.objectives:
                if objective.id == objective_id:
                    return objective
        return None

    def flag(self, key: str) -> FlagSpec | None:
        return next((f for f in self.flags if f.key == key), None)

    def early_flag(self, number: int) -> FlagSpec | None:
        """The choice put at the close of chapter ``number`` (counted from 1), if the plan
        puts one there. Never at the close of the last chapter: that is the finale's."""
        if not 1 <= number < len(self.chapters):
            return None
        return next((f for f in self.flags if f.chapter == number), None)

    def flag_meaning(self, key: str) -> str:
        return next((f.meaning for f in self.flags if f.key == key), "")

    def flag_lead(self, key: str) -> str:
        """The words a tracked choice is offered in."""
        lead = next((f.lead for f in self.flags if f.key == key), "")
        return lead or key.replace("_", " ").capitalize()

    def pick_ending(self, flags: dict[str, bool]) -> Ending | None:
        """The first ending whose conditions the tracked choices satisfy."""
        for ending in self.endings:
            if all(flags.get(key, False) == value for key, value in ending.when.items()):
                return ending
        return self.endings[-1] if self.endings else None

    def finale_decides(self) -> bool:
        """Whether the finale has a choice that changes the ending whichever way a choice
        put early went.

        A plan's endings were once written for two choices put side by side. Read that
        way with one of them put early, a hero who turns the early one down can come to
        a finale that decides nothing: every ending left needs the choice they refused.
        Measured on six such plans played 1,800 times, that was the finale of four
        stories in nine. A plan writer is told how to avoid it; this says whether it did.
        """
        early = [flag.key for flag in self.flags if flag.chapter]
        late = [flag.key for flag in self.flags if not flag.chapter]
        if not early:
            return True
        for went in product((False, True), repeat=len(early)):
            before = dict(zip(early, went, strict=True))
            moved = False
            for key in late:
                for rest in product((False, True), repeat=len(late) - 1):
                    others = dict(zip([k for k in late if k != key], rest, strict=True))
                    yes = self.pick_ending({**before, **others, key: True})
                    no = self.pick_ending({**before, **others, key: False})
                    moved = moved or yes is not no
            if not moved:
                return False
        return True

    def secrets(self) -> list[str]:
        """Hidden strings that must never appear in anything a player reads."""
        out = [self.truth, self.finale]
        for chapter in self.chapters:
            out.extend([chapter.premise, chapter.exit, chapter.push])
            out.extend(o.hidden for o in chapter.objectives)
        out.extend(e.sketch for e in self.endings)
        return [s for s in out if s]

    def to_json(self) -> dict[str, Any]:
        out = to_json(self)
        assert isinstance(out, dict)
        return out

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> Spine:
        return from_json(cls, raw)


class SpineError(ValueError):
    pass


def check_spine(spine: Spine) -> None:
    """Raise if a spine cannot carry a story to an ending."""
    if not spine.goal.strip():
        raise SpineError("a spine needs a goal")
    if not spine.chapters:
        raise SpineError("a spine needs at least one chapter")
    seen: set[str] = set()
    for index, chapter in enumerate(spine.chapters):
        if not chapter.objectives:
            raise SpineError(f"chapter {index + 1} has no objective")
        if chapter.turn_limit < 2:
            raise SpineError(f"chapter {index + 1} is too short to play")
        for objective in chapter.objectives:
            if not objective.id or objective.id in seen or objective.id == "none":
                raise SpineError(f"objective id {objective.id!r} is missing or repeated")
            if not objective.label.strip():
                raise SpineError(f"objective {objective.id} has no label")
            seen.add(objective.id)
    keys = [f.key for f in spine.flags]
    if len(set(keys)) != len(keys) or "none" in keys:
        raise SpineError("flag keys must be distinct")
    early = [f.chapter for f in spine.flags if f.chapter]
    if any(not 1 <= number < len(spine.chapters) for number in early):
        raise SpineError("a choice put early is put at the close of a chapter before the last")
    if len(set(early)) != len(early):
        raise SpineError("two choices cannot be put at the close of the same chapter")
    if spine.places:
        cells = [place.at for place in spine.places]
        if not MIN_MAP_PLACES <= len(cells) <= MAX_MAP_PLACES:
            raise SpineError(f"a map has {MIN_MAP_PLACES} to {MAX_MAP_PLACES} places")
        if any(cell not in CELLS for cell in cells) or len(set(cells)) != len(cells):
            raise SpineError("each place of a map lies in a cell of its own")
        names = [" ".join(place.name.casefold().split()) for place in spine.places]
        if not all(names) or len(set(names)) != len(names):
            raise SpineError("each place of a map has a name of its own")
    if not spine.endings:
        raise SpineError("a spine needs at least one ending")
    for ending in spine.endings:
        unknown = set(ending.when) - set(keys)
        if unknown:
            raise SpineError(f"ending {ending.id} depends on unknown flags: {sorted(unknown)}")
    if spine.endings[-1].when:
        raise SpineError("the last ending must have no conditions, so every story can end")
