"""Deliver a turn on Telegram so that it can never go out blank or twice.

A send that times out cannot be repeated safely: Telegram may have delivered it. An edit
can always be repeated. So each turn first sends a one-line placeholder, and the dice
reveal and the finished scene are put in place by editing that message. After a timeout
or a crash the engine simply edits again. The worst case is a stray placeholder line,
never a missing scene and never a second copy of one.
"""

from __future__ import annotations

from typing import Any

from paracosm.core.actions import Action, Reply
from paracosm.events import EventLog
from paracosm.strings import Catalogue
from paracosm.telegram.client import TelegramError, TelegramTimeout, TelegramUnreachable
from paracosm.telegram.render import esc, render_reply
from paracosm.telegram.sender import PacedSender

_SOFT_ERRORS = (TelegramError, TelegramTimeout, TelegramUnreachable)


class TelegramDeliverer:
    def __init__(
        self, sender: PacedSender, strings: Catalogue, events: EventLog | None = None
    ) -> None:
        self.sender = sender
        self.strings = strings
        self.events = events
        self._last_scene: dict[int, int] = {}  # chat -> the message that holds live buttons
        self._pins: dict[int, int] = {}  # chat -> the pinned quest message

    # -- the deliverer interface -----------------------------------------------------------

    def begin(self, action: Action, delivery: dict[str, Any]) -> dict[str, Any]:
        chat_id = int(action.origin["chat_id"])
        delivery = {**delivery, "chat_id": chat_id}
        callback_id = action.origin.get("callback_id")
        if callback_id and not delivery.get("acked"):
            try:
                self.sender.call(
                    "answerCallbackQuery", {"callback_query_id": callback_id},
                    paced=False, timeout=8.0,
                )  # fmt: skip
            except _SOFT_ERRORS:
                pass  # the tap is still handled; only the spinner on the button lingers
            delivery["acked"] = True
        if not delivery.get("message_id"):
            try:
                message = self.sender.call(
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "text": self.strings.t("system.working"),
                        "disable_notification": True,
                    },
                    chat_id=chat_id,
                    repeatable=True,  # a second placeholder is harmless; a second scene is not
                )
                delivery["message_id"] = int(message["message_id"])
            except _SOFT_ERRORS:
                pass  # finish() will send the reply as a fresh message instead
        return delivery

    def progress(self, action: Action, delivery: dict[str, Any], text: str) -> None:
        message_id = delivery.get("message_id")
        if not message_id:
            return
        try:
            self._edit(int(delivery["chat_id"]), int(message_id), f"<i>{esc(text)}</i>", None)
        except _SOFT_ERRORS:
            pass  # the reveal is a flourish; the scene still arrives

    def finish(
        self, action: Action, seq: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        chat_id = int(delivery.get("chat_id") or action.origin["chat_id"])
        text, markup = render_reply(reply)
        message_id = delivery.get("message_id")
        if reply.extra.get("force_reply") and chat_id < 0 and not delivery.get("shown"):
            # In a group the bot only receives replies to its own messages, so the
            # question is sent with a reply box. That cannot be done by editing.
            return self._ask_with_reply_box(action, chat_id, text, reply, delivery)
        if message_id:
            try:
                self._edit(chat_id, int(message_id), text, markup)
            except TelegramError as exc:
                if exc.blocked_by_user:
                    return {**delivery, "undeliverable": True}
                if not exc.message_gone:
                    raise
                message_id = None
        if not message_id:
            params: dict[str, Any] = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
            }
            if markup is not None:
                params["reply_markup"] = markup
            try:
                message = self.sender.call("sendMessage", params, chat_id=chat_id)
            except TelegramError as exc:
                if exc.blocked_by_user:
                    return {**delivery, "undeliverable": True}
                raise
            message_id = int(message["message_id"])
        delivery = {**delivery, "chat_id": chat_id, "message_id": int(message_id), "shown": True}
        self._retire_old_buttons(chat_id, int(message_id), bool(reply.choices))
        if reply.pin:
            self._update_pin(chat_id, reply.pin)
        return delivery

    def _ask_with_reply_box(
        self, action: Action, chat_id: int, text: str, reply: Reply, delivery: dict[str, Any]
    ) -> dict[str, Any]:
        markup: dict[str, Any] = {"force_reply": True, "selective": True}
        if reply.extra.get("placeholder"):
            markup["input_field_placeholder"] = str(reply.extra["placeholder"])[:64]
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": markup,
        }
        if action.origin.get("message_id"):
            params["reply_parameters"] = {
                "message_id": action.origin["message_id"],
                "allow_sending_without_reply": True,
            }
        message = self.sender.call("sendMessage", params, chat_id=chat_id)
        placeholder = delivery.get("message_id")
        if placeholder:
            try:
                self.sender.call(
                    "deleteMessage", {"chat_id": chat_id, "message_id": placeholder},
                    chat_id=chat_id, repeatable=True,
                )  # fmt: skip
            except _SOFT_ERRORS:
                pass
        return {**delivery, "message_id": int(message["message_id"]), "shown": True}

    def stale(self, action: Action) -> None:
        callback_id = action.origin.get("callback_id")
        if not callback_id:
            return
        try:
            self.sender.call(
                "answerCallbackQuery",
                {"callback_query_id": callback_id, "text": self.strings.t("system.stale_button")},
                paced=False,
                timeout=8.0,
            )
        except _SOFT_ERRORS:
            pass

    # -- messages outside a turn -------------------------------------------------------------

    def notice(self, chat_id: int, text: str) -> int | None:
        """A plain message that is not part of any turn (for example a closed-door reply).

        Returns the id of the message sent, or None if it could not be sent.
        """
        try:
            sent = self.sender.call(
                "sendMessage",
                {"chat_id": chat_id, "text": esc(text), "parse_mode": "HTML"},
                chat_id=chat_id,
            )
        except _SOFT_ERRORS:
            return None
        return int(sent["message_id"]) if isinstance(sent, dict) and "message_id" in sent else None

    # -- internals ---------------------------------------------------------------------------

    def _edit(
        self, chat_id: int, message_id: int, text: str, markup: dict[str, Any] | None
    ) -> None:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if markup is not None:
            params["reply_markup"] = markup
        try:
            self.sender.call("editMessageText", params, chat_id=chat_id, repeatable=True)
        except TelegramError as exc:
            if not exc.not_modified:  # "not modified" means an earlier attempt already landed
                raise

    def _retire_old_buttons(self, chat_id: int, message_id: int, has_buttons: bool) -> None:
        """Only the newest scene keeps its buttons. Old ones are refused in code anyway."""
        previous = self._last_scene.get(chat_id)
        if has_buttons:
            self._last_scene[chat_id] = message_id
        if previous is None or previous == message_id or not has_buttons:
            return
        try:
            self.sender.call(
                "editMessageReplyMarkup",
                {"chat_id": chat_id, "message_id": previous},
                chat_id=chat_id,
                repeatable=True,
            )
        except _SOFT_ERRORS:
            pass

    def _update_pin(self, chat_id: int, text: str) -> None:
        """Keep one pinned quest message per chat, edited in place as the story moves."""
        pinned = self._pins.get(chat_id)
        try:
            if pinned is not None:
                self._edit(chat_id, pinned, esc(text), None)
                return
            message = self.sender.call(
                "sendMessage",
                {"chat_id": chat_id, "text": esc(text), "parse_mode": "HTML",
                 "disable_notification": True},
                chat_id=chat_id,
            )  # fmt: skip
            self._pins[chat_id] = int(message["message_id"])
            self.sender.call(
                "pinChatMessage",
                {"chat_id": chat_id, "message_id": message["message_id"],
                 "disable_notification": True},
                chat_id=chat_id,
                repeatable=True,
            )  # fmt: skip
        except _SOFT_ERRORS:
            pass  # the status line under every scene still carries the goal
