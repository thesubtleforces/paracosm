"""Whether a newer version of the game has been pushed than the one on this machine.

The game is installed from a download of its repository, and start.sh writes down which
commit that download held (the VERSION file beside the game). The same download's first
bytes name its commit, so one small request says which is newest, with nothing installed
and nothing sent but the request itself.

It is asked only by commands the maker runs by hand, never by the running game, and it
is never in the way: with no connection, or with a copy whose version was not written
down, nothing is said.

This was built after the maker fetched the newest code, did not bring the game up to
date with it, and tried a scene on the old one.
"""

from __future__ import annotations

import os
import re
import urllib.request
import zlib
from collections.abc import Callable

from paracosm.paths import code_version

# Where the game is fetched from. The same two words are in start.sh and private-test.sh,
# which do the fetching: a test holds the three together.
REPO = "thesubtleforces/paracosm"
BRANCH = "claude/practical-euler-fhbdi8"

Fetch = Callable[[str, float], bytes]
FIRST_BYTES = 8192
_COMMIT = re.compile(rb"comment=([0-9a-f]{40})")


def archive() -> str:
    """The download the game is fetched from. PARACOSM_ARCHIVE names another, as it does
    for start.sh."""
    named = os.environ.get("PARACOSM_ARCHIVE", "").strip()
    return named or f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.tar.gz"


def commit_in(first: bytes) -> str:
    """The commit a download made by GitHub says it holds, read from its first bytes."""
    try:
        text = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(first, 4096)
    except zlib.error:
        return ""
    found = _COMMIT.search(text)
    return found.group(1).decode("ascii") if found else ""


def _first_bytes(url: str, timeout: float) -> bytes:
    if not url.startswith("https://"):
        return b""
    request = urllib.request.Request(url, headers={"User-Agent": "paracosm"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310
        return bytes(answer.read(FIRST_BYTES))


def newest_pushed(fetch: Fetch | None = None, timeout: float = 4.0) -> str:
    """The newest pushed version, or nothing when that cannot be learned just now."""
    try:
        return commit_in((fetch or _first_bytes)(archive(), timeout))
    except Exception:  # no connection, a slow one, an answer that is not a download
        return ""


def behind(have: str | None = None, fetch: Fetch | None = None) -> tuple[str, str]:
    """(the version here, the newest pushed) when they differ; two empty words when they
    are the same, when this copy's version was not written down, and when the newest
    could not be learned."""
    here = code_version() if have is None else have
    if not here:
        return "", ""
    newest = newest_pushed(fetch)
    return (here, newest) if newest and newest != here else ("", "")


def behind_words(here: str, newest: str) -> str:
    """What the maker is told, in one sentence and one command."""
    if not here or not newest:
        return ""
    return (
        f"A newer version of the game has been pushed than the one on this machine "
        f"({newest[:7]}; this is {here[:7]}). `paracosm update` brings the game and its "
        "pages up to date."
    )
