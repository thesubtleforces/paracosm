"""The places of a story: what makes two names the one place, which of its plan's places
a scene is in, and which of them the story has been to.

A plan lists up to six places (``spine.SpinePlace``). The story's map is drawn from them
once (``media/maps.py``), and lit as they are reached: that is all kept here, as small
counters in the story's notes, so that a story begun before plans had places simply has
no map.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from paracosm.game.models import CampaignState
from paracosm.game.spine import Spine, SpinePlace

HERE = "here"  # which of the plan's places the story is in, counted from 1; 0 for none
FOUND = "at:"  # one for each of the plan's places the story has been to: at:0, at:1, ...
_ARTICLES = ("the ", "a ", "an ")
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
# One short word is not enough to know a place by: "hall" is in too many of them.
_LEAST_ALONE = 5


def place_key(place: str) -> str:
    """A place's name with what does not tell one place from another taken away."""
    words = " ".join(place.casefold().split()).rstrip(".")
    for article in _ARTICLES:
        if words.startswith(article):
            return words[len(article) :]
    return words


def same_place(one: str, other: str) -> bool:
    """Whether two ways of writing a place are the one place: "The lamp room" and "the
    lamp room." are. A narrator does not always word where it is the same way twice."""
    return place_key(one) == place_key(other)


def _words(place: str) -> list[str]:
    """A place's name as its words, for telling whether one name holds another. A curled
    apostrophe and a straight one are the same mark: "the keeper’s quarters"."""
    return _WORD.findall(place_key(place).replace("’", "'"))


def _holds(words: list[str], run: list[str]) -> bool:
    """Whether ``run`` stands in ``words`` whole, word for word and in order."""
    if len(run) == 1 and len(run[0]) < _LEAST_ALONE:
        return False
    return any(words[at : at + len(run)] == run for at in range(len(words) - len(run) + 1))


def place_index(location: str, places: Sequence[SpinePlace]) -> int | None:
    """Which of a plan's places a scene's location is, if it is one of them.

    A narrator is told to head a scene in one of them with its name, and mostly does. It
    also writes "The lamp room, by the lens" and "Varnholt's bell tower". So a location
    that holds a place's whole name, word for word, is that place; where it holds two,
    the longer name is the one meant.
    """
    said = _words(location)
    best: tuple[int, int] | None = None
    for index, place in enumerate(places):
        name = _words(place.name)
        if not name:
            continue
        if name == said:
            return index
        if _holds(said, name) and (best is None or len(name) > best[0]):
            best = (len(name), index)
    return best[1] if best is not None else None


def open_map(state: CampaignState, spine: Spine | None, *, at_opening: bool = True) -> None:
    """Begin a story's map, once. A story opens in the first of its plan's places, under
    whatever words its opening has for it; ``at_opening`` says it has not left yet."""
    if spine is None or not spine.places or HERE in state.notes:
        return
    state.notes[FOUND + "0"] = 1
    here = 0 if at_opening else place_index(state.scene.location, spine.places)
    if here is not None:
        state.notes[FOUND + str(here)] = 1
    state.notes[HERE] = 0 if here is None else here + 1


def mark_place(state: CampaignState, spine: Spine | None) -> None:
    """The story has just come to somewhere. If that is one of its plan's places, it is
    found from now on, and it is where the story is; anywhere else is nowhere on the map."""
    if spine is None or not spine.places:
        return
    here = place_index(state.scene.location, spine.places)
    state.notes[HERE] = 0 if here is None else here + 1
    if here is not None:
        state.notes[FOUND + str(here)] = 1


def found_places(state: CampaignState, spine: Spine | None) -> list[int]:
    """The plan's places this story has been to, as their positions in the plan."""
    count = len(spine.places) if spine is not None else 0
    return [index for index in range(count) if state.notes.get(FOUND + str(index))]


def place_now(state: CampaignState, spine: Spine | None) -> int | None:
    """The plan's place the story is in, or None where it is nowhere on its map."""
    count = len(spine.places) if spine is not None else 0
    here = int(state.notes.get(HERE, 0)) - 1
    return here if 0 <= here < count else None
