"""Text checks applied to everything a model writes before a player sees it."""

from __future__ import annotations

import re
from collections.abc import Iterable

from paracosm.llm.base import looks_like_refusal

__all__ = ["looks_like_refusal"]

_SPACE_RE = re.compile(r"[ \t ]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SENTENCE_END_RE = re.compile(r"[.!?…][\"'”’)\]]*(?=\s|$)")
_TAG_RE = re.compile(r"</?[a-zA-Z][^<>]{0,80}>")
# Emphasis written the way a model writes it in plain text: *so* or _so_.
_STAR_RE = re.compile(r"\*(\S(?:[^*\n]*\S)?)\*")
_UNDERSCORE_RE = re.compile(r"(?<!\w)_(\S(?:[^_\n]*\S)?)_(?!\w)")

# Words that mean the machinery is showing. A scene that contains one is not delivered.
#
# Every entry is something a story could not have said for itself: a file's name, a field's
# name, markup, the rules' own jargon, or the narrator's instructions said back in their
# own words. Plain words a story may own are not here. The narrator is told of "the
# engine" and of "the hidden notes", and both used to be on this list as they stand: so
# a story with a ship in it lost every scene that spoke of the engine, and could not be
# played past the first one that did. What is left of the two is the instructions' own
# phrasing, which no ship's engine and nobody's hidden letters are spoken of in. The
# rules' "DC 14" is read in capitals and as a number of its own: read loosely, it was found
# in a serial number that happened to begin "dc3".
_PLUMBING_RE = re.compile(
    r"state\.json|secrets\.md|journal\.md|recap\.md|\bjson\b|system prompt|"
    r"\bas an ai (?:language )?(?:model|assistant)\b|language model|"
    r"outcome_echo|sets_flag|```|/home/|\btool call|"
    r"\bthe (?:game|story|rules|narrative) engine\b|"
    r"\bthe engine(?:'s|’s) (?:words|ruling|verdict|dice)\b|"
    r"\bthe engine (?:rolls|rolled) (?:the |a |real |its |your )?(?:dice|die|d20)\b|"
    r"\bthe engine (?:keeps the state|decides what happened|"
    r"has (?:decided|determined|ruled) that)|"
    r"\bmy hidden notes\b|\baccording to the hidden notes\b|"
    r"\bthe hidden notes (?:say|are for)\b|"
    r"\bdifficulty (?:class|step)\b|(?-i:\bDC ?\d{1,2}\b)",
    re.IGNORECASE,
)


def count_words(text: str) -> int:
    return len(text.split())


_NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
            "eleven", "twelve")  # fmt: skip


def number_word(n: int) -> str:
    """A small number as it is written in the middle of a sentence: "three", not "3"."""
    return _NUMBERS[n] if 0 <= n < len(_NUMBERS) else str(n)


def clean_prose(text: str) -> str:
    """Normalise a model's prose: no markup, no quote markers, tidy spacing."""
    lines = []
    for line in str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        while line.startswith(">"):
            line = line[1:].lstrip()
        lines.append(_SPACE_RE.sub(" ", line))
    out = _TAG_RE.sub("", "\n".join(lines))
    out = out.replace("**", "").replace("__", "")
    out = _UNDERSCORE_RE.sub(r"\1", _STAR_RE.sub(r"\1", out))
    return _BLANK_LINES_RE.sub("\n\n", out).strip()


# Words that stand before a name and are not the person's own: a rank, an office, a
# calling, a kinship, an age. Two people may share one, and neither is known by it alone.
TITLES = frozenset({
    "mr", "mrs", "ms", "miss", "dr", "doctor", "sir", "dame", "lady", "lord", "madame", "madam",
    "master", "mistress", "captain", "corporal", "sergeant", "marshal", "general", "colonel",
    "major", "lieutenant", "commander", "admiral", "inspector", "constable", "detective",
    "officer", "sheriff", "deputy", "warden", "keeper", "sister", "brother", "father", "mother",
    "abbot", "abbess", "reverend", "old", "young", "aunt", "auntie", "uncle", "granny", "widow",
    "king", "queen", "prince", "princess", "duke", "duchess", "baron", "baroness", "count",
    "countess", "professor", "chief", "judge", "mayor", "saint", "governor", "chancellor",
    "magistrate", "councillor", "senator", "ambassador", "nurse", "matron", "harbourmaster",
    "quartermaster",
})  # fmt: skip

# Words a person may be called by that are not theirs alone.
_NOT_A_NAME = frozenset({
    "old", "young", "captain", "doctor", "sister", "brother", "father", "mother", "master",
    "mistress", "lady", "lord", "sergeant", "constable", "keeper", "warden", "widow", "uncle",
    "aunt",
})  # fmt: skip


def first_namings(text: str, names: Iterable[str]) -> list[tuple[int, int]]:
    """Where a scene first says the name of each person it introduces: one span for each
    name that is in it, in the order they come, none inside another. A full name the
    scene does not say whole is looked for by a word of it that is a name by itself
    ("Aldous" for "Aldous Brine", "Marta" for "Old Marta"): never by a title or by
    "Old", which a scene may say of anything.

    A screen sets those words a little heavier, so that a reader sees a new person
    arrive. Nothing is found for a name the scene never says.
    """
    spans: list[tuple[int, int]] = []
    for name in names:
        name = " ".join(str(name).split())
        if not name:
            continue
        own = [
            word
            for word in name.split()
            if len(word) >= 4 and word[:1].isupper() and word.casefold() not in _NOT_A_NAME
        ]
        for words in [name, *(word for word in own if word != name)]:
            found = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text)
            if found and not any(a < found.end() and found.start() < b for a, b in spans):
                spans.append(found.span())
                break
    return sorted(spans)


def truncate_words(text: str, limit: int) -> tuple[str, bool]:
    """Cut prose to at most ``limit`` words, at the end of a sentence where possible."""
    if count_words(text) <= limit:
        return text, False
    # Walk the text keeping track of word count, remembering the last sentence end seen
    # before the limit is passed.
    best_cut = -1
    seen = 0
    for match in re.finditer(r"\S+", text):
        seen += 1
        if seen > limit:
            break
        if _SENTENCE_END_RE.search(match.group(0) + " "):
            best_cut = match.end()
    if best_cut > 0 and count_words(text[:best_cut]) >= limit // 2:
        return close_quote(text[:best_cut].rstrip()), True
    kept = " ".join(text.split()[:limit]).rstrip(",;:")
    return close_quote(kept + "…"), True


# Words that begin with an apostrophe, so that one is not taken for the start of speech.
_ELISIONS = frozenset(
    {
        "tis", "twas", "twere", "twill", "twould", "tween", "twixt", "em", "im", "er", "e",
        "ere", "ave", "ad", "ow", "allo", "ello", "appen", "til", "cause", "cos", "bout",
        "round", "n", "neath", "fraid", "scuse", "nuff",
    }
)  # fmt: skip
_BEFORE_SPEECH = "([—–-"  # what may stand before the mark that opens a line of speech
_AFTER_SPEECH = ".,;:!?…)]—–-\"”'’"  # and after the mark that closes one
_FIRST_WORD = re.compile(r"[^\W\d_]+")


def _open_speech(text: str, opening: str, closing: str) -> str:
    """The mark that opened a line of speech ``text`` leaves open, or nothing.

    The marks are paired as they are read, because one mark has several jobs. A mark opens
    speech where it starts a word, and closes it where it ends one; so a mark that could
    only be closing something, met when nothing is open, is something else (the
    apostrophe of "the wreckers' boots", the inch mark of 6" of rope).
    """
    is_open = ""
    for at, mark in enumerate(text):
        if mark not in opening and mark not in closing:
            continue
        before, after = text[at - 1 : at], text[at + 1 : at + 2]
        starts = (not before or before.isspace() or before in _BEFORE_SPEECH) and (
            bool(after) and not after.isspace()
        )
        ends = (
            bool(before)
            and not before.isspace()
            and (not after or after.isspace() or after in _AFTER_SPEECH)
        )
        if is_open:
            if ends and mark in closing:
                is_open = ""
        elif starts and mark in opening and _says_something(text, at + 1, mark):
            is_open = mark
    return is_open


def _says_something(text: str, at: int, mark: str) -> bool:
    """Whether what follows an opening mark is speech. After a double mark it always is.
    A single mark also begins a dropped letter ('im, 'tween) and sets off a word or two
    (his 'old girl'), so only what opens on a capital is taken for speech: a line left
    open is a small lapse, and a mark added where no one was speaking is a fault."""
    if mark == '"':
        return True
    found = _FIRST_WORD.match(text, at)
    word = found.group(0) if found else ""
    return word[:1].isupper() and word.lower() not in _ELISIONS


def close_quote(text: str) -> str:
    """Close a line of speech that a cut has left open.

    Prose cut at the end of a sentence can stop inside what someone is saying. Read on a
    screen, the missing mark looks like a fault in the game, and the line reads as whole
    once it is closed. Nothing is added where it is not certain that someone was speaking.
    """
    if text.count("“") > text.count("”"):
        return text + "”"
    if _open_speech(text, '"', '"'):
        return text + '"'
    single = _open_speech(text, "'‘", "'’")
    if single:
        return text + ("’" if single == "‘" else "'")
    return text


def shorten(text: str, limit: int) -> str:
    """Shorten a label to ``limit`` characters at a word boundary."""
    text = _SPACE_RE.sub(" ", str(text).replace("\n", " ")).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    ends_on_a_word = text[limit - 1] == " "
    if not ends_on_a_word and " " in cut[limit // 2 :]:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:.") + "…"


_PART_END = re.compile(r"[,;:](?= )| [-\u2013\u2014](?= )")
PHRASE_LEAST = 12  # a part shorter than this says too little to stand for the whole


def phrase(text: str, limit: int) -> str:
    """Shorten a description to ``limit`` characters at the end of one of its parts.

    Who someone is, as a story tells it, is a few parts set off by commas: what they are,
    then what can be seen of them. Cut in the middle of a part it reads as broken, with a
    mark where the rest was; without its last part it reads as whole. Where there is no
    part to end on, it is cut as a label is.
    """
    text = _SPACE_RE.sub(" ", str(text).replace("\n", " ")).strip()
    if len(text) <= limit:
        return text
    whole = [
        found.start()
        for found in _PART_END.finditer(text)
        if PHRASE_LEAST <= found.start() <= limit
    ]
    if not whole:
        return shorten(text, limit)
    return text[: whole[-1]].rstrip(" ,;:.")


def plumbing_in(text: str) -> str | None:
    match = _PLUMBING_RE.search(text)
    return match.group(0) if match else None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n+")
_STEP_MARK = re.compile(r"^\(?\d+[).:]\s*")  # "1) ", "2. ", "(3) " at the head of a step
LEAK_WHOLE_NOTE = 16  # a whole hidden note this long, word for word, is a leak
LEAK_SENTENCE = 32  # two hidden sentences this long in one scene are a leak
LEAK_LONG_SENTENCE = 90  # and so is one hidden sentence this long


def leak_in(text: str, secrets: Iterable[str], *, min_length: int = LEAK_WHOLE_NOTE) -> str | None:
    """Return a hidden note that ``text`` gives away word for word, if any.

    A scene leaks when it repeats a whole hidden note, one long hidden sentence, or two
    hidden sentences. One short sentence in common is not a leak: a clue the hero has just
    found may fairly be described in the words the plan used. Very short notes are
    ignored: a few words would match ordinary prose.
    """
    haystack = _norm(text)
    found: list[str] = []
    for secret in secrets:
        whole = _norm(secret)
        if len(whole) >= min_length and whole in haystack:
            return secret
        for sentence in _SENTENCE_END.split(secret):
            needle = _STEP_MARK.sub("", _norm(sentence)).strip(" .!?;:")
            if len(needle) < LEAK_SENTENCE or needle not in haystack:
                continue
            if len(needle) >= LEAK_LONG_SENTENCE or (found and needle not in found):
                return secret
            found.append(needle)
    return None


def sentences(text: str) -> list[str]:
    """``text`` in sentences, each with the space that follows it, so that joined again
    they are the text."""
    out: list[str] = []
    start = 0
    for end in _SENTENCE_END_RE.finditer(text):
        stop = end.end()
        while stop < len(text) and text[stop].isspace():
            stop += 1
        out.append(text[start:stop])
        start = stop
    if start < len(text):
        out.append(text[start:])
    return out


# A paragraph longer than this is a block, and a block is what a reader called a wall.
PARAGRAPH_WORDS = 70
MAX_PARAGRAPHS = 5
_OPENS_SPEECH = ('"', "“", "‘", "'", "«")


def _breaks_before(sentence: str) -> bool:
    """Whether a paragraph may begin at this sentence: it opens on a capital, a figure or
    a quotation mark. One that opens in lower case carries on from what came before it
    ("she says."), however the full stops fell."""
    first = sentence.lstrip()[:1]
    return bool(first) and (first.isupper() or first.isdigit() or first in _OPENS_SPEECH)


# A full stop after one of these is a title's, not a sentence's: "Mr. Brine" is never
# parted, however near the middle of a block the stop falls.
_TITLES = ("Mr.", "Mrs.", "Ms.", "Dr.", "St.", "Mt.", "Capt.", "Sgt.", "Prof.", "Fr.", "Sr.", "Jr.")


def _mid_speech(text: str) -> bool:
    """Whether ``text`` stops inside something said aloud: a quotation mark has opened
    and not closed. (A single mark is as often an apostrophe, and is not counted.)"""
    return text.count("“") > text.count("”") or text.count('"') % 2 == 1


def _whole_sentences(block: str) -> list[str]:
    """A block's sentences, with a title's full stop left inside its sentence, and what
    someone says aloud kept whole however many sentences they say.

    Played for real, a line of two sentences in curled quotation marks was parted between
    them, and its second half stood as a paragraph of its own with the closing mark on
    it. Speech longer than a paragraph may be is parted all the same: a monologue is
    still a wall.
    """
    out: list[str] = []
    for part in (piece.strip() for piece in sentences(block)):
        if not part:
            continue
        joined = f"{out[-1]} {part}" if out else part
        said = out and _mid_speech(out[-1]) and count_words(joined) <= PARAGRAPH_WORDS
        if out and (out[-1].endswith(_TITLES) or said):
            out[-1] = joined
        else:
            out.append(part)
    return out


def _in_capitals(words: str) -> bool:
    """Whether words are written in capitals, as a note, a sign or an inscription is."""
    letters = [ch for ch in words if ch.isalpha()]
    return len(letters) > 1 and all(ch.isupper() for ch in letters)


def _one_writing(before: str, after: str) -> bool:
    """Whether two sentences are one piece of writing the scene shows: the second in
    capitals, straight after capitals. A note of two sentences was parted between them,
    and its second half stood as a paragraph of its own, shouting (the owner's own story,
    25 December 2026)."""
    last = before.split()[-1] if before.split() else ""
    return _in_capitals(after) and _in_capitals(last)


def _halved(parts: list[str]) -> list[str]:
    """One long run of sentences as two paragraphs, broken where a sentence ends nearest
    its middle, with something worth a paragraph on either side."""
    total = sum(count_words(part) for part in parts)
    best, gap, seen = 0, float(total), 0
    for index, part in enumerate(parts[:-1]):
        seen += count_words(part)
        fits = seen >= 12 and total - seen >= 12 and _breaks_before(parts[index + 1])
        fits = fits and not _one_writing(part, parts[index + 1])
        if fits and abs(total / 2 - seen) < gap:
            best, gap = index + 1, abs(total / 2 - seen)
    if not best:
        return [" ".join(parts)]
    return [" ".join(parts[:best]), " ".join(parts[best:])]


def _set(block: str) -> list[str]:
    """One block of prose as short paragraphs: what is said aloud begins its own, the
    telling that follows it begins another, and anything still long is halved."""
    runs: list[tuple[bool, list[str]]] = []
    for sentence in _whole_sentences(block):
        spoken = sentence.startswith(_OPENS_SPEECH)
        carries_on = bool(runs) and (not _breaks_before(sentence) or runs[-1][0] == spoken)
        if carries_on:
            runs[-1][1].append(sentence)
        else:
            runs.append((spoken, [sentence]))
    out: list[str] = []
    for _, parts in runs:
        whole = " ".join(parts)
        if count_words(whole) > PARAGRAPH_WORDS:
            for half in _halved(parts):
                again = _whole_sentences(half)
                out.extend(_halved(again) if count_words(half) > PARAGRAPH_WORDS else [half])
        else:
            out.append(whole)
    return out


def paragraphed(text: str) -> str:
    """A scene's words in short paragraphs, with a blank line between them.

    A narrator is asked to write that way, and some do. Others send one unbroken block
    whatever they are asked: the private test called it a wall of text. So what arrives
    as one block is set here. A line said aloud begins a paragraph of its own, the
    telling after it begins another, and a paragraph that still runs past seventy words
    is broken where a sentence ends nearest its middle. What arrives in paragraphs keeps
    them, and only a paragraph that is itself a block is broken. Never more than five:
    past that, the last ones are run together.

    Not a word is changed, added or dropped: only where the lines break.
    """
    blocks = [" ".join(block.split()) for block in re.split(r"\n\s*\n", text.strip())]
    blocks = [block for block in blocks if block]
    out: list[str] = []
    for block in blocks:
        alone = len(blocks) == 1
        out.extend(_set(block) if alone or count_words(block) > PARAGRAPH_WORDS else [block])
    if len(out) > MAX_PARAGRAPHS:
        out = [*out[: MAX_PARAGRAPHS - 1], " ".join(out[MAX_PARAGRAPHS - 1 :])]
    return "\n\n".join(out)


def without_faults(text: str, secrets: Iterable[str]) -> tuple[str, list[str]]:
    """``text`` without the sentences that show the machinery or give a hidden note away,
    and which of the two each cut was for.

    A scene is read through a sentence at a time, and a sentence is kept unless what has
    been kept would, with it, fail one of the two checks. So what comes back passes both,
    however the fault was spread: one sentence of a hidden note may stay, as it may in any
    scene, and the one that would make it two does not.
    """
    hidden = list(secrets)
    kept = ""
    cut: list[str] = []
    for sentence in sentences(text):
        longer = kept + sentence
        if plumbing_in(longer):
            cut.append("machinery")
        elif leak_in(longer, hidden):
            cut.append("hidden_note")
        else:
            kept = longer
    return _BLANK_LINES_RE.sub("\n\n", kept).strip(), cut


# -- the hero's own voice --------------------------------------------------------------------

# How a line of speech is pinned on the hero: "you say", "you tell him", "you hear yourself ask".
_SPEAKS = (
    "say|tell|ask|answer|reply|whisper|shout|call|murmur|mutter|add|begin|offer|admit|agree|"
    "insist|snap|breathe|venture|counter|respond|continue|announce|declare|warn|promise|"
    "manage|blurt|hiss|growl|yell|cry|plead|lie|confess|explain|repeat|echo|croak|rasp|demand|"
    "suggest|finish"
)
# "you tell the old keeper", "you say at last". A word that begins another clause ends
# it: in "You ask about the fire and he spits," what follows is his line and not the hero's.
_NEW_CLAUSE = "and|but|while|as|when|before|until|then|so|who|which|that|he|she|they|it"
_WORDS_ON = rf"(?:[ \t]+(?!(?:{_NEW_CLAUSE})\b)[\w’'-]+){{0,8}}"
# The words that are speech and nothing else: with these a line may follow with no comma.
_SAYS = (
    "say|ask|answer|reply|whisper|shout|murmur|mutter|yell|hiss|growl|blurt|croak|rasp|"
    "respond|insist|declare|announce|warn|plead|demand"
)
# After the mark that closes it: “No,” you say. A sentence of its own does not count ("Hold
# still." You lie flat.): a tag carries on in lower case from the words it tags.
_SAID_AFTER = re.compile(
    rf"(?<=\S)([”\"’'])(?:[ \t]*,[ \t]*|[ \t]+)you[ \t]+(?:hear yourself[ \t]+)?(?:{_SPEAKS})\b"
)
# What goes on after such a tag, in marks of its own: “No,” you say. “I work alone.”
_SAID_ON = re.compile(rf"{_WORDS_ON}[.,][ \t]+([“\"‘'])(?=\S)")
# Before the mark that opens it: You tell the keeper, “Then I walk.” The comma or the colon
# is what makes it speech: "you begin toward the door marked “Keeper”" names a door. With
# none, only a word that is speech and nothing else, and the line straight after it:
# You say “No.”
_SAID_BEFORE = re.compile(
    rf"\b[Yy]ou[ \t]+(?:hear yourself[ \t]+)?"
    rf"(?:(?:{_SPEAKS}){_WORDS_ON}[,:]|(?:{_SAYS}))[ \t]+([“\"‘'])(?=\S)"
)
_OPENS = {"”": "“", "’": "‘", '"': '"', "'": "'"}
_CLOSES = {opening: closing for closing, opening in _OPENS.items()}
_NOT_LETTERS = re.compile(r"[^a-z0-9]+")


def _quoted_before(text: str, closing_at: int) -> str:
    """The words a closing mark closes, as nearly as they can be found."""
    start = text.rfind(_OPENS[text[closing_at]], 0, closing_at)
    return text[start + 1 : closing_at] if start >= 0 else text[:closing_at]


def _quoted_after(text: str, opening_at: int) -> str:
    """The words an opening mark opens. An apostrophe inside a word closes nothing:
    ‘Don’t,’ has three marks and one line."""
    closing = _CLOSES[text[opening_at]]
    end = text.find(closing, opening_at + 1)
    while end >= 0 and text[end - 1].isalpha() and text[end + 1 : end + 2].isalpha():
        end = text.find(closing, end + 1)
    return text[opening_at + 1 : end] if end >= 0 else text[opening_at + 1 :]


def hero_speech(narration: str, typed: str = "") -> list[str]:
    """The lines a scene puts in the hero's own mouth: words in quotation marks with "you
    say" beside them. What the hero says is the player's to give, so a scene tells that
    they spoke ("you ask after the bell") and never writes their lines for them.

    ``typed`` is what the player wrote for this turn: words they put there themselves
    are theirs, and a scene may say them back.
    """
    # Whole words: "No" is not the player's because they wrote "I know nothing".
    theirs = f" {_NOT_LETTERS.sub(' ', typed.lower()).strip()} "
    found: list[str] = []

    def keep(line: str) -> None:
        said = _NOT_LETTERS.sub(" ", line.lower()).strip()
        if said and f" {said} " not in theirs and line not in found:
            found.append(line)

    for tag in _SAID_AFTER.finditer(narration):
        keep(_quoted_before(narration, tag.start(1)))
        more = _SAID_ON.match(narration, tag.end())
        if more is not None:
            keep(_quoted_after(narration, more.start(1)))
    for tag in _SAID_BEFORE.finditer(narration):
        keep(_quoted_after(narration, tag.start(1)))
    return found


_SAID_ALOUD = re.compile(r"“[^”]*”|\"[^\"]*\"")
# The word before "you" that makes what follows something asked for, or still to come, and
# not something done: "until you promise", "if you agree", "would have you swear".
_NOT_YET = frozenset({
    "until", "till", "unless", "if", "whether", "before", "lest", "should", "would", "will",
    "can", "could", "may", "might", "must", "shall", "do", "did", "that", "make", "makes",
    "have", "has", "let", "lets", "once", "or", "either",
})  # fmt: skip
# Done at something is a gesture and no answer: "you nod toward the cove". ("At once" is not.)
_AT_SOMETHING = r"(?!\s+(?:towards?\b|at\s+(?!once\b|last\b|length\b)))"


def hero_did(narration: str, acts: Iterable[str]) -> list[str]:
    """Which of ``acts`` a scene has the hero do, outside anything said aloud: "you
    promise", "you quietly agree". For a scene in which the hero has been asked for
    something and the player has not answered: whichever way it went, it was theirs.

    What a scene only asks for is not done ("he will say no more until you promise"),
    and nor is a gesture at something ("you nod toward the cove").
    """
    told = _SAID_ALOUD.sub(" ", narration)
    done = []
    for act in acts:
        found = re.finditer(
            rf"(?:\b(\w+)\s+)?\byou\s+(?:\w+ly\s+)?{re.escape(act)}\b{_AT_SOMETHING}",
            told, re.IGNORECASE,
        )  # fmt: skip
        if any((match.group(1) or "").lower() not in _NOT_YET for match in found):
            done.append(act)
    return done


_OPEN_ENDING = re.compile(
    "|".join(
        (
            r"waiting for you to",
            r"choice is yours",
            r"what will you",
            r"what do you",
            r"up to you",
            r"you must (?:now )?(?:decide|choose)",
            r"decide what",
            r"which way you mean",
            r"yours to (?:make|keep|spend)",
        )
    ),
    re.IGNORECASE,
)


def open_ending(narration: str) -> bool:
    """Whether a final scene stops on a question or a decision instead of an ending."""
    tail = narration.strip()[-220:]
    return tail.rstrip("\"'”’)* ").endswith("?") or bool(_OPEN_ENDING.search(tail))
