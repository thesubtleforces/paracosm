"""The payment test: what Telegram really does with Stars, seen with the maker's own.

Everything this engine knows about Stars was read from Telegram's documentation and tried
against a stand-in written from the same reading. This module is how that reading is
checked against the real thing, on a real bot, for a few Stars that mostly come back.

It has two parts.

``PaymentRecorder`` writes down the *shape* of every update and every call that has to do
with money: the names of the fields and the kinds of value in them. Amounts, states and
Telegram's own error words are kept, because they are the point. Everything that names a
person, a chat or a charge is replaced: a charge becomes "<charge A>", so that two records
about the same charge can still be told from two about different ones.

``PaymentTest`` walks the maker through five steps in their own chat with the bot: buy a
plan, try to pay the same checkout twice, have it refunded (and refunded again), buy a plan
that the bot stops and the maker then stops, and buy a one-off. Each step ends with what
was seen, in a sentence. `paracosm report` prints the findings and the shapes.

The test runs only while the ``payment_test`` switch is on, which also puts every price at
1 Star and lets nobody but the maker buy. It never runs in production.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from paracosm.app import Services
from paracosm.billing.sales import NotForSale, parse_payload
from paracosm.core.shop import CheckoutFailed
from paracosm.telegram.client import (
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    button,
    inline_keyboard,
    url_button,
)

PLATFORM = "telegram"
FOLDER = "paytest"
MAX_RECORDS = 400
STATE_KEY = "paytest:state"
FINDINGS_KEY = "paytest:findings"
COUNT_KEY = "paytest:records"
ALIAS_KEY = "paytest:aliases"
TAP_PREFIX = "pt:"
MARK = "🧪 "

# Updates that are about money, by the name Telegram gives them.
MONEY_UPDATES = ("pre_checkout_query", "subscription", "purchased_paid_media", "shipping_query")
MONEY_MESSAGES = ("successful_payment", "refunded_payment")
# Updates the game already understands and that have nothing to do with money.
ORDINARY_UPDATES = (
    "message", "edited_message", "callback_query", "my_chat_member", "chat_member",
    "channel_post", "edited_channel_post", "inline_query", "chosen_inline_result", "poll",
    "poll_answer", "chat_join_request", "message_reaction", "message_reaction_count",
    "chat_boost", "removed_chat_boost", "business_connection", "business_message",
    "edited_business_message", "deleted_business_messages",
)  # fmt: skip

# What may be kept as it is: none of it says who anyone is.
KEPT_WORDS = ("currency", "state", "type", "transaction_type", "status", "method")
KEPT_NUMBERS = ("total_amount", "amount", "nanostar_amount", "error_code", "limit", "offset")
DATES = ("date", "subscription_expiration_date", "expiration_date", "until_date")
CHARGES = ("telegram_payment_charge_id", "provider_payment_charge_id")
_NETWORK = (TelegramTimeout, TelegramUnreachable)


def _letters(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA: a short name for the nth thing."""
    name = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        name = chr(65 + rest) + name
    return name


class PaymentRecorder:
    """Writes down the shape of what Telegram says about money, and nothing personal."""

    def __init__(self, services: Services, folder: Path | None = None) -> None:
        self.svc = services
        self.folder = folder or Path(services.config.home) / FOLDER
        self._lock = threading.Lock()

    # -- shapes --------------------------------------------------------------------------------

    def _alias(self, kind: str, value: str) -> str:
        """The same charge always gets the same letter, and never its real id."""
        digest = hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()[:20]
        known: dict[str, str] = json.loads(self.svc.db.kv_get(ALIAS_KEY, "{}") or "{}")
        if digest not in known:
            taken = sum(1 for name in known.values() if name.startswith(f"<{kind} "))
            known[digest] = f"<{kind} {_letters(taken)}>"
            self.svc.db.kv_set(ALIAS_KEY, json.dumps(known))
        return known[digest]

    def shape(self, value: Any, key: str = "", parent: str = "") -> Any:
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, Mapping):
            return {str(k): self.shape(v, str(k), key) for k, v in value.items()}
        if isinstance(value, list | tuple):
            shown = [self.shape(item, key, parent) for item in value[:5]]
            return [*shown, f"<{len(value) - 5} more>"] if len(value) > 5 else shown
        if isinstance(value, int | float):
            if key == "subscription_period":
                return f"{float(value) / 86_400:g} days"
            if key in KEPT_NUMBERS:
                return value
            if key in DATES:
                return f"<date {(float(value) - self.svc.clock.now()) / 86_400:+.1f}d>"
            return "<number>"
        text = str(value)
        if key in KEPT_WORDS:
            return text[:60]
        if key == "description" and parent in ("", "error"):
            from paracosm.admin.report import scrub  # Telegram's own words about an error

            return scrub(text)[:200]
        if key in ("invoice_payload", "payload"):
            parsed = parse_payload(text)
            if parsed is None:
                return "<payload>"
            return f"p1:{self._alias('order', parsed[0])}:{parsed[1]}"
        if key in CHARGES or (key == "id" and parent == "transactions"):
            return self._alias("charge", text) if text else ""
        return "<text>"

    # -- writing -------------------------------------------------------------------------------

    def _write(self, kind: str, name: str, body: dict[str, Any]) -> None:
        with self._lock:
            n = int(self.svc.db.kv_get(COUNT_KEY, "0") or 0)
            if n >= MAX_RECORDS:
                return
            self.svc.db.kv_set(COUNT_KEY, str(n + 1))
            record = {"n": n + 1, "at": round(self.svc.clock.now(), 1), "kind": kind,
                      "name": name, **body}  # fmt: skip
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"{n + 1:04d}-{kind}-{name}.json"
            partial = path.with_suffix(".partial")
            partial.write_text(json.dumps(record, indent=1, sort_keys=True), encoding="utf-8")
            partial.replace(path)

    def update(self, update: Mapping[str, Any], *, everything: bool = False) -> None:
        """Look at one update. Money is written down; with ``everything``, so is any kind
        of update the game has no name for, in case that is how Telegram says something."""
        for name in MONEY_UPDATES:
            if name in update:
                self._write("update", name, {"shape": self.shape(update[name], name)})
                return
        message = update.get("message")
        if isinstance(message, Mapping):
            for name in MONEY_MESSAGES:
                if name in message:
                    self._write("update", name, {"shape": {"message": self.shape(message)}})
                    return
        if not everything:
            return
        unknown = [k for k in update if k != "update_id" and k not in ORDINARY_UPDATES]
        for name in unknown:
            self._write("update", f"unknown-{name[:40]}", {"shape": self.shape(update[name], name)})

    def call(
        self,
        method: str,
        params: Mapping[str, Any],
        *,
        result: Any = None,
        error: TelegramError | None = None,
        ms: float = 0.0,
    ) -> None:
        body: dict[str, Any] = {"params": self.shape(dict(params)), "ms": round(ms)}
        if error is not None:
            body["error"] = {
                "error_code": error.code,
                "description": self.shape(error.description, "description", "error"),
            }
        else:
            body["result"] = self.shape(result)
        self._write("call", method, body)

    # -- reading -------------------------------------------------------------------------------

    def count(self) -> int:
        """How many records have been written so far."""
        return int(self.svc.db.kv_get(COUNT_KEY, "0") or 0)

    def records(self, after: int = 0, kind: str = "", name: str = "") -> list[dict[str, Any]]:
        """What was written down after the first ``after`` records, oldest first."""
        found: list[dict[str, Any]] = []
        if not self.folder.is_dir():
            return found
        for path in sorted(self.folder.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if int(record.get("n", 0)) <= after:
                continue
            if (kind and record.get("kind") != kind) or (name and record.get("name") != name):
                continue
            found.append(record)
        return found


def findings(services: Services) -> list[list[str]]:
    """What the test has found so far: pairs of a question and what was seen."""
    try:
        found = json.loads(services.db.kv_get(FINDINGS_KEY, "[]") or "[]")
    except ValueError:
        return []
    return [list(map(str, pair)) for pair in found if isinstance(pair, list) and len(pair) == 2]


def report_lines(services: Services, *, shapes: bool = True) -> list[str]:
    """The payment test, for `paracosm report`: what was found, then what was recorded."""
    recorder = PaymentRecorder(services)
    records = recorder.records()
    found = findings(services)
    if not (records or found or services.sales.testing):
        return []
    lines = ["Payment test: " + ("ON (every price is 1 Star)" if services.sales.testing else "off")]
    for question, answer in found:
        lines.append(f"  {question}: {answer}")
    if not found:
        lines.append("  no findings yet: send /paytest to the bot")
    if shapes and records:
        lines.append(f"  What Telegram sent and answered ({len(records)} records, shapes only):")
        for record in records:
            body = {k: v for k, v in record.items() if k not in ("n", "at", "kind", "name")}
            text = json.dumps(body, sort_keys=True, separators=(",", ":"))
            lines.append(f"  {record['n']:04d} {record['kind']} {record['name']} {text[:900]}")
    return lines


class PaymentTest:
    """The five steps, in the maker's own chat. One step waits on the maker at a time."""

    STEPS = 5

    def __init__(
        self,
        services: Services,
        stars: Any,
        notice: Callable[[int, str, dict[str, Any] | None], Any],
        recorder: PaymentRecorder,
    ) -> None:
        self.svc = services
        self.stars = stars
        self.notice = notice
        self.recorder = recorder

    # -- state ---------------------------------------------------------------------------------

    def _state(self) -> dict[str, Any]:
        try:
            state = json.loads(self.svc.db.kv_get(STATE_KEY, "{}") or "{}")
        except ValueError:
            state = {}
        return state if isinstance(state, dict) else {}

    def _save(self, state: Mapping[str, Any]) -> None:
        self.svc.db.kv_set(STATE_KEY, json.dumps(dict(state)))

    def _found(self, question: str, answer: str) -> str:
        found = findings(self.svc)
        found.append([question, answer])
        self.svc.db.kv_set(FINDINGS_KEY, json.dumps(found))
        return f"{question}: {answer}"

    def _owner(self) -> tuple[int, str] | None:
        """The maker's chat and their player id, once they have spoken to the bot."""
        owner = self.svc.config.owner_telegram_id
        player = self.svc.identities.find_player(PLATFORM, owner) if owner is not None else None
        return (int(owner), player.id) if owner is not None and player is not None else None

    def _say(self, text: str, rows: list[list[dict[str, Any]]] | None = None) -> None:
        """One message to the maker, behind whatever their own story is doing."""
        who = self._owner()
        if who is None:
            return
        chat = who[0]
        markup = inline_keyboard(rows) if rows else None
        table = self.svc.identities.find_table(PLATFORM, chat)

        def send() -> bool:
            # Marked, so that the test's words are not taken for the game's own.
            self.notice(chat, MARK + text, markup)
            return True

        if table is None:
            send()
        else:
            self.svc.queues.submit(table.id, send)

    def _next(self, *more: tuple[str, str]) -> list[list[dict[str, Any]]]:
        return [[button(label, TAP_PREFIX + verb) for label, verb in more]]

    # -- selling and undoing -------------------------------------------------------------------

    def _sell(self, state: dict[str, Any], slot: str, product: str, words: str) -> bool:
        """Open a checkout for the maker and show it. False if it could not be opened."""
        who = self._owner()
        assert who is not None
        name = self.svc.catalogue.name(product)
        try:
            order = self.svc.sales.open_order(who[1], product, PLATFORM)
            link = self.stars.checkout(order, name, f"Payment test: {name} for 1 Star.")
        except (NotForSale, CheckoutFailed) as exc:
            self._found(f"Opening a checkout for {name}", f"FAILED ({type(exc).__name__}: {exc})")
            self._say(
                f"I could not open a checkout for {name}: {str(exc) or type(exc).__name__}. "
                "Run `paracosm report` on the "
                "server and paste it to Claude."
            )
            return False
        self.svc.sales.set_link(order.id, link)
        state[slot] = {"payload": order.payload, "product": product, "link": link}
        rows = [[url_button(f"⭐ Pay 1 Star: {name}", link)]]
        if slot == "keeper":
            rows.append([button("Skip this one", TAP_PREFIX + "skip")])
        self._say(words, rows)
        return True

    def _fields(self, payment: Mapping[str, Any]) -> str:
        shown = self.recorder.shape(dict(payment))
        keep = ("total_amount", "currency", "is_recurring", "is_first_recurring",
                "subscription_expiration_date")  # fmt: skip
        parts = [f"{key}={json.dumps(shown[key])}" for key in keep if key in shown]
        others = sorted(k for k in shown if k not in keep and k not in CHARGES)
        return ", ".join(parts) + (f"; other fields: {', '.join(others)}" if others else "")

    def _seen(self, state: Mapping[str, Any], name: str, kind: str = "update") -> list[Any]:
        """What has been written down under a name since the step in hand began."""
        return self.recorder.records(int(state.get("n", 0)), kind, name)

    def _enter(self, state: dict[str, Any], step: str, **more: Any) -> None:
        state.update(step=step, t=self.svc.clock.now(), n=self.recorder.count(), **more)

    # -- what the maker does -------------------------------------------------------------------

    def command(self, arg: str = "") -> None:
        """``/paytest``: begin, or begin again."""
        if not self.svc.sales.testing:
            self._say(
                "The payment test is off. On the server, run: paracosm paytest on\n"
                "Then send /paytest again."
            )
            return
        who = self._owner()
        if who is None:
            return
        held = self.svc.sales.subscriptions(who[1], live=True)
        if held:
            # A plan left from an earlier run would be in the way of buying one now.
            for sub in held:
                self._stop_renewing(who[0], sub.first_charge_id)
                self.svc.sales.ask_refund(sub.last_charge_id, "payment test, begun again")
            self._save({})
            self._say(
                "You still have a test plan from an earlier run. I am giving it back now. "
                "Send /paytest again in a minute."
            )
            return
        self.svc.db.kv_set(FINDINGS_KEY, "[]")
        state: dict[str, Any] = {}
        self._enter(state, "plan")
        opened = self._sell(
            state,
            "a",
            "plan:resident",
            "Payment test. Five steps, a few minutes, and about 4 Stars, most of which come "
            "back. Every price is 1 Star and nobody but you can buy."
            f"\n\nStep 1 of {self.STEPS}. Tap to buy the Resident plan for 1 Star.",
        )
        if opened:
            self._save(state)

    def _stop_renewing(self, chat: int, first_charge: str) -> None:
        """Make sure Telegram will not charge a plan again, whatever the game believes
        about it. A plan that is given back must never renew."""
        try:
            self.stars._call(
                "editUserStarSubscription",
                {"user_id": chat, "telegram_payment_charge_id": first_charge,
                 "is_canceled": True},
            )  # fmt: skip
        except (TelegramError, *_NETWORK):
            pass  # already stopped, or to be stopped by the refund's own request

    def paid(self, user_id: int | str, payment: Mapping[str, Any]) -> None:
        """A payment by the maker arrived. Which step was waiting for it?"""
        who = self._owner()
        state = self._state()
        if who is None or str(user_id) != str(who[0]) or not state.get("step"):
            return
        payload = str(payment.get("invoice_payload", ""))
        charge = str(payment.get("telegram_payment_charge_id", ""))
        step = state["step"]
        if step == "plan" and payload == state["a"]["payload"]:
            asked = self._seen(state, "pre_checkout_query")
            answers = self._seen(state, "answerPreCheckoutQuery", "call")
            took = f", answered in {answers[-1]['ms']} ms" if answers else ""
            said = [
                self._found("A plan's first payment says", self._fields(payment)),
                self._found(
                    "Telegram asks before a first payment (pre-checkout)",
                    f"yes{took}" if asked else "NO: the payment arrived without one",
                ),
            ]
            self._enter(state, "again")
            state["a"]["charge"] = charge
            self._save(state)
            self._say(
                "✓ Paid.\n" + "\n".join(said)
                + f"\n\nStep 2 of {self.STEPS}. Scroll up to the Pay button of step 1 and tap "
                "it again. Does Telegram let you pay a second time for the same thing? Try "
                "it, then tell me what happened.",
                self._next(("It took a second payment", "took"),
                           ("It would not let me", "refused")),
            )  # fmt: skip
        elif step == "again" and payload == state["a"]["payload"]:
            state["a"]["second"] = charge
            self._save(state)
            self._second_try(state, "took")
        elif step == "plan2" and payload == state["b"]["payload"]:
            said = [self._found("A second plan's first payment says", self._fields(payment))]
            sub = self.svc.sales.subscription_by_payload(PLATFORM, who[0], payload)
            asked_stop = sub is not None and self.svc.sales.ask_stop(sub.id)
            self._enter(state, "stopped")
            state["b"]["charge"] = charge
            self._save(state)
            self._say(
                "✓ Paid.\n" + "\n".join(said) + "\n\n"
                + ("I have asked Telegram to stop that plan renewing." if asked_stop else
                   "I could not find the plan to stop it, which is itself worth knowing.")
                + " Give it a minute, then tap Next.",
                self._next(("Next", "next")),
            )  # fmt: skip
        elif step == "once" and payload == state["c"]["payload"]:
            said = [self._found("A one-off payment says", self._fields(payment))]
            self.svc.sales.ask_refund(charge, "payment test")
            self._enter(state, "keeper")
            state["c"]["charge"] = charge
            self._save(state)
            opened = self._sell(
                state, "keeper", "plan:resident",
                "✓ Paid, and being given back.\n" + "\n".join(said)
                + "\n\nLast one. A renewal can only be seen when it happens, 30 days from "
                "now. So buy one plan and leave it: Resident, for 1 Star a month, until you "
                "cancel it in Telegram. Tap to pay, or skip it.",
            )  # fmt: skip
            if opened:
                self._save(state)
        elif step == "keeper" and payload == state["keeper"]["payload"]:
            self._found("A plan was left running, so its renewal will be seen", "yes")
            self._finish(state)

    def tapped(self, verb: str) -> None:
        """One of the test's own buttons."""
        state = self._state()
        step = state.get("step")
        if not self.svc.sales.testing or not step:
            self._say("The payment test is not running. Send /paytest to begin it.")
            return
        if step == "again" and verb in ("took", "refused"):
            self._second_try(state, verb)
        elif step == "refund" and verb == "next":
            self._after_refund(state)
        elif step == "stopped" and verb == "next":
            self._after_stop(state)
        elif step == "yours" and verb in ("next", "skip"):
            self._after_yours(state, skipped=verb == "skip")
        elif step == "keeper" and verb == "skip":
            self._found("A plan was left running, so its renewal will be seen", "no: skipped")
            self._finish(state)
        else:
            self._say("That button belongs to an earlier step. The newest message is the one.")

    # -- the steps -----------------------------------------------------------------------------

    def _second_try(self, state: dict[str, Any], verb: str) -> None:
        asked = len(self._seen(state, "pre_checkout_query"))
        second = state["a"].get("second")
        if second:
            again = self.svc.sales.payment(second)
            what = f"written down as '{again.kind}'" if again else "not written down"
            answer = (
                f"Telegram TOOK a second payment, under a different charge ({asked} "
                f"pre-checkout question(s) first). The game has it {what}."
            )
        elif verb == "took":
            answer = (
                "the maker says a second payment was taken, but none reached the bot "
                f"({asked} pre-checkout question(s) seen). Check Telegram's list: "
                "paracosm reconcile"
            )
        else:
            answer = f"Telegram would not take one ({asked} pre-checkout question(s) seen)"
        said = self._found("Paying one checkout a second time", answer)
        first = state["a"]["charge"]
        self.svc.sales.ask_refund(first, "payment test")
        if second:
            self.svc.sales.ask_refund(second, "payment test")
        self._enter(state, "refund", tries=0)
        self._save(state)
        self._say(
            said + f"\n\nStep 3 of {self.STEPS}. I am giving the payment back. "
            "Give it a minute, look for your Star in Telegram (Settings, My Stars), then tap Next.",
            self._next(("Next", "next")),
        )

    def _after_refund(self, state: dict[str, Any]) -> None:
        who = self._owner()
        assert who is not None
        charge = state["a"]["charge"]
        payment = self.svc.sales.payment(charge)
        done = payment is not None and payment.refunded_at is not None
        tries = int(state.get("tries", 0)) + 1
        if not done and tries < 3:
            state["tries"] = tries
            self._save(state)
            self._say("The refund has not gone through yet. Wait a little, then tap Next again.",
                      self._next(("Next", "next")))  # fmt: skip
            return
        calls = self._seen(state, "refundStarPayment", "call")
        errors = [c["error"] for c in calls if "error" in c]
        said = [
            self._found(
                "Giving a payment back (refundStarPayment)",
                "accepted" if done else f"NOT confirmed after {tries} looks; errors: {errors}",
            ),
            self._found(
                "Telegram tells the bot about a refund the bot made (refunded_payment)",
                "yes" if self._seen(state, "refunded_payment") else "no",
            ),
        ]
        try:
            self.stars._call(
                "refundStarPayment",
                {"user_id": who[0], "telegram_payment_charge_id": charge},
            )  # fmt: skip
            twice = "Telegram ACCEPTED a second refund of the same charge"
        except TelegramError as exc:
            known = "ALREADY_REFUNDED" in exc.description.upper()
            twice = (
                f"refused with {exc.code} {self.recorder.shape(exc.description, 'description')}"
                f" ({'as' if known else 'NOT as'} the game expects)"
            )
        except _NETWORK as exc:
            twice = f"could not be tried ({type(exc).__name__})"
        said.append(self._found("Giving the same payment back twice", twice))
        self._enter(state, "plan2")
        opened = self._sell(
            state,
            "b",
            "plan:worldbuilder",
            "\n".join(said)
            + f"\n\nStep 4 of {self.STEPS}. Tap to buy the Worldbuilder plan for 1 Star.",
        )
        if opened:
            self._save(state)

    def _after_stop(self, state: dict[str, Any]) -> None:
        who = self._owner()
        assert who is not None
        calls = self._seen(state, "editUserStarSubscription", "call")
        errors = [c["error"] for c in calls if "error" in c]
        updates = self._seen(state, "subscription")
        states = ", ".join(str(u["shape"].get("state")) for u in updates)
        said = [
            self._found(
                "Stopping a renewal from the bot (editUserStarSubscription)",
                "not tried yet" if not calls
                else ("accepted" if not errors else f"refused: {errors}"),
            ),
            self._found(
                "Telegram sends a subscription update after the bot stops a renewal",
                f"yes (state: {states})" if updates else "no",
            ),
        ]  # fmt: skip
        try:
            self.stars._call(
                "editUserStarSubscription",
                {"user_id": who[0], "telegram_payment_charge_id": state["b"]["charge"],
                 "is_canceled": False},
            )  # fmt: skip
            back = "accepted"
        except TelegramError as exc:
            back = f"refused with {exc.code} {self.recorder.shape(exc.description, 'description')}"
        except _NETWORK as exc:
            back = f"could not be tried ({type(exc).__name__})"
        said.append(self._found("Turning a stopped renewal back on from the bot", back))
        self._enter(state, "yours")
        self._save(state)
        self._say(
            "\n".join(said)
            + "\n\nNow stop it yourself, the way a player would. In Telegram: Settings, My "
            "Stars, find the Paracosm plan among your subscriptions, and cancel it. Then tap "
            "Next. If you cannot find it, tap Skip.",
            self._next(("Next", "next"), ("Skip", "skip")),
        )

    def _after_yours(self, state: dict[str, Any], *, skipped: bool) -> None:
        updates = self._seen(state, "subscription")
        states = ", ".join(str(u["shape"].get("state")) for u in updates)
        if updates:
            seen = f"yes (state: {states})"
        else:
            seen = "skipped" if skipped else "NO update arrived"
        said = [self._found("Telegram sends a subscription update when the player cancels", seen)]
        who = self._owner()
        assert who is not None
        self._stop_renewing(who[0], state["b"]["charge"])
        self.svc.sales.ask_refund(state["b"]["charge"], "payment test")
        self._enter(state, "once")
        opened = self._sell(
            state,
            "c",
            "chronicle",
            "\n".join(said)
            + "\nThat plan is being given back."
            + f"\n\nStep 5 of {self.STEPS}. Tap to buy one illustrated chronicle for 1 Star.",
        )
        if opened:
            self._save(state)

    def _finish(self, state: dict[str, Any]) -> None:
        state.update(step="", done=self.svc.clock.now())
        self._save(state)
        self._say(
            "That is all of it. Thank you.\n\nOn the server, run:  paracosm report\nand paste "
            "what it prints to Claude. It holds what was found here and the shape of "
            "everything Telegram sent, with no ids in it.\n\nparacosm paytest off  puts the "
            "real prices back. A plan you left running keeps renewing at 1 Star a month "
            "until you cancel it in Telegram."
        )
