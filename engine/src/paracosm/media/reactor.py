"""The video vendor (Reactor): scenes a player can walk into, run on its machines.

Everything here is an ordinary HTTPS request, so the engine installs nothing to use it.
The vendor's own words for things are kept on this side of the file only: a "session" is
one running scene, a "token" is what a page is handed so that it can reach one session
and nothing else, and the "key" is the account's secret, which never leaves the engine.

What the game relies on, read from the vendor's documentation on 14 December 2026:

- A session is billed for every second from the moment it is ready until it is ended,
  whether or not anyone is watching, and a dropped connection does not end it. So the
  game ends every session itself (``end``), and never trusts a page to.
- A token can be scoped to one model and one session, and a session it starts can be
  given a length after which the vendor ends it on its own (``mint_token``).
- A session can be started from a server with its picture and its description already
  in place (``create_file``, ``create_session``), read (``session``) and ended.
- The account's sessions for a day can be read back one by one, each with the key that
  started it (``day_sessions``), and the price list is public (``price``).

Every way a call can go wrong ends in one of three errors, so a caller has one decision
to make: ``VendorRefused`` (asking again in the same words will not help),
``VendorBusy`` (no place free just now: wait and ask again) or ``VendorUnavailable``
(not now).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from paracosm.clock import Clock, SystemClock
from paracosm.net import (
    HttpError,
    HttpTimeout,
    HttpUnreachable,
    request_json,
    request_raw,
)

API = "https://api.reactor.inc"
KEY_ENV = "REACTOR_API_KEY"
API_VERSION = "1"
ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# A session that is over, however it got there.
CLOSED = "CLOSED"
# States in which a client is attached and the model is running: the scene has started.
RUNNING = ("ACTIVE",)
# The client has gone and the model is still held, and still billed.
LEFT = ("INACTIVE",)
REFUSED_STATUSES = (400, 401, 402, 403, 404, 410, 413, 422, 426)
MAX_PLAYLIST = 512 * 1024
# The vendor's list of an account's sessions comes a page at a time, 200 at most a page.
LIST_PAGE, LIST_PAGES = 200, 50
Http = Callable[..., tuple[int, dict[str, str], Any]]
Raw = Callable[..., tuple[int, dict[str, str], bytes]]


class VendorError(Exception):
    """Something the vendor was asked for did not happen."""


class VendorRefused(VendorError):
    """The vendor will not do this: a bad key, no funds, a bad request, no such thing."""

    def __init__(self, words: str, status: int = 0, code: str = "") -> None:
        super().__init__(words)
        self.status, self.code = status, code


class VendorBusy(VendorError):
    """No place is free just now. ``retry_after`` is how long the vendor said to wait."""

    def __init__(self, words: str, retry_after: float | None = None) -> None:
        super().__init__(words)
        self.retry_after = retry_after


class VendorUnavailable(VendorError):
    """Not now: the vendor is slow, down or unreachable."""


@dataclass(frozen=True)
class Token:
    """What a page is handed. It reaches the sessions it was made for and nothing else."""

    jwt: str
    expires_at: float


@dataclass(frozen=True)
class Session:
    """One running scene, as the vendor reports it."""

    id: str
    state: str
    closed: bool
    model: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0
    ended_reason: str = ""
    ended_message: str = ""

    @property
    def running(self) -> bool:
        return not self.closed and self.state in RUNNING

    @property
    def left(self) -> bool:
        return not self.closed and self.state in LEFT

    @property
    def seconds(self) -> float:
        """How long it ran, by the vendor's own record: from when it was made to when
        its record last changed, which for a session that is over is when it ended."""
        return max(0.0, self.updated_at - self.created_at)


@dataclass(frozen=True)
class Ran:
    """One session as the vendor's own list of the account has it: which model, how long
    it ran, and which key started it. ``key`` is "" for one no key started, such as one
    played on the vendor's own site."""

    id: str
    model: str
    key: str
    seconds: float
    closed: bool


def _when(text: Any) -> float:
    """An RFC 3339 time as seconds since 1970, or 0.0 when it is not one."""
    if not isinstance(text, str) or not text:
        return 0.0
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def session_from(raw: Mapping[str, Any]) -> Session:
    ended = _mapping(raw.get("ended"))
    model = _mapping(raw.get("model"))
    state = str(raw.get("state") or "")
    return Session(
        id=str(raw.get("session_id") or ""),
        state=state,
        closed=bool(raw.get("closed")) or state == CLOSED,
        model=str(model.get("name") or ""),
        created_at=_when(raw.get("created_at")),
        updated_at=_when(raw.get("updated_at")),
        ended_reason=str(ended.get("reason") or ""),
        ended_message=str(ended.get("message") or "")[:300],
    )


class Reactor:
    # True only for the client the game's own tests are run with, which reaches a stand-in
    # and never the vendor (reactor_standin.py). A page is told, so that it draws a picture
    # of its own where no vendor will send one.
    standin = False

    def __init__(
        self,
        key: str,
        *,
        http: Http = request_json,
        raw: Raw = request_raw,
        clock: Clock | None = None,
        api: str = API,
    ) -> None:
        if not key:
            raise ValueError("the video vendor's key is required")
        self._key = key
        self.http = http
        self.raw = raw
        self.clock = clock or SystemClock()
        self.api = api.rstrip("/")
        self._account = ""
        # Models the vendor started a scene on while saying it will retire them.
        self.warned: set[str] = set()

    # -- one request ---------------------------------------------------------------------------

    def _headers(self, bearer: str | None = None) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {bearer or self._key}",
            "Reactor-API-Version": API_VERSION,
        }

    def _fail(self, exc: Exception) -> VendorError:
        if isinstance(exc, HttpError):
            answer = exc.json()
            code = str(answer.get("error") or "") if isinstance(answer, dict) else ""
            words = f"{exc.status} {code}".strip()
            if exc.status == 429:
                return VendorBusy(words, exc.retry_after)
            if exc.status in REFUSED_STATUSES:
                return VendorRefused(words, exc.status, code)
            return VendorUnavailable(words)
        return VendorUnavailable(type(exc).__name__)

    def _ask(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        bearer: str | None = None,
        timeout: float = 20.0,
        signed: bool = True,
    ) -> Any:
        return self._asked(method, path, body=body, bearer=bearer, timeout=timeout, signed=signed)[
            1
        ]

    def _asked(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        bearer: str | None = None,
        timeout: float = 20.0,
        signed: bool = True,
    ) -> tuple[Mapping[str, str], Any]:
        """One request: what the vendor said beside its answer (its headers), and the
        answer."""
        headers = self._headers(bearer) if signed else {"Reactor-API-Version": API_VERSION}
        try:
            _, said, answer = self.http(
                method, f"{self.api}{path}", body=body, headers=headers, timeout=timeout
            )
        except (HttpError, HttpTimeout, HttpUnreachable) as exc:
            raise self._fail(exc) from None
        return said or {}, answer

    # -- the account ---------------------------------------------------------------------------

    def me(self) -> dict[str, Any]:
        """Whose key this is: the account it acts in and what it may do there."""
        answer = self._ask("GET", "/me")
        if not isinstance(answer, dict) or not answer.get("account_id"):
            raise VendorUnavailable("an answer that names no account")
        self._account = str(answer["account_id"])
        roles = answer.get("roles")
        return {"account": self._account, "roles": list(roles) if isinstance(roles, list) else []}

    def account(self) -> str:
        if not self._account:
            self.me()
        return self._account

    def places(self) -> int:
        """How many sessions the account may run at once. 0 when the vendor does not say."""
        answer = self._ask("GET", f"/accounts/{self.account()}/quotas")
        quotas = answer.get("quotas") if isinstance(answer, dict) else None
        for quota in quotas if isinstance(quotas, list) else []:
            if isinstance(quota, dict) and quota.get("type") == "concurrent_sessions":
                try:
                    return max(0, int(quota.get("limit") or 0))
                except (TypeError, ValueError):
                    return 0
        return 0

    def price(self, model: str) -> float | None:
        """What a second of a model costs, in dollars, from the vendor's public list.
        None when the list does not name it."""
        answer = self._ask("GET", "/pricing", signed=False)
        models = answer.get("models") if isinstance(answer, dict) else None
        for entry in models if isinstance(models, list) else []:
            if isinstance(entry, dict) and entry.get("name") == model:
                try:
                    return float(_mapping(entry.get("rate")).get("amount_per_sec_usd") or "")
                except (TypeError, ValueError):
                    return None
        return None

    def standing(self, model: str) -> str:
        """How a model stands in the vendor's own list: "active", "deprecated" (it still
        works and has a date to stop), "disabled" (retired), or "" when the list does
        not name it."""
        short = model.rsplit("/", 1)[-1]
        answer = self._ask("GET", f"/models?{urlencode({'name': short})}")
        rows = answer if isinstance(answer, list) else []
        for row in rows:
            if isinstance(row, dict) and row.get("name") == model:
                return str(row.get("status") or "").lower()
        return ""

    def day_sessions(self, day: date) -> list[Ran]:
        """Every session the account made on one UTC day, from the vendor's own list. It
        is the whole account's: the game's own scenes, and anything else that used the
        account that day, each with the key that started it. Whoever reads it tells the
        two apart."""
        query = (f"after={day.isoformat()}&before={(day + timedelta(days=1)).isoformat()}"
                 f"&limit={LIST_PAGE}")  # fmt: skip
        found: list[Ran] = []
        cursor = ""
        for _ in range(LIST_PAGES):
            path = f"/accounts/{self.account()}/sessions?{query}"
            if cursor:
                path += f"&cursor={quote(cursor, safe='')}"
            answer = self._ask("GET", path, timeout=30)
            if not isinstance(answer, dict):
                raise VendorUnavailable("an answer that is not a list of sessions")
            rows = answer.get("sessions")
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict) or not row.get("session_id"):
                    continue
                state = str(row.get("state") or "")
                ran = _when(row.get("updated_at")) - _when(row.get("created_at"))
                found.append(Ran(
                    id=str(row["session_id"]), model=str(row.get("model") or ""),
                    key=str(row.get("created_by_api_key_id") or ""), seconds=max(0.0, ran),
                    closed=bool(row.get("closed")) or state == CLOSED,
                ))  # fmt: skip
            cursor = str(answer.get("next_cursor") or "")
            if not cursor:
                return found
        raise VendorUnavailable("more sessions in a day than can be read")

    # -- files ---------------------------------------------------------------------------------

    def create_file(self, name: str, data: bytes, mime_type: str) -> str:
        """Hand the vendor a file for a session that has not started yet. Returns the
        name the vendor gives it, good for a day."""
        if not data:
            raise VendorRefused("an empty file")
        slot = self._ask(
            "POST", "/files", body={"name": name, "size": len(data), "mime_type": mime_type}
        )
        file_id = str(slot.get("file_id") or "") if isinstance(slot, dict) else ""
        where = str(slot.get("presigned_url") or "") if isinstance(slot, dict) else ""
        if not ID_RE.match(file_id) or not where.startswith("https://"):
            raise VendorUnavailable("no place to put the file")
        try:
            # The place is the vendor's storage, and it is signed for exactly this size
            # and kind. The key is not sent there: the address is its own permission.
            self.raw(
                "PUT", where, data=data,
                headers={"Content-Type": mime_type, "Content-Length": str(len(data))},
                timeout=40.0,
            )  # fmt: skip
        except (HttpError, HttpTimeout, HttpUnreachable) as exc:
            raise self._fail(exc) from None
        return file_id

    # -- tokens --------------------------------------------------------------------------------

    def mint_token(
        self,
        model: str,
        *,
        lasts: int,
        session_seconds: int,
        sessions: int = 1,
        bind: Sequence[str] = (),
    ) -> Token:
        """A token that may start ``sessions`` sessions of one model, each ended by the
        vendor itself after ``session_seconds``, and may do nothing else. With ``bind``
        it reaches those sessions, already running, as well."""
        resources: dict[str, Any] = {"models": {"match": [model]}}
        if bind:
            resources["sessions"] = {"bind": list(bind)}
        body = {
            "expires_after": int(lasts),
            "authorization_details": [
                {
                    "type": "session",
                    "resources": resources,
                    "constraints": {
                        "max_sessions": int(sessions) + len(bind),
                        "max_session_duration_seconds": int(session_seconds),
                    },
                }
            ],
        }
        answer = self._ask("POST", "/tokens", body=body)
        jwt = str(answer.get("jwt") or "") if isinstance(answer, dict) else ""
        if not jwt:
            raise VendorUnavailable("an answer that holds no token")
        try:
            expires = float(answer.get("expires_at") or 0.0)
        except (TypeError, ValueError):
            expires = 0.0
        return Token(jwt, expires or self.clock.now() + int(lasts))

    # -- sessions ------------------------------------------------------------------------------

    def create_session(
        self,
        model: str,
        *,
        token: Token | None = None,
        files: Sequence[str] = (),
        state: Mapping[str, Any] | None = None,
        commands: Sequence[Mapping[str, Any]] = (),
        steps: int = 0,
    ) -> Session:
        """Start a session. Made with a ``token``, it is that token's own session: the
        token's length limit applies to it and the token can reach it. ``state`` and
        ``commands`` are applied when it starts, before anyone is watching; ``files``
        are files made earlier that the commands may name; with ``steps`` it ends by
        itself after that many steps of the model."""
        extra: dict[str, str] = {}
        if files:
            extra["file_ids"] = json.dumps(list(files))
        if state or commands:
            starting: dict[str, Any] = {}
            if state:
                starting["state"] = dict(state)
            if commands:
                starting["commands"] = [dict(command) for command in commands]
            extra["starting_input"] = json.dumps(starting, ensure_ascii=False)
        if steps > 0:
            extra["steps"] = str(int(steps))
        body: dict[str, Any] = {"model": {"name": model}}
        if extra:
            body["extra_configs"] = extra
        said, answer = self._asked(
            "POST", "/sessions", body=body, bearer=token.jwt if token else None, timeout=30.0
        )
        if not isinstance(answer, dict) or not ID_RE.match(str(answer.get("session_id") or "")):
            raise VendorUnavailable("an answer that names no session")
        if str(said.get("deprecation", "")).strip().lower() == "true":
            # The vendor's own notice, on every scene it starts on a model it will retire.
            self.warned.add(model)
        made = session_from(answer)
        return made if made.created_at else _at(made, self.clock.now())

    def session(self, session_id: str, token: Token | None = None) -> Session:
        """A session as it stands now. Asked with a ``token``, it is asked as a page
        would ask: the token must be one that reaches this session."""
        if not ID_RE.match(session_id):
            raise VendorRefused("that is not a session's name")
        answer = self._ask("GET", f"/sessions/{session_id}", bearer=token.jwt if token else None)
        if not isinstance(answer, dict):
            raise VendorUnavailable("an answer that is not a session")
        return session_from({"session_id": session_id, **answer})

    def end(self, session_id: str, reason: str = "") -> bool:
        """End a session now, whatever it is doing. Returns False when the vendor says
        there is no such session of ours to end, which is also what it says of one that
        is already over and forgotten."""
        if not ID_RE.match(session_id):
            return False
        try:
            self._ask(
                "DELETE", f"/sessions/{session_id}",
                body={"reason": reason[:200]} if reason else None,
            )  # fmt: skip
        except VendorRefused as refused:
            if refused.status in (403, 404):
                return False
            raise
        return True

    def playlist(self, session_id: str) -> tuple[str, float]:
        """The recording of a session, as a list of its pieces. Returns (the list, 0) when
        it is there, ("", seconds to wait) while it is still being written, the wait never
        less than a second. Raises
        ``VendorRefused`` when the session was not recorded or the recording is gone."""
        if not ID_RE.match(session_id):
            raise VendorRefused("that is not a session's name")
        try:
            status, headers, body = self.raw(
                "GET", f"{self.api}/clips?session_id={session_id}", headers=self._headers(),
                timeout=30.0, max_bytes=MAX_PLAYLIST,
            )  # fmt: skip
        except (HttpError, HttpTimeout, HttpUnreachable) as exc:
            raise self._fail(exc) from None
        if status == 202:
            try:
                wait = float(headers.get("retry-after") or 5.0)
            except ValueError:
                wait = 5.0
            return "", max(1.0, min(wait, 30.0))
        listed = body.decode("utf-8", "replace").strip()
        # An answer with nothing in it is not a recording: it is taken for "not yet", with
        # a wait, so that whoever is waiting for one does not ask again in the same instant.
        return (listed, 0.0) if listed else ("", 5.0)


def _at(session: Session, now: float) -> Session:
    return Session(
        id=session.id, state=session.state, closed=session.closed, model=session.model,
        created_at=now, updated_at=now, ended_reason=session.ended_reason,
        ended_message=session.ended_message,
    )  # fmt: skip


def pieces(playlist: str) -> tuple[str, list[str]]:
    """The addresses a recording's list names: its opening piece, and the pieces after
    it, in order. A piece the vendor could not record is left out."""
    first = ""
    rest: list[str] = []
    gap = False
    for line in playlist.splitlines():
        line = line.strip()
        if line.startswith("#EXT-X-MAP:"):
            found = re.search(r'URI="([^"]+)"', line)
            first = found.group(1) if found else ""
        elif line.startswith("#EXT-X-GAP"):
            gap = True
        elif line and not line.startswith("#"):
            if not gap and line.startswith("https://"):
                rest.append(line)
            gap = False
    return first, rest


__all__ = [
    "API", "CLOSED", "KEY_ENV", "Ran", "Reactor", "Session", "Token", "VendorBusy",
    "VendorError", "VendorRefused", "VendorUnavailable", "pieces", "session_from",
]  # fmt: skip
