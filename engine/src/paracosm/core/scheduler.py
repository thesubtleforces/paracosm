"""Small chores on a timer: seat people from the waitlist, check the alarms, sweep old rows.

Each chore runs on its own interval. A chore that fails is logged and tried again next
time; it never stops the others, and it never stops the game.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.events import EventLog


@dataclass
class Chore:
    name: str
    every: float
    run: Callable[[], object]
    due: float = 0.0
    failures: int = 0


class Scheduler:
    def __init__(self, clock: Clock | None = None, events: EventLog | None = None) -> None:
        self.clock = clock or SystemClock()
        self.events = events
        self.chores: list[Chore] = []

    def every(self, seconds: float, name: str, run: Callable[[], object]) -> None:
        self.chores.append(Chore(name, max(1.0, seconds), run, due=self.clock.now()))

    def tick(self) -> list[str]:
        """Run whatever is due. Returns the names of the chores that ran cleanly."""
        ran = []
        now = self.clock.now()
        for chore in self.chores:
            if chore.due > now:
                continue
            chore.due = now + chore.every
            try:
                chore.run()
            except Exception as exc:  # a chore must never take the scheduler down
                chore.failures += 1
                if self.events is not None:
                    self.events.log(
                        "alarm.raised", alarm="chore_failed", chore=chore.name,
                        error=f"{type(exc).__name__}: {exc}"[:200],
                    )  # fmt: skip
                continue
            chore.failures = 0
            ran.append(chore.name)
        return ran

    def run(self, stop: threading.Event, pause: float = 5.0) -> None:
        while not stop.is_set():
            self.tick()
            stop.wait(pause)
