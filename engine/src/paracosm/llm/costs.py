"""The cost ledger and the named budgets.

Every paid call is written to an append-only ledger against a named line. A line with a
limit stops spending when the limit is reached. The $100 pre-launch seed is eight such
lines; free play is a ninth with a rolling 30-day window.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.config import ONE_TIME_LINES, SEED_LINES
from paracosm.store.db import MainDB

THRESHOLDS = (0.5, 0.8, 1.0)
ROLLING_WINDOW_DAYS = 30
# A standing line that is spent stops new stories. A story already begun may still be
# finished, up to this much over the line: nobody is cut off mid-story.
FINISH_ROOM = 0.25
_DAY = 86_400.0


@dataclass(frozen=True)
class Usage:
    tokens_in: int = 0  # input tokens billed at the full rate
    tokens_out: int = 0
    tokens_cached: int = 0  # input tokens read from a cache
    tokens_cache_write: int = 0
    tokens_reasoning: int = 0  # already counted inside tokens_out by most vendors


@dataclass(frozen=True)
class Price:
    """USD per million tokens."""

    input: float
    output: float
    cached_input: float | None = None
    cache_write: float | None = None


def cost_of(price: Price, usage: Usage) -> float:
    cached = price.input * 0.1 if price.cached_input is None else price.cached_input
    write = price.input * 1.25 if price.cache_write is None else price.cache_write
    total = (
        usage.tokens_in * price.input
        + usage.tokens_out * price.output
        + usage.tokens_cached * cached
        + usage.tokens_cache_write * write
    )
    return total / 1_000_000.0


class BudgetExceeded(Exception):
    def __init__(self, budget: str, spent: float, limit: float) -> None:
        super().__init__(f"budget line '{budget}' is spent: ${spent:.4f} of ${limit:.2f}")
        self.budget = budget
        self.spent = spent
        self.limit = limit


@dataclass(frozen=True)
class BudgetLine:
    name: str
    limit: float | None
    spent: float  # cash
    bundled: float  # drawn from bundled credit, shown apart from cash
    window_days: int | None

    @property
    def used(self) -> float:
        return self.spent + self.bundled

    @property
    def remaining(self) -> float | None:
        return None if self.limit is None else max(0.0, self.limit - self.used)

    @property
    def fraction(self) -> float | None:
        if self.limit is None:
            return None
        return 1.0 if self.limit <= 0 else min(1.0, self.used / self.limit)


class Ledger:
    def __init__(
        self,
        db: MainDB,
        budgets: Mapping[str, float] | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.db = db
        self.budgets = dict(budgets or {})
        self.clock = clock or SystemClock()
        # Lines whose limit is worked out each time it is asked for (free play follows
        # receipts). A line named here ignores any fixed amount of the same name.
        self.limits: dict[str, Callable[[], float | None]] = {}

    # -- reading -------------------------------------------------------------------

    def limit_of(self, budget: str) -> float | None:
        worked_out = self.limits.get(budget)
        return worked_out() if worked_out is not None else self.budgets.get(budget)

    def window_days(self, budget: str) -> int | None:
        """The seed's lines, and what the owner added on top of it, are one-time. Every
        other line counts a rolling 30 days."""
        return None if budget in ONE_TIME_LINES else ROLLING_WINDOW_DAYS

    def _since(self, budget: str) -> float:
        days = self.window_days(budget)
        return 0.0 if days is None else self.clock.now() - days * _DAY

    def spent(self, budget: str, *, bundled: bool | None = None) -> float:
        sql = "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE budget = ? AND ts >= ?"
        params: list[object] = [budget, self._since(budget)]
        if bundled is not None:
            sql += " AND bundled = ?"
            params.append(1 if bundled else 0)
        return float(self.db.scalar(sql, params) or 0.0)

    def line(self, budget: str) -> BudgetLine:
        return BudgetLine(
            name=budget,
            limit=self.limit_of(budget),
            spent=self.spent(budget, bundled=False),
            bundled=self.spent(budget, bundled=True),
            window_days=self.window_days(budget),
        )

    def lines(self) -> list[BudgetLine]:
        names = list(self.budgets)
        seen = set(names)
        for row in self.db.query("SELECT DISTINCT budget FROM usage_ledger ORDER BY budget"):
            if row["budget"] not in seen:
                names.append(row["budget"])
                seen.add(row["budget"])
        return [self.line(name) for name in names]

    def seed_total(self) -> BudgetLine:
        lines = [self.line(name) for name in SEED_LINES]
        limit = sum(line.limit or 0.0 for line in lines)
        return BudgetLine(
            name="seed",
            limit=limit,
            spent=sum(line.spent for line in lines),
            bundled=sum(line.bundled for line in lines),
            window_days=None,
        )

    def spent_by_player(self, player_id: str, since: float, without: Sequence[str] = ()) -> float:
        """What has been booked to one player since a moment, leaving out the kinds of
        cost named."""
        skipped = f" AND kind NOT IN ({', '.join('?' for _ in without)})" if without else ""
        return float(
            self.db.scalar(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger "
                f"WHERE player_id = ? AND ts >= ?{skipped}",
                (player_id, since, *without),
            )
            or 0.0
        )

    # -- spending ------------------------------------------------------------------

    def check(self, budget: str, about_to_spend: float = 0.0, *, finishing: bool = False) -> None:
        """Raise if the line has no room for this spend. Lines without a limit always pass.

        ``finishing`` says the spend carries on a story already begun. On a standing line
        that is allowed a little past the limit; on a one-time line the limit is the limit.
        """
        limit = self.limit_of(budget)
        if limit is None:
            return
        if finishing and self.window_days(budget) is not None:
            limit *= 1.0 + FINISH_ROOM
        used = self.spent(budget)
        if used >= limit or used + max(0.0, about_to_spend) > limit:
            raise BudgetExceeded(budget, used, limit)

    def record(
        self,
        *,
        budget: str,
        kind: str,
        cost_usd: float,
        player_id: str | None = None,
        table_id: str | None = None,
        turn_id: str | None = None,
        role: str | None = None,
        model: str | None = None,
        usage: Usage | None = None,
        units: float = 0.0,
        latency_ms: int | None = None,
        ok: bool = True,
        bundled: bool = False,
        note: str | None = None,
        idem: str | None = None,
    ) -> list[float]:
        """Append a row. Returns the alert thresholds this row crossed (0.5, 0.8, 1.0).

        A row with an ``idem`` key that already exists is ignored, so replaying a turn
        after a crash never charges twice.

        Nothing the game spends is ever negative. The one row that may be is an entry
        made by hand that takes back an earlier one made by hand: the ledger is only ever
        added to, so a slip of the pen is corrected by a second entry and never by
        rewriting the first. No more can be taken back than was entered by hand.
        """
        if cost_usd < 0:
            if kind != "manual":
                raise ValueError("cost cannot be negative")
            by_hand = self.db.scalar(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger "
                "WHERE budget = ? AND kind = 'manual' AND bundled = ?",
                (budget, 1 if bundled else 0),
            )
            if float(by_hand or 0.0) + cost_usd < -1e-9:
                raise ValueError("more is being taken back than was entered by hand on this line")
        u = usage or Usage()
        before = self.line(budget)
        try:
            with self.db.tx() as conn:
                conn.execute(
                    "INSERT INTO usage_ledger (ts, budget, kind, player_id, table_id, turn_id, "
                    "role, model, tokens_in, tokens_out, tokens_cached, tokens_reasoning, units, "
                    "cost_usd, bundled, latency_ms, ok, note, idem) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        self.clock.now(),
                        budget,
                        kind,
                        player_id,
                        table_id,
                        turn_id,
                        role,
                        model,
                        u.tokens_in,
                        u.tokens_out,
                        u.tokens_cached + u.tokens_cache_write,
                        u.tokens_reasoning,
                        units,
                        float(cost_usd),
                        1 if bundled else 0,
                        latency_ms,
                        1 if ok else 0,
                        note,
                        idem,
                    ),
                )
        except sqlite3.IntegrityError:
            if idem is None:
                raise
            return []
        if before.limit is None or before.limit <= 0:
            return []
        was = before.used / before.limit
        now = (before.used + cost_usd) / before.limit
        return [t for t in THRESHOLDS if was < t <= now]
