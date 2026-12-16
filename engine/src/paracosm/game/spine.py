"""The spine: the plan of a story, made before or during its first chapter.

A spine answers the pilot players' complaint in data. It holds the goal, the stakes, a
clock, chapters with objectives that can be checked off, a finale, and endings keyed to
choices the engine tracks. The player sees the goal, the stakes, the clock and their
progress. The rest is hidden: it lives with the campaign and is never shown or committed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from paracosm.game.models import (
    Chapter,
    Clock,
    Objective,
    from_json,
    to_json,
)

SPINE_VERSION = 1
SHAPES: tuple[str, ...] = ("mystery", "heist", "escape", "siege", "journey", "rescue")


@dataclass
class SpineObjective:
    id: str
    label: str  # shown to the player in the status line ("bell clues")
    total: int = 1
    lead: str = ""  # an action that works toward it, offered if the narrator offers none
    hidden: str = ""  # what the steps really are
    counted: bool = False  # planned as several steps, so its label reads after a count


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
    key: str
    meaning: str
    lead: str = ""  # the choice as a button label, so that code can always put it on offer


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
    if not spine.endings:
        raise SpineError("a spine needs at least one ending")
    for ending in spine.endings:
        unknown = set(ending.when) - set(keys)
        if unknown:
            raise SpineError(f"ending {ending.id} depends on unknown flags: {sorted(unknown)}")
    if spine.endings[-1].when:
        raise SpineError("the last ending must have no conditions, so every story can end")
