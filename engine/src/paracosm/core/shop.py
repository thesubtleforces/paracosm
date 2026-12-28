"""The shop: what a player sees about plans, and how a purchase is begun.

Everything here is words and buttons from the text catalogue and numbers from the price
list. It takes no money: it opens an order, asks the platform for a place to pay, and
shows the button. What happens when the payment arrives is in ``billing/sales.py``.

Two switches decide what is shown, and both ship off. With payments off, the price list
is not shown at all. With offers off, plans are shown only to a player who asks.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from paracosm.billing.entitlements import Refusal, Standing, day_said
from paracosm.billing.plans import ALLOWANCES, Plan
from paracosm.billing.sales import IN_THE_WAY, STORES, NotForSale, Order
from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.outcome import TurnOutcome
from paracosm.store.identities import Player
from paracosm.store.tables import TurnRow

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

COMMANDS = ("plans", "plan", "subscribe", "upgrade")


class CheckoutFailed(Exception):
    """The platform could not open a place to pay just now."""


class Seller(Protocol):
    """A platform's way of taking a payment."""

    def checkout(self, order: Order, title: str, description: str) -> str:
        """Return a link where the buyer pays for this order."""
        ...


class Shop:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc
        self.sellers: dict[str, Seller] = {}
        # Platforms where a store takes the money (the iPhone app): each says for itself
        # whether anything is on sale there now. The game opens no checkout of its own.
        self.stores: dict[str, Callable[[], bool]] = {}

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    # -- what may be shown ---------------------------------------------------------------------

    def open(self, platform: str, player: Player | None = None) -> bool:
        """Whether anything can be bought here, now, by this player."""
        sales = self.svc.sales
        if platform in self.stores:
            return bool(self.stores[platform]())
        if platform not in self.sellers or not sales.open_for_business():
            return False
        return not sales.testing or (player is not None and sales.may_buy(player.id))

    def offering(self, player: Player | None, platform: str) -> bool:
        """Whether plans may be put in front of this player unasked."""
        if player is None or player.status != "active" or not self.open(platform, player):
            return False
        if not self.svc.switches.get("offers_enabled"):
            return False
        return not self.e.guard.quiet(player.id)  # never beside a hard moment

    def can_continue(self, player: Player | None, platform: str) -> bool:
        """Whether "continue this story" leads anywhere for this player."""
        return self.e.may_continue(player) or self.offering(player, platform)

    # -- a limit was reached -------------------------------------------------------------------

    def refuse(self, action: Action, refusal: Refusal) -> TurnOutcome:
        """Say why not, in plain words, and show the plans beside it when one would help
        and offers are on."""
        player = self.svc.identities.get_player(action.player_id)
        self.svc.events.log(
            "allowance.reached", player_id=action.player_id, table_id=action.table_id,
            what=refusal.what,
        )  # fmt: skip
        text = self._t(refusal.key, **refusal.values)
        choices: tuple[Choice, ...] = ()
        table = self.e.table_of(action)
        private = table is None or table.kind != "group"
        if refusal.offer and private and self.offering(player, action.platform):
            text += "\n\n" + self._t("plans.lifts_it")
            choices = (Choice(key="plans", label=self._t("plans.see"), emoji="⭐"),)
            self.svc.events.log(
                "offer.shown", player_id=action.player_id, table_id=action.table_id,
                where="allowance", what=refusal.what,
            )  # fmt: skip
        return TurnOutcome(Reply(kind="notice", text=text, choices=choices, extra={"aside": True}))

    # -- commands and buttons ------------------------------------------------------------------

    def command(self, action: Action, name: str) -> TurnOutcome | None:
        if name not in COMMANDS:
            return None
        return self.card(action, where="asked")

    def menu(self, turn: TurnRow, action: Action, key: str) -> TurnOutcome | None:
        if key == "plans":
            self.svc.events.log(
                "offer.tapped", player_id=action.player_id, table_id=action.table_id, what="plans"
            )
            return self.card(action, where="asked")
        if key.startswith("buy:"):
            return self._buy(turn, action, key.split(":", 1)[1])
        if key.startswith("change:"):
            return self._change(action, key.split(":", 1)[1])
        if key == "stop":
            return self._ask_stop(action)
        if key == "stop:yes":
            return self._stop(action)
        return None

    def _private(self, action: Action) -> bool:
        table = self.e.table_of(action)
        return table is None or table.kind != "group"

    # -- the card ------------------------------------------------------------------------------

    def _standing_lines(self, player: Player, standing: Standing) -> list[str]:
        free = self.svc.catalogue.free
        held = standing.held
        # The maker, standing as a plan to test it, is told so and when it ends.
        test = self.svc.entitlements.playing_as(player.id)
        ends = test.expires_at if test is not None else None
        testing = (
            [self._t("playas.testing", name=held.name if held else free.name, date=day_said(ends))]
            if ends is not None
            else []
        )
        if held is None:
            return [
                self._t(
                    "plans.visitor",
                    stories=free.new_stories_per_week,
                    builds=free.builds_per_week,
                    tables=free.host_tables_per_week,
                ),
                *testing,
            ]  # fmt: skip
        date = day_said(standing.period_end) if standing.period_end else ""
        lines = [self._t("plans.yours", name=held.name)]
        used = self._t(
            "plans.used", used=standing.used("turns"), turns=standing.allowance("turns"),
            builds=standing.left("builds"), date=date,
        )  # fmt: skip
        if standing.allowance("premium_turns"):
            used += " " + self._t("plans.used_premium", left=standing.left("premium_turns"))
        if standing.allowance("walks"):
            used += " " + self._t("plans.used_walks", left=standing.left("walks"))
        lines.append(used)
        if standing.plan is None:
            lines.append(self._t("plans.turns_spent", date=date))
        sub = self.svc.sales.current(player.id)
        if testing:
            # In place of where the plan came from: this one came from nowhere but them.
            lines.extend(testing)
        elif sub is not None and sub.platform in STORES:
            # Bought in the app: the store renews it, and is where it is changed or stopped.
            key = "plans.renews_store" if sub.status == "active" else "plans.runs_to"
            lines.append(self._t(key, date=day_said(sub.expires_at)))
            lines.append(self._t("plans.manage_store"))
        elif sub is not None:
            key = "plans.renews" if sub.status == "active" else "plans.runs_to"
            lines.append(self._t(key, date=day_said(sub.expires_at), stars=sub.stars))
        elif standing.source == "pilot":
            lines.append(self._t("plans.pilot"))
        elif standing.grant is not None and standing.grant.expires_at is not None:
            lines.append(self._t("plans.given", date=day_said(standing.grant.expires_at)))
        founder = self.svc.sales.founder(player.id)
        if founder is not None:
            lines.append(self._t("plans.founder", number=founder.number))
        return lines

    def blurb(self, plan: Plan) -> str:
        values: dict[str, Any] = {name: plan.allowance(name) for name in ALLOWANCES}
        values.update(table_size=plan.table_size, name=plan.name)
        key = f"plans.blurb.{plan.key}"
        return self._t(key, **values) if self.svc.strings.has(key) else plan.name

    def card(self, action: Action, *, where: str, lead: str = "") -> TurnOutcome:
        """Where the player stands, and what there is to buy."""
        svc = self.svc
        player = svc.identities.get_player(action.player_id)
        if player is None:
            return self._notice("plans.closed")
        if not self._private(action):
            return self._notice("plans.private_only")
        standing = svc.entitlements.standing(player)
        lines = [lead, ""] if lead else []
        lines.extend(self._standing_lines(player, standing))
        choices: list[Choice] = []
        if action.platform in self.stores:
            # In the app the plans are a screen of their own, with the store's own prices
            # and buttons. Here is where the player stands, and the way to that screen.
            if self.open(action.platform, player):
                lines.extend(["", self._t("plans.in_app")])
            else:
                lines.extend(["", self._t("plans.closed")])
            return TurnOutcome(Reply(kind="card", text="\n".join(lines),
                                     extra={"aside": True, "open": "plans"}))  # fmt: skip
        held = svc.sales.current(player.id, IN_THE_WAY)
        if held is not None and held.platform != action.platform:
            # A plan bought somewhere else is changed there. Offering another here would
            # leave them paying for two.
            return TurnOutcome(Reply(kind="card", text="\n".join(lines), extra={"aside": True}))
        if not self.open(action.platform, player):
            key = "plans.paused" if svc.switches.get("payments_enabled") else "plans.closed"
            lines.extend(["", self._t(key)])
            return TurnOutcome(Reply(kind="card", text="\n".join(lines), extra={"aside": True}))
        if svc.sales.testing:
            lines.extend(["", self._t("plans.test")])
        current = svc.sales.current(player.id, IN_THE_WAY)
        mine = svc.catalogue.plan(current.product) if current else None
        rank = mine.rank if mine else 0
        for plan in svc.catalogue.on_sale():
            price = svc.sales.price_for(player.id, plan.id) or plan.stars
            lines.extend(
                ["", self._t("plans.line", name=plan.name, stars=price, usd=f"{plan.usd:.2f}"),
                 self.blurb(plan)]
            )  # fmt: skip
            if current is None or plan.rank > rank:
                label = self._t("plans.buy", name=plan.name, stars=price)
                choices.append(Choice(key=f"buy:{plan.id}", label=label, emoji="⭐"))
            elif plan.rank < rank and current is not None and current.status == "active":
                label = self._t("plans.change", name=plan.name)
                choices.append(Choice(key=f"buy:{plan.id}", label=label, emoji="↘️"))
        if current is not None and current.status == "active":
            choices.append(Choice(key="stop", label=self._t("plans.stop"), emoji="⏹"))
        lines.extend(["", self._t("plans.small_print")])
        svc.events.log(
            "offer.shown", player_id=action.player_id, table_id=action.table_id, where=where
        )
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=tuple(choices),
                  extra={"aside": True})
        )  # fmt: skip

    def offer(self, action: Action, *, where: str, lead: str) -> TurnOutcome:
        """The plans, shown at a moment the player wanted something a plan gives."""
        return self.card(action, where=where, lead=lead)

    # -- buying --------------------------------------------------------------------------------

    def _buy(self, turn: TurnRow, action: Action, product: str) -> TurnOutcome:
        svc, sales = self.svc, self.svc.sales
        player = svc.identities.get_player(action.player_id)
        if player is None or not self._private(action):
            return self._notice("plans.private_only")
        if action.platform in self.stores:
            return self._notice("plans.in_app")  # bought on the app's own Plans screen
        if not self.open(action.platform, player):
            return self._notice("billing.closed")
        if player.status != "active":
            return self._notice("billing.account_paused")
        name = svc.catalogue.name(product)
        plan = svc.catalogue.plan(product) if svc.catalogue.is_plan(product) else None
        current = sales.current(player.id, IN_THE_WAY)
        note = ""
        if plan is not None and current is not None:
            mine = svc.catalogue.plan(current.product)
            mine_rank, mine_name = (mine.rank, mine.name) if mine else (0, current.product)
            date = day_said(current.expires_at)
            if plan.rank == mine_rank:
                return self._notice("billing.already_have", name=mine_name, date=date)
            if plan.rank < mine_rank:
                if current.status != "active":
                    return self._notice("billing.have_bigger", name=mine_name, date=date)
                choices = (
                    Choice(key=f"change:{plan.id}", emoji="↘️",
                           label=self._t("plans.change_yes", name=plan.name)),
                    Choice(key="plans", label=self._t("plans.back"), emoji="↩️"),
                )  # fmt: skip
                text = self._t("plans.change_ask", name=plan.name, current=mine_name, date=date)
                return TurnOutcome(
                    Reply(kind="card", text=text, choices=choices, extra={"aside": True})
                )
            note = self._t("plans.upgrade_note", name=plan.name, current=mine_name)
        try:
            # The order is named after this turn, so a turn run again opens no second one.
            order = sales.open_order(
                player.id, product, action.platform, order_id="or_" + turn.id.split("_", 1)[1]
            )
        except NotForSale:
            return self._notice("billing.not_for_sale", name=name)
        link = order.link
        if not link:
            description = self.blurb(plan) if plan else self._t(f"plans.about.{product}")
            try:
                link = self.sellers[action.platform].checkout(order, name, description)
            except CheckoutFailed:
                return self._notice("billing.checkout_failed")
            sales.set_link(order.id, link)
        key = "plans.pay_plan" if plan is not None else "plans.pay_once"
        lines = [self._t(key, name=name, stars=order.stars)]
        if plan is not None:
            lines.append(self.blurb(plan))
        if note:
            lines.extend(["", note])
        lines.extend(["", self._t("plans.small_print")])
        svc.events.log(
            "offer.tapped", player_id=action.player_id, table_id=action.table_id, what=product
        )
        pay = Choice(key="pay", label=self._t("plans.pay", stars=order.stars), emoji="⭐", url=link)
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=(pay,), extra={"aside": True})
        )

    def _change(self, action: Action, product: str) -> TurnOutcome:
        """Move to a smaller plan when the one they have runs out."""
        sales = self.svc.sales
        current = sales.current(action.player_id, IN_THE_WAY)
        plan = self.svc.catalogue.plan(product)
        if current is None or plan is None or not self._private(action):
            return self.card(action, where="asked")
        sales.ask_stop(current.id, change_to=plan.id)
        return self._notice(
            "plans.change_done", name=plan.name, date=day_said(current.expires_at),
            current=self.svc.catalogue.name(current.product),
        )  # fmt: skip

    def _ask_stop(self, action: Action) -> TurnOutcome:
        current = self.svc.sales.current(action.player_id, IN_THE_WAY)
        if current is None or current.status != "active" or not self._private(action):
            return self.card(action, where="asked")
        choices = (
            Choice(key="stop:yes", label=self._t("plans.stop_yes"), emoji="⏹"),
            Choice(key="plans", label=self._t("plans.back"), emoji="↩️"),
        )
        text = self._t(
            "plans.stop_ask", name=self.svc.catalogue.name(current.product),
            date=day_said(current.expires_at),
        )  # fmt: skip
        return TurnOutcome(Reply(kind="card", text=text, choices=choices, extra={"aside": True}))

    def _stop(self, action: Action) -> TurnOutcome:
        sales = self.svc.sales
        current = sales.current(action.player_id, IN_THE_WAY)
        if current is None or not self._private(action):
            return self.card(action, where="asked")
        sales.ask_stop(current.id)
        return self._notice(
            "plans.stop_done", name=self.svc.catalogue.name(current.product),
            date=day_said(current.expires_at),
        )  # fmt: skip
