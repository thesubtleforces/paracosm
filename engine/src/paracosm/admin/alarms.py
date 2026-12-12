"""Alarms that act on their own, then tell the maker.

When the free-play budget is spent, new free stories pause until the rolling window frees
room again; nobody mid-story is cut off. When a seed line crosses a threshold, or a desk
item that must be answered goes past its deadline, the maker is told once.

Each alarm is remembered, so it is raised once and not on every check.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from paracosm.admin.health import check_health
from paracosm.app import Services
from paracosm.billing.sales import outage_days
from paracosm.config import SEED_LINES

RESUME_BELOW = 0.9  # free play resumes once the line is back under this share of its limit
UNWELL_CHECKS_BEFORE_STOPPING = 2  # this many bad checks in a row stop sales
SALES_KEY = "alarm:sales_stopped"  # when an alarm stopped sales, or "0"
UNWELL_KEY = "alarm:unwell_checks"
NIGHTLY_KEY = "nightly:last"  # where the nightly check of the model in use leaves its verdict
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

    def _nightly(self) -> dict[str, Any] | None:
        """The last nightly check, if it failed. It runs in a process of its own and
        leaves its verdict in the database; this is how the maker hears of a failure."""
        raw = self.svc.db.kv_get(NIGHTLY_KEY)
        try:
            verdict = json.loads(raw) if raw else None
        except ValueError:
            return None
        if not isinstance(verdict, dict) or verdict.get("ok") is not False:
            return None
        return verdict

    def _sales(self) -> list[str]:
        """Nothing is sold while the game cannot be played. When it can again, sales
        resume, and plans get back the days of a long outage."""
        svc = self.svc
        raised: list[str] = []
        if not svc.switches.get("payments_enabled"):
            return raised
        report = check_health(svc)
        stopped_at = svc.db.kv_get(SALES_KEY) or "0"
        if not report["ok"]:
            unwell = int(svc.db.kv_get(UNWELL_KEY) or 0) + 1
            svc.db.kv_set(UNWELL_KEY, str(unwell))
            if unwell >= UNWELL_CHECKS_BEFORE_STOPPING and not svc.switches.get("sales_stopped"):
                svc.switches.set("sales_stopped", True, reason="the game is unwell", by="alarm")
                svc.db.kv_set(SALES_KEY, f"{svc.clock.now():.0f}")
                raised.append(self._raise(
                    "sales_stopped",
                    "⚠️ Sales are stopped until the game is well again: "
                    + "; ".join(report["problems"])[:300],
                ))  # fmt: skip
            return raised
        svc.db.kv_set(UNWELL_KEY, "0")
        if stopped_at != "0":
            # Only an alarm's own stop is lifted. One the maker set stays set.
            if svc.switches.get("sales_stopped"):
                svc.switches.set("sales_stopped", False, reason="the game is well", by="alarm")
            svc.db.kv_set(SALES_KEY, "0")
            hours = float(svc.config.section("billing").get("outage_hours", 4))
            days = outage_days(svc.clock.now() - float(stopped_at), hours)
            plans = svc.sales.outage_credit(days, key=f"stopped:{stopped_at}") if days else 0
            credit = f" Every plan was given {days} more day(s): {plans} plans." if plans else ""
            raised.append(self._raise("sales_resumed", "✅ Sales have resumed." + credit))
        return raised

    def check(self) -> list[str]:
        svc, raised = self.svc, self._sales()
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

        # Media has a ceiling for the day, held where it is made. The maker hears of it once.
        from paracosm.media.config import load_media

        ceiling = load_media().daily_usd
        spent = float(
            svc.db.scalar(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger "
                "WHERE kind IN ('image', 'video', 'voice') AND ts >= ?",
                (svc.clock.now() - 86_400.0,),
            )
            or 0.0
        )
        day = int(svc.clock.now() // 86_400)
        if spent >= ceiling * 0.98 and self._once(f"media:{day}"):
            raised.append(self._raise(
                "media_ceiling",
                f"🖼 Pictures, clips and voice have reached today's ceiling (${spent:.2f} of "
                f"${ceiling:.2f}). The game carries on in words until tomorrow. The ceiling "
                "is daily_usd in config/media.toml.",
            ))  # fmt: skip

        nightly = self._nightly()
        if nightly is not None and self._once(f"nightly:{nightly['at']}"):
            what = "; ".join(str(f) for f in nightly.get("failures") or []) or "see its report"
            raised.append(self._raise(
                "nightly_failed",
                "🧪 The nightly check of the model in use failed: " + what[:300],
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
