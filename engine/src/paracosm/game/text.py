"""Text checks applied to everything a model writes before a player sees it."""

from __future__ import annotations

import re
from collections.abc import Iterable

_SPACE_RE = re.compile(r"[ \t ]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_SENTENCE_END_RE = re.compile(r"[.!?…][\"'”’)\]]*(?=\s|$)")
_TAG_RE = re.compile(r"</?[a-zA-Z][^<>]{0,80}>")

# Words that mean the machinery is showing. A scene that contains one is not delivered.
_PLUMBING_RE = re.compile(
    r"state\.json|secrets\.md|journal\.md|recap\.md|\bjson\b|system prompt|\bas an ai\b|"
    r"language model|outcome_echo|sets_flag|```|/home/|\btool call|\bapi key\b|"
    r"hidden notes|the engine\b|\bdifficulty (?:class|step)\b|\bDC ?\d",
    re.IGNORECASE,
)

_REFUSAL_RE = re.compile(
    r"^\W*(?:i['’]?m sorry|i am sorry|sorry,|i can['’]?t|i cannot|i won['’]?t|i will not|"
    r"i['’]?m not able|i am not able|i['’]?m unable|i am unable|as an ai|"
    r"i must decline|i have to decline)",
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
        return text[:best_cut].rstrip(), True
    kept = " ".join(text.split()[:limit]).rstrip(",;:")
    return kept + "…", True


def shorten(text: str, limit: int) -> str:
    """Shorten a label to ``limit`` characters at a word boundary."""
    text = _SPACE_RE.sub(" ", str(text).replace("\n", " ")).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2 :]:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:.") + "…"


def plumbing_in(text: str) -> str | None:
    match = _PLUMBING_RE.search(text)
    return match.group(0) if match else None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def leak_in(text: str, secrets: Iterable[str], *, min_length: int = 16) -> str | None:
    """Return the first hidden string that appears in ``text``, if any.

    Short strings are ignored: a hidden note of a few words would match ordinary prose.
    """
    haystack = _norm(text)
    for secret in secrets:
        needle = _norm(secret)
        if len(needle) >= min_length and needle in haystack:
            return secret
    return None


def looks_like_refusal(text: str) -> bool:
    """True when a model answered a story request with an apology instead of a story."""
    return bool(_REFUSAL_RE.match(text.strip()[:200]))


def one_emoji(text: str, default: str) -> str:
    """Keep at most one short emoji; fall back to a default."""
    text = str(text).strip()
    if not text or len(text) > 8 or any(ch.isalnum() or ch in "<>&" for ch in text):
        return default
    return text
