"""Who gets what.

A player's standing is worked out, each time it is asked for, from three things: the
grants they hold, the price list, and what they have used. Nothing is cached and there is
no "tier" field to fall out of step.

The rules, all of them:

- With no plan a player is a Visitor: a short story at a time, so many new ones a week.
- A plan gives longer stories and a month's allowances. The allowances are the limits.
- When a plan's turns are used up, the player is a Visitor until the plan renews.
- A story already begun is never stopped by any of this. Only the next one waits.
- Above the allowances sits a daily cost backstop that only an error can reach. It is set
  above what every allowance of the plan costs, it does not count scenes, and it never
  pauses the maker's own account.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from paracosm.billing.allowances import Allowances
from paracosm.billing.grants import AS_VISITOR, TEST, Grant, Grants
from paracosm.billing.plans import PERIOD_SECONDS, PLAN_PREFIX, Catalogue, FreeTier, Plan
from paracosm.clock import Clock
from paracosm.config import Config
from paracosm.dates import stamp
from paracosm.events import EventLog
from paracosm.llm.costs import Ledger
from paracosm.store.identities import Identities, Player

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

WEEK_SECONDS = 7 * 86_400.0
DAY_SECONDS = 86_400.0
PLAY_AS_DAYS = 7.0  # how long the maker's test of a plan runs before it ends by itself
PAID_SOURCES = ("stars", "apple", "google")
# What the daily backstop does not count. A scene to step into is allowed or bought one at
# a time and has limits of its own: a credit each, three in a day that come to nothing,
# and the vendor's own count beside the game's every day. One costs about three dollars,
# which was a plan's whole day: a story and a scene in the same day paused the maker's own
# account "until tomorrow" (25 December 2026).
UNCOUNTED = ("walk",)
OWNER_PLATFORM = "telegram"  # where the maker's own account is known by (``[access]``)
PAID_LINE = "paid_play"  # what paying players' stories cost: covered by what they paid
COMP_LINE = "comp_play"  # plans given away: the maker's own gift
LOW_SHARE = 0.1  # a heads-up when this share of a plan's turns is left
DAYPASS = "daypass"


def day_of(moment: float) -> str:
    """A date as a person writes it: 14 January."""
    stamp = datetime.fromtimestamp(moment, tz=UTC)
    return f"{stamp.day} {stamp:%B}"


def day_said(moment: float) -> str:
    """A date in a line said to a player: the same words, with the moment kept beside
    them, so that Telegram can show each reader the day by their own clock (``dates``)."""
    return stamp(moment, "D", day_of(moment))


def in_words(seconds: float) -> str:
    """How long from now, roughly, with no clock or time zone to get wrong."""
    if seconds <= 3600:
        return "within the hour"
    if seconds < 36 * 3600:
        return f"in about {math.ceil(seconds / 3600)} hours"
    return f"in about {math.ceil(seconds / DAY_SECONDS)} days"


@dataclass(frozen=True)
class Refusal:
    """Why a player may not do something just now, as a line from the text catalogue."""

    key: str
    what: str  # which limit: stories, builds, tables, turns, daily_cap, backstop
    values: Mapping[str, Any] = field(default_factory=dict)
    offer: bool = False  # a plan would lift it, so the plans may be shown beside it


class Standing:
    """What one player has, at one moment."""

    def __init__(
        self,
        allowances: Allowances,
        player_id: str | None,
        held: Plan | None,
        grant: Grant | None,
        source: str,
        period_start: float,
        period_end: float | None,
        limits: Mapping[str, int] | None = None,
        extras: Mapping[str, int] | None = None,
    ) -> None:
        self._allowances = allowances
        self.player_id = player_id
        self.held = held  # the plan they hold, whether or not it has turns left
        self.grant = grant
        self.source = source  # where the plan came from; "" for a Visitor
        self.period_start = period_start
        self.period_end = period_end  # when the allowances are counted afresh
        self._limits = dict(limits) if limits is not None else None
        # What this standing has on top of its plan: the pilot's plan may carry scenes.
        self._extras = dict(extras) if extras is not None else {}

    def allowance(self, what: str) -> int:
        if self.held is None:
            return 0
        if self._limits is not None:
            return self._limits.get(what, 0)  # a pass allows what it lists, and no more
        return max(self.held.allowance(what), self._extras.get(what, 0))

    def used(self, what: str) -> int:
        if self.player_id is None:
            return 0
        return self._allowances.used(self.player_id, what, self.period_start)

    def left(self, what: str) -> int:
        return max(0, self.allowance(what) - self.used(what))

    @property
    def plan(self) -> Plan | None:
        """The plan in force: the one held, while it still has turns."""
        if self.held is None or self.left("turns") <= 0:
            return None
        return self.held

    @property
    def paid(self) -> bool:
        return self.plan is not None and self.source in PAID_SOURCES


class Entitlements:
    def __init__(
        self,
        catalogue: Catalogue,
        grants: Grants,
        allowances: Allowances,
        ledger: Ledger,
        config: Config,
        clock: Clock,
        events: EventLog | None,
        identities: Identities,
    ) -> None:
        self.identities = identities
        self.catalogue = catalogue
        self.grants = grants
        self.allowances = allowances
        self.ledger = ledger
        self.config = config
        self.clock = clock
        self.events = events

    # -- standing ------------------------------------------------------------------------------

    @property
    def free(self) -> FreeTier:
        return self.catalogue.free

    def is_maker(self, player: Player) -> bool:
        """Whether this is the maker's own account. The daily backstop is there to catch
        an error in a stranger's account, and it says "while the maker looks": to the
        maker it said that of themselves, and locked them out of their own testing for a
        day. Their play is held by the budget line it is booked to, as it always was."""
        owner = str(self.config.owner_telegram_id)  # with none set, nobody is known by it
        found = self.identities.find_player(OWNER_PLATFORM, owner)
        return found is not None and found.id == player.id

    def day_cost(self, player: Player, plan: Plan | None) -> tuple[float, float]:
        """What the daily backstop counts for a player over the last day, and the amount
        at which it pauses them: their plan's, or a Visitor's."""
        cap = plan.backstop_usd_per_day if plan else self.free.daily_cost_cap_usd
        since = self.clock.now() - DAY_SECONDS
        return self.ledger.spent_by_player(player.id, since, without=UNCOUNTED), cap

    def playing_as(self, player_id: str, at: float | None = None) -> Grant | None:
        """The test the maker has set for this player, if one is running."""
        active = self.grants.active(player_id, at)
        return next((grant for grant in reversed(active) if grant.source == TEST), None)

    def play_as(self, player_id: str, plan_id: str, days: float = PLAY_AS_DAYS) -> Grant | None:
        """Have a player stand as one plan exactly, from now, for a few days: ``visitor``
        for no plan at all, and an empty name to stop. Whatever was set before is ended.

        It is the maker's way of seeing each plan as its holder does. While the doors are
        closed everyone plays on the pilot's plan, and a plan given by hand only ever
        raises someone: neither shows what a Visitor meets, or a Resident. It ends by
        itself, so that it cannot be forgotten and leave an account smaller than it was.
        """
        kind = AS_VISITOR if plan_id == "visitor" else ""
        if plan_id and not kind:
            # Looked up before anything is ended: a mistyped name changes nothing.
            plan = self.catalogue.plan(plan_id)
            if plan is None:
                raise ValueError(f"no such plan: {plan_id}")
            kind = plan.id
        for old in self.grants.active(player_id):
            if old.source == TEST:
                self.grants.revoke(old.id)
        if not kind:
            return None
        now = self.clock.now()
        return self.grants.give(player_id, kind, TEST, starts_at=now,
                                expires_at=now + days * DAY_SECONDS)  # fmt: skip

    def pilot_plan(self) -> Plan | None:
        """While the doors are closed, everyone let in plays with the pilot's plan."""
        if self.config.access_mode != "allowlist":
            return None
        name = self.config.section("access").get("pilot_plan", "worldbuilder")
        return self.catalogue.plan(str(name)) if name else None

    def pilot_extras(self) -> dict[str, int]:
        """What the pilot's plan gives on top of the plan it is named after: scenes to step
        into, so many a month, when the maker has set a number (``access.pilot_walks``).

        Scenes belong to the top plan, which is not on sale during a pilot, and one bought
        on its own needs payments, which are off. Without this nobody in a pilot could be
        offered a scene at all, the maker included.
        """
        if self.config.access_mode != "allowlist" or self.config.pilot_walks <= 0:
            return {}
        return {"walks": self.config.pilot_walks}

    def _period(self, start: float, now: float) -> tuple[float, float]:
        """The 30 days that ``now`` falls in, counted from ``start``."""
        blocks = max(0, math.floor((now - start) / PERIOD_SECONDS))
        begin = start + blocks * PERIOD_SECONDS
        return begin, begin + PERIOD_SECONDS

    def standing(self, player: Player | None, at: float | None = None) -> Standing:
        now = self.clock.now() if at is None else at
        if player is None:
            return Standing(self.allowances, None, None, None, "", now - WEEK_SECONDS, None)
        testing = self.playing_as(player.id, now)
        if testing is not None:
            # The maker is playing as one plan exactly, to see it as its holder does: that
            # plan and nothing on top of it, whatever else they hold, with everything
            # counted from the moment they began. As a Visitor, no plan at all.
            trial = self.catalogue.plan(testing.kind)
            return Standing(self.allowances, player.id, trial, testing, TEST if trial else "",
                            testing.starts_at, testing.expires_at if trial else None)  # fmt: skip
        best: tuple[int, float, Grant, Plan, Mapping[str, int] | None] | None = None
        for grant in self.grants.active(player.id, now):
            plan: Plan | None = None
            limits: Mapping[str, int] | None = None
            if grant.kind.startswith(PLAN_PREFIX):
                plan = self.catalogue.plan(grant.kind)
            elif grant.kind == DAYPASS:
                # A day of a plan, inside the pass's own smaller allowances.
                product = self.catalogue.product(DAYPASS)
                details = product.details if product else {}
                plan = self.catalogue.plan(str(details.get("plan", "")))
                limits = {k: int(v) for k, v in details.items() if isinstance(v, int)}
            if plan is None:
                continue
            rank = (plan.rank, grant.expires_at or math.inf, grant, plan, limits)
            if best is None or rank[:2] > best[:2]:
                best = rank
        pilot = self.pilot_plan()
        if best is not None and pilot is not None and pilot.rank > best[3].rank:
            # While the doors are closed, a pilot who buys a smaller plan than the pilot's
            # own keeps playing as a pilot: paying must never make the game smaller.
            best = None
        if best is not None:
            _, _, grant, plan, limits = best
            if grant.kind == DAYPASS:
                start, end = grant.starts_at, grant.expires_at
            elif "period_start" in grant.meta:
                # A plan that renews: its month begins when it was last paid for, and a
                # late renewal does not hand out a fresh month in the meantime.
                start = float(grant.meta["period_start"])
                end = float(grant.meta.get("period_end") or start + PERIOD_SECONDS)
            else:
                start, end = self._period(grant.starts_at, now)
            # While the doors are closed, nobody let in has less than the pilot's plan
            # gives: a plan given or bought must never make the game smaller.
            extras = self.pilot_extras() if limits is None else None
            return Standing(self.allowances, player.id, plan, grant, grant.source, start, end,
                            limits, extras)  # fmt: skip
        if pilot is not None:
            start, end = self._period(player.created_at, now)
            return Standing(self.allowances, player.id, pilot, None, "pilot", start, end,
                            extras=self.pilot_extras())  # fmt: skip
        return Standing(self.allowances, player.id, None, None, "", now - WEEK_SECONDS, None)

    # -- the questions the game asks ---------------------------------------------------------------

    def is_paying(self, player: Player | None) -> bool:
        return self.standing(player).plan is not None

    def story_form(self, player: Player | None) -> str:
        plan = self.standing(player).plan
        return plan.form if plan is not None else self.free.form

    def forms(self, player: Player | None) -> tuple[str, ...]:
        """The lengths of story this player may choose between when they build a world."""
        plan = self.standing(player).plan
        if plan is None:
            return (self.free.form,)
        return plan.forms or (plan.form,)

    def saves(self, player: Player | None) -> int:
        """How many unfinished stories this player may move between."""
        plan = self.standing(player).plan
        return plan.saves if plan is not None else self.free.saves

    def may_continue(self, player: Player | None) -> bool:
        plan = self.standing(player).plan
        return plan is not None and plan.form != "short"

    def tier_for(self, player: Player | None, role: str, beat: str) -> str:
        standing = self.standing(player)
        plan = standing.plan
        if plan is None:
            return "default"
        if role == "planner":
            # A pass with no worlds of its own builds as a Visitor does.
            return plan.planner if standing.allowance("builds") > 0 else "default"
        if role == "narrator":
            if beat == "ending" and standing.left("top_beats") > 0:
                return "top"
            if standing.left("premium_turns") > 0:
                return "premium"
        return "default"

    def table_size(self, host: Player | None) -> int:
        standing = self.standing(host)
        if standing.plan is None:
            return self.free.table_size
        return standing.allowance("table_size") or standing.plan.table_size

    def line_for(self, player: Player | None, free_line: str) -> str:
        """Which budget line a player's play is booked to."""
        standing = self.standing(player)
        if standing.plan is None or standing.source in ("pilot", TEST):
            # A plan the maker is only trying is their own play, under the same limit.
            return free_line
        return PAID_LINE if standing.source in PAID_SOURCES else COMP_LINE

    def _weekly(self, player: Player, what: str, limit: int, key: str) -> Refusal | None:
        now = self.clock.now()
        since = now - WEEK_SECONDS
        testing = self.playing_as(player.id, now)
        if testing is not None:
            # A test counts from when it began: what the maker did before it, on another
            # plan, is not held against the Visitor they are now.
            since = max(since, testing.starts_at)
        if self.allowances.used(player.id, what, since) < limit:
            return None
        oldest = self.allowances.oldest(player.id, what, since) or now
        return Refusal(
            key, what, {"n": limit, "when": in_words(oldest + WEEK_SECONDS - now)}, offer=True
        )

    def may(self, player: Player | None, what: str) -> Refusal | None:
        """May this player begin a story, build a world, host a table or take a turn?"""
        if player is None:
            return None
        standing = self.standing(player)
        plan = standing.plan
        if what == "turn":
            spent, cap = self.day_cost(player, plan)
            if cap <= 0 or spent < cap or self.is_maker(player):
                return None
            if plan is not None:
                return Refusal("allowance.backstop", "backstop", {"spent": round(spent, 4)})
            return Refusal("allowance.daily_cap", "daily_cap", {"spent": round(spent, 4)})
        free = self.free
        if plan is not None:
            if what != "build":
                return None
            if standing.allowance("builds") <= 0:
                # A day pass lists no worlds of its own: the Visitor's weekly one stands.
                return self._weekly(player, "builds", free.builds_per_week, "allowance.builds")
            if standing.left("builds") <= 0:
                when = day_said(standing.period_end) if standing.period_end else ""
                return Refusal(
                    "allowance.builds_spent", "builds",
                    {"n": standing.allowance("builds"), "date": when},
                )  # fmt: skip
            return None
        if what == "host":
            return self._weekly(player, "tables", free.host_tables_per_week, "allowance.tables")
        if what == "build":
            refused = self._weekly(player, "builds", free.builds_per_week, "allowance.builds")
            if refused is not None:
                return refused
        if what in ("story", "build"):
            return self._weekly(player, "stories", free.new_stories_per_week, "allowance.stories")
        return None

    def uses(
        self, player: Player | None, what: str, tier: str = "default"
    ) -> list[tuple[str, int]]:
        """What one thing a player did counts against."""
        if what == "turn":
            counted = [("turns", 1)]
            if tier == "premium":
                counted.append(("premium_turns", 1))
            elif tier == "top":
                counted.append(("top_beats", 1))
            return counted
        if what == "build":
            return [("builds", 1), ("stories", 1)]
        if what == "host":
            return [("tables", 1)]
        if what == "host_build":
            return [("tables", 1), ("builds", 1)]
        return [("stories", 1)]

    def record(self, player_id: str, what: str, n: int, idem: str) -> None:
        self.allowances.use(player_id, what, n, idem=idem)

    def heads_up(
        self, player: Player | None, tier: str = "default"
    ) -> tuple[str, dict[str, Any]] | None:
        """A line to add under the scene that uses up, or nearly uses up, a plan's turns.

        Asked before the turn is counted, so "one left" means this turn takes it.
        """
        if player is None:
            return None
        standing = self.standing(player)
        if standing.plan is None:
            return None
        date = day_said(standing.period_end) if standing.period_end else ""
        left, allowed = standing.left("turns"), standing.allowance("turns")
        if left == 1:
            self._reached(player, "turns", standing)
            return "allowance.turns_spent", {"n": allowed, "date": date}
        if tier == "premium" and standing.left("premium_turns") == 1:
            self._reached(player, "premium_turns", standing)
            return "allowance.premium_spent", {"n": standing.allowance("premium_turns"),
                                               "date": date}  # fmt: skip
        low = max(1, int(allowed * LOW_SHARE))
        if left - 1 == low and allowed >= 10:
            return "allowance.turns_low", {"left": low, "date": date}
        return None

    def _reached(self, player: Player, what: str, standing: Standing) -> None:
        if self.events is not None:
            self.events.log(
                "allowance.reached", player_id=player.id, what=what,
                plan=standing.held.key if standing.held else "",
                idem=f"reached:{player.id}:{what}:{standing.period_start:.0f}",
            )  # fmt: skip

    # -- wiring --------------------------------------------------------------------------------

    def install(self, engine: Engine) -> None:
        """Put these rules in charge of an engine's plan questions."""
        engine.is_paying = self.is_paying
        engine.story_form = self.story_form
        engine.may_continue = self.may_continue
        engine.tier_for = self.tier_for
        engine.party.table_size = self.table_size
        engine.line_for = lambda player: self.line_for(player, engine.spend_line)
        engine.may = self.may
        engine.uses = self.uses
        engine.record_use = self.record
        engine.heads_up = self.heads_up
        engine.forms_for = self.forms
        engine.shelf.keep = self.saves
        engine.shelf.may_branch = self.is_paying
