"""The takedown list: properties whose owners have asked that they not be used here.

Any player may describe a world inspired by a film, a show or a game they love. If a
rights holder objects, that property goes on this list, and from then on a new world is
refused when its description names the property, or when the planner says the world is
inspired by it. Nothing already played is deleted by adding a name here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

_WORD_RE = re.compile(r"[a-z0-9]+")


def normalise(text: str) -> str:
    """Lower-case words with single spaces: "Star-Wars™: Episode IV" -> "star wars episode iv"."""
    return " ".join(_WORD_RE.findall(text.lower()))


@dataclass(frozen=True)
class Blocked:
    name: str
    terms: tuple[str, ...]
    note: str
    added_at: float


class Blocklist:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def add(self, name: str, aliases: tuple[str, ...] | list[str] = (), note: str = "") -> Blocked:
        """Block a property by its name and any other names it goes by."""
        name = " ".join(name.split())
        terms = sorted({t for t in (normalise(x) for x in (name, *aliases)) if len(t) >= 3})
        if not terms:
            raise ValueError("a property needs a name of at least three letters")
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO blocked_properties (name, terms, note, added_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET terms = excluded.terms, note = excluded.note",
                (name, json.dumps(terms), note or None, self.clock.now()),
            )
        return Blocked(name, tuple(terms), note, self.clock.now())

    def remove(self, name: str) -> bool:
        with self.db.tx() as conn:
            cursor = conn.execute(
                "DELETE FROM blocked_properties WHERE lower(name) = lower(?)",
                (" ".join(name.split()),),
            )
        return cursor.rowcount > 0

    def all(self) -> list[Blocked]:
        rows = self.db.query("SELECT * FROM blocked_properties ORDER BY name")
        return [
            Blocked(r["name"], tuple(json.loads(r["terms"])), r["note"] or "", r["added_at"])
            for r in rows
        ]

    def match(self, text: str) -> str | None:
        """The blocked property this text names, or None. Whole words only, so that a
        blocked "Alien" does not refuse a story about alienation."""
        haystack = f" {normalise(text)} "
        if not haystack.strip():
            return None
        for blocked in self.all():
            if any(f" {term} " in haystack for term in blocked.terms):
                return blocked.name
        return None
