"""The app's side of the drill: phones beside the chats.

The drill's Telegram chats are joined by installs of the app, playing through the API over
HTTP as a phone does. While they play:

- turns die half-way, and the phone asks again with the same id;
- plans are bought. A stand-in for the purchase provider, answering in the shapes its own
  documentation gives, holds what each buyer holds and tells the game with signed notices:
  some once, some twice, some late, some never, and some forged;
- a second phone finds its account through Sign in with Apple and sits down at the first
  phone's table, so that two phones play one story.

Then every phone is checked the way every chat is. Nothing one table wrote was shown at
another, in a chat or on a phone. Every scene written at a table is in each of its phones'
feeds exactly once, in order. Asking twice for a turn gave the same turn. And the game's
books say what the store's say, for every buyer and for nobody else.

``--break feed`` makes the API answer one phone from another phone's table, and the drill
has to notice.
"""

from __future__ import annotations

import copy
import http.client
import json
import random
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from paracosm.api.front import SHARED_TABLE, AppFrontend, Refused
from paracosm.api.server import ApiServer
from paracosm.api.sessions import Session, device_id
from paracosm.billing.appstore import AUTH_ENV, KEY_ENV, SIGNING_ENV, AppStore, signed
from paracosm.billing.appstore import PLATFORM as STORE
from paracosm.billing.sales import LIVE
from paracosm.core.engine import Engine
from paracosm.store.tables import table_folder

if TYPE_CHECKING:
    from paracosm.tools.drill import Drill

PLATFORM = "app"
KEYS = {KEY_ENV: "sk_drill", AUTH_ENV: "Bearer drill-notices", SIGNING_ENV: "whsec_drill"}
PLAN = "resident"  # the plan the drill's buyers buy
APPLE = "drill-apple:"  # how the drill's stand-in for Apple spells a token
MONTH = 31 * 86_400.0
SETTINGS = (
    '[api]\npages = ""\nnew_installs_per_address = 0\n[apple]\nbundle_id = "drill.paracosm"\n'
)


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Provider:
    """The purchase provider: what each buyer holds, and its answer when the game asks."""

    def __init__(self, now: Callable[[], float]) -> None:
        self.now = now
        self.buyers: dict[str, dict[str, Any]] = {}
        self.asked = 0
        self._charges = 0
        self._lock = threading.Lock()

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        buyer = unquote(url.rsplit("/", 1)[1])
        with self._lock:
            self.asked += 1
            if method == "DELETE":
                self.buyers.pop(buyer, None)
                return 200, {}, {"app_user_id": buyer, "deleted": True}
            held = self.buyers.get(buyer) or {"subscriptions": {}, "non_subscriptions": {}}
            subscriber = {**copy.deepcopy(held), "original_app_user_id": buyer}
        return 200, {}, {"subscriber": subscriber}

    def buy(self, buyer: str, product: str) -> str:
        """A plan begins: a charge, paid up to a month from now."""
        with self._lock:
            self._charges += 1
            charge, now = f"30000007{self._charges:05d}", self.now()
            held = self.buyers.setdefault(buyer, {"subscriptions": {}, "non_subscriptions": {}})
            held["subscriptions"][product] = {
                "store": "app_store", "is_sandbox": False, "period_type": "normal",
                "ownership_type": "PURCHASED", "store_transaction_id": charge,
                "original_purchase_date": _iso(now), "purchase_date": _iso(now),
                "expires_date": _iso(now + MONTH), "unsubscribe_detected_at": None,
                "billing_issues_detected_at": None, "grace_period_expires_date": None,
                "refunded_at": None, "auto_resume_date": None,
            }  # fmt: skip
        return charge

    def refund(self, buyer: str, product: str) -> None:
        with self._lock:
            self.buyers[buyer]["subscriptions"][product]["refunded_at"] = _iso(self.now())

    def holds(self, buyer: str, product: str) -> bool:
        with self._lock:
            entry = self.buyers.get(buyer, {}).get("subscriptions", {}).get(product)
        return entry is not None and entry["refunded_at"] is None

    def charge(self, buyer: str, product: str) -> str:
        """The store's id for the charge that pays for what a buyer holds."""
        with self._lock:
            entry = self.buyers.get(buyer, {}).get("subscriptions", {}).get(product) or {}
        return str(entry.get("store_transaction_id") or "")

    def issued(self) -> set[str]:
        """Every charge the store ever took."""
        with self._lock:
            return {f"30000007{number:05d}" for number in range(1, self._charges + 1)}


@dataclass
class Phone:
    """One install of the app, and what it has seen."""

    number: int
    install: str
    address: str  # every phone is somewhere of its own
    token: str = ""
    pending: dict[str, Any] | None = None  # a move sent whose answer has not been had
    scene: dict[str, Any] | None = None  # the newest thing on screen with buttons
    seen: int = 0  # how far down its table's feed it has read
    # Every turn it was shown as it went along, asking each time for "what is new since
    # the last one I have", as the app does. Compared at the end with the feed read whole.
    shown: set[int] = field(default_factory=set)
    caught_up: bool = False  # its last look reached the end of its feed
    moves: int = 0
    buyer: str = ""  # the name it buys under, once it has asked
    bought: bool = False
    apple: str = ""  # the Apple ID its account is kept with
    twin_of: int | None = None  # a second phone of the same person
    joined: bool = False
    feed: list[dict[str, Any]] = field(default_factory=list)  # read whole, at the end

    @property
    def canary(self) -> str:
        return f"canary{900_000 + self.number}x"


class AppSide:
    def __init__(self, drill: Drill, count: int) -> None:
        self.d = drill
        self.svc = drill.svc
        self.rng = random.Random(drill.rng.random())
        self.provider = Provider(self.svc.clock.now)
        self.phones: list[Phone] = []
        self.base = ""
        self.front: AppFrontend | None = None
        self.api: ApiServer | None = None
        self.broken = False
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="phone")
        self._calls: list[Future[None]] = []
        self._notices: list[dict[str, Any]] = []  # notices the provider still has to send
        self._events = 0
        self._lock = threading.Lock()
        self._mid_moves = 0  # moves that were being written when the drill considered a look
        self._at: dict[str, list[Phone]] = {}  # which phones sit at a table, once found
        self._direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        plan = next((p for p in self.svc.catalogue.on_sale() if p.key == PLAN), None)
        self.product = plan.apple if plan is not None else ""
        # The drill is about isolation, not about who may play or buy: everyone is let in.
        self.svc.switches.set("app_devices", True)
        self.svc.switches.set("apple_payments", True)
        for number in range(max(0, count)):
            self._add_phone(number)
        # One phone in four belongs to someone who will get a second phone.
        for phone in self.phones[::4][: max(1, count // 4)] if count >= 2 else []:
            phone.apple = f"000{phone.number}.drill"

    def _add_phone(self, number: int, twin_of: int | None = None) -> Phone:
        install = f"{number:04d}" + self.rng.getrandbits(160).to_bytes(20, "big").hex()
        phone = Phone(number, install, f"10.9.{number // 250}.{number % 250 + 1}", twin_of=twin_of)
        self.svc.identities.allow(PLATFORM, device_id(install) or "", note="the drill")
        self.phones.append(phone)
        return phone

    # -- the process: started, killed and started again with the engine -----------------------

    def start(self, engine: Engine) -> None:
        store = AppStore(self.svc, http=self.provider, env=KEYS)
        store.install(engine)
        engine.appstore = store
        self.front = AppFrontend(self.svc, engine)
        self.front.who_at_apple = self._apple
        act = self.front.act

        def guarded(session: Session, body: Any, **how: Any) -> dict[str, Any]:
            try:
                return act(session, body, **how)
            except BaseException as died:
                if type(died).__name__ != "Crash":
                    raise
                # The process died with this move half-made. A phone is told nothing at
                # all then; here it is told to ask again, which is what it does either way.
                raise Refused(503, "away", "the game is restarting") from None

        self.front.act = guarded  # type: ignore[method-assign]
        if self.broken:
            self._cross_feeds()
        self.api = ApiServer(self.front).start()
        self.base = f"http://127.0.0.1:{self.api.port}"

    def stop(self) -> None:
        if self.api is not None:
            self.api.stop()
            self.api = None

    def close(self) -> None:
        self.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def busy(self) -> bool:
        with self._lock:
            self._calls = [call for call in self._calls if not call.done()]
            return bool(self._calls)

    @staticmethod
    def _apple(token: str, session: Session) -> str | None:
        """Apple, as far as the drill goes: a token names whoever it says it names."""
        return token[len(APPLE) :] if token.startswith(APPLE) and len(token) > len(APPLE) else None

    # -- talking to the API as a phone does ------------------------------------------------------

    def _call(
        self, phone: Phone | None, method: str, path: str, body: Any = None,
        headers: dict[str, str] | None = None, raw: bytes | None = None,
    ) -> tuple[int, Any]:  # fmt: skip
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310
        request.add_header("Content-Type", "application/json")
        if phone is not None:
            request.add_header("CF-Connecting-IP", phone.address)
            if phone.token:
                request.add_header("Authorization", f"Bearer {phone.token}")
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            with self._direct.open(request, timeout=60) as answer:
                payload = answer.read()
                return int(answer.status), json.loads(payload) if payload else None
        except urllib.error.HTTPError as error:
            payload = error.read()
            try:
                return int(error.code), json.loads(payload) if payload else None
            except ValueError:
                return int(error.code), None
        except (OSError, http.client.HTTPException, ValueError):
            return 0, None  # the game is away: nothing came back

    def _sign_in(self, phone: Phone) -> bool:
        status, body = self._call(None, "POST", "/v1/session/device",
                                  {"install": phone.install, "source": ""},
                                  headers={"CF-Connecting-IP": phone.address})  # fmt: skip
        if status == 200 and isinstance(body, dict):
            phone.token = str(body.get("token") or "")
        return bool(phone.token)

    def _took(self, phone: Phone, answer: Any) -> bool:
        """Take in the answer to a move. False if the move is still being made."""
        if not isinstance(answer, dict) or answer.get("status") == "pending":
            return False
        reply = answer.get("reply") or {}
        if any(choice.get("data") for choice in reply.get("choices") or []):
            phone.scene = reply
        return True

    def _look(self, phone: Phone) -> None:
        """Read what the table has said since this phone last looked: the other phone may
        have moved the story on, or the game may have said something unasked."""
        status, body = self._call(phone, "GET", f"/v1/feed?after={phone.seen}")
        if status == 401:
            phone.token = ""
        if status != 200 or not isinstance(body, dict):
            return
        for turn in body.get("turns") or []:
            reply = turn.get("reply") or {}
            phone.shown.add(int(turn.get("seq") or 0))
            if any(choice.get("data") for choice in reply.get("choices") or []):
                phone.scene = reply
        phone.seen = max(phone.seen, int(body.get("last_seq") or 0))

    def look_mid_move(self, table_id: str) -> None:
        """A phone at this table looks at its feed now, while a move there is still being
        written. Called from inside the turn itself, every third time."""
        with self._lock:
            self._mid_moves += 1
            if self._mid_moves % 3:
                return
            phones = self._at.get(table_id)
        if phones is None:
            phones = self.tables().get(table_id, [])
            with self._lock:
                self._at[table_id] = phones
        for phone in phones[:1]:
            if phone.token:
                self._look(phone)

    def _choose(self, phone: Phone) -> dict[str, Any]:
        """What the person holding the phone does next, judged from what is on screen."""
        rng = self.rng
        choices = [c for c in (phone.scene or {}).get("choices") or [] if c.get("data")]
        for wanted in ("Try again", "Tell another story"):
            found = next((c for c in choices if wanted in c["label"]), None)
            if found is not None:
                return {"kind": "tap", "data": found["data"]}
        digits = [c for c in choices if str(c["key"]).isdigit()]
        if digits:
            phone.moves += 1
            roll = rng.random()
            if roll < 0.35:
                return {"kind": "text", "text": f"I search for the {phone.canary} mark"}
            if roll < 0.42:
                return {"kind": "command", "name": "recap"}
            return {"kind": "tap", "data": rng.choice(digits)["data"]}
        worlds = [c for c in choices if str(c["key"]).startswith("start:")]
        if worlds:
            return {"kind": "tap", "data": rng.choice(worlds)["data"]}
        return {"kind": "start"}

    def _play(self, phone: Phone, serial: int) -> None:
        if not phone.token and not self._sign_in(phone):
            return
        if phone.twin_of is not None and not phone.joined:
            self._join(phone)
            if not phone.joined:
                return
        self._look(phone)
        move = phone.pending
        if move is None:
            move = {"id": f"d{phone.number:04d}m{serial:06d}", **self._choose(phone)}
        status, answer = self._call(phone, "POST", "/v1/turns", move)
        if status == 401:
            phone.token = ""
        if status not in (200, 202) or not self._took(phone, answer):
            # Not answered, or still being written: the same move, with the same id, is
            # sent again next time. It must never be played twice.
            phone.pending = move
            return
        phone.pending = None
        if self.rng.random() < 0.1:
            # A connection that dropped after the answer was made: the phone asks again.
            again_status, again = self._call(phone, "POST", "/v1/turns", move)
            same = (
                again_status == 200
                and isinstance(again, dict)
                and again.get("seq") == answer.get("seq")
                and (again.get("reply") or {}).get("text")
                == (answer.get("reply") or {}).get("text")
            )
            if again_status not in (0, 503) and not same:
                self.d.report.violations.append(
                    f"phone {phone.number}: asking twice for one move gave two different turns"
                )

    # -- accounts: a second phone finds the first one's account ----------------------------------

    def _keep(self, phone: Phone) -> None:
        if phone.token:
            self._call(phone, "POST", "/v1/session/apple", {"identity_token": APPLE + phone.apple})

    def _join(self, phone: Phone) -> None:
        first = self.phones[phone.twin_of or 0]
        status, body = self._call(phone, "POST", "/v1/session/apple",
                                  {"identity_token": APPLE + first.apple})  # fmt: skip
        if status == 200 and isinstance(body, dict) and body.get("found"):
            phone.joined = True
            self.d.report.joined += 1
            if body.get("stories") != "here":
                self.d.report.violations.append(
                    f"phone {phone.number}: a new phone did not find its account's stories"
                )

    # -- money: purchases, and the notices that tell of them -------------------------------------

    def _notice(self, kind: str, buyer: str) -> dict[str, Any]:
        self._events += 1
        now = self.svc.clock.now()
        return {"api_version": "1.0", "event": {
            "id": f"DRILL-{self._events:06d}", "type": kind, "environment": "PRODUCTION",
            "store": "APP_STORE", "app_user_id": buyer, "original_app_user_id": buyer,
            "aliases": [buyer], "event_timestamp_ms": int(now * 1000),
        }}  # fmt: skip

    def _send(self, notice: dict[str, Any], *, forged: bool = False) -> int:
        """Send a notice as the provider does: signed, over the body exactly as sent."""
        body = json.dumps(notice).encode()
        secret = "not-the-secret" if forged else KEYS[SIGNING_ENV]
        signature = signed(secret, body, self.svc.clock.now())
        headers = {"Authorization": KEYS[AUTH_ENV], "X-RevenueCat-Webhook-Signature": signature}
        status, _ = self._call(None, "POST", "/v1/store/notice", raw=body, headers=headers)
        return status

    def _shop(self, wave: int) -> None:
        """A wave's buying and refunding, and the provider's notices about it."""
        report, rng = self.d.report, self.rng
        # The provider sends again whatever did not get through.
        waiting, self._notices = self._notices, []
        for notice in waiting:
            if notice.get("at", 0) > wave or self._send(notice["body"]) not in (200, 401):
                self._notices.append(notice)
            else:
                report.notices += 1
        solo = [p for p in self.phones if p.token and p.twin_of is None and not p.apple]
        if not self.product or wave < 4 or wave % 3 != 1 or not solo:
            return
        for phone in solo:
            if not phone.buyer:
                # The Plans screen was opened: the game says what name this phone buys under.
                status, plans = self._call(phone, "GET", "/v1/plans")
                phone.buyer = str((plans or {}).get("store_user") or "") if status == 200 else ""
        buyers = [p for p in solo if not p.bought and p.buyer]
        for phone in rng.sample(buyers, min(len(buyers), max(1, len(self.phones) // 6))):
            self.provider.buy(phone.buyer, self.product)
            phone.bought = True
            report.purchases += 1
            told = self._notice("INITIAL_PURCHASE", phone.buyer)
            how = rng.choice(("once", "twice", "late", "never"))
            if how == "never":
                # No notice ever comes. The app says "look now" after the purchase.
                self._call(phone, "POST", "/v1/store/sync", {})
            elif how == "late":
                self._notices.append({"body": told, "at": wave + 2})
            else:
                for _ in range(2 if how == "twice" else 1):
                    if self._send(told) == 200:
                        report.notices += 1
                    else:
                        self._notices.append({"body": told, "at": wave + 1})
                        break
        # Somebody who is not the provider says that a phone which bought nothing did.
        victims = [p for p in solo if not p.bought and p.buyer]
        if victims:
            forged = self._notice("INITIAL_PURCHASE", rng.choice(victims).buyer)
            if self._send(forged, forged=True) == 200:
                report.violations.append("a notice nobody signed was listened to")
            report.forged += 1
        # And a plan bought a while ago is refunded.
        held = [p for p in solo if p.bought and self.provider.holds(p.buyer, self.product)]
        if wave >= 10 and held and rng.random() < 0.5:
            phone = rng.choice(held)
            self.provider.refund(phone.buyer, self.product)
            self._notices.append({"body": self._notice("CANCELLATION", phone.buyer), "at": wave})
            report.refunds += 1

    # -- a wave -------------------------------------------------------------------------------

    def act(self, wave: int) -> None:
        if wave == 5:
            for phone in self.phones:
                if phone.apple:
                    self._keep(phone)
        if wave == 6:
            for first in [p for p in self.phones if p.apple and p.twin_of is None]:
                twin = self._add_phone(len(self.phones), twin_of=first.number)
                twin.apple = first.apple
        self._shop(wave)
        with self._lock:
            for phone in self.phones:
                self._calls.append(self._pool.submit(self._play, phone, wave))

    def finish(self) -> None:
        """Before the game stops: the provider's last notices, every buyer's app opened
        once more, and every phone's whole feed read, as the phone would read it."""
        for _ in range(3):
            self._shop(10_000)
            if not self._notices:
                break
            self.d._settle()
        for phone in self.phones:
            if phone.bought and phone.token:
                self._call(phone, "POST", "/v1/store/sync", {})
        self.d._settle()
        for phone in self.phones:
            if not phone.token and not self._sign_in(phone):
                continue
            # First the way the app reads: from the last turn it has. Then the whole feed,
            # from the beginning. Whatever the second holds and the first never showed is
            # a scene the player would never have seen.
            for whole in (False, True):
                after, waits = (0 if whole else phone.seen), 0
                while waits < 6:
                    status, body = self._call(phone, "GET", f"/v1/feed?after={after}")
                    if status == 429:
                        waits += 1
                        self.svc.clock.sleep(61)  # one address may ask only so often a minute
                        continue
                    if status != 200 or not isinstance(body, dict):
                        break
                    turns = body.get("turns") or []
                    if whole:
                        phone.feed.extend(turns)
                    else:
                        phone.shown.update(int(turn.get("seq") or 0) for turn in turns)
                    last = int(body.get("last_seq") or 0)
                    if last <= after:
                        if not whole:
                            phone.caught_up = True
                        break  # read to the end
                    after = last

    # -- breaking it on purpose ------------------------------------------------------------------

    def _cross_feeds(self) -> None:
        """One phone is answered from another phone's table: the fault the drill is for."""
        front = self.front
        solo = [p for p in self.phones if p.twin_of is None and not p.apple]
        if front is None or len(solo) < 2:
            return
        mine, theirs = device_id(solo[0].install), device_id(solo[1].install)
        find = front._table

        def crossed(session: Session, player: Any, create: bool = True) -> Any:
            if session.external_id == mine and not create:
                other = self.svc.identities.find_table(PLATFORM, theirs or "")
                if other is not None:
                    return other
            return find(session, player, create)

        front._table = crossed  # type: ignore[method-assign]

    def break_feeds(self) -> None:
        self.broken = True
        self._cross_feeds()

    # -- checking --------------------------------------------------------------------------------

    def tables(self) -> dict[str, list[Phone]]:
        """Which phones sit at which table."""
        found: dict[str, list[Phone]] = {}
        for phone in self.phones:
            device = device_id(phone.install) or ""
            shared = self.svc.db.kv_get(SHARED_TABLE + device)
            table = self.svc.identities.get_table(shared) if shared else None
            table = table or self.svc.identities.find_table(PLATFORM, device)
            if table is not None:
                found.setdefault(table.id, []).append(phone)
        return found

    def verify(
        self,
        written: dict[str, list[tuple[int, str]]],
        owners: dict[str, str],
        elsewhere: dict[str, Any],
        snippet_of: Callable[[str], str],
    ) -> None:
        """``written``: each app table's scenes, as (turn, opening words), from its own
        store. ``owners``: whose table each of those openings belongs to. ``elsewhere``:
        the openings of scenes written at the chats' tables."""
        report = self.d.report
        tables = self.tables()
        at = {phone.number: table_id for table_id, phones in tables.items() for phone in phones}
        for phone in self.phones:
            table_id = at.get(phone.number)
            if table_id is None:
                if phone.moves:
                    report.violations.append(f"phone {phone.number} has no table at all")
                continue
            mates = {mate.canary for mate in tables[table_id]}
            said = "\n".join(str((turn.get("reply") or {}).get("text") or "")
                             for turn in phone.feed).lower()  # fmt: skip
            for other in self.phones:
                if other.canary not in mates and other.canary in said:
                    report.violations.append(
                        f"phone {phone.number} was shown words typed on another phone"
                    )
                    break
            if "canary1" in said:  # the chats' players are numbered from ten thousand
                report.violations.append(f"phone {phone.number} was shown words typed in a chat")
            seqs = [int(turn.get("seq") or 0) for turn in phone.feed]
            # Read as the app reads, a look at a time and sometimes while a move was still
            # being written, the phone must have been shown everything its feed holds.
            never = sorted(set(seqs) - phone.shown) if phone.caught_up else []
            if never:
                report.violations.append(
                    f"phone {phone.number} was never shown {len(never)} of its own table's "
                    f"turns as it went along (the first, turn {never[0]}): its feed skipped them"
                )
            if seqs != sorted(set(seqs)):
                report.violations.append(f"phone {phone.number}: its feed is out of order")
            shown: dict[str, int] = {}
            for turn in phone.feed:
                reply = turn.get("reply") or {}
                if reply.get("kind") not in ("scene", "ending"):
                    continue
                text = str(reply.get("text") or "")
                if not text.strip():
                    report.violations.append(f"phone {phone.number} was shown a blank scene")
                opening = snippet_of(text)
                shown[opening] = shown.get(opening, 0) + 1
                owner = owners.get(opening)
                if owner is not None and owner != table_id:
                    report.violations.append(
                        f"a scene from another phone's table was shown on phone {phone.number}"
                    )
                elif opening in elsewhere:
                    report.violations.append(
                        f"a scene from a chat's table was shown on phone {phone.number}"
                    )
            for _, opening in written.get(table_id, []):
                count = shown.get(opening, 0)
                if count == 0:
                    report.violations.append(
                        f"phone {phone.number}: a scene was written and never shown"
                    )
                elif count > 1:
                    report.violations.append(
                        f"phone {phone.number}: a scene was shown {count} times"
                    )
        self._verify_money()
        # Not vacuous: what was typed on a phone did reach that phone's own table.
        reached = False
        for table_id, phones in tables.items():
            folder = table_folder(self.svc.config.home, table_id)
            if not folder.is_dir():
                continue
            stored = b"".join(p.read_bytes() for p in sorted(folder.iterdir()) if p.is_file())
            reached = reached or any(phone.canary.encode() in stored for phone in phones)
        if self.phones and not reached:
            report.violations.append("nothing typed on a phone ever reached its own table")

    def _verify_money(self) -> None:
        """The game's books against the store's, buyer by buyer. A plan refunded before
        the game ever heard of it leaves nothing in the books, and that is right: nothing
        was given for it."""
        report, svc = self.d.report, self.svc
        for phone in self.phones:
            player = svc.identities.find_player(PLATFORM, device_id(phone.install) or "")
            if player is None:
                continue
            names = [ext for platform, ext in svc.identities.identities_of(player.id)
                     if platform == STORE]  # fmt: skip
            plans = [plan for name in names for plan in svc.sales.store_plans(STORE, name)]
            live = any(plan.status in LIVE and plan.payload == self.product for plan in plans)
            holds = bool(phone.buyer) and self.provider.holds(phone.buyer, self.product)
            if holds and not live:
                report.violations.append(
                    f"phone {phone.number} bought a plan the game does not know of"
                )
            if live and not holds:
                report.violations.append(
                    f"phone {phone.number} holds a plan the store says it does not"
                )
            if plans and not phone.bought:
                report.violations.append(
                    f"phone {phone.number} bought nothing, and the books say it did"
                )
            charge = self.provider.charge(phone.buyer, self.product) if holds else ""
            if charge and svc.sales.payment(f"apple:{charge}") is None:
                report.violations.append(
                    f"phone {phone.number}: a charge the store holds was never written down"
                )
        rows = svc.db.query("SELECT charge_id FROM payments WHERE platform = ?", (STORE,))
        written = [str(row["charge_id"]).removeprefix("apple:") for row in rows]
        if len(written) != len(set(written)):
            report.violations.append("a charge was written down more than once")
        if set(written) - self.provider.issued():
            report.violations.append("a payment was written down that the store never took")
