"""Telegram Stars: Telegram's side of a purchase.

This module speaks the Bot API's payment calls and updates, and hands what they mean to
``billing/sales.py``, which decides. Written against Bot API 10.5; the calls and fields it
relies on are listed in ``docs/research/2026-12-12-telegram-stars-api.md``.

What it does:

- opens a checkout (an invoice link) for an order;
- answers "may this buyer pay?" inside Telegram's ten seconds;
- passes on a charge, a refund, and a plan that was cancelled or failed to renew;
- asks Telegram to stop a renewal or refund a charge, as jobs that are retried;
- reads Telegram's own list of Star transactions and makes good whatever the bot missed.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from typing import Any

from paracosm import RULES_VERSION
from paracosm.app import Services
from paracosm.billing.plans import PERIOD_SECONDS
from paracosm.billing.sales import (
    BILL_TELL_JOB,
    PAY_REFUND_JOB,
    PAY_STOP_JOB,
    NotForSale,
    Order,
)
from paracosm.core.actions import make_callback
from paracosm.core.jobs import MAX_ATTEMPTS, Job, RetryLater
from paracosm.core.shop import CheckoutFailed
from paracosm.dates import unstamped
from paracosm.telegram.client import (
    Bot,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    button,
    inline_keyboard,
    url_button,
)
from paracosm.telegram.deliver import TelegramDeliverer

PLATFORM = "telegram"
CURRENCY = "XTR"
SEEN_KEY = "stars:seen"  # how many of Telegram's transactions have been read
RECONCILED_KEY = "stars:reconciled"
PAGE = 100
LOOK_BACK = 50  # re-read this many each time: reading one twice changes nothing
MAX_TITLE, MAX_DESCRIPTION = 32, 255
PLANS_BUTTON_FOR = ("billing.ended", "billing.renewal_failed", "billing.renews_soon")
_NETWORK = (TelegramTimeout, TelegramUnreachable)


class Stars:
    def __init__(
        self,
        services: Services,
        bot: Bot,
        deliverer: TelegramDeliverer,
        recorder: Any = None,
    ) -> None:
        self.svc = services
        self.bot = bot
        self.deliverer = deliverer
        self.sales = services.sales
        # Outside production, the shape of every call below is written down, so that what
        # Telegram really answers can be compared with what this module expects.
        self.recorder = recorder

    def _call(self, method: str, params: Mapping[str, Any], timeout: float = 15.0) -> Any:
        # Nothing about money is set as HTML: a date in it is said in its words.
        params = {name: unstamped(value) for name, value in params.items()}
        if self.recorder is None:
            return self.bot.client.call(method, params, timeout=timeout)
        began = time.monotonic()
        try:
            result = self.bot.client.call(method, params, timeout=timeout)
        except TelegramError as exc:
            self._record(method, params, began, error=exc)
            raise
        self._record(method, params, began, result=result)
        return result

    def _record(self, method: str, params: Mapping[str, Any], began: float, **what: Any) -> None:
        try:
            self.recorder.call(method, params, ms=(time.monotonic() - began) * 1000.0, **what)
        except Exception as exc:  # a note that cannot be written never costs a payment
            self.svc.events.log("turn.failed", step="paytest", error=type(exc).__name__)

    # -- opening a checkout --------------------------------------------------------------------

    def checkout(self, order: Order, title: str, description: str) -> str:
        """An invoice link for an order. A plan's link is a subscription: Telegram charges
        it again every 30 days until it is stopped."""
        params: dict[str, Any] = {
            "title": title[:MAX_TITLE],
            "description": description[:MAX_DESCRIPTION] or title[:MAX_TITLE],
            "payload": order.payload,
            "provider_token": "",
            "currency": CURRENCY,
            "prices": [{"label": title[:MAX_TITLE], "amount": int(order.stars)}],
        }
        if self.svc.catalogue.is_plan(order.product):
            params["subscription_period"] = int(PERIOD_SECONDS)
        try:
            link = self._call("createInvoiceLink", params, timeout=8.0)
        except (TelegramError, *_NETWORK) as exc:
            raise CheckoutFailed(type(exc).__name__) from exc
        if not isinstance(link, str) or not link:
            raise CheckoutFailed("no link came back")
        return link

    # -- what Telegram tells us ----------------------------------------------------------------

    def precheckout(self, query: Mapping[str, Any]) -> bool:
        """The buyer pressed Pay. Telegram waits ten seconds for a yes or a no."""
        user = query.get("from") or {}
        answer = self.sales.check(
            PLATFORM, user.get("id", ""), str(query.get("invoice_payload", "")),
            int(query.get("total_amount", 0)), currency=str(query.get("currency", "")),
        )  # fmt: skip
        params: dict[str, Any] = {"pre_checkout_query_id": query.get("id"), "ok": answer.ok}
        if not answer.ok:
            params["error_message"] = self.svc.strings.t(answer.key, **answer.values)
        try:
            self._call("answerPreCheckoutQuery", params, timeout=8.0)
        except (TelegramError, *_NETWORK):
            return False  # unanswered, Telegram cancels the payment: nothing was charged
        return answer.ok

    def payment(self, user_id: int | str, payment: Mapping[str, Any]) -> None:
        """A charge went through: the first for something, or a plan's renewal."""
        charge_id = str(payment.get("telegram_payment_charge_id") or "")
        if not charge_id:
            return
        first: bool | None = None
        if payment.get("is_first_recurring"):
            first = True
        elif payment.get("is_recurring"):
            first = False
        expires = payment.get("subscription_expiration_date")
        self.sales.paid(
            PLATFORM, user_id, charge_id, str(payment.get("invoice_payload", "")),
            int(payment.get("total_amount", 0)),
            expires_at=float(expires) if expires else None, first=first,
        )  # fmt: skip

    def refund(self, payment: Mapping[str, Any]) -> None:
        charge_id = str(payment.get("telegram_payment_charge_id") or "")
        if charge_id:
            self.sales.refunded(PLATFORM, charge_id)

    def subscription(self, event: Mapping[str, Any]) -> None:
        """A plan was cancelled, turned back on, or failed to renew. Telegram names it by
        its buyer and its payload, with no charge and no date."""
        user = event.get("user") or {}
        if user.get("id") is None:
            return
        self.sales.subscription_changed(
            PLATFORM, user["id"], str(event.get("invoice_payload", "")), str(event.get("state"))
        )

    # -- jobs: what has to be done at Telegram, or said to a player ----------------------------

    def job_handlers(self) -> dict[str, Callable[[Job], None]]:
        return {BILL_TELL_JOB: self._tell, PAY_STOP_JOB: self._stop, PAY_REFUND_JOB: self._refund}

    def _chat_of(self, player_id: str) -> int | None:
        for platform, external_id in self.svc.identities.identities_of(player_id):
            if platform == PLATFORM:
                return int(external_id)
        return None

    def reaches(self, player_id: str) -> bool:
        """Whether this player has a chat with the bot to be told things in."""
        return self._chat_of(player_id) is not None

    def tell_job(self, job: Job) -> None:
        self._tell(job)

    def _tell(self, job: Job) -> None:
        """Say something to a player about their money, in their own chat with the bot,
        behind anything their story is doing."""
        svc = self.svc
        player_id = str(job.payload.get("player_id", ""))
        key = str(job.payload.get("key", ""))
        values = dict(job.payload.get("values") or {})
        chat = self._chat_of(player_id)
        if chat is None or not svc.strings.has(key):
            return  # an account since deleted, or another platform's player
        text = svc.strings.t(key, **values)
        markup: dict[str, Any] | None = None
        offer = str(values.get("offer") or "")
        if offer:
            # The smaller plan they asked for when this one ended, ready to pay.
            try:
                # Named after the job, so that a job run again opens no second order.
                digest = hashlib.sha256(job.id.encode()).hexdigest()[:16]
                order = self.sales.open_order(player_id, offer, PLATFORM, order_id=f"or_{digest}")
                link = order.link or self.checkout(order, svc.catalogue.name(offer), text)
                self.sales.set_link(order.id, link)
                label = svc.strings.t("plans.pay", stars=order.stars)
                markup = inline_keyboard([[url_button(f"⭐ {label}", link)]])
            except (NotForSale, CheckoutFailed):
                markup = None
        if markup is None and key in PLANS_BUTTON_FOR:
            data = make_callback(RULES_VERSION, 0, "plans")
            markup = inline_keyboard([[button("⭐ " + svc.strings.t("plans.see"), data)]])
        asked = [pair for pair in job.payload.get("buttons") or [] if len(pair) == 2]
        if markup is None and asked:
            # Whatever the message invites: one tap each, read as a tap on the game's own menu.
            markup = inline_keyboard(
                [[button(str(words), make_callback(RULES_VERSION, 0, str(what)))]
                 for words, what in asked]
            )  # fmt: skip
        table = svc.identities.find_table(PLATFORM, chat)

        def send() -> bool:
            return self.deliverer.notice(chat, text, markup) is not None

        if table is None:
            sent = send()
        else:
            sent = bool(svc.queues.submit(table.id, send).result(timeout=60))
        if not sent and job.attempts < MAX_ATTEMPTS:
            raise RetryLater(60.0, "the player could not be reached")

    def _stop(self, job: Job) -> None:
        """Ask Telegram to stop renewing a plan. It stays in force to the end of what was
        paid for."""
        if job.payload.get("platform") != PLATFORM:
            return
        sub_id = str(job.payload.get("subscription_id") or "")
        sub = self.sales.subscription(sub_id) if sub_id else None
        if sub is not None:
            user_id, charge_id = sub.external_user_id, sub.first_charge_id
        else:
            user_id = str(job.payload.get("external_user_id") or "")
            charge_id = str(job.payload.get("charge_id") or "")
        if not user_id or not charge_id:
            return
        try:
            self._call(
                "editUserStarSubscription",
                {"user_id": int(user_id), "telegram_payment_charge_id": charge_id,
                 "is_canceled": True},
            )  # fmt: skip
        except _NETWORK as exc:
            raise RetryLater(60.0, str(exc)) from exc
        except TelegramError as exc:
            if job.attempts < MAX_ATTEMPTS:
                raise RetryLater(300.0, exc.description) from exc
            self.sales._note(
                sub.player_id if sub else None,
                f"Telegram would not stop a plan renewing ({exc.description[:120]}). It may "
                f"charge again. Charge {charge_id}.",
                charge=charge_id,
            )
            return
        if sub is not None:
            self.sales.stopped(sub.id)

    def _refund(self, job: Job) -> None:
        """Give a payment back. Stars are returned to the buyer as Stars."""
        if job.payload.get("platform") != PLATFORM:
            return
        charge_id = str(job.payload.get("charge_id") or "")
        payment = self.sales.payment(charge_id)
        if payment is None or payment.refunded_at is not None:
            return
        try:
            self._call(
                "refundStarPayment",
                {"user_id": int(payment.external_user_id),
                 "telegram_payment_charge_id": charge_id},
            )  # fmt: skip
        except _NETWORK as exc:
            raise RetryLater(60.0, str(exc)) from exc
        except TelegramError as exc:
            if "ALREADY_REFUNDED" not in exc.description.upper():
                if job.attempts < MAX_ATTEMPTS:
                    raise RetryLater(300.0, exc.description) from exc
                self.sales._note(
                    payment.player_id,
                    f"Telegram would not refund charge {charge_id} "
                    f"({exc.description[:120]}). It still needs giving back.",
                    charge=charge_id,
                )
                return
        self.sales.refunded(PLATFORM, charge_id)

    # -- looking back --------------------------------------------------------------------------

    def reconcile(self) -> dict[str, int]:
        """Read Telegram's own list of Star transactions and make good what was missed.

        Telegram keeps an update the bot did not collect for a day. After a longer outage a
        renewal is known only from this list. Every payment in it that is not written down
        here is written down now and given, and every refund is taken note of.
        """
        db = self.svc.db
        offset = max(0, int(db.kv_get(SEEN_KEY, "0") or 0) - LOOK_BACK)
        found = {"read": 0, "payments": 0, "refunds": 0}
        while True:
            page = self._call("getStarTransactions", {"offset": offset, "limit": PAGE})
            rows = list((page or {}).get("transactions") or [])
            for row in rows:
                self._reconcile_one(row, found)
            offset += len(rows)
            found["read"] += len(rows)
            if len(rows) < PAGE:
                break
        db.kv_set(SEEN_KEY, str(offset))
        db.kv_set(RECONCILED_KEY, f"{self.svc.clock.now():.0f}")
        self.svc.events.log(
            "ops.reconciled", platform=PLATFORM, read=found["read"],
            payments=found["payments"], refunds=found["refunds"],
        )  # fmt: skip
        return found

    def _reconcile_one(self, row: Mapping[str, Any], found: dict[str, int]) -> None:
        charge_id = str(row.get("id") or "")
        if not charge_id:
            return
        source, receiver = row.get("source") or {}, row.get("receiver") or {}
        if source.get("type") == "user" and source.get("transaction_type") == "invoice_payment":
            user = source.get("user") or {}
            if user.get("id") is None:
                return
            date = float(row.get("date") or self.svc.clock.now())
            period = source.get("subscription_period")
            result = self.sales.paid(
                PLATFORM, user["id"], charge_id, str(source.get("invoice_payload", "")),
                int(row.get("amount", 0)), paid_at=date,
                # The list does not say when a plan is paid up to: it is a period on.
                expires_at=date + float(period) if period else None,
                found_by="reconcile",
            )  # fmt: skip
            found["payments"] += 1 if result.new else 0
        elif receiver.get("type") == "user":
            # Money out to a buyer is a refund, and carries the id of the payment it undoes.
            when = float(row.get("date") or self.svc.clock.now())
            if self.sales.refunded(PLATFORM, charge_id, at=when):
                found["refunds"] += 1

    def balance(self) -> int | None:
        """The bot's Star balance, or None if Telegram would not say."""
        try:
            got = self._call("getMyStarBalance", {})
        except (TelegramError, *_NETWORK):
            return None
        return int(got.get("amount", 0)) if isinstance(got, Mapping) else None
