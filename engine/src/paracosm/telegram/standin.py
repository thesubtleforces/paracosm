"""A stand-in Telegram that answers over HTTP, for trying the whole game on one machine.

``FakeTelegram`` behind a small web server that speaks the Bot API's own shape
(``POST /bot<token>/<method>``). The real client, the real poller and ``paracosm setup``
can all be pointed at it with ``[telegram] api_base``, so everything except Telegram
itself is the real thing: the processes, the files, the users and the permissions.

Whoever drives the test plays the people. The addresses under ``/standin/`` do that:

    POST /standin/say       {"user": 4242, "text": "/start", "name": "Ada"}
    POST /standin/tap       {"user": 4242, "index": 0}
    POST /standin/label     {"user": 4242, "label": "Next"}       tap a button by its words
    POST /standin/pay       {"user": 4242}                        press Pay on the newest checkout
    POST /standin/subscription  {"user": 4242, "state": "canceled"}
    POST /standin/fail      {"method": "getUpdates", "mode": "conflict", "times": 3}
    GET  /standin/chat?chat=4242      what the bot has said there, with its buttons

    python -m paracosm.telegram.standin --port 8081 --token 123456:AAE...

It listens on this machine only, and is never part of a running game.
"""

from __future__ import annotations

import argparse
import json
import threading
from email.parser import BytesParser
from email.policy import default as default_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from paracosm.telegram.client import (
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    Upload,
)
from paracosm.telegram.fake import FakeTelegram

LONG_POLL_CAP = 2.0  # real seconds a long poll may wait here


def read_form(raw: bytes, content_type: str) -> dict[str, Any]:
    """A multipart/form-data body, read by the standard library's own MIME parser: a file
    becomes an ``Upload``, and a field that is JSON becomes what it says."""
    head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
    message = BytesParser(policy=default_policy).parsebytes(head + raw)
    found: dict[str, Any] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str):
            continue
        data = part.get_payload(decode=True)
        payload = data if isinstance(data, bytes) else b""
        filename = part.get_filename()
        if filename:
            found[name] = Upload(filename, payload, part.get_content_type())
            continue
        text = payload.decode("utf-8", "replace")
        try:
            found[name] = json.loads(text)
        except ValueError:
            found[name] = text
    return found


class StandIn:
    """The server and the stand-in it wraps."""

    def __init__(
        self, *, port: int = 0, token: str = "", telegram: FakeTelegram | None = None
    ) -> None:
        self.telegram = telegram or FakeTelegram()
        self.telegram.long_poll_cap = LONG_POLL_CAP
        self.token = token  # when set, any other token is unknown, as it is at Telegram
        standin = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return  # a test's output is not the place for an access log

            def _answer(self, status: int, body: Any) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if not length:
                    return {}
                raw = self.rfile.read(length)
                kind = self.headers.get("Content-Type") or ""
                if kind.startswith("multipart/form-data"):
                    return read_form(raw, kind)
                try:
                    found = json.loads(raw)
                except ValueError:
                    return {}
                return found if isinstance(found, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                url = urlparse(self.path)
                if url.path == "/standin/chat":
                    chat = int((parse_qs(url.query).get("chat") or ["0"])[0])
                    self._answer(200, standin.shown(chat))
                    return
                parts = url.path.strip("/").split("/", 2)
                if len(parts) == 3 and parts[0] == "file" and parts[1].startswith("bot"):
                    # A file the bot sent, fetched back: its bytes, for the bot's own token.
                    known = not standin.token or parts[1][3:] == standin.token
                    try:
                        data = standin.telegram.download(parts[2]) if known else None
                    except TelegramError:
                        data = None
                    if data is not None:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/octet-stream")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                self._answer(404, {"ok": False, "error_code": 404, "description": "Not Found"})

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                args = self._body()
                if path.startswith("/standin/"):
                    try:
                        self._answer(200, standin.control(path.rsplit("/", 1)[1], args))
                    except (AssertionError, KeyError, ValueError, StopIteration) as exc:
                        self._answer(400, {"ok": False, "description": str(exc)[:200]})
                    return
                parts = path.strip("/").split("/")
                if len(parts) != 2 or not parts[0].startswith("bot"):
                    self._answer(404, {"ok": False, "error_code": 404, "description": "Not Found"})
                    return
                if standin.token and parts[0][3:] != standin.token:
                    self._answer(
                        401, {"ok": False, "error_code": 401, "description": "Unauthorized"}
                    )
                    return
                try:
                    result = standin.telegram.call(parts[1], args)
                except TelegramError as exc:
                    extra = {
                        key: value
                        for key, value in (
                            ("retry_after", exc.retry_after),
                            ("migrate_to_chat_id", exc.migrate_to_chat_id),
                        )
                        if value is not None
                    }
                    self._answer(
                        exc.code if 400 <= exc.code < 600 else 400,
                        {"ok": False, "error_code": exc.code, "description": exc.description,
                         "parameters": extra},
                    )  # fmt: skip
                    return
                except (TelegramTimeout, TelegramUnreachable):
                    self._answer(
                        504, {"ok": False, "error_code": 504, "description": "Gateway Timeout"}
                    )
                    return
                self._answer(200, {"ok": True, "result": result})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = int(self.server.server_address[1])
        self.base = f"http://127.0.0.1:{self.port}"
        self._thread: threading.Thread | None = None

    # -- playing the people ----------------------------------------------------------------

    def control(self, what: str, args: dict[str, Any]) -> dict[str, Any]:
        tg = self.telegram
        if what == "say":
            user = int(args["user"])
            chat = int(args.get("chat") or user)
            if user not in tg.users:
                tg.add_user(user, str(args.get("name") or "Player"))
            tg.user_says(chat, user, str(args["text"]))
            return {"ok": True}
        if what == "tap":
            user = int(args["user"])
            tg.tap_button(int(args.get("chat") or user), user, int(args.get("index") or 0))
            return {"ok": True}
        if what == "label":
            user = int(args["user"])
            chat = int(args.get("chat") or user)
            for message in reversed(tg.bot_messages(chat)):
                for found in message.buttons():
                    if str(args["label"]) in found.get("text", "") and "callback_data" in found:
                        tg.user_taps(chat, user, message.message_id, found["callback_data"])
                        return {"ok": True}
            raise ValueError(f"no button says {args['label']!r}")
        if what == "pay":
            # Press Pay on the newest checkout link in the chat, or on the one given.
            user = int(args["user"])
            link = str(args.get("link") or "")
            for message in reversed(tg.bot_messages(int(args.get("chat") or user))):
                if link:
                    break
                link = next((b["url"] for b in message.buttons() if "url" in b), "")
            if not link:
                raise ValueError("no checkout link in this chat")
            return {"ok": True, "query": tg.pay(link, user), "link": link}
        if what == "subscription":
            user = int(args["user"])
            payload = next(p for (who, p) in reversed(list(tg.star_subscriptions)) if who == user)
            tg.subscription_event(user, payload, str(args.get("state") or "canceled"))
            return {"ok": True}
        if what == "fail":
            tg.fail_next(str(args["method"]), str(args["mode"]), int(args.get("times") or 1))
            return {"ok": True}
        raise ValueError(f"no such control: {what}")

    def shown(self, chat: int) -> dict[str, Any]:
        tg = self.telegram
        return {
            "messages": [
                {
                    "text": m.text,
                    "buttons": [b.get("text", "") for b in m.buttons()],
                    "media": m.media,
                }
                for m in tg.bot_messages(chat)
            ],
            "waiting": tg.pending_updates(),
            "commands": {scope: len(menu) for scope, menu in tg.commands.items()},
        }

    # -- running ---------------------------------------------------------------------------

    def start(self) -> StandIn:
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="a stand-in Telegram on this machine")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--token", default="", help="the only bot token it knows")
    args = parser.parse_args(argv)
    standin = StandIn(port=args.port, token=args.token)
    print(f"stand-in Telegram at {standin.base}", flush=True)
    try:
        standin.server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
