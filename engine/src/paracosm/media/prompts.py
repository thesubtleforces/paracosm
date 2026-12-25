"""What is asked of the picture model, put together the same way every time.

A campaign's pictures look like one hand drew them because every prompt is built in one
order: the campaign's style first and word for word, then one sentence of what a camera
would see, then the fixed look of anyone in frame, then how the picture is to sit in the
frame it will stand in, and last what must never be in a picture.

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
MAX_PROMPT = 1600
MAX_LOOKS = 3
# A picture is painted to its edges. One made by hand is as often drawn with room round
# it, and a model asked for a hand-made picture draws the room too: stood in a frame, it
# showed as a gap down each side (the owner's first play-through, 24 December 2026).
FULL = (
    "The picture fills the whole frame, painted right to all four edges and into all four "
    "corners: no border, no margin, no frame, no vignette, no blank paper at the edges."
)
# How a picture is to sit in the frame it will stand in, by the frame's name. A picture is
# drawn at the shape of its frame (``Studio.frames``, the price list's sizes) and told
# where its subject goes: drawn four by three and cut to the app's low arch, a scene lost
# the heads of the people in it. The frame itself is never described: told of an arch's
# "rounded upper corners", the model drew the picture with its own corners rounded off.
ARCH = "arch"  # the low, wide arch the app stands a scene's picture in
COVER = "cover"  # a story's own picture: the shelf's frame, and the arch it opens under
SEATED: dict[str, str] = {
    ARCH: (
        "The people and what they are doing are in the middle of the picture, shown whole, "
        "with clear space above their heads and at both sides."
    ),
    # Told of "the subject", a picture of an empty hall came back with a woman standing in
    # the middle of it, and a terrace with a suitcase on it with the suitcase's owner: a
    # story's own picture must not show a hero, when its player may choose any of six.
    COVER: (
        "What the picture shows is in the middle of it, clear of the edges and of the "
        "corners. Nobody is in it who is not described."
    ),
}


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


# The look on a face belongs to the moment, and a look says what stays the same about
# someone. Some looks say a smile all the same ("an easy smile", "a wiry, grinning
# twenty-something"), and each stood in for its owner's name in the sentence of every
# picture: the owner's hero grinned through a robbery going wrong, in picture after
# picture and for the whole of a clip (their first story, 24 December 2026). A face may
# smile where it is shown beside a name. In a scene, that part of a look is left out.
_MOOD = "smile|grin|smirk|scowl|frown|sneer|laugh"
_MOOD_PHRASE = re.compile(
    rf"(?:\s+(?:and|with))?\s*\b(?:an?|the|his|her|their)\s+(?:[\w'’-]+\s+){{0,3}}?"
    rf"(?:{_MOOD})\b(?:\s+that\s+[^,;.]*)?",
    re.IGNORECASE,
)
# "with a crooked smile and a pole" is still "with a pole".
_MOOD_FIRST = re.compile(
    rf"\b(with)\s+(?:an?|the|his|her|their)\s+(?:[\w'’-]+\s+){{0,3}}?(?:{_MOOD})\s+and\s+",
    re.IGNORECASE,
)
_MOOD_WORD = re.compile(
    r"\b(?:smiling|grinning|smirking|scowling|frowning|sneering|laughing|beaming|glowering|"
    r"cheerful|cheery|jolly|merry)\b"
    r",?\s*",
    re.IGNORECASE,
)
_LEFT_COMMA = re.compile(r"^((?:an?|the)\s+[\w'’-]+),\s+(?=[\w'’-]+\s+(?:in|with|of|wearing)\b)")


def at_rest(look: str) -> str:
    """A look without the look on the face: "an elegant figure in a midnight suit, an
    easy smile, eyes that are always counting" is "an elegant figure in a midnight suit,
    eyes that are always counting". A look that says nothing else is kept as it is."""
    plain = _MOOD_WORD.sub("", _MOOD_PHRASE.sub("", _MOOD_FIRST.sub(r"\1 ", look)))
    plain = re.sub(r"\s*,(?:\s*,)+", ",", plain)  # where a part between two commas went
    plain = _LEFT_COMMA.sub(r"\1 ", " ".join(plain.split()).strip(" ,"))
    return plain if len(plain.split()) > 1 else look.strip()


# The small words a name may hold, which are nobody's name.
_NOT_NAMES = frozenset({
    "the", "and", "for", "of", "de", "la", "le", "du", "da", "di", "el", "al", "af", "av",
    "zu", "van", "von", "der", "den", "del", "dos", "das", "bin", "ibn", "ter", "ten",
})  # fmt: skip


def _written_as(name: str) -> re.Pattern[str]:
    """Where a name is written: every word of it with its capital, as a name has. "Bold"
    may be someone, and "bold" is a word; "the Wanderer" is someone, and "the wanderer"
    is a way of saying what they are. The small words a name may hold are written
    either way."""
    small = [word.lower() in _NOT_NAMES for word in name.split()]
    if all(small):
        small[0] = False  # a name of nothing but small words is still written as a name
    words = [
        f"(?i:{re.escape(word)})" if is_small
        else f"{re.escape(word[0].upper())}(?i:{re.escape(word[1:])})"
        for word, is_small in zip(name.split(), small, strict=True)
    ]  # fmt: skip
    whole = r"\s+".join(words)
    return re.compile(rf"(?<![\w]){whole}(?:'s)?(?![\w])")


def _called(looks: Mapping[str, str]) -> list[tuple[re.Pattern[str], str, str]]:
    """What each of these people may be called by, the longest first: how it is written,
    their look, and whose name it is."""
    names: list[tuple[str, str, str]] = []
    for name, look in looks.items():
        clean = name.strip()
        if not clean:
            continue
        look = at_rest(look)  # the look on their face is the scene's to say
        names.append((clean, look, clean))
        # Someone is as often called by one part of their name: "Renn", "the Constable".
        plain = _NOT_NAMES | set(re.findall(r"[^\W\d_]+", look.lower()))
        for word in clean.split():
            if word != clean and len(word) > 2 and word.lower() not in plain:
                names.append((word, look, clean))
    return [
        (_written_as(name), look, whose)
        for name, look, whose in sorted(names, key=lambda entry: -len(entry[0]))
    ]


def names_said(scene: str, looks: Mapping[str, str]) -> list[str]:
    """Each place a scene calls one of these people by their name or by a part of it, as
    it is written there."""
    return [match.group(0) for pattern, _, _ in _called(looks) for match in pattern.finditer(scene)]


def without_names(scene: str, looks: Mapping[str, str]) -> tuple[str, list[str]]:
    """The scene with every known name replaced, and the looks of those who were named.

    The first time someone is named their look stands in for the name; after that a short
    form of it does ("the slight young woman"). Longer names are replaced first, so a full
    name goes before its first name does. Someone with no look ("") is "someone", and then
    "the same figure": their name is taken out all the same.

    Someone is called by one part of their name as often as by the whole of it. But a
    name may hold ordinary words ("Brenna the Bold", "Old Marta", "The Wanderer"), and
    each of those used to be taken for the person wherever it stood: a picture of
    "the old stone bridge" was asked for as "the <her whole look> stone bridge", and with
    a "the" in a name every "the" in the sentence went the same way (found on 25 December
    2026, behind a narrower fault an independent reader had reported). So a name, and a
    part of one, stands for its person only where it is written as a name is, with its
    capital; a part never when it is a small word any name may hold, and never when
    their own look uses it as a plain word ("a wiry old woman").
    """
    used: list[str] = []
    text = scene
    brought_in: set[str] = set()
    for pattern, look, whose in _called(looks):
        if not pattern.search(text):
            continue
        again = short_look(look) if look else "the same figure"
        first_time = whose not in brought_in and look not in used
        brought_in.add(whose)
        if first_time and look:
            used.append(look)

        def swap(match: re.Match[str], words: str) -> str:
            return words + ("'s" if match.group(0).lower().endswith("'s") else "")

        if first_time:
            text = pattern.sub(partial(swap, words=look or "someone"), text, count=1)
        text = pattern.sub(partial(swap, words=again), text)
    return text, used


# Words of a look that could be anybody's. What is left tells one person from another.
_ANYBODYS = frozenset({
    "a", "an", "the", "of", "in", "on", "at", "to", "with", "and", "or", "over", "under",
    "his", "her", "their", "its", "man", "woman", "person", "figure", "one", "two", "very",
    "old", "young", "older", "younger", "middle", "aged", "tall", "short",
})  # fmt: skip


def _telling(words: str) -> set[str]:
    """The words of a phrase that tell one person from another, in lower case."""
    found = {word.strip(".,;:'’\"()").lower() for word in words.split()}
    return {word for word in found if len(word) > 2 and word not in _ANYBODYS}


def described(scene: str, look: str) -> bool:
    """Whether a picture's sentence describes the person this look is of, without naming
    them.

    A narrator is told to name everyone in a picture, so that each is put in by their own
    look and drawn from their own face. Some describe them instead ("a heavyset man in an
    oilskin coat"), and the person was then drawn from those words alone, as a
    stranger: in one story a man the player had met was himself in three pictures of
    seven. Their face is handed over all the same when the sentence has what they are (a
    word from the head of their look: "heavyset", "huge") and something more of theirs (what
    they wear or carry). What they wear is not enough alone: a hero in a borrowed jacket
    is not its owner.
    """
    look = at_rest(look)
    said = _telling(scene)
    # "the heavyset man of sixty" is "heavyset": what they are, before how old.
    head = _telling(short_look(look).split(" of ")[0])
    rest = _telling(look) - head
    if not head:
        return len(rest & said) >= 3
    return bool(head & said) and bool(rest & said)


_NTH = ("first", "second", "third", "fourth")


def drawn_from(shown: Sequence[str], *, named: bool = True) -> str:
    """What a picture drawn from faces is told of them. ``shown`` is how each of those
    faces' people looks, in the order their faces are handed over. ``named`` says the
    picture's own sentence names them: a hero's face is handed over with a sentence that
    names nobody too, and nothing then says the hero is in the picture at all.

    Handed one face and no word about it, the picture model gave that face to every figure
    it drew: a wall of soldiers who were all the story's hero, and a hero standing beside
    her own double (two real stories, 24 December 2026). Told whose face it is and
    that they are there once, it mostly did not.

    It was also told that "everyone else in it has a face of their own", and took that
    for news of other people: a hero alone at a vault door was drawn among five men in
    suits, four pictures in four. Told that nobody else has that face, the hero stood
    alone, two in two (the same day)."""
    people = [short_look(at_rest(look)) for look in shown if look.strip()][: len(_NTH)]
    if not people:
        return ""
    # A reference picture has a look on its face too, and a face that smiles beside a
    # name was drawn smiling wherever its owner stood.
    moment = (
        "The look on every face is what this moment calls for, whatever it is in a "
        "reference picture."
    )
    if len(people) == 1:
        once = (
            "That person is in this picture once"
            if named
            else "If that person is in this picture, they are in it once"
        )
        return (
            f"The reference picture is of one person: {people[0]}. {once}, and nobody else "
            f"in it has their face. {moment}"
        )
    listed = "; ".join(f"the {_NTH[n]} is {who}" for n, who in enumerate(people))
    return (
        f"The reference pictures are of {len(people)} people: {listed}. Each is in this "
        f"picture once, with the face, the hair and the clothes of their own reference "
        f"picture, and nobody else in it has any of those faces. {moment}"
    )


def _whole(told: Sequence[str], rules: Sequence[str]) -> str:
    """A prompt of what is to be drawn and then the rules every picture keeps. Where the
    two would run past what a prompt may hold, it is the telling that is cut short: the
    rules are the last words of every prompt, whole."""
    last = " ".join(part for part in rules if part)
    first = " ".join(part for part in told if part)
    return f"{first[: max(0, MAX_PROMPT - len(last) - 1)].rstrip()} {last}".strip()


def picture_prompt(
    style: str,
    scene: str,
    looks: Mapping[str, str] | None = None,
    *,
    rating: str = "PG-13",
    present: tuple[str, ...] = (),
    frame: str = "",
    faces: Sequence[str] = (),
) -> str:
    """The whole prompt for one picture. ``looks`` maps a name to a fixed look; ``present``
    names those who are in frame even if the scene sentence does not say so. ``frame`` is
    the frame the picture will stand in, where it is drawn for one (``SEATED``). ``faces``
    is how each person looks whose face the picture is drawn from, in the order the faces
    are handed over (``drawn_from``): a look the sentence did not name is one whose person
    may not be in the picture."""
    looks = {name: at_rest(look) for name, look in (looks or {}).items()}
    faces = [at_rest(look) for look in faces]
    scene_text, shown = without_names(scene, looks)
    extra = [looks[name] for name in present if looks.get(name) and looks[name] not in shown]
    told = [_sentence(style), _sentence(scene_text)]
    figures = extra[: max(0, MAX_LOOKS - len(shown))]
    if figures:
        told.append(_sentence("In frame: " + "; ".join(figures)))
    gentle = GENTLE if rating in RATED_GENTLY else ""
    whose = drawn_from(faces, named=all(look.strip() in shown for look in faces))
    return _whole(told, [whose, SEATED.get(frame, ""), FULL, NEVER, gentle])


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
# A face is what its owner's scenes are drawn from, and the look on it goes with it into
# every one of them: handed a face that smiled, the picture model drew the smile in a
# vault with the alarm going, whatever the scene's own words said (six test pictures,
# 24 December 2026). So a face is drawn at rest, and the scene says the rest.
AT_REST = "The face is calm and at rest, mouth closed, looking levelly out."


def portrait_prompt(style: str, look: str, *, hero: bool = True) -> str:
    """A character alone, plainly lit, to draw their later scenes from, and to show as
    their face. ``hero`` is False for someone a story's hero meets."""
    told = [_sentence(style), _sentence(f"{PORTRAIT if hero else CLOSE}: {at_rest(look)}")]
    return _whole(told, [FRAMED, AT_REST, SKIN if painted(style) else "", FULL, NEVER])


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
    told = [_sentence(style), _sentence(MAP)]
    told.extend(_sentence(f"{where}, {look}") for where, look in laid)
    return _whole(told, [UNLETTERED, FULL])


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


# A clip is a few seconds of the scene happening. It was asked for "slow, small movements:
# weather, light, breath", so that nothing in it could go wrong, and nothing in it went at
# all: the owner's first play-through had clips in which "maybe someone's arm moves or
# something, or the colors shift" (24 December 2026). Six real clips of two stills showed
# the difference: asked only for small movements, soldiers at a wall stood still for five
# seconds; told what happens and that it is to happen, the ladder went over.
MOVES = (
    "The action plays out as described, in real time: people move, act and turn. The "
    "camera pushes slowly forward. One continuous shot, no cuts."
)
MAX_CLIP_SCENE = 500
MAX_CLIP_THEN = 320
_YOU = (
    (re.compile(r"\byou(?:rself)?\b", re.IGNORECASE), "the hero"),
    (re.compile(r"\byours?\b", re.IGNORECASE), "the hero's"),
)


def in_third_person(told: str) -> str:
    """A scene's own words, which say "you", as someone watching would say them. A clip's
    maker is shown a picture with several people in it and does not know which is "you"."""
    told = _YOU[1][0].sub(_YOU[1][1], told)  # "your" and "yours" before "you"
    told = _YOU[0][0].sub(_YOU[0][1], told)
    return told[:1].upper() + told[1:]


def clip_prompt(scene: str, looks: Mapping[str, str] | None = None, then: str = "") -> str:
    """What happens in a few seconds of motion made from a still: what the still shows,
    then how the scene ends in its own words (``then``), and that it is to happen."""
    # Read as one text, so that someone both parts name is described once and is "the
    # tall woman" after that: a look said twice left little room for what happens.
    both = " ".join(scene.split()) + "\n" + in_third_person(" ".join(then.split()))
    seen, _, after = without_names(both, dict(looks or {}))[0].partition("\n")
    told = [_sentence(seen)[:MAX_CLIP_SCENE]]
    if after.strip():
        told.append(_sentence(after)[:MAX_CLIP_THEN])
    return " ".join([*told, MOVES])
