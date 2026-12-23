"""A story's map: one picture of its places, drawn once.

A plan lists the places its story goes, how each looks from above and where each lies
(``spine.SpinePlace``). The map is drawn from that, in the story's own style, with
nothing written on it. A screen shows it dark, lights each place the story has come to,
and names those and no others: the picture holds every landmark, and says nothing a
player has not found out.

Like the faces of a story's people, a starter story's map is drawn on the machine that
wrote the plan, and kept in the data folder beside it (``paracosm worlds art --maps``; an
update draws the ones that are missing). It is named from the words it was drawn from:
a plan written again that kept its places finds its map, a plan whose places changed has
a new one drawn, and nobody who has not been sent the address can work it out. In a
story a player described, the map is drawn once the plan is there, for a player whose
plan gives pictures, and kept beside that story alone.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

from paracosm.game.spine import CELLS, MIN_MAP_PLACES, SpinePlace
from paracosm.media.faces import NAME_RE, STORY_RE

MAP_DIR = "map"
# A table's note of the map kept beside one of its stories: this, and the story.
KEPT_KEY = "map:"
# A story's own note that its map has been asked for: it is asked for once.
ASKED = "map:asked"
# Raised when how a map is asked for changes, so that every map is drawn again: a map's
# name is made from this as well as from its places.
DRAWING = 1
# Where a cell is, in words a picture can be told.
WHERE: dict[str, str] = {
    "top left": "In the top left corner",
    "top": "At the top, in the middle",
    "top right": "In the top right corner",
    "left": "On the left, halfway down",
    "middle": "In the very middle",
    "right": "On the right, halfway down",
    "bottom left": "In the bottom left corner",
    "bottom": "At the bottom, in the middle",
    "bottom right": "In the bottom right corner",
}
assert set(WHERE) == set(CELLS)


def mappable(places: Sequence[SpinePlace]) -> bool:
    """Whether a plan's places can be drawn as a map: enough of them, each with a look
    and a cell there is. A plan written before places were asked for has none."""
    return len(places) >= MIN_MAP_PLACES and all(
        place.look.strip() and place.at in CELLS for place in places
    )


def map_name(style: str, places: Sequence[SpinePlace]) -> str:
    """The file a map is kept in: named from what it was drawn from, which is how its
    places look and where they lie, and from nothing a player is ever shown. What the
    places are called is no part of it."""
    words = [f"map {DRAWING}", " ".join(style.split())]
    words.extend(f"{place.at}: {' '.join(place.look.split())}" for place in places)
    return hashlib.sha256("\n".join(words).encode("utf-8")).hexdigest()[:32] + ".jpg"


def folder(spines_dir: Path, world_id: str) -> Path:
    return spines_dir / world_id / MAP_DIR


def find(spines_dir: Path, world_id: str, name: str) -> Path | None:
    """Where a map kept beside a story's plan is, if there is one by that name."""
    if not STORY_RE.fullmatch(world_id) or not NAME_RE.fullmatch(name):
        return None
    path = folder(spines_dir, world_id) / name
    return path if path.is_file() and not path.is_symlink() else None
