"""A stand-in for the video vendor, speaking its API as its documentation and three real
runs on 14 December 2026 showed it. For the tests, the drill and the app's own browser
test: it spends nothing and reaches nobody.

It keeps sessions, files and tokens in memory and answers the engine's own client
(``paracosm.media.reactor.Reactor``) through the two callables the client is handed. What
a real session does over time is told to it from outside: ``play`` adds seconds of
recording, ``close`` ends one the way the vendor would.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from paracosm.clock import Clock
from paracosm.net import HttpError

KEY = "rk_standin_the_games_own_key"
KEY_ID = "6f1d2c3b-0000-4000-8000-00000000000a"  # how the vendor names that key in its lists
ACCOUNT = "2a146713-0000-4000-8000-000000000001"
STORAGE = "https://storage.vendor.test"
PRICES = {
    "reactor/lingbot-world-2": "0.0070",
    "reactor/helios": "0.0017",
    "reactor/happy-oyster-adventure": "0.0278",
    "reactor/happy-oyster-director": "0.0350",
}
DIRECTOR = "reactor/happy-oyster-director"
# A world is not recorded, and neither is a directed scene: the picture goes from its maker
# straight to the page.
UNRECORDED = ("reactor/happy-oyster-adventure", DIRECTOR)
# What each of the two is asked for besides its words and its picture, as the vendor's own
# list of commands has it (read 25 December 2026): a world is told the view, and a directed
# scene how it is filmed. Neither takes the other's.
WORLD_VIEWS = {"perspective": ("first_person", "third_person")}
DIRECTED_WAYS = {
    "layout": ("Stable", "Fast"),
    "narrative": ("Calm", "Dramatic", "Normal"),
    "resolution": ("480p", "720p"),
}
WORLD_WORDS = 2000  # the longest description a world's maker reads
PIECE_SECONDS = 4.0
STEP_SECONDS = 1.8  # how long one step of a run takes, and how much recording it leaves


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat().replace("+00:00", "Z")


class Vendor:
    def __init__(self, clock: Clock, *, places: int = 5) -> None:
        self.clock = clock
        self.quota = places
        self.sessions: dict[str, dict[str, Any]] = {}
        self.files: dict[str, dict[str, Any]] = {}
        self.tokens: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.sent: list[Any] = []  # every body the engine sent, to look for what must not leave
        self.down = False  # every call fails as a server that is away
        self.busy = 0  # this many session starts are answered "no place free"
        self.refuse_key = False
        self.funds = True
        self.token_starts = True  # whether a token may start a session, as a page's must
        self.records = True  # whether sessions are recorded
        self.prices = dict(PRICES)
        self.retired: set[str] = set()  # models it has retired: a start answers 410
        self.retiring: set[str] = set()  # models it still runs, and says it will retire
        # A recording's own bytes: its opening piece and the pieces after it. Left unset,
        # a piece is a few words saying which piece it is.
        self.recording: tuple[bytes, list[bytes]] | None = None
        self.moderates = False  # a run with steps is stopped by the vendor's own checker
        self.stalls = False  # a run with steps never finishes them
        self.blank = False  # a recording's list comes back with nothing in it
        # Set to a reason, a session is ended by the vendor the moment it is made: with
        # "START_REFUSED" as a model does that will not take what it was started with.
        self.gives_up = ""

    # -- what a test tells it ------------------------------------------------------------------

    def play(self, session_id: str, seconds: float) -> None:
        """The scene has been playing for this long: its recording grows with it."""
        self.sessions[session_id]["played"] += seconds

    def close(self, session_id: str, reason: str = "STOPPED", message: str = "") -> None:
        session = self.sessions[session_id]
        if session["state"] == "CLOSED":
            return
        session.update(state="CLOSED", closed=True, updated_at=self.clock.now(),
                       ended={"at": _iso(self.clock.now()), "reason": reason,
                              "message": message})  # fmt: skip

    def open_sessions(self) -> list[str]:
        return [sid for sid, s in self.sessions.items() if s["state"] != "CLOSED"]

    def elsewhere(self, model: str, seconds: float, key: str = "", ago: float = 0.0) -> str:
        """Something other than the game used the account: a session that is over, made
        by another key (``key``) or by no key at all, as one played on the vendor's own
        site is. With the game's own key's name it is one the game's key made and the
        game knows nothing of."""
        session_id = str(uuid.uuid4())
        made = self.clock.now() - ago - seconds
        self.sessions[session_id] = {
            "session_id": session_id, "state": "CLOSED", "closed": True,
            "model": {"name": model, "version": "1.0.0"}, "created_at": made,
            "updated_at": made + seconds, "starting": {}, "files": [], "steps": 0,
            "max_seconds": None, "played": 0.0, "recorded": False, "by": "", "key_id": key,
            "ended": {"at": _iso(made + seconds), "reason": "USER_REQUEST", "message": ""},
        }  # fmt: skip
        return session_id

    def _expire(self) -> None:
        """What the vendor does by itself: a session made with a token that set a length
        is ended when it has run that long."""
        now = self.clock.now()
        for sid, session in self.sessions.items():
            limit = session.get("max_seconds")
            if session["state"] != "CLOSED" and limit and now - session["created_at"] >= limit:
                self.close(sid, "MAX_DURATION_EXCEEDED")
            # A run told to start and given a number of steps plays them with nobody
            # watching, and stops when they are done.
            steps = session.get("steps") or 0
            told = [c.get("command") for c in session.get("starting", {}).get("commands", [])]
            if session["state"] != "CLOSED" and steps and "start" in told:
                if self.moderates:
                    self.close(sid, "MODERATED", "the content was not allowed")
                elif not self.stalls and now - session["created_at"] >= steps * STEP_SECONDS:
                    session["played"] = steps * STEP_SECONDS
                    self.close(sid, "STOPPED", "the requested steps are complete")

    # -- the two callables the client is handed -------------------------------------------------

    def http(self, method: str, url: str, *, body: Any = None, headers: Any = None,
             timeout: float = 20.0) -> tuple[int, dict[str, str], Any]:  # fmt: skip
        path = url.split("api.reactor.inc", 1)[-1]
        self.calls.append((method, path.split("?")[0]))
        if body is not None:
            self.sent.append(body)
        if self.down:
            raise HttpError(503, '{"error": "unavailable"}')
        self._expire()
        headers = dict(headers or {})
        if path == "/pricing":
            models = [{"name": name, "rate": {"amount_per_sec_usd": usd}}
                      for name, usd in self.prices.items()]  # fmt: skip
            return 200, {}, {"settings": {"currency_code": "USD"}, "models": models}
        bearer = str(headers.get("Authorization", "")).removeprefix("Bearer ")
        token = self.tokens.get(bearer)
        if bearer != KEY and token is None or self.refuse_key:
            raise HttpError(401, '{"error": "unauthorized"}')
        if token is not None and not path.startswith(("/sessions", "/clips")):
            raise HttpError(401 if path in ("/tokens", "/files") else 403, '{"error": "forbidden"}')
        if method == "GET" and path == "/me":
            return 200, {}, {"id": "user-1", "account_id": ACCOUNT, "roles": ["developer"]}
        if method == "GET" and path == f"/accounts/{ACCOUNT}/quotas":
            return 200, {}, {"quotas": [
                {"type": "concurrent_sessions", "limit": self.quota, "source": "default"},
                {"type": "sessions_per_minute", "limit": 10, "source": "default"},
            ]}  # fmt: skip
        if method == "GET" and path.split("?")[0] == f"/accounts/{ACCOUNT}/sessions":
            return 200, {}, self._listed(path)
        if method == "POST" and path == "/tokens":
            return 200, {}, self._mint(body or {})
        if method == "POST" and path == "/files":
            return 201, {}, self._file(body or {})
        if method == "POST" and path == "/sessions":
            started = self._start(body or {}, token, bearer)
            model = str(((body or {}).get("model") or {}).get("name") or "")
            said = (
                {
                    "deprecation": "true",
                    "link": '<https://docs.reactor.inc/deprecations>; rel="deprecation"',
                }
                if model in self.retiring
                else {}
            )
            return 201, said, started
        if method == "GET" and path.split("?")[0] == "/models":
            wanted = path.partition("name=")[2].split("&")[0].lower()
            return 200, {}, [
                {"name": name, "status": "disabled" if name in self.retired
                 else "deprecated" if name in self.retiring else "active"}
                for name in sorted(self.prices) if wanted in name.lower()
            ]  # fmt: skip
        found = re.fullmatch(r"/sessions/([0-9a-f-]{36})", path)
        if found:
            session = self.sessions.get(found.group(1))
            if session is None or (token is not None and found.group(1) not in token["bound"]):
                raise HttpError(403, '{"error": "forbidden"}')
            if method == "GET":
                return 200, {}, self._shown(session)
            if method == "DELETE":
                why = str((body or {}).get("reason", ""))
                self.close(session["session_id"], "USER_REQUEST", why)
                return 200, {}, None
        raise HttpError(404, '{"error": "not_found"}')

    def raw(
        self, method: str, url: str, *, data: bytes | None = None, headers: Any = None,
        timeout: float = 20.0, max_bytes: int = 0,
    ) -> tuple[int, dict[str, str], bytes]:  # fmt: skip
        self.calls.append((method, url.split("?")[0].replace("https://api.reactor.inc", "")))
        if self.down:
            raise HttpError(503, "")
        headers = dict(headers or {})
        if method == "PUT" and url.startswith(STORAGE):
            file = self.files[url.rsplit("/", 1)[1]]
            if len(data or b"") != file["size"] or headers.get("Content-Type") != file["mime_type"]:
                raise HttpError(403, "SignatureDoesNotMatch")
            file["data"] = data
            return 200, {}, b""
        found = re.search(r"/clips\?session_id=([0-9a-f-]{36})", url)
        if method == "GET" and found:
            session = self.sessions.get(found.group(1))
            if session is None:
                raise HttpError(403, '{"error": "forbidden"}')
            if not session["recorded"]:
                raise HttpError(404, '{"error": "not_found"}')
            if self.blank:
                return 200, {}, b""
            whole = int(session["played"] // PIECE_SECONDS)
            last = session["played"] - whole * PIECE_SECONDS
            count = whole + (1 if session["state"] == "CLOSED" and last > 0.2 else 0)
            if count == 0:
                if session["state"] == "CLOSED":
                    raise HttpError(410, '{"error": "recording_failed"}')
                return 202, {"retry-after": "4"}, b'{"status": "recording_in_progress"}'
            if self.recording is not None:
                count = len(self.recording[1])
            sid = session["session_id"]
            lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-TARGETDURATION:4",
                     "#EXT-X-PLAYLIST-TYPE:VOD",
                     f'#EXT-X-MAP:URI="{STORAGE}/chunks/{sid}/init.mp4?signature=a"']  # fmt: skip
            for n in range(count):
                lines += ["#EXTINF:4.000,", f"{STORAGE}/chunks/{sid}/{n}.m4s?signature=b"]
            lines.append("#EXT-X-ENDLIST")
            return 200, {}, "\n".join(lines).encode()
        found = re.fullmatch(rf"{STORAGE}/chunks/([0-9a-f-]{{36}})/(init\.mp4|\d+\.m4s)\?.*", url)
        if method == "GET" and found:
            if headers.get("Authorization"):
                raise HttpError(400, "a signed address takes no other credential")
            if self.recording is not None:
                name = found.group(2)
                part = (self.recording[0] if name == "init.mp4"
                        else self.recording[1][int(name.split(".")[0])])  # fmt: skip
                return 200, {"content-type": "video/mp4"}, part
            return 200, {"content-type": "video/mp4"}, f"<{found.group(2)}>".encode()
        raise HttpError(404, "")

    # -- what it does --------------------------------------------------------------------------

    def _mint(self, body: dict[str, Any]) -> dict[str, Any]:
        detail = (body.get("authorization_details") or [{}])[0]
        limits = detail.get("constraints") or {}
        resources = detail.get("resources") or {}
        bound = list((resources.get("sessions") or {}).get("bind") or [])
        for session_id in bound:
            if session_id not in self.sessions or self.sessions[session_id]["state"] == "CLOSED":
                raise HttpError(403, '{"error": "forbidden"}')
        jwt = f"jwt.{uuid.uuid4().hex}.sig"
        lasts = min(int(body.get("expires_after") or 3600), 21_600)
        self.tokens[jwt] = {
            "models": list((resources.get("models") or {}).get("match") or []),
            "left": int(limits.get("max_sessions") or 5) - len(bound),
            "max_seconds": limits.get("max_session_duration_seconds"),
            "bound": bound,
            "expires_at": self.clock.now() + lasts,
        }
        return {"jwt": jwt, "expires_at": int(self.clock.now() + lasts)}

    def _file(self, body: dict[str, Any]) -> dict[str, Any]:
        if set(body) != {"name", "size", "mime_type"} or int(body["size"]) < 1:
            raise HttpError(400, '{"error": "invalid_argument"}')
        file_id = str(uuid.uuid4())
        self.files[file_id] = {**body, "data": None}
        return {"file_id": file_id, "presigned_url": f"{STORAGE}/{file_id}",
                "expires_at": _iso(self.clock.now() + 86_400)}  # fmt: skip

    def _start(self, body: dict[str, Any], token: dict[str, Any] | None,
               bearer: str) -> dict[str, Any]:  # fmt: skip
        model = str((body.get("model") or {}).get("name") or "")
        if model not in self.prices:
            raise HttpError(404, '{"error": "not_found", "resource": "model"}')
        if model in self.retired:
            raise HttpError(410, '{"error": "gone", "message": "the model has been retired"}')
        if token is not None and (model not in token["models"] or token["left"] < 1):
            raise HttpError(403, '{"error": "forbidden"}')
        if token is not None and not self.token_starts:
            raise HttpError(403, '{"error": "forbidden"}')
        if not self.funds:
            raise HttpError(402, '{"error": "credits_depleted"}')
        if self.busy > 0 or len(self.open_sessions()) >= self.quota:
            self.busy = max(0, self.busy - 1)
            raise HttpError(429, '{"error": "quota_exceeded", "retry_after_seconds": 6}', 6.0)
        extra = body.get("extra_configs") or {}
        files = json.loads(extra.get("file_ids") or "[]")
        for file_id in files:
            if self.files.get(file_id, {}).get("data") is None:
                raise HttpError(400, '{"error": "invalid_request", "message": "file"}')
        starting = json.loads(extra.get("starting_input") or "{}")
        for command in starting.get("commands") or []:
            # A place built before is opened by the name it was given then, and nothing
            # else is said with it.
            if command.get("command") == "attach_world":
                named = command.get("data") or {}
                if list(named) != ["encrypted_world_id"] or not isinstance(
                    named["encrypted_world_id"], str
                ):
                    raise HttpError(400, '{"error": "invalid_request", "message": "attach_world"}')
                continue
            # A world is told to build itself as the session is made. Its maker reads a
            # description of a certain length, in one of two views, and a picture that
            # was handed over for this session.
            if command.get("command") != "create_world":
                continue
            data = command.get("data") or {}
            words = data.get("prompt")
            frame = (data.get("first_frame_image") or {}).get("upload_id")
            asked, others = (
                (DIRECTED_WAYS, WORLD_VIEWS) if model == DIRECTOR else (WORLD_VIEWS, DIRECTED_WAYS)
            )
            if (not isinstance(words, str) or not 0 < len(words) <= WORLD_WORDS
                    or any(data.get(name) not in known for name, known in asked.items())
                    or any(name in data for name in others)
                    or frame not in files):  # fmt: skip
                raise HttpError(400, '{"error": "invalid_request", "message": "create_world"}')
        session_id = str(uuid.uuid4())
        now = self.clock.now()
        self.sessions[session_id] = {
            "session_id": session_id, "state": "ACTIVE", "closed": False,
            "model": {"name": model, "version": "1.0.0"}, "created_at": now, "updated_at": now,
            "starting": starting, "files": files, "steps": int(extra.get("steps") or 0),
            "max_seconds": token["max_seconds"] if token else None, "played": 0.0,
            "recorded": self.records and model not in UNRECORDED, "by": bearer,
            "key_id": KEY_ID,
        }  # fmt: skip
        if token is not None:
            token["left"] -= 1
            token["bound"].append(session_id)
        if self.gives_up:
            self.close(session_id, self.gives_up, "the vendor ended it by itself")
        return {"session_id": session_id, "state": "CREATED", "model": {"name": model},
                "cluster": "c1", "zone": "us-west"}  # fmt: skip

    def _shown(self, session: dict[str, Any]) -> dict[str, Any]:
        if session["state"] != "CLOSED":
            session["updated_at"] = max(session["updated_at"], session["created_at"])
        shown = {key: session[key] for key in ("session_id", "state", "closed", "model")}
        shown["created_at"] = _iso(session["created_at"])
        shown["updated_at"] = _iso(session["updated_at"])
        if "ended" in session:
            shown["ended"] = session["ended"]
        return shown

    def _listed(self, path: str) -> dict[str, Any]:
        """The account's sessions made in a span of days, newest first, a page at a time."""
        after = re.search(r"after=(\d{4}-\d\d-\d\d)", path)
        before = re.search(r"before=(\d{4}-\d\d-\d\d)", path)
        size = re.search(r"limit=(\d+)", path)
        cursor = re.search(r"cursor=(\d+)", path)

        def midnight(found: re.Match[str] | None, otherwise: float) -> float:
            if found is None:
                return otherwise
            return datetime.fromisoformat(found.group(1)).replace(tzinfo=UTC).timestamp()

        start, end = midnight(after, 0.0), midnight(before, float("inf"))
        limit = int(size.group(1)) if size else 50
        if not 1 <= limit <= 200:
            raise HttpError(400, '{"error": "invalid_argument"}')
        now = self.clock.now()
        rows = []
        for session in sorted(self.sessions.values(), key=lambda s: -s["created_at"]):
            if not start <= session["created_at"] < end:
                continue
            closed = session["state"] == "CLOSED"
            row = {
                "session_id": session["session_id"], "model": session["model"]["name"],
                "state": session["state"], "closed": closed,
                "created_at": _iso(session["created_at"]),
                "updated_at": _iso(session["updated_at"] if closed else now),
                "recording_enabled": bool(session["recorded"]),
            }  # fmt: skip
            if session.get("key_id"):
                row["created_by_api_key_id"] = session["key_id"]
            rows.append(row)
        at = int(cursor.group(1)) if cursor else 0
        page = rows[at : at + limit]
        more = at + limit < len(rows)
        return {"sessions": page, "total": len(page), "limit": limit, "offset": 0,
                "has_more": more, "next_cursor": str(at + limit) if more else None}  # fmt: skip


def standin_reactor(clock: Clock) -> tuple[Any, Vendor]:
    """The engine's own client, talking to a stand-in vendor."""
    from paracosm.media.reactor import Reactor

    vendor = Vendor(clock)
    stood = Reactor(KEY, http=vendor.http, raw=vendor.raw, clock=clock)
    stood.standin = True
    return stood, vendor
