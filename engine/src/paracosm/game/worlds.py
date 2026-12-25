"""Worlds: a public brief in the repository, a hidden story plan in the data folder.

A starter world ships with its opening scene, its first choices and its ready characters,
so Scene 1 needs no model call. Its hidden plan (the spine) is generated at deploy and
kept beside the player data, never in the repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from paracosm.game.kinds import KINDS, emoji_of, guess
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
    to_json,
)
from paracosm.game.places import open_map
from paracosm.game.spine import SHAPES, Spine, SpineError, check_spine
from paracosm.game.text import shorten
from paracosm.media.palette import checked
from paracosm.media.styles import HOUSE, styled

WORLD_ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-"
PLAN_FILE = "spine.json"
PLAN_META_FILE = "plan-meta.json"
# Raised when the game asks something of a plan that plans written before do not hold, so
# that an update writes the starter stories' plans again (``plan_stale``). An older plan
# still plays. 2: a plan lists the story's people, its labels give nothing away, its finale
# is one scene with the decision in it, and five first chapters gained a third step.
# 3: a plan says how each of its people looks, which is what their face is drawn from.
# 4: one of a plan's two choices is put where an earlier chapter closes, with what it
# changes; and a plan lists the story's places, which is what its map is drawn from.
PLAN_VERSION = 4
MAX_HOOK = 160  # a hook is two short lines: longer, and it is a pitch
BRIEF_STAMP = "brief3"  # where a plan's note keeps the fingerprint of the brief it was written for
# A world a player described, and the button that asks for one: a pen, in a chat.
OWN_EMOJI = "🖋"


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
    pitch: str  # for the card: who the player is, what they must do, what is at stake
    goal: str
    genre: str = ""  # the kind of story, in two or three words, beside its title
    stakes: str = ""
    tone: str = ""
    rating: str = "PG-13"
    # How its pictures are drawn: one of the five house styles (media/styles.py), and the
    # whole sentence the picture model is given, which is that style and then the story's
    # own colours and light.
    house: str = ""
    style: str = ""
    shape: str = "mystery"
    emoji: str = "📖"
    opening: Opening = field(default_factory=lambda: Opening(narration=""))
    cast: list[Character] = field(default_factory=list)
    first_objectives: list[dict[str, Any]] = field(default_factory=list)  # id, label, total
    first_chapter_title: str = ""
    clock: dict[str, Any] | None = None
    hook: str = ""  # two lines that have already begun the story: shown with it, under its name
    # What a player is told before the first scene of a story built for them: who they
    # are, where, and what has brought them to this moment. A story from the shelf has
    # said as much on its card before it was chosen.
    premise: str = ""
    # The story's own colours, for the app to wear while it is played (media/palette.py).
    # Empty: the quiet look.
    look: dict[str, str] = field(default_factory=dict)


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
    label = shorten(str(raw["label"]), 60)
    # What kind of thing it is, from the fixed list. A file written before there were kinds
    # names none: the label's own verb says, where it can.
    kind = str(raw.get("kind") or "")
    if kind and kind not in KINDS:
        raise WorldError(f"unknown kind in opening choice {key}: {kind}")
    kind = kind or guess(label)
    return PendingChoice(
        key=key,
        label=label,
        emoji=emoji_of(kind),
        kind=kind,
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
    if str(raw.get("shape", "mystery")) not in SHAPES:
        raise WorldError(f"world {world_id} has an unknown shape")
    house = str(raw.get("house", ""))
    if house and house not in HOUSE:
        known = ", ".join(HOUSE)
        raise WorldError(f"world {world_id}: {house!r} is not a house style (one of {known})")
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
        genre=shorten(str(raw.get("genre", "")), 40),
        stakes=str(raw.get("stakes", "")),
        tone=str(raw.get("tone", "")),
        rating=rating,
        house=house,
        # In the file, "style" is the story's own colours and light. With a house style
        # it becomes the whole sentence; without one it stands as it was written.
        style=styled(house, str(raw.get("style", ""))),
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
        hook=shorten(str(raw.get("hook", "")), MAX_HOOK),
        # A set that cannot be read is not an error in the file: the story wears the
        # quiet look.
        look=checked(raw.get("look")),
    )


def brief_digest(world: World) -> str:
    """A fingerprint of a world's public brief, to notice when it changes under its plan.

    The hook is left out: it is said on the shelf and nowhere in the story, so no plan
    depends on it, and a plan written before a story had one is still that story's plan.
    So is how a choice is marked, its kind and the emoji a chat shows for it: a plan
    depends on what a choice does, never on the picture beside it.
    """
    brief = to_json(world)
    assert isinstance(brief, dict)
    brief.pop("hook", None)
    brief.pop("look", None)  # nor does a plan depend on what colours a story wears
    brief.pop("house", None)  # or on how its pictures are drawn
    brief.pop("style", None)
    for choice in (brief.get("opening") or {}).get("choices") or []:
        choice.pop("emoji", None)
        choice.pop("kind", None)
    text = json.dumps(brief, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def plan_mismatch(world: World, spine: Spine) -> str | None:
    """Why this plan cannot be used with this brief, or None if it can."""
    try:
        check_spine(spine)
    except SpineError as exc:
        return f"the plan is not playable: {exc}"
    planned = [o.id for o in spine.chapters[0].objectives]
    wanted = [str(o.get("id")) for o in world.first_objectives]
    if planned != wanted:
        return f"the plan opens with {planned} but the brief opens with {wanted}"
    return None


def write_plan(
    spines_dir: Path, world: World, spine: Spine, *, model: str, scripted: bool, planned_at: str
) -> Path:
    """Store a world's hidden plan in the data folder, never in the repository."""
    why = plan_mismatch(world, spine)
    if why is not None:
        raise WorldError(f"world {world.id}: {why}")
    folder = spines_dir / world.id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / PLAN_FILE
    tmp = folder / (PLAN_FILE + ".tmp")
    tmp.write_text(json.dumps(spine.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    meta = {
        "model": model,
        "scripted": scripted,
        "planned_at": planned_at,
        # Named anew when what the fingerprint covers changed (a choice's mark left it): a
        # plan stamped the old way is not judged against a fingerprint made the new way.
        BRIEF_STAMP: brief_digest(world),
        "version": PLAN_VERSION,
    }
    (folder / PLAN_META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return path


def read_plan_meta(spines_dir: Path, world_id: str) -> dict[str, Any]:
    path = spines_dir / world_id / PLAN_META_FILE
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return raw if isinstance(raw, dict) else {}


def plan_stale(spines_dir: Path, world_id: str) -> bool:
    """Whether a stored plan was written for an older version of the game.

    Such a plan still plays, and a story already begun keeps the copy it began with. An
    update writes it again, because what was fixed in how plans are written (who the
    people are, what a label may give away) reaches a player only through a new plan.
    """
    if not (spines_dir / world_id / PLAN_FILE).exists():
        return False
    try:
        version = int(read_plan_meta(spines_dir, world_id).get("version", 1))
    except (TypeError, ValueError):
        version = 1
    return version < PLAN_VERSION


def read_plan(
    spines_dir: Path, world: World, *, allow_scripted: bool = True
) -> tuple[Spine | None, str]:
    """A world's stored plan, or None and the reason it cannot be used."""
    path = spines_dir / world.id / PLAN_FILE
    if not path.exists():
        return None, "no plan yet"
    try:
        spine = Spine.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, TypeError, KeyError) as exc:
        return None, f"the plan file cannot be read: {type(exc).__name__}"
    why = plan_mismatch(world, spine)
    if why is not None:
        return None, why
    if read_plan_meta(spines_dir, world.id).get("scripted") and not allow_scripted:
        return None, "the plan is a scripted stand-in, for development only"
    return spine, ""


class WorldLibrary:
    """Starter worlds and their hidden plans."""

    def __init__(self) -> None:
        self._worlds: dict[str, World] = {}
        self._spines: dict[str, Spine] = {}
        self.problems: dict[str, str] = {}  # world id -> why it cannot be played yet

    def add(self, world: World, spine: Spine | None = None) -> None:
        self._worlds[world.id] = world
        self._spines.pop(world.id, None)
        if spine is not None:
            check_spine(spine)
            self._spines[world.id] = spine
            self.problems.pop(world.id, None)

    def load(
        self, briefs_dir: Path, spines_dir: Path | None = None, *, allow_scripted: bool = True
    ) -> int:
        """Load every world brief, and its hidden plan where one has been generated."""
        count = 0
        if not briefs_dir.is_dir():
            return 0
        for path in sorted(briefs_dir.glob("*/world.toml")):
            with open(path, "rb") as fh:
                world = world_from_toml(tomllib.load(fh))
            if world.id != path.parent.name:
                raise WorldError(f"{path}: a world's id must match its folder name")
            spine, why = None, "no plan yet"
            if spines_dir is not None:
                spine, why = read_plan(spines_dir, world, allow_scripted=allow_scripted)
            self.add(world, spine)
            if spine is None:
                self.problems[world.id] = why
            count += 1
        return count

    def get(self, world_id: str) -> World | None:
        return self._worlds.get(world_id)

    def spine(self, world_id: str) -> Spine | None:
        return self._spines.get(world_id)

    def endings_today(self) -> dict[str, frozenset[str]]:
        """For each story that can be started, the endings its plan has now, by their
        hidden ids. What a player's count of endings found is taken against."""
        return {
            world.id: frozenset(ending.id for ending in spine.endings)
            for world in self.playable()
            if (spine := self.spine(world.id)) is not None
        }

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
        preys=template.preys,
    )
    state = CampaignState(
        title=world.title,
        goal=spine.goal or world.goal,
        stakes=spine.stakes or world.stakes,
        world_id=world.id,
        form=form,
        tone=world.tone,
        style=world.style,
        look=dict(world.look),
        settings=Settings(rating=rating or world.rating),
        seats=[hero],
        chapters=spine.visible_chapters(),
        clock=spine.visible_clock(),
        scene=Scene(
            location=world.opening.location,
            summary=world.opening.situation,
            last_narration=world.opening.narration,
        ),
        # Where the story opens is the first place it has been: the map has it from the
        # start, and the first move is not told that it has come to where it already was.
        places=[opened_at] if (opened_at := " ".join(world.opening.location.split())[:80]) else [],
        flags=spine.initial_flags(),
        pending=[PendingChoice(**vars(c)) for c in world.opening.choices],
        tally=Tally(started_at=now),
    )
    open_map(state, spine)
    return state
