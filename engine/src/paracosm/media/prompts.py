"""What is asked of the picture model, put together the same way every time.

A campaign's pictures look like one hand drew them because every prompt is built in one
order: the campaign's style first and word for word, then one sentence of what a camera
would see, then the fixed look of anyone in frame, then what must never be in a picture.

A name never reaches the picture model. Where a scene names someone, their look is put in
the name's place: a name means nothing to a picture model, or worse, means somebody real.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from functools import partial

from paracosm.media.styles import SKIN, painted

# A drawing or a print made by hand is as often signed in a corner, and a model asked for
# one signs it too: so a signature is named with the rest.
NEVER = "No text, no lettering, no captions, no signature, no watermark, no logos."
GENTLE = "Nothing gory, nothing explicit."
RATED_GENTLY = ("G", "PG", "PG-13")
MAX_PROMPT = 1400
MAX_LOOKS = 3


def _sentence(text: str) -> str:
    text = " ".join(text.split()).strip()
    if not text:
        return ""
    return text if text[-1] in ".!?" else text + "."


_HEAD_ENDS = (
    " in ", " with ", " wearing ", " carrying ", " holding ", " hung ", " who ", " whose ",
)  # fmt: skip


def short_look(look: str) -> str:
    """ "a broad, tidy man in a green uniform coat" -> "the broad, tidy man": how someone
    already described is spoken of the second time."""
    cut = min((look.find(end) for end in _HEAD_ENDS if end in look), default=-1)
    head = (look[:cut] if cut > 0 else look.split(",")[0]).rstrip(", ")
    before, comma, after = head.rpartition(", ")
    if comma and len(after.split()) == 1:
        head = before  # "an old sailor, one-eyed": the afterthought goes
    words = head.split()[:6]
    if words and words[0].lower() in ("a", "an"):
        words[0] = "the"
    return " ".join(words) or "the same figure"


def without_names(scene: str, looks: Mapping[str, str]) -> tuple[str, list[str]]:
    """The scene with every known name replaced, and the looks of those who were named.

    The first time someone is named their look stands in for the name; after that a short
    form of it does ("the slight young woman"). Longer names are replaced first, so a full
    name goes before its first name does.
    """
    used: list[str] = []
    text = scene
    names: list[tuple[str, str]] = []
    for name, look in looks.items():
        clean = name.strip()
        if not clean:
            continue
        names.append((clean, look.strip()))
        # Someone is as often called by one part of their name: "Renn", "the Constable".
        for word in clean.split():
            if word != clean and len(word) > 2:
                names.append((word, look.strip()))
    for name, look in sorted(names, key=lambda pair: -len(pair[0])):
        pattern = re.compile(rf"(?<![\w]){re.escape(name)}(?:'s)?(?![\w])", re.IGNORECASE)
        if not pattern.search(text):
            continue
        again = short_look(look) if look else "the same figure"
        first_time = bool(look) and look not in used
        if first_time:
            used.append(look)

        def swap(match: re.Match[str], words: str) -> str:
            return words + ("'s" if match.group(0).lower().endswith("'s") else "")

        if first_time:
            text = pattern.sub(partial(swap, words=look), text, count=1)
        text = pattern.sub(partial(swap, words=again), text)
    return text, used


def picture_prompt(
    style: str,
    scene: str,
    looks: Mapping[str, str] | None = None,
    *,
    rating: str = "PG-13",
    present: tuple[str, ...] = (),
) -> str:
    """The whole prompt for one picture. ``looks`` maps a name to a fixed look; ``present``
    names those who are in frame even if the scene sentence does not say so."""
    looks = dict(looks or {})
    scene_text, shown = without_names(scene, looks)
    extra = [looks[name] for name in present if looks.get(name) and looks[name] not in shown]
    parts = [_sentence(style), _sentence(scene_text)]
    figures = extra[: max(0, MAX_LOOKS - len(shown))]
    if figures:
        parts.append(_sentence("In frame: " + "; ".join(figures)))
    parts.append(NEVER)
    if rating in RATED_GENTLY:
        parts.append(GENTLE)
    return " ".join(part for part in parts if part)[:MAX_PROMPT]


# A look often says what someone wears on their feet or carries at their belt, and a
# model shown that draws the whole figure, small. Everyone in the game is an adult, and
# a "small woman" drawn whole came back looking like a child: so both are said outright.
# A face is shown in an arch, which is rounded at the top, where a head is. So a portrait
# is asked for with room about the head: drawn close, "the face filling most of the frame",
# every one came back with the crown of the head at the picture's edge or past it, and
# the arch cut what was left (the private test, 15 December 2026).
# Asked for only "with clear background above the hair", two faces in three still touched
# the top; told how large the head is to be, all of them came back with room (three
# drawings each way, 20 December 2026).
ROOM = (
    "from the chest up, seen from the front and centred. The figure is small in the frame: "
    "the head takes up about a third of the picture's height, with a wide band of plain "
    "background above the hair and at both sides"
)
PORTRAIT = f"A bust portrait of an adult, {ROOM}"
# Someone a hero meets may be any age, and their look says which. Nothing is claimed of
# them here but the framing.
CLOSE = f"A bust portrait, {ROOM}"
FRAMED = "Nothing below the chest is in the picture. Plain background, even light."


def portrait_prompt(style: str, look: str, *, hero: bool = True) -> str:
    """A character alone, plainly lit, to draw their later scenes from, and to show as
    their face. ``hero`` is False for someone a story's hero meets."""
    return " ".join(
        part for part in (
            _sentence(style),
            _sentence(f"{PORTRAIT if hero else CLOSE}: {look}"),
            FRAMED,
            SKIN if painted(style) else "",
            NEVER,
        ) if part
    )[:MAX_PROMPT]  # fmt: skip


MAP = (
    "An illustrated map of a small place seen from high above, like the endpaper map of a storybook"
)
# A map is lettered by whoever shows it, and only with what a player has found.
UNLETTERED = (
    "Narrow footpaths wind between them. Nothing is written on it: no words, no letters, "
    "no labels, no numbers, no compass, no border text."
)


def map_prompt(style: str, laid: Sequence[tuple[str, str]]) -> str:
    """A story's places as one picture from above, in its own style. ``laid`` is each
    place as where it lies, in words ("In the top left corner"), and how it looks."""
    return " ".join(
        part for part in (
            _sentence(style),
            _sentence(MAP),
            *(_sentence(f"{where}, {look}") for where, look in laid),
            UNLETTERED,
        ) if part
    )[:MAX_PROMPT]  # fmt: skip


def beat_prompt(words: str, looks: Mapping[str, str] | None = None) -> str:
    """One beat of a longer clip: what is seen, or what happens next, in a single shot."""
    text, _ = without_names(words, dict(looks or {}))
    return _sentence(text)[:500] + " One continuous shot. No cuts, no lettering."


def closing_words(narration: str, limit: int = 320) -> str:
    """How a scene ends, in its own last sentence or two: the second beat of its clip."""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", " ".join(narration.split()))]
    kept: list[str] = []
    for sentence in reversed([part for part in sentences if part]):
        if kept and len(" ".join([sentence, *kept])) > limit:
            break
        kept.insert(0, sentence)
        if len(kept) == 2:
            break
    return " ".join(kept)[:limit]


def clip_prompt(scene: str, looks: Mapping[str, str] | None = None) -> str:
    """What moves in a few seconds of motion made from a still."""
    text, _ = without_names(scene, dict(looks or {}))
    return _sentence(text)[:600] + " Slow, small movements: weather, light, breath. No cuts."
