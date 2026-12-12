"""Worlds: a public brief in the repository, a hidden story plan in the data folder.

A starter world ships with its opening scene, its first choices and its ready characters,
so Scene 1 needs no model call. Its hidden plan (the spine) is generated at deploy and
kept beside the player data, never in the repository.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from paracosm.game.models import (
    DIFFICULTIES,
    RATINGS,
    RISKS,
    STATS,
    CampaignState,
    Character,
    PendingChoice,
    Scene,
    Settings,
    Tally,
)
from paracosm.game.spine import Spine, check_spine
from paracosm.game.text import shorten

WORLD_ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"


class WorldError(ValueError):
    pass


@dataclass
class Opening:
    narration: str
    location: str = ""
    situation: str = ""
    picture: str = ""
    choices: list[PendingChoice] = field(default_factory=list)


@dataclass
class World:
    id: str
    title: str
    pitch: str  # one or two lines for the card
    goal: str
    stakes: str = ""
    tone: str = ""
    rating: str = "PG-13"
    style: str = ""
    shape: str = "mystery"
    emoji: str = "📖"
    opening: Opening = field(default_factory=lambda: Opening(narration=""))
    cast: list[Character] = field(default_factory=list)
    first_objectives: list[dict[str, Any]] = field(default_factory=list)  # id, label, total
    first_chapter_title: str = ""
    clock: dict[str, Any] | None = None


def valid_world_id(world_id: str) -> bool:
    return bool(world_id) and len(world_id) <= 40 and all(c in WORLD_ID_CHARS for c in world_id)


def _choice(raw: dict[str, Any], key: str) -> PendingChoice:
    stat = raw.get("stat")
    if stat in (None, "", "none"):
        stat = None
    elif stat not in STATS:
        raise WorldError(f"unknown stat in opening choice: {stat}")
    difficulty = raw.get("difficulty") if stat else None
    if stat and difficulty not in DIFFICULTIES:
        raise WorldError(f"opening choice {key} needs a difficulty")
    risk = raw.get("risk", "none") if stat else "none"
    if risk not in RISKS:
        raise WorldError(f"unknown risk in opening choice: {risk}")
    return PendingChoice(
        key=key,
        label=shorten(str(raw["label"]), 60),
        emoji=str(raw.get("emoji", "")),
        stat=stat,
        difficulty=difficulty,
        risk=risk,
        objective=raw.get("objective") or None,
        sets_flag=raw.get("sets_flag") or None,
    )


def _character(raw: dict[str, Any], seat: str) -> Character:
    stats = dict.fromkeys(STATS, 0)
    for name, value in (raw.get("stats") or {}).items():
        if name not in STATS or not -2 <= int(value) <= 4:
            raise WorldError(f"bad stat {name}={value} for {raw.get('name')}")
        stats[name] = int(value)
    hp = int(raw.get("hp", 10))
    return Character(
        seat=seat,
        name=str(raw["name"]),
        concept=str(raw.get("concept", "")),
        stats=stats,
        hp=hp,
        hp_max=hp,
        inventory=[str(i) for i in raw.get("inventory", [])],
        look=str(raw.get("look", "")),
    )


def world_from_toml(raw: dict[str, Any]) -> World:
    world_id = str(raw.get("id", ""))
    if not valid_world_id(world_id):
        raise WorldError(f"bad world id: {world_id!r}")
    for key in ("title", "pitch", "goal"):
        if not str(raw.get(key, "")).strip():
            raise WorldError(f"world {world_id} needs a {key}")
    rating = str(raw.get("rating", "PG-13"))
    if rating not in RATINGS:
        raise WorldError(f"world {world_id} has an unknown rating")
    opening_raw = raw.get("opening") or {}
    if not str(opening_raw.get("narration", "")).strip():
        raise WorldError(f"world {world_id} needs an opening scene")
    choices = [_choice(c, str(i)) for i, c in enumerate(opening_raw.get("choices", []), start=1)]
    if not 2 <= len(choices) <= 4:
        raise WorldError(f"world {world_id} needs two to four opening choices")
    cast = [_character(c, "a") for c in raw.get("cast", [])]
    if not cast:
        raise WorldError(f"world {world_id} needs at least one ready character")
    first = raw.get("first_chapter") or {}
    objectives = [dict(o) for o in first.get("objectives", [])]
    ids = {o.get("id") for o in objectives}
    for choice in choices:
        if choice.objective and choice.objective not in ids:
            raise WorldError(f"opening choice points at unknown objective {choice.objective}")
    if objectives and not any(c.objective for c in choices):
        raise WorldError(f"world {world_id}: no opening choice works toward the goal")
    return World(
        id=world_id,
        title=str(raw["title"]),
        pitch=str(raw["pitch"]),
        goal=str(raw["goal"]),
        stakes=str(raw.get("stakes", "")),
        tone=str(raw.get("tone", "")),
        rating=rating,
        style=str(raw.get("style", "")),
        shape=str(raw.get("shape", "mystery")),
        emoji=str(raw.get("emoji", "📖")),
        opening=Opening(
            narration=str(opening_raw["narration"]).strip(),
            location=str(opening_raw.get("location", "")),
            situation=str(opening_raw.get("situation", "")),
            picture=str(opening_raw.get("picture", "")),
            choices=choices,
        ),
        cast=cast,
        first_objectives=objectives,
        first_chapter_title=str(first.get("title", "")),
        clock=dict(raw["clock"]) if raw.get("clock") else None,
    )


class WorldLibrary:
    """Starter worlds and their hidden plans."""

    def __init__(self) -> None:
        self._worlds: dict[str, World] = {}
        self._spines: dict[str, Spine] = {}

    def add(self, world: World, spine: Spine | None = None) -> None:
        self._worlds[world.id] = world
        if spine is not None:
            check_spine(spine)
            self._spines[world.id] = spine

    def load(self, briefs_dir: Path, spines_dir: Path | None = None) -> int:
        """Load every world brief, and its hidden plan where one has been generated."""
        count = 0
        if not briefs_dir.is_dir():
            return 0
        for path in sorted(briefs_dir.glob("*/world.toml")):
            with open(path, "rb") as fh:
                world = world_from_toml(tomllib.load(fh))
            spine: Spine | None = None
            if spines_dir is not None:
                spine_path = spines_dir / world.id / "spine.json"
                if spine_path.exists():
                    spine = Spine.from_json(json.loads(spine_path.read_text(encoding="utf-8")))
            self.add(world, spine)
            count += 1
        return count

    def get(self, world_id: str) -> World | None:
        return self._worlds.get(world_id)

    def spine(self, world_id: str) -> Spine | None:
        return self._spines.get(world_id)

    def playable(self) -> list[World]:
        """Worlds that have a plan and can be started right now."""
        return [w for w in self._worlds.values() if w.id in self._spines]

    def all(self) -> list[World]:
        return list(self._worlds.values())


def new_campaign_state(
    world: World,
    spine: Spine,
    *,
    player_id: str,
    character_index: int = 0,
    form: str = "short",
    rating: str | None = None,
    now: float = 0.0,
) -> CampaignState:
    """The state of a fresh campaign, standing at Scene 1 with its choices committed."""
    template = world.cast[character_index % len(world.cast)]
    hero = Character(
        seat="a",
        name=template.name,
        concept=template.concept,
        player_id=player_id,
        stats=dict(template.stats),
        hp=template.hp_max,
        hp_max=template.hp_max,
        inventory=list(template.inventory),
        look=template.look,
    )
    return CampaignState(
        title=world.title,
        goal=spine.goal or world.goal,
        stakes=spine.stakes or world.stakes,
        world_id=world.id,
        form=form,
        tone=world.tone,
        style=world.style,
        settings=Settings(rating=rating or world.rating),
        seats=[hero],
        chapters=spine.visible_chapters(),
        clock=spine.visible_clock(),
        scene=Scene(
            location=world.opening.location,
            summary=world.opening.situation,
            last_narration=world.opening.narration,
        ),
        flags=spine.initial_flags(),
        pending=[PendingChoice(**vars(c)) for c in world.opening.choices],
        tally=Tally(started_at=now),
    )
