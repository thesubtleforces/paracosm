"""What changed in the game, read from the change log that travels with it.

CHANGELOG.md sits beside the game's code and is written by hand with each push, newest
first: a heading for each day, and under it a line for each change, which begins with
the short id of the commit that made it. The maker reads it with `paracosm changes`, and
an update says which of its lines are new to the machine it ran on.

Nothing here asks the network anything. The log that is read is the one on this machine,
so it speaks only of versions this machine has had.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

from paracosm.paths import ENGINE_ROOT

LOG_NAME = "CHANGELOG.md"
LOG_FILE = ENGINE_ROOT.parent / LOG_NAME
# How many changes an update lists before it says how many more there are.
AT_MOST = 30
# How many `paracosm changes` shows when it is not told how many.
USUAL = 12

_DAY = re.compile(r"^##\s+(\S.*?)\s*$")
_ENTRY = re.compile(r"^-\s+((?:`[0-9a-f]{7,40}`\s+)+)(\S.*)$")
_ID = re.compile(r"`([0-9a-f]{7,40})`")


@dataclass(frozen=True)
class Change:
    day: str
    ids: tuple[str, ...]  # the commits that made it, as the log writes them
    words: str

    def made_by(self, commit: str) -> bool:
        """Whether a commit is one of those that made this change. Either may be given by
        its short id."""
        commit = commit.strip().lower()
        if len(commit) < 7:
            return False
        return any(mine.startswith(commit) or commit.startswith(mine) for mine in self.ids)


def read(path: Path | None = None) -> list[Change]:
    """Every change the log lists, newest first. A log that is missing or cannot be read
    lists none."""
    try:
        lines = (path or LOG_FILE).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    changes: list[Change] = []
    day = ""
    open_entry = False
    for line in lines:
        heading = _DAY.match(line)
        if heading:
            day, open_entry = heading.group(1), False
            continue
        entry = _ENTRY.match(line)
        if entry and day:
            ids = tuple(found.lower() for found in _ID.findall(entry.group(1)))
            changes.append(Change(day, ids, entry.group(2).strip()))
            open_entry = True
        elif open_entry and line.startswith("  ") and line.strip():
            last = changes[-1]  # a long line carried on: the next lines are indented
            changes[-1] = Change(last.day, last.ids, f"{last.words} {line.strip()}")
        else:
            open_entry = False
    return changes


def newest(path: Path | None = None) -> str:
    """The id of the newest change a log names, or nothing."""
    changes = read(path)
    return changes[0].ids[0] if changes else ""


def since(changes: list[Change], known: str) -> list[Change] | None:
    """The changes that came after the one a commit made: every line above it. None when
    the log names no such commit, so that nothing is claimed about a version it does not
    know."""
    for index, change in enumerate(changes):
        if change.made_by(known):
            return changes[:index]
    return None


def tell(changes: list[Change], width: int = 78) -> list[str]:
    """The changes as lines for a terminal: each day, and its changes under it."""
    lines: list[str] = []
    day: str | None = None
    for change in changes:
        if change.day != day:
            if lines:
                lines.append("")
            day = change.day
            lines.append(day)
        words = f"{change.words.replace('`', '')} ({change.ids[0][:7]})"
        lines.extend(
            textwrap.wrap(words, width=width, initial_indent="  - ", subsequent_indent="    ")
        )
    return lines


def new_to(log: Path, knew: str) -> list[str]:
    """What an update says: the changes in ``log`` that are newer than the last one the
    machine knew of (``knew``: a commit's id, or nothing if it is not known)."""
    changes = read(log)
    if not changes:
        return []
    found = since(changes, knew) if knew else None
    if found is None:
        # The version this machine had is not one the log names: it is older than the
        # log, or it was never written down. The newest lines are shown, and not called new.
        lines = ["The newest changes (the version this machine had is not in the list, so",
                 "some of these may not be new to it):", ""]  # fmt: skip
        shown, more = changes[:USUAL], len(changes) - USUAL
    elif not found:
        return []
    else:
        lines = ["New since the version this machine had:", ""]
        shown, more = found[:AT_MOST], len(found) - AT_MOST
    lines.extend(tell(shown))
    if more > 0:
        lines.extend(["", f"...and {more} before those. `paracosm changes --all` lists every one."])
    return lines
