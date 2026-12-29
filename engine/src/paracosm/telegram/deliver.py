"""Deliver a turn on Telegram so that it can never go out blank or twice.

A send that times out cannot be repeated safely: Telegram may have delivered it. An edit
can always be repeated. So each turn first sends a one-line placeholder, and the dice
reveal and the finished scene are put in place by editing that message. After a timeout
or a crash the engine simply edits again. The worst case is a stray placeholder line,
never a missing scene and never a second copy of one.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from paracosm.core.actions import Action, Reply
from paracosm.dates import plain
from paracosm.events import EventLog
from paracosm.strings import Catalogue
from paracosm.telegram.client import (
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    Upload,
    disabled_button,
    inline_keyboard,
)
from paracosm.telegram.render import (
    PICTURE,
    PICTURE_BLOCK,
    esc,
    render_reply,
    render_rich,
    roll_bar,
)
from paracosm.telegram.sender import PacedSender, PacingBusy
from paracosm.telegram.widgets import roll_message

_SOFT_ERRORS = (TelegramError, TelegramTimeout, TelegramUnreachable, PacingBusy)
# How each kind of media is sent: the method, and the name of the field that carries it.
MEDIA_METHODS = {
    "photo": ("sendPhoto", "photo"),
    "video": ("sendVideo", "video"),
    "voice": ("sendVoice", "voice"),
    "document": ("sendDocument", "document"),
}
MEDIA_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".ogg": "audio/ogg"}  # fmt: skip
REVEAL_WAIT = 2.0  # the dice reveal is a flourish: it never holds the scene back
LIGHT_WAIT = 1.5  # nor does a line that only says who has moved


@dataclass
class RichScene:
    """A scene that stands in a chat as a rich message."""

    message_id: int
    html: str  # its words as they were set, without its picture
    markup: dict[str, Any] | None  # its buttons, which an edit has to hand over again
    pictured: bool = False


class TelegramDeliverer:
    def __init__(
        self, sender: PacedSender, strings: Catalogue, events: EventLog | None = None
    ) -> None:
        self.sender = sender
        self.strings = strings
        self.events = events
        self._last_scene: dict[int, int] = {}  # chat -> the message that holds live buttons
        self._pins: dict[int, int] = {}  # chat -> the pinned quest message
        # Where the app's table view lives, if this game has a web build: a button under
        # a scene opens it inside Telegram. In a group that button is a link to the bot's
        # main Mini App, which names the table; it exists only if the bot has one.
        self.table_url = ""
        self.group_table_link: Callable[[str], str] | None = None
        # Whether a new kind of message (a drawn roll, say) goes to a chat: the maker
        # tries each in their own chat first. Nothing new is sent until the game says so.
        self.wants: Callable[[str, int], bool] = lambda kind, chat_id: False
        # chat -> the scene that stands there as a rich message: where it is, its words
        # as they were set, and its buttons. Its picture is put into it when it is drawn.
        self._rich: dict[int, RichScene] = {}
        # chat -> the picture of the ending that stands there: its message, and Telegram's
        # name for it. None while an ending has been told and its picture is still to come.
        self._ending: dict[int, tuple[int, str] | None] = {}
        self._last_media: dict[int, int] = {}  # chat -> the newest message that holds media
        # How a made clip is fetched from where it was made, to be handed to Telegram as a
        # file: the moving half of a live photo is not taken by its address.
        self.fetch: Callable[[str], bytes | None] | None = None

    # -- the deliverer interface -----------------------------------------------------------

    def origin(self, external_id: str) -> dict[str, Any]:
        return {"chat_id": int(external_id)}

    def begin(self, action: Action, delivery: dict[str, Any]) -> dict[str, Any]:
        chat_id = int(action.origin["chat_id"])
        delivery = {**delivery, "chat_id": chat_id}
        if delivery.get("quiet"):
            # Answered in place by finish(): a word on the button, or an edit. Nothing is
            # sent now, so there is no placeholder to take back.
            return delivery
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
        if action.origin.get("ephemeral"):
            # Asked where only the asker could see it: answered the same way, in one
            # message. Nothing is sent now, so there is no placeholder for a table to see.
            return delivery
        if not delivery.get("message_id"):
            params: dict[str, Any] = {
                "chat_id": chat_id,
                "text": self.strings.t("system.working"),
                "disable_notification": True,
            }
            if chat_id < 0 and not callback_id and action.origin.get("message_id"):
                # In a group, answer the message that asked, so the table can see whose
                # words the reply belongs to.
                params["reply_parameters"] = {
                    "message_id": action.origin["message_id"],
                    "allow_sending_without_reply": True,
                }
            try:
                message = self.sender.call(
                    "sendMessage",
                    params,
                    chat_id=chat_id,
                    repeatable=True,  # a second placeholder is harmless; a second scene is not
                )
                delivery["message_id"] = int(message["message_id"])
            except _SOFT_ERRORS:
                pass  # finish() will send the reply as a fresh message instead
        return delivery

    def progress(
        self, action: Action, delivery: dict[str, Any], text: str,
        roll: Mapping[str, Any] | None = None,
    ) -> None:  # fmt: skip
        message_id = delivery.get("message_id")
        if not message_id:
            return
        chat_id = int(delivery["chat_id"])
        drawn = bool(roll) and chat_id > 0 and self.wants("roll_drawn", chat_id)
        if drawn and roll and self._draw_roll(chat_id, delivery, text, roll):
            return
        # A roll's bar stands under its words, where the chat is one that is sent it.
        bar = roll_bar(roll) if self._barred(chat_id) else ""
        try:
            self._edit(
                int(delivery["chat_id"]), int(message_id),
                f"<i>{esc(text)}</i>" + (f"\n{bar}" if bar else ""), None,
                max_wait=REVEAL_WAIT,
            )  # fmt: skip
        except _SOFT_ERRORS:
            pass  # the reveal is a flourish; the scene still arrives

    def finish(
        self, action: Action, seq: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        chat_id = int(delivery.get("chat_id") or action.origin["chat_id"])
        if delivery.get("quiet"):
            return self._finish_quiet(action, chat_id, delivery, reply)
        message_id = delivery.get("message_id")
        if action.origin.get("ephemeral") and not message_id:
            private = self._finish_private(action, chat_id, delivery, reply)
            if private is not None:
                return private
        if reply.kind == "none":
            # Nothing to show after all: take the placeholder away again.
            if message_id:
                self._delete(chat_id, int(message_id))
            return {**delivery, "chat_id": chat_id, "shown": True}
        # A roll that was drawn above this scene has its line of words under the drawing.
        said = replace(reply, dice_line="") if delivery.get("roll_drawn") else reply
        barred = self._barred(chat_id) and bool(said.dice_line and roll_bar(said.extra.get("roll")))
        if barred and said.hint == self.strings.t("hint.dice"):
            # The first roll explains itself, once: its bar is explained with it.
            said = replace(said, hint=f"{said.hint} {self.strings.t('hint.bar')}")
        text, markup = render_reply(said, barred)
        if reply.kind == "scene" and markup is not None:
            # One more button under a scene: the map, the sheet and the quest log, opened
            # inside Telegram. Telegram allows a Mini App button only in a private chat with
            # the bot, so a group gets a link that opens the bot's main Mini App at its table.
            table_button: dict[str, Any] | None = None
            if chat_id > 0 and self.table_url:
                table_button = {"web_app": {"url": self.table_url}}
            elif chat_id < 0 and self.group_table_link is not None:
                table_button = {"url": self.group_table_link(action.table_id)}
            if table_button is not None:
                table_button["text"] = self.strings.t("scene.table_button")
                markup = {**markup, "inline_keyboard": [*markup["inline_keyboard"], [table_button]]}
        if reply.extra.get("force_reply") and chat_id < 0 and not delivery.get("shown"):
            # In a group the bot only receives replies to its own messages, so the
            # question is sent with a reply box. That cannot be done by editing.
            return self._ask_with_reply_box(action, chat_id, text, reply, delivery)
        rich = False
        wanted = chat_id > 0 and reply.kind in ("scene", "ending")
        if message_id and wanted and self.wants("rich_scenes", chat_id):
            rich = self._put_rich(chat_id, int(message_id), render_rich(said, barred), markup)
        if message_id and not rich:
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
        delivery = {
            **delivery,
            "chat_id": chat_id,
            "message_id": int(message_id),
            "shown": True,
            # When the player could first read it: what comes after is tidying up.
            "shown_at": self.sender.clock.now(),
        }
        # A card beside the story (who is at the table, "report this scene?") leaves the
        # scene's own buttons alone.
        if reply.kind == "ending":
            self._ending[chat_id] = None  # its picture, when it is drawn, is the ending's
        elif reply.kind == "scene":
            self._ending.pop(chat_id, None)
        if not reply.extra.get("aside"):
            # In a chat of one, the scene left behind keeps the choice that was taken. A
            # table's buttons are everyone's, and its round line says who chose what.
            taken = str(action.origin.get("tapped") or "") if chat_id > 0 else ""
            self._retire_old_buttons(
                chat_id, int(message_id), bool(reply.choices),
                kept=taken, on=action.origin.get("message_id"),
            )  # fmt: skip
        if reply.pin:
            self._update_pin(chat_id, reply.pin)
        return delivery

    def _put_rich(
        self, chat_id: int, message_id: int, html: str, markup: dict[str, Any] | None
    ) -> bool:
        """Put a scene in its place as a rich message (Bot API 10.1): one message that can
        hold its picture over its words. False when Telegram will not have it there, and
        the scene is then put as plain text, as it always was. Safe to do again."""
        known = self._rich.get(chat_id)
        if known is not None and (known.message_id, known.html) == (message_id, html):
            return True  # delivered before; its picture, if it has one, is left where it is
        params: dict[str, Any] = {
            "chat_id": chat_id, "message_id": message_id, "rich_message": {"html": html},
        }  # fmt: skip
        if markup is not None:
            params["reply_markup"] = markup
        try:
            self.sender.call("editMessageText", params, chat_id=chat_id, repeatable=True)
        except TelegramError as exc:
            if not exc.not_modified:
                return False
        self._rich[chat_id] = RichScene(message_id, html, markup)
        return True

    def show(
        self, chat: str, kind: str, source: str | Path | Upload, caption: str = ""
    ) -> str | None:
        """Show a made piece in a chat. A scene's own picture goes into the scene's message,
        over its words, where the scene stands there as a rich message. Everything else,
        and a picture Telegram will not put there, is a message of its own, as before."""
        chat_id = int(chat)
        if kind == "photo" and not caption and self._picture_into_scene(chat_id, source):
            return ""
        if kind == "video" and not caption and self._ending_comes_alive(chat_id, source):
            return ""
        handle = self.media(chat, kind, source, caption)
        awaited = chat_id in self._ending and self._ending[chat_id] is None
        if kind == "photo" and not caption and handle and awaited:
            # The first picture after an ending is the ending's own.
            self._ending[chat_id] = (self._last_media[chat_id], handle)
        return handle

    def _ending_comes_alive(self, chat_id: int, source: str | Path | Upload) -> bool:
        """An ending's clip, put into the ending's picture: one photo that plays when it is
        touched (a "live photo", Bot API 10.0), where they were two messages. False when
        that is not wanted here or cannot be done, and the clip is then sent as it always
        was. Telegram takes ten seconds and ten megabytes, and only a file, not an address."""
        picture = self._ending.get(chat_id)
        wanted = self.wants("live_endings", chat_id) and isinstance(source, str)
        if picture is None or not wanted or self.fetch is None:
            return False
        clip = self.fetch(str(source))
        if not clip:
            return False
        message_id, photo = picture
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "media": {"type": "live_photo", "media": "attach://clip", "photo": photo},
            "clip": Upload("ending.mp4", clip, "video/mp4"),
        }
        try:
            self.sender.call("editMessageMedia", params, chat_id=chat_id, timeout=60.0)
        except (TelegramError, TelegramUnreachable, PacingBusy):
            return False
        del self._ending[chat_id]  # an ending has one clip
        return True

    def _picture_into_scene(self, chat_id: int, source: str | Path | Upload) -> bool:
        scene = self._rich.get(chat_id)
        if scene is None or scene.pictured:
            return False
        value: Any = source
        if isinstance(source, Path):
            content = MEDIA_TYPES.get(source.suffix.lower(), "application/octet-stream")
            value = Upload(source.name, source.read_bytes(), content)
        handed: Any = f"attach://{PICTURE}" if isinstance(value, Upload) else value
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": scene.message_id,
            "rich_message": {
                "html": PICTURE_BLOCK + scene.html,
                "media": [{"id": PICTURE, "media": {"type": "photo", "media": handed}}],
            },
        }
        if isinstance(value, Upload):
            params[PICTURE] = value  # the file itself, under the name the message asks for
        if scene.markup is not None:
            params["reply_markup"] = scene.markup
        try:
            self.sender.call("editMessageText", params, chat_id=chat_id, timeout=60.0)
        except (TelegramError, TelegramUnreachable, PacingBusy):
            return False
        scene.pictured = True
        return True

    def _finish_private(
        self, action: Action, chat_id: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any] | None:
        """Answer one member of a table where only they can see it (an "ephemeral"
        message, Bot API 10.2): a command Telegram showed to nobody else, or a button
        under such an answer. None when it cannot be done that way, and the answer then
        goes out in front of the table, as it used to.

        Telegram lets a bot do this only as a reply to what that member has just done,
        within fifteen seconds. Nothing else at the table is touched: the scene keeps its
        buttons, and nothing is pinned."""
        if reply.kind == "none":
            return {**delivery, "chat_id": chat_id, "shown": True}
        if reply.extra.get("force_reply"):
            return None  # a question needs a reply box, and a reply box is the table's
        text, markup = render_reply(reply)
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if markup is not None:
            params["reply_markup"] = markup
        callback_id = action.origin.get("callback_id")
        if callback_id:
            params["ephemeral_message_parameters"] = {"callback_query_id": callback_id}
        else:
            params["ephemeral_message_parameters"] = {
                "receiver_user_id": int(action.origin["user_id"])
            }
            params["reply_parameters"] = {"ephemeral_message_id": int(action.origin["ephemeral"])}
        try:
            self.sender.call("sendMessage", params, chat_id=chat_id)
        except TelegramError as exc:
            return {**delivery, "undeliverable": True} if exc.blocked_by_user else None
        return {
            **delivery, "chat_id": chat_id, "shown": True, "private": True,
            "shown_at": self.sender.clock.now(),
        }  # fmt: skip

    def _barred(self, chat_id: int) -> bool:
        """Whether a roll in this chat has its bar under its words: a chat of one, where
        the game's maker has asked for it. A table's rolls are several to a round."""
        return chat_id > 0 and self.wants("roll_bar", chat_id)

    def _draw_roll(
        self, chat_id: int, delivery: dict[str, Any], line: str, roll: Mapping[str, Any]
    ) -> bool:
        """Send the roll as a drawing of its own (a widget), with its line of words under
        it. False when Telegram would not take it: the line is then put in the old way.

        The drawing has to stand above its scene, and the scene is put by editing a
        placeholder that was sent before the dice were cast. So the scene is given a new
        place under the drawing and the old one is taken away. A second placeholder does
        no harm, which keeps the scene itself safe to deliver again."""
        try:
            self.sender.call(
                "sendWidget", {"chat_id": chat_id, **roll_message(roll, esc(line))},
                chat_id=chat_id, attempts=1, timeout=6.0, max_wait=REVEAL_WAIT,
            )  # fmt: skip
        except _SOFT_ERRORS:
            return False
        delivery["roll_drawn"] = True
        try:
            place = self.sender.call(
                "sendMessage",
                {"chat_id": chat_id, "text": self.strings.t("system.working"),
                 "disable_notification": True},
                chat_id=chat_id, repeatable=True,
            )  # fmt: skip
        except _SOFT_ERRORS:
            return True  # the scene goes into its first place, over the drawing
        old, delivery["message_id"] = int(delivery["message_id"]), int(place["message_id"])
        self._delete(chat_id, old)
        return True

    def _ask_with_reply_box(
        self, action: Action, chat_id: int, text: str, reply: Reply, delivery: dict[str, Any]
    ) -> dict[str, Any]:
        # Telegram opens a reply box only for the people a message names, and for whoever
        # wrote the message it answers. So the one who asked is named. A question that
        # answers their own message (a command) reaches them that way too; one that
        # follows a button they tapped must not be sent as an answer to the message the
        # button was on, which is the game's own: the box would then open for nobody,
        # and a message that is not a reply never reaches a bot in a group.
        name = esc(str(reply.extra.get("mention") or ""))
        user_id = action.origin.get("user_id")
        tapped = bool(action.origin.get("callback_id"))
        named = bool(name) and user_id is not None
        if name and user_id is not None:
            text = f'<a href="tg://user?id={int(user_id)}">{name}</a>, {text}'
        markup: dict[str, Any] = {"force_reply": True}
        if named or not tapped:
            markup["selective"] = True  # otherwise the box opens for everyone: nobody is shut out
        if reply.extra.get("placeholder"):
            markup["input_field_placeholder"] = str(reply.extra["placeholder"])[:64]
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": markup,
        }
        if action.origin.get("message_id") and not tapped:
            params["reply_parameters"] = {
                "message_id": action.origin["message_id"],
                "allow_sending_without_reply": True,
            }
        message = self.sender.call("sendMessage", params, chat_id=chat_id)
        placeholder = delivery.get("message_id")
        if placeholder:
            self._delete(chat_id, int(placeholder))
        return {**delivery, "message_id": int(message["message_id"]), "shown": True}

    def _finish_quiet(
        self, action: Action, chat_id: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        """Answer a tap in place: a word on the button, the message it sits on edited, or
        a reply box opened for that player. Every part is safe to do again."""
        callback_id = action.origin.get("callback_id")
        if callback_id and not delivery.get("acked"):
            params: dict[str, Any] = {"callback_query_id": callback_id}
            toast = plain(str(reply.extra.get("toast") or ""))  # a toast holds no markup
            if toast:
                params["text"] = toast[:200]
            try:
                self.sender.call("answerCallbackQuery", params, paced=False, timeout=8.0)
            except _SOFT_ERRORS:
                pass  # the tap is still handled; only the word on the button is lost
        target = action.origin.get("message_id")
        if reply.extra.get("edit_origin") and target:
            text, markup = render_reply(reply)
            try:
                # A line that only says who has moved can be skipped when the chat is busy.
                # Anything else (a seat taken, a moment softened) is put in place.
                wait = LIGHT_WAIT if reply.extra.get("light") else None
                self._edit(chat_id, int(target), text, markup, max_wait=wait)
            except PacingBusy:
                pass
            except TelegramError as exc:
                if not (exc.message_gone or exc.blocked_by_user):
                    raise
        if reply.extra.get("ask"):
            self._ask_player(action, chat_id, reply)
        return {**delivery, "chat_id": chat_id, "acked": True, "shown": True}

    def _ask_player(self, action: Action, chat_id: int, reply: Reply) -> None:
        """Ask one player a question with a reply box. In a group the bot is sent only
        replies to its own messages, so this is how a move in a player's own words gets in."""
        name = esc(str(reply.extra.get("mention") or ""))
        user_id = action.origin.get("user_id")
        who = f'<a href="tg://user?id={int(user_id)}">{name}</a>, ' if user_id and name else ""
        markup: dict[str, Any] = {"force_reply": True, "selective": True}
        if reply.extra.get("placeholder"):
            markup["input_field_placeholder"] = str(reply.extra["placeholder"])[:64]
        try:
            self.sender.call(
                "sendMessage",
                {"chat_id": chat_id, "text": who + esc(reply.text), "parse_mode": "HTML",
                 "reply_markup": markup},
                chat_id=chat_id,
                repeatable=True,  # a second copy of the question does no harm
            )  # fmt: skip
        except _SOFT_ERRORS:
            pass  # a reply to the scene itself works just as well

    def _delete(self, chat_id: int, message_id: int) -> None:
        try:
            self.sender.call(
                "deleteMessage", {"chat_id": chat_id, "message_id": message_id},
                chat_id=chat_id, repeatable=True,
            )  # fmt: skip
        except _SOFT_ERRORS:
            pass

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

    def notice(self, chat_id: int, text: str, markup: dict[str, Any] | None = None) -> int | None:
        """A plain message that is not part of any turn (for example a closed-door reply),
        with buttons under it if any are given.

        Returns the id of the message sent, or None if it could not be sent.
        """
        params: dict[str, Any] = {"chat_id": chat_id, "text": esc(text), "parse_mode": "HTML"}
        if markup is not None:
            params["reply_markup"] = markup
        try:
            sent = self.sender.call("sendMessage", params, chat_id=chat_id)
        except _SOFT_ERRORS:
            return None
        return int(sent["message_id"]) if isinstance(sent, dict) and "message_id" in sent else None

    def media(
        self, chat: str, kind: str, source: str | Path | Upload, caption: str = ""
    ) -> str | None:
        """Send a picture ("photo"), a clip ("video"), a voice note ("voice") or a file
        ("document") as a message of its own. ``source`` is an address, a file id Telegram
        gave before, a file on this machine, or the bytes themselves.

        Returns Telegram's file id for what was sent ("" if it gave none), or None if it
        was certainly not sent. A send whose fate is unknown raises, and is not retried:
        a picture twice is worse than a picture missing.
        """
        method, name = MEDIA_METHODS[kind]
        chat_id = int(chat)
        value: Any = source
        if isinstance(source, Path):
            content = MEDIA_TYPES.get(source.suffix.lower(), "application/octet-stream")
            value = Upload(source.name, source.read_bytes(), content)
        params: dict[str, Any] = {"chat_id": chat_id, name: value}
        if caption:
            params.update(caption=esc(caption), parse_mode="HTML")
        try:
            sent = self.sender.call(method, params, chat_id=chat_id, timeout=60.0)
        except (TelegramError, TelegramUnreachable, PacingBusy):
            return None
        if not isinstance(sent, dict):
            return ""
        if sent.get("message_id"):
            self._last_media[chat_id] = int(sent["message_id"])
        found = sent.get(name) or sent.get("audio") or sent.get("document")
        if isinstance(found, list) and found:
            found = found[-1]  # a photo comes back in several sizes: the last is the largest
        return str(found.get("file_id") or "") if isinstance(found, dict) else ""

    def film(self, chat: str, name: str, data: bytes, caption: str = "") -> bool:
        """Send a clip that is held as its bytes, as a message of its own. Whether it was
        sent: a send whose fate is unknown raises, as for any media."""
        return self.media(chat, "video", Upload(name, data, "video/mp4"), caption) is not None

    # -- internals ---------------------------------------------------------------------------

    def _edit(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        markup: dict[str, Any] | None,
        *,
        max_wait: float | None = None,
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
            if max_wait is None:
                self.sender.call("editMessageText", params, chat_id=chat_id, repeatable=True)
            else:
                # A call that may be skipped is not worth waiting long for either.
                self.sender.call(
                    "editMessageText", params, chat_id=chat_id, attempts=1, timeout=5.0,
                    max_wait=max_wait,
                )  # fmt: skip
        except TelegramError as exc:
            if not exc.not_modified:  # "not modified" means an earlier attempt already landed
                raise

    def _retire_old_buttons(
        self, chat_id: int, message_id: int, has_buttons: bool, *, kept: str = "",
        on: Any = None,
    ) -> None:  # fmt: skip
        """Only the newest scene keeps its buttons. Old ones are refused in code anyway.

        ``kept`` is the words of the button that was tapped, and ``on`` the message it was
        on. Where that is the scene now left behind, the scene keeps that one button,
        disabled (Bot API 10.3): reading back, the chat shows the story that was chosen."""
        previous = self._last_scene.get(chat_id)
        if has_buttons and previous is not None and message_id < previous:
            # A reply that arrived late, for a moment that has passed: the newer scene
            # keeps its buttons and this one loses its own.
            # It was not tapped on, so nothing of it is kept.
            previous, message_id = message_id, previous
        elif has_buttons:
            self._last_scene[chat_id] = message_id
        if previous is None or previous == message_id or not has_buttons:
            return
        bare: dict[str, Any] = {"chat_id": chat_id, "message_id": previous}
        ways = [bare]
        if kept and on == previous:
            # First with the one button kept. A Telegram that does not know a disabled
            # button refuses that, and the scene is then left bare, as it used to be.
            ways.insert(0, {**bare, "reply_markup": inline_keyboard([[disabled_button(kept)]])})
        for params in ways:
            try:
                self.sender.call("editMessageReplyMarkup", params, chat_id=chat_id, repeatable=True)
                return
            except TelegramError:
                continue
            except _SOFT_ERRORS:
                return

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
