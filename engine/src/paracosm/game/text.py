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
_PLUMBING_RE = re.compile(
    r"state\.json|secrets\.md|journal\.md|recap\.md|\bjson\b|system prompt|\bas an ai\b|"
    r"language model|outcome_echo|sets_flag|```|/home/|\btool call|\bapi key\b|"
    r"hidden notes|the engine\b|\bdifficulty (?:class|step)\b|\bDC ?\d",
    re.IGNORECASE,
)


def count_words(text: str) -> int:
    return len(text.split())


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
_ELISIONS = frozenset({"tis", "twas", "twere", "em", "til", "cause", "bout", "round", "n", "neath"})
_OPENS_SPEECH = re.compile(r"(?:^|(?<=[\s(\[—–]))['‘](?=([A-Za-z]+))")
_CLOSES_SPEECH = re.compile(r"(?<=[.,!?…—–])['’](?=[\s)\]]|$)")


def close_quote(text: str) -> str:
    """Close a line of speech that a cut has left open.

    Prose cut at the end of a sentence can stop inside what someone is saying. Read on a
    screen, the missing mark looks like a fault in the game, and the line reads as whole
    once it is closed.
    """
    if text.count("“") > text.count("”"):
        return text + "”"
    if text.count('"') % 2:
        return text + '"'
    opened = [m for m in _OPENS_SPEECH.finditer(text) if m.group(1).lower() not in _ELISIONS]
    if len(opened) > len(_CLOSES_SPEECH.findall(text)):
        return text + ("’" if opened[-1].group(0) == "‘" else "'")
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


def one_emoji(text: str, default: str) -> str:
    """Keep at most one short emoji; fall back to a default."""
    text = str(text).strip()
    if not text or len(text) > 8 or any(ch.isalnum() or ch in "<>&" for ch in text):
        return default
    return text
