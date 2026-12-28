"""Turn a Telegram update into something the engine can act on.

Two rules from July are enforced here and nowhere else:

- The chat id and the user id are read from the update being handled. Nothing is
  remembered from an earlier message, and no model is ever asked which chat this is.
- In a group, only what is addressed to the bot gets through: a command, a button tap,
  or a reply to one of the bot's own messages. Everything else is dropped unread and
  unstored, whether or not Telegram's privacy mode is doing its job.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

MAX_TEXT_IN = 1200  # characters of a typed action the engine will read
_COMMAND_RE = re.compile(
    r"^/([A-Za-z][A-Za-z0-9_]{0,31})(?:@([A-Za-z0-9_]{3,}))?(?:\s+(.*))?$", re.S
)
_START_PAYLOAD_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NON_TEXT = ("voice", "audio", "photo", "video", "video_note", "sticker", "document", "animation")


@dataclass(frozen=True)
class Routed:
    """The engine's view of one update."""

    update_id: int
    kind: str  # action | fast | service | drop
    reason: str = ""
    chat_id: int | None = None
    chat_type: str | None = None  # private | group
    user_id: int | None = None
    user_name: str | None = None
    action_kind: str | None = None  # start | tap | typed | command
    text: str = ""
    data: Mapping[str, Any] = field(default_factory=dict)
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_group(self) -> bool:
        return self.chat_type == "group"


def _chat_type(chat: Mapping[str, Any]) -> str:
    return "private" if chat.get("type") == "private" else "group"


def _user_name(user: Mapping[str, Any]) -> str | None:
    name = str(user.get("first_name") or "").strip()
    return name or None


def route(update: Mapping[str, Any], *, bot_id: int, bot_username: str) -> Routed:
    update_id = int(update.get("update_id", 0))

    if "pre_checkout_query" in update:
        query = update["pre_checkout_query"]
        user = query.get("from") or {}
        return Routed(
            update_id, "fast", "pre_checkout", user_id=user.get("id"),
            user_name=_user_name(user), data={"query": dict(query)}, raw=update,
        )  # fmt: skip

    if "subscription" in update:
        return Routed(
            update_id, "fast", "subscription", data={"event": dict(update["subscription"])},
            raw=update,
        )  # fmt: skip

    if "my_chat_member" in update:
        change = update["my_chat_member"]
        chat = change.get("chat") or {}
        user = change.get("from") or {}
        return Routed(
            update_id, "service", "membership", chat_id=chat.get("id"),
            chat_type=_chat_type(chat), user_id=user.get("id"),
            data={"status": (change.get("new_chat_member") or {}).get("status")}, raw=update,
        )  # fmt: skip

    if "callback_query" in update:
        return _route_callback(update_id, update["callback_query"], update)

    if "message" in update:
        return _route_message(update_id, update["message"], update, bot_id, bot_username)

    return Routed(update_id, "drop", "unhandled_update_type", raw=update)


def _tapped(message: Mapping[str, Any], data: str) -> str:
    """The words on the button that was tapped, as the message itself shows them."""
    rows = (message.get("reply_markup") or {}).get("inline_keyboard") or []
    for row in rows:
        for item in row:
            if isinstance(item, Mapping) and data and item.get("callback_data") == data:
                return str(item.get("text") or "")
    return ""


def _route_callback(update_id: int, query: Mapping[str, Any], update: Mapping[str, Any]) -> Routed:
    user = query.get("from") or {}
    message = query.get("message") or {}
    chat = message.get("chat") or {}
    if not chat or user.get("id") is None:
        return Routed(update_id, "drop", "callback_without_chat", raw=update)
    return Routed(
        update_id,
        "action",
        chat_id=int(chat["id"]),
        chat_type=_chat_type(chat),
        user_id=int(user["id"]),
        user_name=_user_name(user),
        action_kind="tap",
        data={
            "callback_id": str(query.get("id", "")),
            "data": str(query.get("data", "")),
            "message_id": message.get("message_id"),
            "tapped": _tapped(message, str(query.get("data", ""))),
            # A button under an answer only this player was shown (Bot API 10.2).
            "ephemeral": message.get("ephemeral_message_id"),
        },
        raw=update,
    )


def _route_message(
    update_id: int,
    message: Mapping[str, Any],
    update: Mapping[str, Any],
    bot_id: int,
    bot_username: str,
) -> Routed:
    chat = message.get("chat") or {}
    if chat.get("id") is None:
        return Routed(update_id, "drop", "message_without_chat", raw=update)
    chat_id = int(chat["id"])
    chat_type = _chat_type(chat)

    if "migrate_to_chat_id" in message:
        return Routed(
            update_id, "service", "migrate", chat_id=chat_id, chat_type="group",
            data={"old": chat_id, "new": int(message["migrate_to_chat_id"])}, raw=update,
        )  # fmt: skip
    if "migrate_from_chat_id" in message:
        return Routed(
            update_id, "service", "migrate", chat_id=chat_id, chat_type="group",
            data={"old": int(message["migrate_from_chat_id"]), "new": chat_id}, raw=update,
        )  # fmt: skip

    allowed = message.get("write_access_allowed")
    inviter = allowed.get("inviter") if isinstance(allowed, Mapping) else None
    if chat_type == "private" and isinstance(inviter, Mapping) and inviter.get("id") is not None:
        # The bot's owner picked this person in their own Telegram (t.me/botinvite/<bot>,
        # Bot API 10.5), and Telegram says so in the person's chat with the bot. That chat
        # is the person's own, so its id says who they are, whoever the message names as
        # its sender. Whether the inviter is this game's maker is for the game to say.
        return Routed(
            update_id, "service", "invited", chat_id=chat_id, chat_type="private",
            user_id=chat_id, user_name=_user_name(chat),
            data={"inviter": int(inviter["id"]), "message_id": message.get("message_id")},
            raw=update,
        )  # fmt: skip

    user = message.get("from") or {}
    if user.get("id") is None:
        return Routed(update_id, "drop", "message_without_sender", raw=update)
    if user.get("is_bot"):
        return Routed(update_id, "drop", "from_a_bot", raw=update)
    user_id = int(user["id"])
    message_id = message.get("message_id")

    def make(
        kind: str,
        reason: str = "",
        *,
        action_kind: str | None = None,
        text: str = "",
        data: Mapping[str, Any] | None = None,
    ) -> Routed:
        return Routed(
            update_id,
            kind,
            reason,
            chat_id=chat_id,
            chat_type=chat_type,
            user_id=user_id,
            user_name=_user_name(user),
            action_kind=action_kind,
            text=text,
            data=data or {},
            raw=update,
        )

    for key in ("successful_payment", "refunded_payment"):
        if key in message:
            return make("fast", key, data={"payment": dict(message[key])})

    reply_to = message.get("reply_to_message") or {}
    is_reply_to_bot = (reply_to.get("from") or {}).get("id") == bot_id
    text = message.get("text")

    if not isinstance(text, str) or not text.strip():
        unsupported = next((k for k in _NON_TEXT if k in message), None)
        if unsupported is None:
            return make("drop", "service_message")
        if chat_type == "group" and not is_reply_to_bot:
            return make("drop", "unaddressed")
        return make(
            "action",
            action_kind="typed",
            data={"unsupported": unsupported, "message_id": message_id},
        )

    text = text.strip()
    command = _COMMAND_RE.match(text)
    if command:
        name, target, args = command.group(1).lower(), command.group(2), command.group(3) or ""
        if target and target.lower() != bot_username.lower():
            return make("drop", "command_for_another_bot")
        args = args.strip()
        if name == "start":
            payload = args if _START_PAYLOAD_RE.match(args) else ""
            return make(
                "action",
                action_kind="start",
                data={"payload": payload, "message_id": message_id},
            )
        return make(
            "action",
            action_kind="command",
            text=args[:MAX_TEXT_IN],
            # A command Telegram showed to nobody else at the table: its answer is for
            # the one who sent it.
            data={"name": name, "message_id": message_id,
                  "ephemeral": message.get("ephemeral_message_id")},
        )  # fmt: skip

    if chat_type == "group" and not is_reply_to_bot:
        return make("drop", "unaddressed")

    return make(
        "action",
        action_kind="typed",
        text=text[:MAX_TEXT_IN],
        data={
            "message_id": message_id,
            "truncated": len(text) > MAX_TEXT_IN,
            "reply_to_message_id": reply_to.get("message_id") if is_reply_to_bot else None,
        },
    )
