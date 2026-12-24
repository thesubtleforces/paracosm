"""The faces of the people a story's hero meets.

Who is in a story is written into its hidden plan, and every installation writes its own
plans: so there is no one cast to draw once and ship, as there is for a story's heroes.
A face is drawn on the machine that wrote the plan, from the look the plan gives that
person and in the story's own style, and is kept in the data folder beside the plan
(``paracosm worlds art --people``; an update draws the ones that are missing). In a story
a player described, and wherever the maker has chosen it, a face is drawn the first time
its person is met instead, for players whose plan keeps characters recognisable, and is
kept beside that story.

Either way a face is shown only once a scene has named its person, and never before: a
picture must not give a stranger away.

A face kept beside a plan is named from the words it was drawn from. Nobody who has not
been sent its address can work the address out, so it is fetched without a sign-in; and
a plan written again finds the faces it still has, and only the ones that changed are
drawn.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from paracosm.config import PEOPLE_FACES

# Who sees the face of someone they have met (the setting ``faces.people``). "everyone":
# whoever plays, from the faces drawn on this machine when its plans were written.
# "plans": only players whose plan keeps characters recognisable, drawn as each person is
# met. "off": nobody.
EVERYONE, PLANS, OFF = PEOPLE_FACES
FACES_DIR = "faces"
NAME_RE = re.compile(r"^[a-f0-9]{32}\.jpg$")
STORY_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# A table's note of the face kept beside one of its stories: this, the story, a colon,
# and the name the face would have beside a plan.
KEPT_KEY = "face:"
# A hand-made style draws its own margins: the edge of the paper, the border of a print.
# A face is shown in an arch, cut to the arch's edge, so whoever shows one enlarges it by
# this much first and the margin falls outside. (The heroes' faces ship already trimmed.)
ZOOM = 1.19


def hero_file(n: int) -> str:
    """The file the face of a story's ready hero ships in, beside the story's own picture.
    ``n`` counts the story's cast from nought."""
    return f"hero-{n + 1}.jpg"


def face_name(style: str, look: str) -> str:
    """The file a face is kept in: named from what it was drawn from, and from nothing a
    player is ever shown whole."""
    words = f"{' '.join(style.split())}\n{' '.join(look.split())}"
    return hashlib.sha256(words.encode("utf-8")).hexdigest()[:32] + ".jpg"


def folder(spines_dir: Path, world_id: str) -> Path:
    return spines_dir / world_id / FACES_DIR


# How a face is drawn has changed twice. Drawn close, every head lost its crown to the
# arch it is shown in. And drawn with whatever look its words gave it, a face that smiled
# was drawn smiling in every scene its owner stood in: a face is now drawn at rest
# (``prompts.AT_REST``, 24 December 2026). A face keeps its name when it is drawn again
# (the name comes from what it was drawn from), so which faces were drawn as faces are
# drawn today is written down beside them, and the others are drawn again, once, by the
# next update.
FRAMING = 3
FRAMED_FILE = "framing.json"


def framed(spines_dir: Path, world_id: str) -> set[str]:
    """The faces beside a story's plan that were drawn under today's framing."""
    try:
        noted = json.loads((folder(spines_dir, world_id) / FRAMED_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(noted, dict) or noted.get("framing") != FRAMING:
        return set()
    names = noted.get("faces")
    return {name for name in names if isinstance(name, str)} if isinstance(names, list) else set()


def note_framed(spines_dir: Path, world_id: str, name: str) -> None:
    """Write down that a face has been drawn under today's framing."""
    names = sorted(framed(spines_dir, world_id) | {name})
    place = folder(spines_dir, world_id)
    place.mkdir(parents=True, exist_ok=True)
    partial = place / (FRAMED_FILE + ".partial")
    partial.write_text(json.dumps({"framing": FRAMING, "faces": names}), encoding="utf-8")
    partial.replace(place / FRAMED_FILE)


def current(spines_dir: Path, world_id: str, name: str) -> bool:
    """Whether a face is there and was drawn as faces are drawn today."""
    return find(spines_dir, world_id, name) is not None and name in framed(spines_dir, world_id)


def find(spines_dir: Path, world_id: str, name: str) -> Path | None:
    """Where a face kept beside a story's plan is, if there is one by that name."""
    if not STORY_RE.fullmatch(world_id) or not NAME_RE.fullmatch(name):
        return None
    path = folder(spines_dir, world_id) / name
    return path if path.is_file() and not path.is_symlink() else None
