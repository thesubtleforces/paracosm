"""The service's own log: what `paracosm logs` (the system journal) shows.

The game keeps its events in its own store, and until now that was the only place a
failed turn was written: the maker, looking where one looks first, found nothing. So the
events that mean something went wrong are also said here, a line each, as they happen.

A line is the event's name, what it means, and what was recorded with it:

    turn.over_budget: a turn could not be told, and its player was asked to try again ·
    why=narrator: plumbing · table=tb_1c2d · player=pl_9a8b

Ids are the game's own. Nothing a player wrote and nothing a model wrote is recorded with
these events, so none of it is said here either. A turn that broke where nothing expected
it to is followed by where in the code it broke. Whatever a service's own error words
bring with them (a bot's token, a key, a chat's number, somebody's handle) is struck out
before the line is written, as it is from `paracosm report`.

Only the running service writes these lines. A command run by hand, a test and the drill
say nothing unless they ask to.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from collections.abc import Mapping
from typing import Any, TextIO

LOG = logging.getLogger("paracosm")
LOG.addHandler(logging.NullHandler())  # silent until the service turns it on

# A second line of defence, for the log and for the report alike. Nothing is meant to put
# a key, an id or a name into either; whatever does anyway (a path, a service's own error
# words) is struck out here.
SCRUB = (
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}"), "[token]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"), "[key]"),
    (re.compile(r"@[A-Za-z][A-Za-z0-9_]{3,}"), "@[name]"),
    (re.compile(r"(/home|/Users)/[^/\s]+"), r"\1/[user]"),
    (re.compile(r"(?<![\w.$])-?\d{7,}(?![\w.])"), "[id]"),
)


def scrub(text: str) -> str:
    for pattern, instead in SCRUB:
        text = pattern.sub(instead, text)
    return text


# What is said, and how loudly. The words are for someone reading the log cold.
JOURNALED: dict[str, tuple[int, str]] = {
    "turn.failed": (logging.ERROR, "a turn failed"),
    "turn.over_budget": (
        logging.WARNING,
        "a turn could not be told, and its player was asked to try again",
    ),
    "turn.invalid_output": (logging.WARNING, "a model's answer was sent back"),
    "turn.fallback": (logging.INFO, "a model did not answer, and the next was asked"),
    "turn.decision_unclear": (
        logging.INFO,
        "two referees read a typed answer to a decision differently, and nothing was decided",
    ),
    "turn.refused": (logging.INFO, "a model declined, and the move was not played"),
    "budget.exhausted": (logging.WARNING, "a spending limit was reached, and play paused"),
    "alarm.raised": (logging.WARNING, "an alarm was raised"),
}
FIRST = ("step", "where", "role", "why", "error", "detail", "model", "alarm", "budget")
LONGEST = 300  # of any one value: a line is for reading


def line(
    name: str, props: Mapping[str, Any], table_id: str | None = None, player_id: str | None = None
) -> str:
    """One line for the log: the event, what it means, and what came with it."""
    parts = [f"{name}: {JOURNALED[name][1]}"]
    keys = [key for key in FIRST if key in props]
    keys += sorted(key for key in props if key not in FIRST)
    for key in keys:
        value = " ".join(str(props[key]).split())
        if value:
            parts.append(f"{key}={value[:LONGEST]}")
    if table_id:
        parts.append(f"table={table_id}")
    if player_id:
        parts.append(f"player={player_id}")
    return " · ".join(parts)


def note(
    name: str, props: Mapping[str, Any], table_id: str | None = None, player_id: str | None = None
) -> None:
    """Say an event in the service's log, if it is one that means trouble."""
    if name not in JOURNALED:
        return
    level = JOURNALED[name][0]
    # Said from where the failure was caught, so the place it broke can be shown with it.
    broke = level >= logging.ERROR and sys.exc_info()[0] is not None
    LOG.log(level, line(name, props, table_id, player_id), exc_info=broke)


class _ForTheJournal(logging.Formatter):
    """Under systemd each line carries its weight, so that `journalctl -p warning` shows
    only what went wrong. In a terminal the lines are plain."""

    WEIGHTS = ((logging.ERROR, 3), (logging.WARNING, 4), (logging.INFO, 6))

    def __init__(self, marked: bool) -> None:
        super().__init__("%(message)s")
        self.marked = marked

    def format(self, record: logging.LogRecord) -> str:
        text = scrub(super().format(record))
        if not self.marked:
            return text
        weight = next((n for level, n in self.WEIGHTS if record.levelno >= level), 7)
        return "\n".join(f"<{weight}>{each}" for each in text.splitlines())


def start(stream: TextIO | None = None, *, marked: bool | None = None) -> logging.Handler:
    """Begin writing the log, to stderr: the service's journal. Asked for twice, it is
    still written once."""
    for old in list(LOG.handlers):
        if getattr(old, "_paracosm_journal", False):
            LOG.removeHandler(old)
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    under_systemd = bool(os.environ.get("JOURNAL_STREAM")) if marked is None else marked
    handler.setFormatter(_ForTheJournal(under_systemd))
    handler.setLevel(logging.INFO)
    handler._paracosm_journal = True  # type: ignore[attr-defined]
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    return handler
