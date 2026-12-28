"""The Bot API client.

Three outcomes matter to the engine, because each needs a different next step:

- ``TelegramError``       Telegram answered "no". The request was not applied.
- ``TelegramUnreachable`` The request never left. It was not applied.
- ``TelegramTimeout``     No answer came back. It may or may not have been applied.

The token is part of the URL, so nothing in this module ever puts a URL in an error.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from paracosm.dates import unstamped

# allowed_updates is sticky on Telegram's side, so it is sent on every poll.
DEFAULT_ALLOWED_UPDATES: tuple[str, ...] = (
    "message",
    "callback_query",
    "pre_checkout_query",
    "my_chat_member",
    "subscription",
)


@dataclass(frozen=True)
class Upload:
    """A file to hand to Telegram itself, in place of an address or a file id."""

    filename: str
    data: bytes
    content_type: str = "application/octet-stream"


def _form(params: Mapping[str, Any]) -> tuple[bytes, str]:
    """Parameters as multipart/form-data: how the Bot API takes a file."""
    boundary = "paracosm" + uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in params.items():
        head = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
        if isinstance(value, Upload):
            safe = value.filename.replace('"', "")
            head += f'; filename="{safe}"\r\nContent-Type: {value.content_type}'
            parts.append(head.encode() + b"\r\n\r\n" + value.data + b"\r\n")
        else:
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            parts.append(head.encode() + b"\r\n\r\n" + text.encode("utf-8") + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class TelegramError(Exception):
    def __init__(
        self,
        method: str,
        code: int,
        description: str,
        *,
        retry_after: float | None = None,
        migrate_to_chat_id: int | None = None,
    ) -> None:
        super().__init__(f"{method}: {code} {description}")
        self.method = method
        self.code = code
        self.description = description
        self.retry_after = retry_after
        self.migrate_to_chat_id = migrate_to_chat_id

    @property
    def not_modified(self) -> bool:
        return self.code == 400 and "message is not modified" in self.description

    @property
    def message_gone(self) -> bool:
        text = self.description.lower()
        return self.code == 400 and (
            "message to edit not found" in text
            or "message can't be edited" in text
            or "message to delete not found" in text
        )

    @property
    def blocked_by_user(self) -> bool:
        """The chat can no longer be reached at all: the player blocked the bot, the bot
        was removed from the group, or the chat is gone. Trying again will not help."""
        text = self.description.lower()
        if self.code == 400 and "chat not found" in text:
            return True
        return self.code == 403 and (
            "blocked" in text or "deactivated" in text or "kicked" in text or "not a member" in text
        )


class TelegramTimeout(Exception):
    def __init__(self, method: str) -> None:
        super().__init__(f"{method}: no answer")
        self.method = method


class TelegramUnreachable(Exception):
    def __init__(self, method: str, why: str = "") -> None:
        super().__init__(f"{method}: unreachable {why}".strip())
        self.method = method


class TelegramClient(Protocol):
    def call(
        self, method: str, params: Mapping[str, Any] | None = None, *, timeout: float = 15.0
    ) -> Any: ...


class TelegramFiles(TelegramClient, Protocol):
    """A client that can also fetch back a file Telegram holds."""

    def download(self, path: str, *, timeout: float = 30.0) -> bytes: ...


# What Telegram lets a bot fetch back, and the shape of the path it gives for a file.
MAX_FETCH_BYTES = 20 * 1024 * 1024
FILE_PATH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,199}")


def fetch_file(client: TelegramFiles, file_id: str) -> bytes:
    """A file by the name Telegram gave it when the bot sent it: a picture or a clip a
    story showed. Telegram keeps what a bot sent, and hands back up to 20 MB of it."""
    found = client.call("getFile", {"file_id": file_id})
    path = str(found.get("file_path") or "")
    if not path:
        raise TelegramError("getFile", 400, "Telegram gave no path for that file")
    return client.download(path)


class BotAPI:
    """The real client, over HTTPS with the standard library."""

    def __init__(self, token: str, api_base: str = "https://api.telegram.org") -> None:
        if not token:
            raise ValueError("a bot token is required")
        self._base = f"{api_base.rstrip('/')}/bot{token}/"
        self._files = f"{api_base.rstrip('/')}/file/bot{token}/"

    def download(self, path: str, *, timeout: float = 30.0) -> bytes:
        """A file Telegram holds, by the path `getFile` gave for it. Its address holds the
        bot's token, so nothing that goes wrong here says where it was fetched from."""
        if not FILE_PATH_RE.fullmatch(path) or ".." in path:
            raise TelegramError("download", 400, "not a file's path")
        request = urllib.request.Request(self._files + path, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data: bytes = response.read(MAX_FETCH_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise TelegramError("download", exc.code, "the file could not be fetched") from None
        except TimeoutError:
            raise TelegramTimeout("download") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TelegramTimeout("download") from None
            raise TelegramUnreachable("download", type(exc.reason).__name__) from None
        except OSError as exc:
            raise TelegramUnreachable("download", type(exc).__name__) from None
        if len(data) > MAX_FETCH_BYTES:
            raise TelegramError("download", 413, "larger than a bot may fetch")
        return data

    def call(
        self, method: str, params: Mapping[str, Any] | None = None, *, timeout: float = 15.0
    ) -> Any:
        # A date's marks mean something to this game alone. Text set as HTML has had them
        # made into Telegram's own date already; whatever else still holds them (a button,
        # an invoice's words) is sent as the words.
        given = {name: unstamped(value) for name, value in (params or {}).items()}
        if any(isinstance(value, Upload) for value in given.values()):
            body, content_type = _form(given)
        else:
            body = json.dumps(given, ensure_ascii=False).encode("utf-8")
            content_type = "application/json"
        request = urllib.request.Request(
            self._base + method,
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            if not raw:
                raise TelegramError(method, exc.code, "empty error body") from None
        except TimeoutError:
            raise TelegramTimeout(method) from None
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, TimeoutError):
                raise TelegramTimeout(method) from None
            raise TelegramUnreachable(method, type(reason).__name__) from None
        except (ConnectionError, OSError) as exc:
            # A connection that dropped mid-flight may have delivered the request.
            raise TelegramTimeout(method) from exc
        try:
            payload = json.loads(raw)
        except ValueError:
            raise TelegramError(method, 502, "unreadable answer") from None
        if payload.get("ok"):
            return payload.get("result")
        extra = payload.get("parameters") or {}
        raise TelegramError(
            method,
            int(payload.get("error_code", 500)),
            str(payload.get("description", "")),
            retry_after=extra.get("retry_after"),
            migrate_to_chat_id=extra.get("migrate_to_chat_id"),
        )


def inline_keyboard(rows: Sequence[Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    return {"inline_keyboard": [[dict(button) for button in row] for row in rows]}


def button(text: str, callback_data: str, *, style: str = "") -> dict[str, Any]:
    """A button that sends ``callback_data`` back when tapped. ``style`` colours it
    (Bot API 9.4): "primary", "success" or "danger"; an app that does not know styles
    draws it as any other button."""
    if len(callback_data.encode("utf-8")) > 64:
        raise ValueError("callback data is limited to 64 bytes")
    made = {"text": text, "callback_data": callback_data}
    return {**made, "style": style} if style else made


def disabled_button(text: str) -> dict[str, Any]:
    """A button that is shown and does nothing (Bot API 10.3)."""
    return {"text": text, "disabled": {}}


def url_button(text: str, url: str) -> dict[str, Any]:
    return {"text": text, "url": url}


class Bot:
    """Typed helpers over a client. Works the same over the real API and the fake."""

    def __init__(self, client: TelegramClient) -> None:
        self.client = client

    def get_me(self) -> dict[str, Any]:
        return dict(self.client.call("getMe"))

    def get_updates(
        self,
        *,
        offset: int,
        timeout: int,
        allowed_updates: Sequence[str] = DEFAULT_ALLOWED_UPDATES,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        result = self.client.call(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout,
                "limit": limit,
                "allowed_updates": list(allowed_updates),
            },
            timeout=timeout + 10.0,
        )
        return list(result or [])

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: Mapping[str, Any] | None = None,
        parse_mode: str | None = "HTML",
        silent: bool = False,
        reply_to_message_id: int | None = None,
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "link_preview_options": {"is_disabled": True},
        }
        if parse_mode:
            params["parse_mode"] = parse_mode
        if reply_markup is not None:
            params["reply_markup"] = dict(reply_markup)
        if silent:
            params["disable_notification"] = True
        if reply_to_message_id is not None:
            params["reply_parameters"] = {
                "message_id": reply_to_message_id,
                "allow_sending_without_reply": True,
            }
        return dict(self.client.call("sendMessage", params, timeout=timeout))

    def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: Mapping[str, Any] | None = None,
        parse_mode: str | None = "HTML",
        timeout: float = 15.0,
    ) -> None:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "link_preview_options": {"is_disabled": True},
        }
        if parse_mode:
            params["parse_mode"] = parse_mode
        if reply_markup is not None:
            params["reply_markup"] = dict(reply_markup)
        self.client.call("editMessageText", params, timeout=timeout)

    def edit_reply_markup(
        self, chat_id: int, message_id: int, reply_markup: Mapping[str, Any] | None
    ) -> None:
        params: dict[str, Any] = {"chat_id": chat_id, "message_id": message_id}
        if reply_markup is not None:
            params["reply_markup"] = dict(reply_markup)
        self.client.call("editMessageReplyMarkup", params)

    def delete_message(self, chat_id: int, message_id: int) -> None:
        self.client.call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

    def answer_callback(
        self, callback_id: str, text: str | None = None, *, alert: bool = False
    ) -> None:
        params: dict[str, Any] = {"callback_query_id": callback_id}
        if text:
            params["text"] = unstamped(text)[:200]  # a word on a button holds no markup
            params["show_alert"] = alert
        self.client.call("answerCallbackQuery", params, timeout=8.0)

    def send_photo(
        self,
        chat_id: int,
        photo: str,
        *,
        caption: str | None = None,
        parse_mode: str | None = "HTML",
        silent: bool = True,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"chat_id": chat_id, "photo": photo}
        if caption:
            params["caption"] = caption
            if parse_mode:
                params["parse_mode"] = parse_mode
        if silent:
            params["disable_notification"] = True
        return dict(self.client.call("sendPhoto", params, timeout=30.0))

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        self.client.call("sendChatAction", {"chat_id": chat_id, "action": action}, timeout=8.0)

    def pin_message(self, chat_id: int, message_id: int) -> None:
        self.client.call(
            "pinChatMessage",
            {"chat_id": chat_id, "message_id": message_id, "disable_notification": True},
        )

    def set_my_commands(self, commands: Sequence[Mapping[str, str]]) -> None:
        self.client.call("setMyCommands", {"commands": [dict(c) for c in commands]})
