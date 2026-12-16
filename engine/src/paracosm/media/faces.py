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


def face_name(style: str, look: str) -> str:
    """The file a face is kept in: named from what it was drawn from, and from nothing a
    player is ever shown whole."""
    words = f"{' '.join(style.split())}\n{' '.join(look.split())}"
    return hashlib.sha256(words.encode("utf-8")).hexdigest()[:32] + ".jpg"


def folder(spines_dir: Path, world_id: str) -> Path:
    return spines_dir / world_id / FACES_DIR


def find(spines_dir: Path, world_id: str, name: str) -> Path | None:
    """Where a face kept beside a story's plan is, if there is one by that name."""
    if not STORY_RE.fullmatch(world_id) or not NAME_RE.fullmatch(name):
        return None
    path = folder(spines_dir, world_id) / name
    return path if path.is_file() and not path.is_symlink() else None
