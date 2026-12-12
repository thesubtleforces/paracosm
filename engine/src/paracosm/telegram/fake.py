"""An in-memory Telegram for tests, the drill and terminal play.

It behaves like the real Bot API where that matters to the engine: empty text is refused,
unescaped markup is refused, an unchanged edit is refused, and a call can be made to time
out before or after it is applied. A turn that would have gone out blank or twice on
Telegram fails here first.
"""

from __future__ import annotations

import copy
import re
import threading
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.telegram.client import TelegramError, TelegramTimeout, TelegramUnreachable

MAX_TEXT = 4096
_ALLOWED_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del",
    "code", "pre", "a", "blockquote", "tg-spoiler", "span", "tg-emoji",
}  # fmt: skip
_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^<>]*)?)>")


def check_html(text: str) -> None:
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
        if name not in _ALLOWED_TAGS:
            raise TelegramError(
                "sendMessage", 400, "Bad Request: can't parse entities: unsupported start tag"
            )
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

    def buttons(self) -> list[dict[str, Any]]:
        rows = (self.reply_markup or {}).get("inline_keyboard", [])
        return [button for row in rows for button in row]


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
        answer), ``unreachable``, ``server``, ``flood:<seconds>``.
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
    ) -> dict[str, Any] | None:
        """A person sends a message. Returns the update, or None if privacy mode hid it."""
        with self._cond:
            chat = self._chat(chat_id)
            user = self._user(user_id)
            msg = self._store(chat, from_bot=False, user_id=user_id, text=text, reply_to=reply_to)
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

    def user_taps(self, chat_id: int, user_id: int, message_id: int, data: str) -> dict[str, Any]:
        with self._cond:
            chat = self._chat(chat_id)
            user = self._user(user_id)
            message = chat.messages[message_id]
            callback_id = f"cb{self._next_callback_id}"
            self._next_callback_id += 1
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

    # -- inspection ----------------------------------------------------------------

    def bot_messages(self, chat_id: int) -> list[FakeMessage]:
        with self._lock:
            chat = self.chats.get(chat_id)
            if chat is None:
                return []
            return [
                m
                for m in sorted(chat.messages.values(), key=lambda m: m.message_id)
                if m.from_bot and not m.deleted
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
        message = self._store(
            chat, from_bot=True, user_id=self.me["id"], text=text, reply_markup=markup,
            reply_to=reply_to,
        )  # fmt: skip
        return self._message_json(message)

    def _m_editMessageText(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "editMessageText")
        message = chat.messages.get(int(args.get("message_id", 0)))
        if message is None or message.deleted or not message.from_bot:
            raise TelegramError("editMessageText", 400, "Bad Request: message to edit not found")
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

    def _m_sendPhoto(self, args: dict[str, Any]) -> dict[str, Any]:
        chat = self._chat_for_send(args, "sendPhoto")
        photo = str(args.get("photo") or "")
        if not photo:
            raise TelegramError("sendPhoto", 400, "Bad Request: there is no photo in the request")
        caption = str(args.get("caption") or "")
        if caption and args.get("parse_mode") == "HTML":
            check_html(caption)
        message = self._store(chat, from_bot=True, user_id=self.me["id"], text=caption, photo=photo)
        return self._message_json(message)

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

    def _m_setMyCommands(self, args: dict[str, Any]) -> bool:
        return True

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
        return out

    def _push(self, body: dict[str, Any]) -> dict[str, Any]:
        update = {"update_id": self._next_update_id, **body}
        self._next_update_id += 1
        self._updates.append(update)
        self._cond.notify_all()
        return copy.deepcopy(update)
