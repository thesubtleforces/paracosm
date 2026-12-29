"""The HTTP face of the app: its API, and its web build's pages beside it.

It listens on this machine only. The one way in from outside is a tunnel that ends here,
so the box has no open port. Every route under ``/v1/`` needs a session token but six:
the health check, the site's front-page facts, the terms and notices, a world's opening
picture, the two ways to sign in, and the page of a scene being stepped into, which is
not signed in as anybody and is known by its one-time pass.
Requests are small, answers are JSON, and anything unexpected is refused with a plain
reason and no detail about the inside of the game.

Every other address is a page of the web build, if this game has one (``api/site.py``):
plain files, held in memory, the same for everyone.

It is built on the standard library alone, like the rest of the engine: there is nothing
to install.
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from paracosm import __version__
from paracosm.api.front import AppFrontend, Refused
from paracosm.api.site import Page, Site
from paracosm.dates import plain
from paracosm.paths import SITE_DIR
from paracosm.safety.limits import RateLimiter

MAX_BODY = 16 * 1024
MAX_NOTICE = 64 * 1024  # a notice from the purchase provider
NOTICES_PER_MINUTE = 600
# Requests from one address, signed in or not. One person playing at a quick pace asks
# about forty times a minute (each move, each look for what the game says unasked, each
# picture the game keeps), and one address is often several people: a household, an
# office, or everyone a phone network puts behind one address. So this is room for a dozen
# of them, and still stops a script. What costs anything has a limit of its own: moves
# (the game's, for each player), sign-ins (below) and new players from one address.
ADDRESS_PER_MINUTE = 600
PAGES_PER_MINUTE = 600  # the web build's files, which cost nothing to hand over
SIGN_INS_PER_MINUTE = 6  # new sessions from one address
ROUTE = re.compile(r"^/v1/([a-z]+)(?:/([A-Za-z0-9_-]{1,64}))?(?:/([A-Za-z0-9_.-]{1,64}))?/?$")
LOCAL = ("127.0.0.1", "::1", "localhost")
KNOWN = (
    "session", "home", "table", "feed", "turns", "link", "plans", "store", "push", "kept", "walk",
    "passport", "hero",
)  # fmt: skip
WALK_STEPS = ("open", "enter", "beat", "act", "leave")
# The most a scene's page may hand over as the clip of its act: the game reads less.
MAX_CLIP = 16 * 1024 * 1024
# A picture kept for one player is theirs alone: no cache between the game and their app
# may hold it. Its name is made from its contents, so their own app never asks twice.
PRIVATE_FOREVER = "private, max-age=31536000, immutable"
# A face is named from what it was drawn from: the same address is always the same picture.
FACE_FOREVER = "public, max-age=31536000, immutable"


def _is_api(path: str) -> bool:
    return path == "/v1" or path.startswith("/v1/")


def version_tuple(text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", text)[:4]
    return tuple(int(part) for part in parts)


def site_for(section: dict[str, Any]) -> Site | None:
    """The web build this game serves: ``[api] pages`` names another folder, and
    ``pages = ""`` serves none. Without the setting it is the one that ships."""
    named = section.get("pages")
    if named is not None and not str(named).strip():
        return None
    return Site.load(Path(str(named)) if named else SITE_DIR)


class ApiServer:
    def __init__(
        self, front: AppFrontend, host: str = "127.0.0.1", port: int = 0,
        site: Site | None = None,
    ) -> None:  # fmt: skip
        self.front = front
        clock = front.svc.clock
        section = front.svc.config.section("api")
        self.origins = {str(o).rstrip("/") for o in section.get("origins") or []}
        self.by_address = RateLimiter(clock, ADDRESS_PER_MINUTE)
        self.sign_ins = RateLimiter(clock, SIGN_INS_PER_MINUTE)
        self.for_pages = RateLimiter(clock, PAGES_PER_MINUTE)
        self.for_notices = RateLimiter(clock, NOTICES_PER_MINUTE)
        self.site = site if site is not None else site_for(dict(section))
        api = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "paracosm"
            sys_version = ""
            protocol_version = "HTTP/1.1"
            timeout = 40  # a socket that says nothing for this long is closed

            def log_message(self, format: str, *args: Any) -> None:
                pass  # nothing about a request is written to the service's log

            def version_string(self) -> str:
                return "paracosm"  # and nothing about what it is built on is sent out

            def do_GET(self) -> None:
                api.handle(self, "GET")

            def do_HEAD(self) -> None:
                api.handle(self, "HEAD")

            def do_POST(self) -> None:
                api.handle(self, "POST")

            def do_OPTIONS(self) -> None:
                api.handle(self, "OPTIONS")

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])
        self._thread: threading.Thread | None = None

    def start(self) -> ApiServer:
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="api", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)

    # -- one request ---------------------------------------------------------------------------

    def _address(self, request: BaseHTTPRequestHandler) -> str:
        """Who is asking. Behind the tunnel every connection comes from this machine, and
        the tunnel says whose it really is; that header is believed from nowhere else."""
        peer = str(request.client_address[0])
        forwarded = request.headers.get("CF-Connecting-IP", "").strip()
        return forwarded[:64] if peer in LOCAL and forwarded else peer

    def _cors(self, request: BaseHTTPRequestHandler) -> dict[str, str]:
        origin = request.headers.get("Origin", "").rstrip("/")
        if not origin or origin not in self.origins:
            return {}
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Headers": "Authorization, Content-Type, X-App-Version",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Max-Age": "600",
            "Vary": "Origin",
        }

    def _send(
        self, request: BaseHTTPRequestHandler, status: int, body: Any,
        headers: dict[str, str] | None = None, raw: bytes | None = None,
        content_type: str = "application/json; charset=utf-8", head: bool = False,
    ) -> None:  # fmt: skip
        """``head`` answers a HEAD request: everything but the body."""
        # The app is told a date in the game's own words: the marks a chat's date carries
        # (``paracosm.dates``) mean nothing to it.
        said = "" if raw is not None else plain(json.dumps(body, ensure_ascii=False))
        data = raw if raw is not None else said.encode("utf-8")
        with contextlib.suppress(OSError):  # the app went away before it was answered
            request.send_response(status)
            request.send_header("Content-Type", content_type)
            request.send_header("Content-Length", str(len(data)))
            sent = {
                "Cache-Control": "public, max-age=86400" if raw else "no-store",
                "X-Content-Type-Options": "nosniff",
                **self._cors(request),
                **(headers or {}),
            }
            for name, value in sent.items():
                request.send_header(name, value)
            request.end_headers()
            if not head:
                request.wfile.write(data)

    def _raw(self, request: BaseHTTPRequestHandler, most: int) -> bytes:
        """A request's body, exactly as it was sent."""
        try:
            length = int(request.headers.get("Content-Length", "0"))
        except ValueError:
            raise Refused(400, "bad_request", "no length") from None
        if length <= 0:
            return b""
        if length > most:
            raise Refused(413, "too_large", "that is more than is read here")
        return request.rfile.read(length)

    def _body(self, request: BaseHTTPRequestHandler) -> dict[str, Any]:
        try:
            length = int(request.headers.get("Content-Length", "0"))
        except ValueError:
            raise Refused(400, "bad_request", "no length") from None
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise Refused(413, "too_large", "that is more than a move needs")
        try:
            body = json.loads(request.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Refused(400, "bad_request", "that is not JSON") from None
        if not isinstance(body, dict):
            raise Refused(400, "bad_request", "an object was expected")
        return body

    def _page(self, request: BaseHTTPRequestHandler, method: str, path: str) -> None:
        """One of the web build's files, or its own page for an address with nothing at it."""
        assert self.site is not None
        if not self.for_pages.allow(self._address(request)):
            raise Refused(429, "slow_down", "too many requests from here; wait a minute")
        page: Page | None = self.site.find(path)
        status = 200
        if page is None:
            page, status = self.site.missing, 404
            if page is None:
                raise Refused(404, "not_found", "there is nothing at that address")
        unchanged = status == 200 and request.headers.get("If-None-Match", "") == page.etag
        body = b"" if unchanged or method == "HEAD" else page.body
        with contextlib.suppress(OSError):  # the browser went away before it was answered
            request.send_response(304 if unchanged else status)
            request.send_header("Content-Type", page.content_type)
            if not unchanged:
                request.send_header("Content-Length", str(len(page.body)))
            request.send_header("Cache-Control", page.cache if status == 200 else "no-store")
            request.send_header("ETag", page.etag)
            request.send_header("X-Content-Type-Options", "nosniff")
            # A start code or an invitation rides in a page's address: it is not passed on
            # to any other site a page might link to.
            request.send_header("Referrer-Policy", "same-origin")
            request.end_headers()
            request.wfile.write(body)

    def handle(self, request: BaseHTTPRequestHandler, method: str) -> None:
        try:
            if method == "OPTIONS":
                self._send(request, 204, None, raw=b"")
                return
            path = urlparse(request.path).path
            if self.site is not None and method in ("GET", "HEAD") and not _is_api(path):
                self._page(request, method, path)
                return
            if method == "HEAD":
                raise Refused(405, "bad_request", "ask with GET")
            address = self._address(request)
            if method == "POST" and path.rstrip("/") == "/v1/store/notice":
                # The purchase provider, not a player: it has an allowance of its own, and
                # what it sends is read as it was sent, because it is signed that way.
                if not self.for_notices.allow(address):
                    raise Refused(429, "slow_down", "too many notices from here")
                heard = self.front.store_notice(
                    self._raw(request, MAX_NOTICE), dict(request.headers.items())
                )
                self._send(request, 200, heard)
                return
            if not self.by_address.allow(address):
                raise Refused(429, "slow_down", "too many requests from here; wait a minute")
            status, body = self.route(request, method, address)
            if isinstance(body, tuple):  # a file: (bytes, content type, and how it is cached)
                cache = {"Cache-Control": body[2]} if len(body) > 2 else None
                self._send(request, status, None, raw=body[0], content_type=body[1],
                           headers=cache)  # fmt: skip
            else:
                self._send(request, status, body)
        except Refused as refused:
            self._send(request, refused.status,
                       {"error": refused.code, "message": refused.message},
                       head=method == "HEAD")  # fmt: skip
        except Exception as exc:  # the server must outlive any one request
            self.front.svc.events.log("turn.failed", step="api", error=type(exc).__name__)
            self._send(request, 500, {"error": "failed", "message": "something went wrong here"},
                       head=method == "HEAD")  # fmt: skip

    def route(self, request: BaseHTTPRequestHandler, method: str, address: str) -> tuple[int, Any]:
        front = self.front
        url = urlparse(request.path)
        match = ROUTE.match(url.path)
        if match is None:
            raise Refused(404, "not_found", "there is nothing at that address")
        what, first, second = match.group(1), match.group(2) or "", match.group(3) or ""
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if what == "health" and method == "GET":
            return 200, {"ok": True, "version": __version__, "min_app_version": front.min_version}
        if what == "site" and method == "GET":
            return 200, front.site_info()
        if what == "legal" and method == "GET":
            return 200, front.legal_text(first)
        if what == "art" and method == "GET":
            found = front.art(first, second)
            if found is None:
                raise Refused(404, "not_found", "there is no such picture")
            return 200, (found.read_bytes(), "image/jpeg")
        if what == "face" and method == "GET":
            # Someone a story's hero has met. The address is the secret: it is named from
            # what the face was drawn from, and sent only to whose story has met them.
            found = front.face(first, second)
            if found is None:
                raise Refused(404, "not_found", "there is no such picture")
            return 200, (found.read_bytes(), "image/jpeg", FACE_FOREVER)
        if what == "map" and method == "GET":
            # A story's map, drawn beside its plan. As with a face, the address is the
            # secret: named from what the map was drawn from, sent only to who plays it.
            found = front.map_picture(first, second)
            if found is None:
                raise Refused(404, "not_found", "there is no such picture")
            return 200, (found.read_bytes(), "image/jpeg", FACE_FOREVER)
        if what not in KNOWN:
            raise Refused(404, "not_found", "there is nothing at that address")
        self._check_version(request)
        if what == "session" and method == "POST" and first in ("device", "telegram"):
            if not self.sign_ins.allow(address):
                raise Refused(429, "slow_down", "too many sign-ins from here; wait a minute")
            body = self._body(request)
            if first == "device":
                return 200, front.sign_in_device(
                    str(body.get("install") or ""), str(body.get("source") or ""), address
                )
            return 200, front.sign_in_telegram(str(body.get("init_data") or ""))
        if what == "walk" and method == "POST" and first == "still" and not second:
            # The picture a scene opens on, for the page that holds that scene and no
            # other: it is asked for by the page's own token. It is one player's, and
            # nothing between the game and their browser may keep it.
            picture, kind = front.walk_still(self._body(request), self._token(request))
            return 200, (picture, kind, "private, no-store")
        if what == "walk" and method == "POST" and first == "clip" and not second:
            # The clip a scene's page recorded of its act: the file itself, by the page's
            # own token. A file has no room for a token in it, so here it is the header.
            return 200, front.walk_clip(self._raw(request, MAX_CLIP), self._token(request))
        if what == "walk" and method == "POST" and first in WALK_STEPS and not second:
            # The page of a scene being stepped into. It is nobody's session: a pass
            # opens it once, and after that it is known by the token the pass was traded for.
            return 200, front.walk(first, self._body(request), self._token(request))
        session = front.session(self._token(request))
        if what == "session" and method == "POST" and first == "apple":
            # A second way back to an account the app is already signed in to.
            if not self.sign_ins.allow(address):
                raise Refused(429, "slow_down", "too many sign-ins from here; wait a minute")
            token = str(self._body(request).get("identity_token") or "")
            return 200, front.sign_in_apple(session, token)
        if what == "session" and method == "POST" and first == "age":
            return 200, front.age_signal(session, self._body(request).get("lower"))
        if what == "session" and method == "GET" and first == "nonce":
            return 200, front.nonce_for(session)
        if what == "session" and method == "POST" and first != "end":
            raise Refused(404, "not_found", "there is no such way to sign in")
        if what == "home" and method == "GET":
            return 200, front.home(session)
        if what == "table" and method == "GET":
            return 200, front.table_view(session, query.get("at", ""))
        if what == "passport" and method == "GET":
            return 200, front.passport(session)
        if what == "feed" and method == "GET":
            after = int(query.get("after", "0")) if query.get("after", "0").isdigit() else 0
            return 200, front.feed(session, after)
        if what == "turns" and method == "POST" and not first:
            made = front.act(session, self._body(request))
            return (202 if made["status"] == "pending" else 200), made
        if what == "turns" and method == "GET" and first:
            made = front.turn(session, first)
            return (202 if made["status"] == "pending" else 200), made
        if what == "link" and method == "POST":
            return 200, front.link(session, str(self._body(request).get("code") or ""))
        if what == "hero" and method == "POST" and not first:
            # A hero of the player's own, from a sentence they wrote.
            return 200, front.describe_hero(session, self._body(request))
        if what == "plans" and method == "GET":
            return 200, front.plans(session)
        if what == "store" and first == "sync" and method == "POST":
            return 200, front.store_sync(session)
        if what == "kept" and method == "GET":
            data, kind = front.kept(session, first, second)
            return 200, (data, kind, PRIVATE_FOREVER)
        if what == "push" and method == "GET" and not first:
            return 200, front.push_state(session)
        if what == "push" and method == "POST" and not first:
            body = self._body(request)
            return 200, front.push_on(session, str(body.get("address") or ""),
                                      body.get("reminders"))  # fmt: skip
        if what == "push" and method == "POST" and first == "off":
            return 200, front.push_off(session)
        if what == "session" and method == "POST" and first == "end":
            front.sessions.end(self._token(request))
            return 200, {"ok": True}
        raise Refused(404, "not_found", "there is nothing at that address")

    def _token(self, request: BaseHTTPRequestHandler) -> str:
        given = request.headers.get("Authorization", "")
        return given[7:].strip() if given.lower().startswith("bearer ") else ""

    def _check_version(self, request: BaseHTTPRequestHandler) -> None:
        """An app too old to be understood is told to update, and nothing else."""
        wanted = version_tuple(self.front.min_version)
        given = request.headers.get("X-App-Version", "")
        if wanted and given and version_tuple(given) < wanted:
            raise Refused(426, "update_needed", "this version of the app is too old: update it")
