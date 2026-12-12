"""Alarms that act on their own, then tell the maker.

When the free-play budget is spent, new free stories pause until the rolling window frees
room again; nobody mid-story is cut off. When a seed line crosses a threshold, or a desk
item that must be answered goes past its deadline, the maker is told once.

Each alarm is remembered, so it is raised once and not on every check.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from paracosm.app import Services
from paracosm.config import SEED_LINES

RESUME_BELOW = 0.9  # free play resumes once the line is back under this share of its limit
THRESHOLDS = (0.5, 0.8, 1.0)


class Alarms:
    def __init__(self, services: Services, tell: Callable[[str], object] | None = None) -> None:
        self.svc = services
        self.tell = tell or (lambda text: None)

    def _once(self, key: str) -> bool:
        """True the first time a key is seen."""
        if self.svc.db.kv_get(f"alarm:{key}") is not None:
            return False
        self.svc.db.kv_set(f"alarm:{key}", f"{self.svc.clock.now():.0f}")
        return True

    def _raise(self, name: str, text: str, **props: Any) -> str:
        self.svc.events.log("alarm.raised", alarm=name, **props)
        self.tell(text)
        return name

    def check(self) -> list[str]:
        svc, raised = self.svc, []
        free = svc.ledger.line("free_play")
        share = free.fraction
        paused_by_us = svc.db.kv_get("alarm:free_play_paused") == "1"
        if share is not None and share >= 1.0 and not svc.switches.get("free_play_paused"):
            svc.switches.set("free_play_paused", True, reason="free-play budget spent", by="alarm")
            svc.db.kv_set("alarm:free_play_paused", "1")
            raised.append(self._raise(
                "free_play_paused",
                f"⚠️ The free-play budget is spent (${free.used:.2f} of ${free.limit:.2f}). New "
                "free stories are paused; stories already begun carry on.",
            ))  # fmt: skip
        elif share is not None and share < RESUME_BELOW and paused_by_us:
            # Only an alarm's own pause is lifted. A pause the maker set stays set.
            if svc.switches.get("free_play_paused"):
                svc.switches.set("free_play_paused", False, reason="budget has room", by="alarm")
            svc.db.kv_set("alarm:free_play_paused", "0")
            raised.append(self._raise("free_play_resumed", "✅ Free play has resumed."))

        for name in SEED_LINES:
            line = svc.ledger.line(name)
            if line.fraction is None:
                continue
            for threshold in THRESHOLDS:
                if line.fraction >= threshold and self._once(f"budget:{name}:{threshold}"):
                    raised.append(self._raise(
                        "budget_threshold",
                        f"💰 The {name} line of the seed budget is at {line.fraction:.0%} "
                        f"(${line.used:.2f} of ${line.limit:.2f}).",
                        budget=name, threshold=threshold,
                    ))  # fmt: skip

        for item in svc.desk.overdue():
            if self._once(f"desk:{item.id}"):
                raised.append(self._raise(
                    "desk_overdue",
                    f"⏰ A {item.kind} question is past its deadline: {item.id}. "
                    f"{item.text[:120]}",
                    kind=item.kind,
                ))  # fmt: skip
        return raised
