"""An in-memory Telegram for tests, the drill and terminal play.

It behaves like the real Bot API where that matters to the engine: empty text is refused,
unescaped markup is refused, an unchanged edit is refused, and a call can be made to time
out before or after it is applied. A turn that would have gone out blank or twice on
Telegram fails here first.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import zlib
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.telegram.client import (
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    Upload,
)

MAX_TEXT = 4096
STARS_PERIOD = 2_592_000  # the only subscription period Telegram offers: 30 days
CHECKOUT_SECONDS = 10.0  # how long Telegram waits for an answer to "may this buyer pay?"
# What a button in an inline keyboard can be: Telegram wants exactly one of these on each.
BUTTON_KINDS = ("callback_data", "url", "web_app", "login_url", "switch_inline_query",
                "switch_inline_query_current_chat", "switch_inline_query_chosen_chat",
                "copy_text", "callback_game", "pay", "disabled")  # fmt: skip
_ALLOWED_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del",
    "code", "pre", "a", "blockquote", "tg-spoiler", "span", "tg-emoji", "tg-time",
}  # fmt: skip
# A date shown in each reader's own clock (Bot API 9.5): the moment, and how to set it.
_TIME_RE = re.compile(r'\s+unix="\d{1,12}"\s+format="(?:r|w?[dD]?[tT]?)"')
# What a rich message's HTML may hold besides (Bot API 10.1 to 10.3): the tags the game
# uses and their near kin, not Telegram's whole list.
_RICH_TAGS = _ALLOWED_TAGS | {
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "footer", "figure", "figcaption",
    "img", "details", "summary", "aside", "cite", "mark", "sub", "sup", "ul", "ol", "li",
}  # fmt: skip
_VOID_TAGS = {"br", "hr", "img"}  # tags that stand alone and are never closed
_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^<>]*)?)>")
MAX_RICH = 32_768


def check_html(text: str, allowed: set[str] = _ALLOWED_TAGS) -> None:
    """Raise the error Telegram raises for markup it cannot parse."""
    stack: list[str] = []
    pos = 0
    while True:
        lt = text.find("<", pos)
        if lt < 0:
            break
        match = _TAG_RE.match(text, lt)
        if not match:
            raise TelegramError("sendMessage", 400, "Bad Request: can't parse entities")
        closing, name = match.group(1), match.group(2).lower()
        if name not in allowed:
            raise TelegramError(
                "sendMessage", 400, "Bad Request: can't parse entities: unsupported start tag"
            )
        if name == "tg-time" and not closing and not _TIME_RE.fullmatch(match.group(3)):
            raise TelegramError("sendMessage", 400, "Bad Request: can't parse entities: tg-time")
        if name in _VOID_TAGS and not closing:
            pos = match.end()
            continue
        if closing:
            if not stack or stack[-1] != name:
                raise TelegramError(
                    "sendMessage", 400, "Bad Request: can't parse entities: unmatched end tag"
                )
            stack.pop()
        else:
            stack.append(name)
        pos = match.end()
    if stack:
        raise TelegramError("sendMessage", 400, "Bad Request: can't parse entities: unclosed tag")


@dataclass
class FakeMessage:
    message_id: int
    chat_id: int
    from_bot: bool
    user_id: int
    text: str = ""
    reply_markup: dict[str, Any] | None = None
    photo: str | None = None
    reply_to: int | None = None
    date: float = 0.0
    deleted: bool = False
    history: list[str] = field(default_factory=list)  # earlier texts, oldest first
    media: str | None = None  # "photo:<what was sent>", "video:...", "voice:..."
    widget: dict[str, Any] | None = None  # a drawing the message holds, with its state
    only_for: int | None = None  # an "ephemeral" message: the one member who is shown it
    rich: bool = False  # a rich message: headings, paragraphs, a footer, a picture inside
    pictured: bool = False  # a rich message with a picture standing in it
    rich_media: str = "[]"  # what was handed over for it, to tell one edit from another

    def buttons(self) -> list[dict[str, Any]]:
        rows = (self.reply_markup or {}).get("inline_keyboard", [])
        return [button for row in rows for button in row]


@dataclass
class FakeInvoice:
    link: str
    title: str
    description: str
    payload: str
    amount: int
    period: int | None


@dataclass
class FakeCharge:
    id: str
    user_id: int
    payload: str
    amount: int
    date: float
    period: int | None
    first: bool
    expires: float | None
    refunded: bool = False


@dataclass
class FakeChat:
    id: int
    type: str
    title: str | None = None
    messages: dict[int, FakeMessage] = field(default_factory=dict)
    pinned: int | None = None
    blocked: bool = False
    next_message_id: int = 1


class FakeTelegram:
    def __init__(
        self,
        clock: Clock | None = None,
        *,
        bot_id: int = 7_000_001,
        username: str = "paracosm_test_bot",
        privacy_mode: bool = True,
    ) -> None:
        self.clock = clock or SystemClock()
        self.me: dict[str, Any] = {
            "id": bot_id,
            "is_bot": True,
            "first_name": "Paracosm",
            "username": username,
            "can_join_groups": True,
            "can_read_all_group_messages": not privacy_mode,
        }
        self.privacy_mode = privacy_mode
        self.knows_disabled_buttons = True  # False: a Telegram from before Bot API 10.3
        self.knows_widgets = True  # False: a Telegram from before Bot API 10.4
        # False: Telegram as it has been since 13 November 2026, taking a widget from no
        # ordinary bot.
        self.takes_widgets = True
        self.knows_ephemeral = True  # False: a Telegram from before Bot API 10.2
        self.knows_rich = True  # False: a Telegram from before Bot API 10.1
        self.rich_from_plain = True  # False: a plain message cannot be edited into a rich one
        self.knows_live_photos = True  # False: a Telegram from before Bot API 10.0
        self._tapped_at: dict[str, tuple[int, float]] = {}  # callback id -> who, when
        self.chats: dict[int, FakeChat] = {}
        self.users: dict[int, dict[str, Any]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.callback_answers: dict[str, dict[str, Any]] = {}
        self.long_poll_cap = 0.05  # real seconds a long poll may block in tests
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._updates: list[dict[str, Any]] = []
        self._next_update_id = 1000
        self._next_callback_id = 1
        self._faults: dict[str, deque[str]] = {}
        self.commands: dict[str, list[dict[str, Any]]] = {}  # the command menus, by scope
        # What the bot says of itself: its picture, and its two texts.
        self.profile_photo = b""
        self.description = ""
        self.short_description = ""
        self.files: set[str] = set()  # the file ids this Telegram has given out
        self.file_data: dict[str, bytes] = {}  # and what each one holds
        # Files handed over as bytes, by the message that carried them: (name, bytes).
        self.documents: dict[int, tuple[str, bytes]] = {}
        self.webhook_url = ""  # set when another program receives this bot's updates
        # Stars: what is for sale, who is at a checkout, what was charged, what renews.
        self.invoices: dict[str, FakeInvoice] = {}
        self.checkouts: dict[str, dict[str, Any]] = {}
        self.charges: dict[str, FakeCharge] = {}
        self.star_transactions: list[dict[str, Any]] = []
        self.star_subscriptions: dict[tuple[int, str], dict[str, Any]] = {}

    # -- test controls -------------------------------------------------------------

    def add_user(
        self, user_id: int, first_name: str = "Player", username: str | None = None
    ) -> int:
        with self._lock:
            self.users[user_id] = {"id": user_id, "is_bot": False, "first_name": first_name}
            if username:
                self.users[user_id]["username"] = username
            self.chats.setdefault(user_id, FakeChat(id=user_id, type="private"))
        return user_id

    def add_group(self, chat_id: int, title: str = "Table", *, supergroup: bool = False) -> int:
        if chat_id >= 0:
            raise ValueError("Telegram group ids are negative")
        with self._lock:
            kind = "supergroup" if supergroup else "group"
            self.chats.setdefault(chat_id, FakeChat(id=chat_id, type=kind, title=title))
        return chat_id

    def fail_next(self, method: str, mode: str, times: int = 1) -> None:
        """Make the next call(s) to ``method`` fail.

        Modes: ``timeout_before`` (not applied), ``timeout_after`` (applied, then no
        answer), ``unreachable``, ``server``, ``flood:<seconds>``, ``conflict`` (another
        program is running this bot), ``unauthorized`` (Telegram does not know the token).
        """
        with self._lock:
            self._faults.setdefault(method, deque()).extend([mode] * times)

    def user_says(
        self,
        chat_id: int,
        user_id: int,
        text: str,
        *,
        reply_to: int | None = None,
        force: bool = False,
        extra: Mapping[str, Any] | None = None,
        ephemeral: bool = False,
    ) -> dict[str, Any] | None:
        """A person sends a message. Returns the update, or None if privacy mode hid it.
        ``ephemeral``: a command the group's menu marks as its sender's own, which their
        app sends so that nobody else at the table is shown it."""
        with self._cond:
            chat = self._chat(chat_id)
            user = self._user(user_id)
            msg = self._store(chat, from_bot=False, user_id=user_id, text=text, reply_to=reply_to)
            if ephemeral:
                msg.only_for = user_id
                extra = {**(extra or {}), "ephemeral_message_id": msg.message_id}
            if chat.type != "private" and self.privacy_mode and not force:
                replied = chat.messages.get(reply_to) if reply_to else None
                addressed = text.startswith("/") or bool(replied and replied.from_bot)
                if not addressed:
                    return None
            payload: dict[str, Any] = {
                "message_id": msg.message_id,
                "date": int(msg.date),
                "chat": self._chat_json(chat),
                "from": dict(user),
                "text": text,
            }
            if reply_to is not None and reply_to in chat.messages:
                payload["reply_to_message"] = self._message_json(chat.messages[reply_to])
            if extra:
                if "text" in extra and extra["text"] is None:
                    payload.pop("text")
                payload.update({k: v for k, v in extra.items() if k != "text"})
            return self._push({"message": payload})

    def owner_invites(
        self, user_id: int, inviter_id: int, *, sender: int | None = None
    ) -> dict[str, Any]:
        """The bot's owner picks someone with the bot's invitation link (Bot API 10.5):
        Telegram puts a service message in that person's chat with the bot. Who it names as
        its sender is not documented, so a test can say."""
        with self._cond:
            chat = self._chat(user_id)
            invited = self._user(user_id)
            msg = self._store(chat, from_bot=False, user_id=user_id, text="")
            payload: dict[str, Any] = {
                "message_id": msg.message_id,
                "date": int(msg.date),
                "chat": {**self._chat_json(chat), "first_name": invited["first_name"]},
                "write_access_allowed": {"inviter": dict(self._user(inviter_id))},
            }
            if sender is not None:
                payload["from"] = (
                    dict(self.me) if sender == self.me["id"] else dict(self._user(sender))
                )
            return self._push({"message": payload})

    def user_taps(self, chat_id: int, user_id: int, message_id: int, data: str) -> dict[str, Any]:
        with self._cond:
            chat = self._chat(chat_id)
            user = self._user(user_id)
            message = chat.messages[message_id]
            assert message.only_for in (None, user_id), "nobody else is shown that message"
            callback_id = f"cb{self._next_callback_id}"
            self._next_callback_id += 1
            self._tapped_at[callback_id] = (user_id, self.clock.now())
            return self._push(
                {
                    "callback_query": {
                        "id": callback_id,
                        "from": dict(user),
                        "message": self._message_json(message),
                        "chat_instance": str(chat_id),
                        "data": data,
                    }
                }
            )

    def tap_button(self, chat_id: int, user_id: int, index: int = 0) -> dict[str, Any]:
        """Tap a button on the newest bot message that has any."""
        with self._lock:
            for message in reversed(self.bot_messages(chat_id)):
                buttons = [b for b in message.buttons() if "callback_data" in b]
                if buttons:
                    return self.user_taps(
                        chat_id, user_id, message.message_id, buttons[index]["callback_data"]
                    )
        raise AssertionError("no bot message with buttons in this chat")

    def migrate_group(self, old_chat_id: int, new_chat_id: int) -> dict[str, Any]:
        """A group becomes a supergroup and its id changes."""
        with self._cond:
            old = self._chat(old_chat_id)
            new = FakeChat(id=new_chat_id, type="supergroup", title=old.title)
            new.messages, new.next_message_id = old.messages, old.next_message_id
            for message in new.messages.values():
                message.chat_id = new_chat_id
            self.chats[new_chat_id] = new
            del self.chats[old_chat_id]
            return self._push(
                {
                    "message": {
                        "message_id": new.next_message_id,
                        "date": int(self.clock.now()),
                        "chat": {"id": old_chat_id, "type": "group", "title": old.title},
                        "migrate_to_chat_id": new_chat_id,
                    }
                }
            )

    def push_update(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """Queue any update shape (used for payment and membership updates)."""
        with self._cond:
            return self._push(dict(body))

    def lose_updates(self) -> int:
        """Forget every update not yet collected, as Telegram does after a day."""
        with self._cond:
            lost, self._updates = len(self._updates), []
            return lost

    # -- Stars: what a buyer, and Telegram, can do ----------------------------------------

    def pay(self, link: str, user_id: int) -> str:
        """A buyer opens a checkout and presses Pay. Returns the id of the question the
        bot is now asked; ``checkouts[id]`` says how it went."""
        with self._cond:
            invoice = self.invoices[link]
            user = self._user(user_id)
            query_id = f"pcq{len(self.checkouts) + 1}"
            self.checkouts[query_id] = {
                "link": link, "user_id": user_id, "asked_at": self.clock.now(),
                "answered": False, "ok": None, "error": None, "charge_id": None,
            }  # fmt: skip
            self._push(
                {
                    "pre_checkout_query": {
                        "id": query_id,
                        "from": dict(user),
                        "currency": "XTR",
                        "total_amount": invoice.amount,
                        "invoice_payload": invoice.payload,
                    }
                }
            )
            return query_id

    def _charge(
        self, user_id: int, invoice: FakeInvoice, *, first: bool, deliver: bool = True
    ) -> FakeCharge:
        now = self.clock.now()
        key = (user_id, invoice.payload)
        expires: float | None = None
        if invoice.period:
            running = self.star_subscriptions.get(key)
            start = max(now, running["expires"]) if running and not first else now
            expires = start + invoice.period
        charge = FakeCharge(
            id=f"ch{len(self.charges) + 1:05d}u{user_id}", user_id=user_id,
            payload=invoice.payload, amount=invoice.amount, date=now, period=invoice.period,
            first=first, expires=expires,
        )  # fmt: skip
        self.charges[charge.id] = charge
        if invoice.period:
            running = self.star_subscriptions.setdefault(
                key, {"first_charge": charge.id, "canceled": False, "link": invoice.link}
            )
            running["expires"] = expires
            if first:
                running.update(first_charge=charge.id, canceled=False)
        source: dict[str, Any] = {
            "type": "user",
            "transaction_type": "invoice_payment",
            "user": dict(self._user(user_id)),
            "invoice_payload": invoice.payload,
        }
        if invoice.period:
            source["subscription_period"] = invoice.period
        self.star_transactions.append(
            {"id": charge.id, "amount": charge.amount, "date": int(now), "source": source}
        )
        if deliver:
            payment: dict[str, Any] = {
                "currency": "XTR",
                "total_amount": charge.amount,
                "invoice_payload": charge.payload,
                "telegram_payment_charge_id": charge.id,
                "provider_payment_charge_id": "",
            }
            if invoice.period:
                payment["subscription_expiration_date"] = int(expires or 0)
                payment["is_recurring"] = True
                if first:
                    payment["is_first_recurring"] = True
            self._service_message(user_id, {"successful_payment": payment})
        return charge

    def _service_message(self, user_id: int, body: dict[str, Any]) -> None:
        chat = self._chat(user_id)
        stored = self._store(chat, from_bot=False, user_id=user_id, text="")
        self._push(
            {
                "message": {
                    "message_id": stored.message_id,
                    "date": int(stored.date),
                    "chat": self._chat_json(chat),
                    "from": dict(self._user(user_id)),
                    **body,
                }
            }
        )

    def renew(self, user_id: int, payload: str, *, deliver: bool = True) -> str:
        """Telegram charges a plan again. With ``deliver`` off the bot is not told, as
        when it was not running: the charge is then only in the list of transactions."""
        with self._cond:
            running = self.star_subscriptions[(user_id, payload)]
            invoice = self.invoices[running["link"]]
            return self._charge(user_id, invoice, first=False, deliver=deliver).id

    def subscription_event(self, user_id: int, payload: str, state: str) -> None:
        """A plan was cancelled ("canceled"), turned back on ("active"), or a renewal
        failed ("failed")."""
        with self._cond:
            running = self.star_subscriptions.get((user_id, payload))
            if running is not None:
                running["canceled"] = state != "active"
            self._push(
                {
                    "subscription": {
                        "user": dict(self._user(user_id)),
                        "invoice_payload": payload,
                        "state": state,
                    }
                }
            )

    def refund_from_telegram(self, charge_id: str, *, deliver: bool = True) -> None:
        """A payment is taken back from Telegram's side."""
        with self._cond:
            self._refund(self.charges[charge_id], deliver=deliver)

    def _refund(self, charge: FakeCharge, *, deliver: bool = True) -> None:
        charge.refunded = True
        self.star_transactions.append(
            {
                "id": charge.id,
                "amount": charge.amount,
                "date": int(self.clock.now()),
                "receiver": {
                    "type": "user",
                    "transaction_type": "invoice_payment",
                    "user": dict(self._user(charge.user_id)),
                    "invoice_payload": charge.payload,
                },
            }
        )
        if deliver:
            self._service_message(
                charge.user_id,
                {
                    "refunded_payment": {
                        "currency": "XTR",
                        "total_amount": charge.amount,
                        "invoice_payload": charge.payload,
                        "telegram_payment_charge_id": charge.id,
                    }
                },
            )

    # -- inspection ----------------------------------------------------------------

    def bot_messages(self, chat_id: int) -> list[FakeMessage]:
        with self._lock:
            chat = self.chats.get(chat_id)
            if chat is None:
                return []
            return [
                m
                for m in sorted(chat.messages.values(), key=lambda m: m.message_id)
                if m.from_bot and not m.deleted and m.only_for is None
            ]

    def texts(self, chat_id: int) -> list[str]:
        return [m.text for m in self.bot_messages(chat_id)]

    def last_bot_message(self, chat_id: int) -> FakeMessage | None:
        messages = self.bot_messages(chat_id)
        return messages[-1] if messages else None

    def everything_shown(self, chat_id: int) -> str:
        """Every text the bot ever showed in a chat, including text later edited away."""
        with self._lock:
            chat = self.chats.get(chat_id)
            if chat is None:
                return ""
            parts: list[str] = []
            for message in sorted(chat.messages.values(), key=lambda m: m.message_id):
                if message.from_bot:
                    parts.extend(message.history)
                    parts.append(message.text)
                    parts.extend(b.get("text", "") for b in message.buttons())
            return "\n".join(parts)

    def count_calls(self, method: str) -> int:
        with self._lock:
            return sum(1 for name, _ in self.calls if name == method)

    def pending_updates(self) -> int:
        with self._lock:
            return len(self._updates)

    # -- the Bot API ---------------------------------------------------------------

    def call(
        self, method: str, params: Mapping[str, Any] | None = None, *, timeout: float = 15.0
    ) -> Any:
        args = copy.deepcopy(dict(params or {}))
        # The marks a date carries inside the game are never sent as they are: by now a
        # date is Telegram's own tag, or its words. One that got this far is a fault.
        sent = json.dumps(args, ensure_ascii=False, default=str)
        assert not re.search("[\ue000-\ue002]", sent), f"{method}: a date's marks were sent"
        with self._cond:
            self.calls.append((method, args))
            fault = self._faults.get(method)
            mode = fault.popleft() if fault else None
            if mode == "timeout_before":
                raise TelegramTimeout(method)
            if mode == "unreachable":
                raise TelegramUnreachable(method, "test")
            if mode == "server":
                raise TelegramError(method, 500, "Internal Server Error")
            if mode == "conflict":
                raise TelegramError(
                    method, 409,
                    "Conflict: terminated by other getUpdates request; make sure that only "
                    "one bot instance is running",
                )  # fmt: skip
            if mode == "unauthorized":
                raise TelegramError(method, 401, "Unauthorized")
            if mode and mode.startswith("flood:"):
                seconds = float(mode.split(":", 1)[1])
                raise TelegramError(
                    method, 429, f"Too Many Requests: retry after {seconds:g}", retry_after=seconds
                )
            handler = getattr(self, f"_m_{method}", None)
            if handler is None:
                raise TelegramError(method, 404, "Not Found: method not found")
            result = handler(args)
            if mode == "timeout_after":
                raise TelegramTimeout(method)
            return copy.deepcopy(result)

    def _m_getMe(self, args: dict[str, Any]) -> dict[str, Any]:
        return dict(self.me)

    def _m_getUpdates(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        offset = int(args.get("offset") or 0)
        limit = int(args.get("limit") or 100)
        timeout = float(args.get("timeout") or 0)
        self._updates = [u for u in self._updates if u["update_id"] >= offset]
        if not self._updates and timeout > 0:
            self._cond.wait(timeout=min(timeout, self.long_poll_cap))
            self._updates = [u for u in self._updates if u["update_id"] >= offset]
        return list(self._updates[:limit])

    def _m_sendMessage(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "sendMessage")
        text = self._check_text(args, "sendMessage")
        markup = self._check_markup(args.get("reply_markup"), "sendMessage")
        reply_to = (args.get("reply_parameters") or {}).get("message_id")
        only_for = self._ephemeral_receiver(chat, args)
        message = self._store(
            chat, from_bot=True, user_id=self.me["id"], text=text, reply_markup=markup,
            reply_to=reply_to,
        )  # fmt: skip
        message.only_for = only_for
        return self._message_json(message)

    def _ephemeral_receiver(self, chat: FakeChat, args: dict[str, Any]) -> int | None:
        """Who alone is shown a message sent with ``ephemeral_message_parameters`` (Bot
        API 10.2 to 10.4), held to Telegram's rule: only as a reply to what that member
        has just done, a button pressed or an ephemeral message sent, within 15 seconds."""
        asked = args.get("ephemeral_message_parameters")
        if not asked:
            return None
        late = TelegramError("sendMessage", 400, "Bad Request: EPHEMERAL_MESSAGE_EXPIRED")
        if not self.knows_ephemeral:
            raise TelegramError("sendMessage", 400, "Bad Request: unsupported parameter")
        now = self.clock.now()
        if asked.get("callback_query_id") and asked.get("receiver_user_id") is None:
            who, when = self._tapped_at.get(str(asked["callback_query_id"]), (0, -1e9))
            if now - when > 15:
                raise late
            return who
        receiver = int(asked.get("receiver_user_id") or 0)
        answered = (args.get("reply_parameters") or {}).get("ephemeral_message_id")
        asked_in = chat.messages.get(int(answered or 0))
        if asked_in is None or asked_in.only_for != receiver or asked_in.from_bot:
            raise TelegramError("sendMessage", 400, "Bad Request: EPHEMERAL_MESSAGE_INVALID")
        if now - asked_in.date > 15:
            raise late
        return receiver

    def private_messages(self, chat_id: int, user_id: int) -> list[FakeMessage]:
        """What the bot has shown this one member of a chat and nobody else."""
        with self._lock:
            chat = self.chats.get(chat_id)
            found = chat.messages.values() if chat else ()
            return [
                m for m in sorted(found, key=lambda m: m.message_id)
                if m.from_bot and not m.deleted and m.only_for == user_id
            ]  # fmt: skip

    def _check_rich(self, args: dict[str, Any], method: str) -> tuple[str, bool]:
        """A rich message's HTML, held to what Telegram takes (Bot API 10.1 and 10.2), and
        whether a picture stands in it. Every picture it names has to be handed over, and
        nothing may be handed over that it does not name."""
        if not self.knows_rich:
            raise TelegramError(method, 400, "Bad Request: message text is empty")
        rich = args.get("rich_message") or {}
        html = rich.get("html")
        if not isinstance(html, str) or not html.strip():
            raise TelegramError(method, 400, "Bad Request: RICH_MESSAGE_EMPTY")
        if len(html.encode("utf-8")) > MAX_RICH:
            raise TelegramError(method, 400, "Bad Request: RICH_MESSAGE_TOO_LONG")
        try:
            check_html(html, _RICH_TAGS)
        except TelegramError as exc:
            raise TelegramError(method, exc.code, exc.description) from None
        named = set(re.findall(r"tg://photo\?id=([A-Za-z0-9_-]{1,64})", html))
        handed = {str(item.get("id")) for item in rich.get("media") or []}
        if named != handed:
            raise TelegramError(method, 400, "Bad Request: RICH_MESSAGE_MEDIA_INVALID")
        for item in rich.get("media") or []:
            source = str((item.get("media") or {}).get("media") or "")
            if source.startswith("attach://") and source[len("attach://") :] not in args:
                raise TelegramError(method, 400, "Bad Request: RICH_MESSAGE_MEDIA_INVALID")
        return html, bool(named)

    def _m_sendRichMessage(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "sendRichMessage")
        html, pictured = self._check_rich(args, "sendRichMessage")
        markup = self._check_markup(args.get("reply_markup"), "sendRichMessage")
        message = self._store(
            chat, from_bot=True, user_id=self.me["id"], text=html, reply_markup=markup
        )
        message.rich, message.pictured = True, pictured
        return self._message_json(message)

    def _m_editMessageText(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "editMessageText")
        message = chat.messages.get(int(args.get("message_id", 0)))
        if message is None or message.deleted or not message.from_bot:
            raise TelegramError("editMessageText", 400, "Bad Request: message to edit not found")
        if "rich_message" in args:
            html, pictured = self._check_rich(args, "editMessageText")
            if not message.rich and not self.rich_from_plain:
                # It is not written down whether a plain message may become a rich one.
                raise TelegramError("editMessageText", 400, "Bad Request: MESSAGE_TYPE_INVALID")
            markup = self._check_markup(args.get("reply_markup"), "editMessageText")
            media = repr((args.get("rich_message") or {}).get("media") or [])
            if (message.text, message.reply_markup or None, message.rich_media) == (
                html, markup or None, media,
            ):  # fmt: skip
                raise TelegramError("editMessageText", 400, "Bad Request: message is not modified")
            message.history.append(message.text)
            message.text, message.reply_markup, message.rich_media = html, markup, media
            message.rich, message.pictured = True, pictured
            return self._message_json(message)
        text = self._check_text(args, "editMessageText")
        markup = self._check_markup(args.get("reply_markup"), "editMessageText")
        if message.text == text and (message.reply_markup or None) == (markup or None):
            raise TelegramError(
                "editMessageText",
                400,
                "Bad Request: message is not modified: specified new message content and "
                "reply markup are exactly the same as a current content and reply markup",
            )
        message.history.append(message.text)
        message.text = text
        message.reply_markup = markup
        return self._message_json(message)

    def _m_editMessageReplyMarkup(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "editMessageReplyMarkup")
        message = chat.messages.get(int(args.get("message_id", 0)))
        if message is None or message.deleted or not message.from_bot:
            raise TelegramError(
                "editMessageReplyMarkup", 400, "Bad Request: message to edit not found"
            )
        markup = self._check_markup(args.get("reply_markup"), "editMessageReplyMarkup")
        if (message.reply_markup or None) == (markup or None):
            raise TelegramError(
                "editMessageReplyMarkup", 400, "Bad Request: message is not modified"
            )
        message.reply_markup = markup
        return self._message_json(message)

    def _m_deleteMessage(self, args: dict[str, Any]) -> bool:
        chat = self._chat_for_send(args, "deleteMessage")
        message = chat.messages.get(int(args.get("message_id", 0)))
        if message is None or message.deleted:
            raise TelegramError("deleteMessage", 400, "Bad Request: message to delete not found")
        message.deleted = True
        return True

    def _file(self, method: str, name: str, value: Any) -> tuple[str, str]:
        """What a file parameter is, as Telegram reads it: an upload, an address it can
        fetch, or a file id it gave out earlier. Returns (what was sent, its file id)."""
        if isinstance(value, Upload):
            if not value.data:
                raise TelegramError(method, 400, "Bad Request: file must be non-empty")
            sent = f"upload:{value.filename}"
        else:
            sent = str(value or "")
            if not sent:
                raise TelegramError(method, 400, f"Bad Request: there is no {name} in the request")
            if not sent.startswith(("http://", "https://")) and sent not in self.files:
                raise TelegramError(
                    method, 400, "Bad Request: wrong file identifier/HTTP URL specified"
                )
        if sent in self.files:
            return sent, sent  # a file id sends the same file again
        file_id = (
            "file-" + hashlib.sha256(f"{name}:{sent}:{len(self.files)}".encode()).hexdigest()[:24]
        )
        self.files.add(file_id)
        # What Telegram then holds: the upload itself, or what it fetched from the address.
        self.file_data[file_id] = (
            value.data if isinstance(value, Upload) else b"fetched from " + sent.encode()
        )
        return sent, file_id

    def _m_getFile(self, args: dict[str, Any]) -> dict[str, Any]:
        file_id = str(args.get("file_id") or "")
        if file_id not in self.file_data:
            raise TelegramError("getFile", 400, "Bad Request: invalid file_id")
        return {
            "file_id": file_id,
            "file_unique_id": file_id[-12:],
            "file_size": len(self.file_data[file_id]),
            "file_path": f"sent/{file_id}",
        }

    def download(self, path: str, *, timeout: float = 30.0) -> bytes:
        """What `getFile` gave a path for, as the real client fetches it."""
        with self._lock:
            data = self.file_data.get(path.removeprefix("sent/"))
        if data is None or not path.startswith("sent/"):
            raise TelegramError("download", 404, "Not Found")
        return data

    def _send_file(self, method: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, method)
        sent, file_id = self._file(method, name, args.get(name))
        caption = str(args.get("caption") or "")
        if caption and args.get("parse_mode") == "HTML":
            check_html(caption)
        message = self._store(
            chat, from_bot=True, user_id=self.me["id"], text=caption,
            photo=sent if name == "photo" else None,
        )  # fmt: skip
        message.media = f"{name}:{sent}"
        body = self._message_json(message)
        body[name] = [{"file_id": file_id}] if name == "photo" else {"file_id": file_id}
        return body

    def _m_sendWidget(self, args: dict[str, Any]) -> dict[str, Any]:
        """A message that holds a small drawing (Bot API 10.4), held to Telegram's limits."""
        if not self.knows_widgets:
            raise TelegramError("sendWidget", 404, "Not Found: method not found")
        if not self.takes_widgets:
            raise TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED")
        chat = self._chat_for_send(args, "sendWidget")
        if chat.type != "private":
            raise TelegramError("sendWidget", 400, "Bad Request: WIDGET_CHAT_INVALID")
        html = str(args.get("html") or "")
        packed = len(zlib.compress(html.encode("utf-8"), 9))
        if not html or "\x00" in html:
            raise TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_HTML_INVALID")
        if len(html.encode("utf-8")) > 32_768 or packed > 4_096:
            raise TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_TOO_LARGE")
        state = {key: str(args.get(key) or "") for key in ("public_data", "chat_data")}
        if any(len(value.encode("utf-8")) > 1_024 for value in state.values()):
            raise TelegramError("sendWidget", 400, "Bad Request: WIDGET_DATA_TOO_LONG")
        caption = str(args.get("caption") or "")
        if caption and args.get("parse_mode") == "HTML":
            check_html(caption)
        if len(caption) > 1_024:
            raise TelegramError("sendWidget", 400, "Bad Request: message caption is too long")
        markup = self._check_markup(args.get("reply_markup"), "sendWidget")
        message = self._store(
            chat, from_bot=True, user_id=self.me["id"], text=caption, reply_markup=markup
        )
        message.widget = {"html": html, "height": args.get("height"), **state}
        return {**self._message_json(message), "widget": dict(message.widget)}

    def _m_editMessageMedia(self, args: dict[str, Any]) -> dict[str, Any]:
        """A sent picture made into a photo that moves (a "live photo", Bot API 10.0): the
        picture by the name Telegram gave it, and the moving half as a file of at most ten
        megabytes. Nothing else is edited this way here."""
        chat = self._chat_for_send(args, "editMessageMedia")
        message = chat.messages.get(int(args.get("message_id", 0)))
        if message is None or message.deleted or not message.from_bot or not message.photo:
            raise TelegramError("editMessageMedia", 400, "Bad Request: message to edit not found")
        media = args.get("media") or {}
        if media.get("type") != "live_photo" or not self.knows_live_photos:
            raise TelegramError("editMessageMedia", 400, "Bad Request: MEDIA_TYPE_INVALID")
        if media.get("photo") not in self.files:
            raise TelegramError("editMessageMedia", 400, "Bad Request: wrong file identifier")
        clip = args.get(str(media.get("media") or "").removeprefix("attach://"))
        if not isinstance(clip, Upload) or not clip.data:
            raise TelegramError("editMessageMedia", 400, "Bad Request: MEDIA_EMPTY")
        if len(clip.data) > 10 * 1024 * 1024:
            raise TelegramError("editMessageMedia", 413, "Request Entity Too Large")
        message.media = f"live_photo:{message.photo}+upload:{clip.filename}"
        return self._message_json(message)

    def _m_sendPhoto(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._send_file("sendPhoto", "photo", args)

    def _m_sendVideo(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._send_file("sendVideo", "video", args)

    def _m_sendVoice(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._send_file("sendVoice", "voice", args)

    def _m_sendDocument(self, args: dict[str, Any]) -> dict[str, Any]:
        value = args.get("document")
        body = self._send_file("sendDocument", "document", args)
        if isinstance(value, Upload):
            self.documents[int(body["message_id"])] = (value.filename, value.data)
        return body

    def _m_answerCallbackQuery(self, args: dict[str, Any]) -> bool:
        self.callback_answers[str(args.get("callback_query_id"))] = args
        return True

    def _m_sendChatAction(self, args: dict[str, Any]) -> bool:
        self._chat_for_send(args, "sendChatAction")
        return True

    def _m_pinChatMessage(self, args: dict[str, Any]) -> bool:
        chat = self._chat_for_send(args, "pinChatMessage")
        chat.pinned = int(args.get("message_id", 0))
        return True

    def _m_setMySettings(self, args: dict[str, Any]) -> bool:
        """A bot changing its own settings (Bot API 10.5). What is not named stays."""
        known = ("can_join_groups", "can_read_all_group_messages", "has_topics_enabled",
                 "supports_inline_queries", "supports_guest_queries")  # fmt: skip
        unknown = sorted(set(args) - set(known))
        if unknown:
            raise TelegramError("setMySettings", 400, f"Bad Request: unknown setting {unknown[0]}")
        for name, value in args.items():
            self.me[name] = bool(value)
        self.privacy_mode = not self.me["can_read_all_group_messages"]
        return True

    def _m_setMyCommands(self, args: dict[str, Any]) -> bool:
        scope = str((args.get("scope") or {}).get("type", "default"))
        commands = [dict(command) for command in args.get("commands") or []]
        if not self.knows_ephemeral:
            for command in commands:  # a field an older Telegram does not know is dropped
                command.pop("is_ephemeral", None)
        self.commands[scope] = commands
        return True

    # -- what a bot says of itself: its picture and its two texts ------------------------------

    def _m_setMyProfilePhoto(self, args: dict[str, Any]) -> bool:
        photo = args.get("photo")
        if isinstance(photo, str):
            photo = json.loads(photo)
        if not isinstance(photo, dict) or photo.get("type") != "static":
            raise TelegramError("setMyProfilePhoto", 400, "Bad Request: photo must be static")
        named = str(photo.get("photo") or "")
        sent = args.get(named.removeprefix("attach://")) if named.startswith("attach://") else None
        # A profile picture is always a new file, never one sent before, and a JPEG.
        if not isinstance(sent, Upload) or not sent.data.startswith(b"\xff\xd8\xff"):
            raise TelegramError(
                "setMyProfilePhoto", 400, "Bad Request: wrong file identifier/HTTP URL specified"
            )
        self.profile_photo = sent.data
        return True

    def _m_setMyDescription(self, args: dict[str, Any]) -> bool:
        words = str(args.get("description") or "")
        if len(words) > 512:
            raise TelegramError("setMyDescription", 400, "Bad Request: description is too long")
        self.description = words
        return True

    def _m_setMyShortDescription(self, args: dict[str, Any]) -> bool:
        words = str(args.get("short_description") or "")
        if len(words) > 120:
            raise TelegramError(
                "setMyShortDescription", 400, "Bad Request: short description is too long"
            )
        self.short_description = words
        return True

    def _m_getMyDescription(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"description": self.description}

    def _m_getMyShortDescription(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"short_description": self.short_description}

    def _m_getMyCommands(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        scope = str((args.get("scope") or {}).get("type", "default"))
        return list(self.commands.get(scope, []))

    def _m_getWebhookInfo(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"url": self.webhook_url, "pending_update_count": len(self._updates)}

    # -- the Bot API: Stars ----------------------------------------------------------------

    def _m_createInvoiceLink(self, args: dict[str, Any]) -> str:
        method = "createInvoiceLink"
        title, description = str(args.get("title") or ""), str(args.get("description") or "")
        payload, prices = str(args.get("payload") or ""), args.get("prices") or []
        period = args.get("subscription_period")
        if not 1 <= len(title) <= 32:
            raise TelegramError(method, 400, "Bad Request: INVOICE_TITLE_INVALID")
        if not 1 <= len(description) <= 255:
            raise TelegramError(method, 400, "Bad Request: INVOICE_DESCRIPTION_INVALID")
        if not 1 <= len(payload.encode("utf-8")) <= 128:
            raise TelegramError(method, 400, "Bad Request: INVOICE_PAYLOAD_INVALID")
        if args.get("currency") != "XTR" or args.get("provider_token") not in ("", None):
            raise TelegramError(method, 400, "Bad Request: CURRENCY_INVALID")
        if len(prices) != 1 or int(prices[0].get("amount", 0)) < 1:
            raise TelegramError(method, 400, "Bad Request: STARS_INVOICE_INVALID")
        amount = int(prices[0]["amount"])
        if period is not None and (int(period) != STARS_PERIOD or amount > 10_000):
            raise TelegramError(method, 400, "Bad Request: SUBSCRIPTION_PERIOD_INVALID")
        link = f"https://t.me/$fake{len(self.invoices) + 1}"
        self.invoices[link] = FakeInvoice(
            link, title, description, payload, amount, int(period) if period else None
        )
        return link

    def _m_answerPreCheckoutQuery(self, args: dict[str, Any]) -> bool:
        method = "answerPreCheckoutQuery"
        checkout = self.checkouts.get(str(args.get("pre_checkout_query_id")))
        if checkout is None or checkout["answered"]:
            raise TelegramError(method, 400, "Bad Request: query ID is invalid")
        if self.clock.now() - checkout["asked_at"] > CHECKOUT_SECONDS:
            checkout.update(answered=True, ok=False, error="too late")
            raise TelegramError(
                method, 400, "Bad Request: query is too old and response timeout expired"
            )
        ok = bool(args.get("ok"))
        if not ok and not str(args.get("error_message") or "").strip():
            raise TelegramError(method, 400, "Bad Request: error_message is required")
        checkout.update(answered=True, ok=ok, error=args.get("error_message"))
        if ok:
            invoice = self.invoices[checkout["link"]]
            charge = self._charge(int(checkout["user_id"]), invoice, first=True)
            checkout["charge_id"] = charge.id
        return True

    def _m_refundStarPayment(self, args: dict[str, Any]) -> bool:
        charge = self.charges.get(str(args.get("telegram_payment_charge_id")))
        if charge is None or charge.user_id != int(args.get("user_id", 0)):
            raise TelegramError("refundStarPayment", 400, "Bad Request: CHARGE_NOT_FOUND")
        if charge.refunded:
            raise TelegramError("refundStarPayment", 400, "Bad Request: CHARGE_ALREADY_REFUNDED")
        self._refund(charge)
        return True

    def _m_editUserStarSubscription(self, args: dict[str, Any]) -> bool:
        charge = self.charges.get(str(args.get("telegram_payment_charge_id")))
        if charge is None or charge.user_id != int(args.get("user_id", 0)) or not charge.period:
            raise TelegramError("editUserStarSubscription", 400, "Bad Request: CHARGE_NOT_FOUND")
        running = self.star_subscriptions.get((charge.user_id, charge.payload))
        if running is not None:
            running["canceled"] = bool(args.get("is_canceled"))
        return True

    def _m_getStarTransactions(self, args: dict[str, Any]) -> dict[str, Any]:
        offset, limit = int(args.get("offset") or 0), int(args.get("limit") or 100)
        if not 1 <= limit <= 100:
            raise TelegramError("getStarTransactions", 400, "Bad Request: LIMIT_INVALID")
        return {"transactions": self.star_transactions[offset : offset + limit]}

    def _m_getMyStarBalance(self, args: dict[str, Any]) -> dict[str, Any]:
        taken = sum(c.amount for c in self.charges.values() if not c.refunded)
        return {"amount": taken, "nanostar_amount": 0}

    # -- internals -----------------------------------------------------------------

    def _chat(self, chat_id: int) -> FakeChat:
        chat = self.chats.get(chat_id)
        if chat is None:
            raise KeyError(f"no such chat in the fake: {chat_id}")
        return chat

    def _user(self, user_id: int) -> dict[str, Any]:
        user = self.users.get(user_id)
        if user is None:
            raise KeyError(f"no such user in the fake: {user_id}")
        return user

    def _chat_for_send(self, args: dict[str, Any], method: str) -> FakeChat:
        chat = self.chats.get(int(args.get("chat_id", 0)))
        if chat is None:
            raise TelegramError(method, 400, "Bad Request: chat not found")
        if chat.blocked:
            raise TelegramError(method, 403, "Forbidden: bot was blocked by the user")
        return chat

    def _check_text(self, args: dict[str, Any], method: str) -> str:
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            raise TelegramError(method, 400, "Bad Request: message text is empty")
        if len(text) > MAX_TEXT:
            raise TelegramError(method, 400, "Bad Request: message is too long")
        if args.get("parse_mode") == "HTML":
            try:
                check_html(text)
            except TelegramError as exc:
                raise TelegramError(method, exc.code, exc.description) from None
        return text

    def _check_markup(self, markup: Any, method: str) -> dict[str, Any] | None:
        if not markup:
            return None
        rows = markup.get("inline_keyboard")
        if rows is None:
            return dict(markup)
        for row in rows:
            for item in row:
                if not str(item.get("text", "")).strip():
                    raise TelegramError(method, 400, "Bad Request: button text is empty")
                data = item.get("callback_data")
                if data is not None and not 1 <= len(str(data).encode("utf-8")) <= 64:
                    raise TelegramError(method, 400, "Bad Request: BUTTON_DATA_INVALID")
                kinds = [kind for kind in BUTTON_KINDS if kind in item]
                if len(kinds) != 1:
                    # A button is of exactly one kind; one of none is "a text button".
                    raise TelegramError(
                        method, 400,
                        "Bad Request: text buttons are unallowed in the inline keyboard",
                    )  # fmt: skip
                if "disabled" in item and not self.knows_disabled_buttons:
                    raise TelegramError(
                        method, 400,
                        "Bad Request: text buttons are unallowed in the inline keyboard",
                    )  # fmt: skip
                if item.get("style", "primary") not in ("primary", "success", "danger"):
                    raise TelegramError(method, 400, "Bad Request: BUTTON_STYLE_INVALID")
        return dict(markup)

    def _store(
        self,
        chat: FakeChat,
        *,
        from_bot: bool,
        user_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        photo: str | None = None,
        reply_to: int | None = None,
    ) -> FakeMessage:
        message = FakeMessage(
            message_id=chat.next_message_id,
            chat_id=chat.id,
            from_bot=from_bot,
            user_id=user_id,
            text=text,
            reply_markup=reply_markup,
            photo=photo,
            reply_to=reply_to,
            date=self.clock.now(),
        )
        chat.next_message_id += 1
        chat.messages[message.message_id] = message
        return message

    def _chat_json(self, chat: FakeChat) -> dict[str, Any]:
        out: dict[str, Any] = {"id": chat.id, "type": chat.type}
        if chat.title:
            out["title"] = chat.title
        return out

    def _message_json(self, message: FakeMessage) -> dict[str, Any]:
        sender = dict(self.me) if message.from_bot else dict(self.users[message.user_id])
        out: dict[str, Any] = {
            "message_id": message.message_id,
            "date": int(message.date),
            "chat": self._chat_json(self.chats[message.chat_id]),
            "from": sender,
        }
        if message.photo:
            out["photo"] = [{"file_id": f"file-{message.message_id}", "width": 768, "height": 768}]
            if message.text:
                out["caption"] = message.text
        else:
            out["text"] = message.text
        if message.reply_markup:
            out["reply_markup"] = message.reply_markup
        if message.only_for is not None:
            out["ephemeral_message_id"] = message.message_id
            if message.from_bot:
                out["receiver_user"] = dict(self.users[message.only_for])
        return out

    def _push(self, body: dict[str, Any]) -> dict[str, Any]:
        update = {"update_id": self._next_update_id, **body}
        self._next_update_id += 1
        self._updates.append(update)
        self._cond.notify_all()
        return copy.deepcopy(update)
