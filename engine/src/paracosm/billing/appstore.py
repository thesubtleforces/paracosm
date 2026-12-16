"""Purchases made in the iPhone app, as Apple's purchase provider reports them.

The app buys through Apple. A provider (RevenueCat) checks Apple's receipts and keeps what
each buyer holds. The game never sees a receipt and never decides whether one is real. It
does two things:

- **It asks.** Given a buyer, it asks the provider what they hold now, and makes its own
  books say the same (``Sales.store_plan``, ``Sales.store_once``).
- **It listens, and then asks.** The provider sends a notice when something changes. A
  notice is only a reason to ask. Three things alone are taken from the notice itself:
  which buyers to ask about, what a charge was worth, and that a charge was refunded.

So a notice that comes twice, late, out of order or not at all does no harm: the next ask
puts things right. That is the provider's own advice for its notices.

A buyer is known to the provider by a name the game makes up for them, which is one of
the player's identities here. It is not their account id, so the provider's records and
the game's cost ledger share no name, and it stays the same when an app account is joined
to a Telegram one. The name is a random UUID, because that is the one shape the provider
can also hand to Apple with each purchase: then word that comes from Apple first (a
refund, most of all) still says whose purchase it was.

Keys come from the environment (the keys file), never from the settings:

- ``REVENUECAT_SECRET_KEY``: lets the game ask. Without it nothing is sold here. It is a
  secret key of the provider's first API (V1): its two versions' keys do not work across.
- ``REVENUECAT_WEBHOOK_AUTH``: what the provider sends as ``Authorization`` with a notice.
- ``REVENUECAT_WEBHOOK_SECRET``: the secret the provider signs each notice with.
- ``REVENUECAT_APP_KEY``: the app's own public key, which the game hands to the app. It
  is no secret; it is kept with the others so that one command sets all of them.

At least one of the two in the middle must be set for a notice to be heard at all, and
every one that is set must hold. ``paracosm purchases on`` asks for the keys, tries them
against the provider, and writes them down (``KeyCheck``, below).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from paracosm.billing.sales import IN_THE_WAY, LIVE, Subscription
from paracosm.core.jobs import Job, Jobs, RetryLater
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_json

if TYPE_CHECKING:
    from paracosm.app import Services
    from paracosm.core.engine import Engine

PLATFORM = "apple"  # the store, as the books name it
APP = "app"  # the platform a player plays on when they buy there
SWITCH = "apple_payments"
STORE_SYNC_JOB = "store_sync"  # ask the provider about one buyer, and write it down
STORE_FORGET_JOB = "store_forget"  # ask the provider to delete what it holds on a buyer
KEY_ENV = "REVENUECAT_SECRET_KEY"
AUTH_ENV = "REVENUECAT_WEBHOOK_AUTH"
SIGNING_ENV = "REVENUECAT_WEBHOOK_SECRET"
APP_KEY_ENV = "REVENUECAT_APP_KEY"
NOTICE_PATH = "/v1/store/notice"  # where the provider sends its notices
HEARD_KEY = "store.heard"  # the last notice that proved where it came from: when, and its kind
LEFT_KEY = "store.check_left"  # buyers made up to try a key with, that it could not delete
REFUSED_KEY = "store.refused"  # the last one that did not: when, and why
KEY_SHAPE = re.compile(r"^[A-Za-z0-9_.\-]{8,200}$")  # nothing a shell or a settings file reads
SIGNATURE_HEADER = "x-revenuecat-webhook-signature"
API = "https://api.revenuecat.com"
TOLERANCE_SECONDS = 300.0  # how old a signed notice may be
MAX_NOTICE_BYTES = 64 * 1024
DEFAULT_COMMISSION = 0.15
MANAGE_URL = "https://apps.apple.com/account/subscriptions"
REFUND_REASON = "CUSTOMER_SUPPORT"  # how the provider says "Apple gave the money back"

Http = Callable[..., tuple[int, dict[str, str], Any]]


class StoreUnreachable(Exception):
    """The provider did not answer, or answered with an error. Nothing was changed.
    ``status`` is what it answered, when it answered at all."""

    def __init__(self, why: str, status: int | None = None) -> None:
        super().__init__(why)
        self.status = status


class KeyRefused(Exception):
    """A key that will not do, in words for the person who pasted it."""


class NotHeard(Exception):
    """A notice that is not listened to. ``status`` is what its sender is answered."""

    def __init__(self, status: int, why: str) -> None:
        super().__init__(why)
        self.status = status


def moment(text: Any) -> float | None:
    """A moment the provider wrote, as seconds: ``2027-01-12T10:00:00Z``."""
    if not isinstance(text, str) or not text:
        return None
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.timestamp()


def signed(secret: str, body: bytes, at: float) -> str:
    """The signature header the provider sends with a notice, as its guide describes it:
    HMAC-SHA256 over the time, a dot, and the body exactly as sent."""
    stamp = str(int(at))
    digest = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={digest}"


def _same(given: str, wanted: str) -> bool:
    """Whether a notice carries the value only the provider was given. The word ``Bearer``
    in front of it adds nothing, so a value sent with it is the same value."""
    forms = [given]
    if given[:7].lower() == "bearer ":
        forms.append(given[7:].strip())
    return any(hmac.compare_digest(form.encode(), wanted.encode()) for form in forms)


def notice_value() -> str:
    """A new value for the provider to send with each notice. Letters, digits, ``-`` and
    ``_`` only, so that it reads the same in a form, a keys file and a shell."""
    return secrets.token_urlsafe(32)


class KeyCheck:
    """Trying the provider's keys before they are written down: each is put to the
    provider itself, with a buyer made up for the purpose and deleted again.

    What is known of the keys is the provider's own account of them: a secret key begins
    ``sk_``, belongs on a server and may delete a customer; a public key is for the app
    and may not. A developer's own key (``dk_``) works with neither the app nor the API
    the game asks through. And a key of one API version does not work with the other."""

    def __init__(self, *, api: str = API, http: Http = request_json) -> None:
        self.api = api.rstrip("/")
        self.http = http
        # Buyers made up here that are still at the provider: a key that may not delete
        # leaves the one it was tried with. The next key that may takes them away.
        self.left: list[str] = []

    def _ask(self, method: str, key: str, path: str) -> tuple[int | None, Any]:
        """The status the provider answered with, or ``None`` if it did not answer."""
        try:
            status, _, body = self.http(
                method, f"{self.api}{path}", headers={"Authorization": f"Bearer {key}"},
                timeout=15.0,
            )  # fmt: skip
        except HttpError as error:
            return error.status, None
        except (HttpTimeout, HttpUnreachable):
            return None, None
        return status, body

    def _buyer(self) -> str:
        return "/v1/subscribers/paracosm-check-" + secrets.token_hex(8)

    def secret(self, key: str) -> None:
        """A key the game can ask with. Raises ``KeyRefused`` with the reason, or
        ``StoreUnreachable`` when the provider cannot be asked just now."""
        if not KEY_SHAPE.fullmatch(key):
            raise KeyRefused("that is not a key: a key is one unbroken run of letters and digits")
        if key.startswith("dk_"):
            raise KeyRefused(
                "that is a developer key (dk_), which is your own and not the project's. The "
                "game needs a secret key of the project: API keys, + New secret API key, V1"
            )
        buyer = self._buyer()
        status, body = self._ask("GET", key, buyer)
        if status is None or status >= 500:
            raise StoreUnreachable("the purchase provider did not answer", status)
        if status in (401, 403):
            # A key of the provider's second API is refused by the first. Say which it is.
            newer, _ = self._ask("GET", key, "/v2/projects")
            if newer == 200:
                raise KeyRefused(
                    "that is a V2 key. The game asks through the provider's first API, and a "
                    "key of one version does not work with the other. Make another: API "
                    "keys, + New secret API key, and choose V1"
                )
            raise KeyRefused(
                "the provider does not know that key. Copy the whole of it, from where it "
                "was made: API keys, + New secret API key, V1"
            )
        held = body.get("subscriber") if isinstance(body, dict) else None
        if status not in (200, 201) or not isinstance(held, dict):
            raise StoreUnreachable(f"the purchase provider answered {status}", status)
        gone, _ = self._ask("DELETE", key, buyer)
        if gone is None or gone >= 300:
            self.left.append(buyer)
        if gone in (401, 403):
            raise KeyRefused(
                "that key can look but may not delete, so it is not a secret key: it is "
                "most likely the app's public key. The secret one is made under API keys, "
                "+ New secret API key, V1"
            )
        if gone is None or gone >= 500:
            raise StoreUnreachable("the purchase provider did not answer", gone)

    def sweep(self, key: str, buyers: Iterable[str]) -> list[str]:
        """Take away made-up buyers an earlier try left behind. Returns those still there."""
        still = []
        for buyer in buyers:
            gone, _ = self._ask("DELETE", key, buyer)
            if gone is None or (gone >= 300 and gone != 404):
                still.append(buyer)
        return still

    def public(self, key: str, secret: str) -> bool:
        """A key that is safe to hand to every phone. Raises ``KeyRefused`` if it is a
        secret one. Returns whether the provider also answered to it as an app's key:
        ``False`` means it could not be shown to work, which a mistyped key looks like."""
        if not KEY_SHAPE.fullmatch(key):
            raise KeyRefused("that is not a key: a key is one unbroken run of letters and digits")
        if key.startswith(("sk_", "dk_")) or key == secret:
            raise KeyRefused(
                "that is a secret key, and this one is handed to every phone that has the "
                "app. The app's own key is listed under SDK API keys, and begins appl_"
            )
        buyer = self._buyer()
        status, _ = self._ask("GET", key, buyer)
        if status is None or status >= 500:
            raise StoreUnreachable("the purchase provider did not answer", status)
        works = status in (200, 201)
        # What makes a key secret is that it may delete. This one must not be able to.
        gone, _ = self._ask("DELETE", key, buyer)
        if gone is not None and gone < 300:
            raise KeyRefused(
                "that key may delete a customer, so it is a secret key, and this one is "
                "handed to every phone that has the app. The app's own key is listed under "
                "SDK API keys, and begins appl_"
            )
        if works:  # the made-up buyer, taken away again with the key that may
            cleared, _ = self._ask("DELETE", secret, buyer)
            if cleared is None or cleared >= 300:
                self.left.append(buyer)
        return works


class AppStore:
    def __init__(
        self, services: Services, *, http: Http = request_json,
        env: Mapping[str, str] | None = None,
    ) -> None:  # fmt: skip
        self.svc = services
        self.http = http
        self.env = os.environ if env is None else env
        self.jobs = Jobs(services.db, services.clock)
        section = services.config.section("apple")
        self.api = str(section.get("api") or API).rstrip("/")
        # Apple's test purchases. Only someone handed a test build can make one, and so
        # can Apple's own reviewers, who buy this way on the very build that goes on sale:
        # an app whose test purchase gives nothing is sent back. So they count unless the
        # maker says otherwise, and are booked as worth nothing.
        self.accept_sandbox = bool(section.get("accept_sandbox", True))
        self.commission = float(section.get("commission", DEFAULT_COMMISSION))
        self._refused_noted = float("-inf")

    # -- whether anything is sold here ---------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.env.get(KEY_ENV))

    @property
    def listening(self) -> bool:
        return bool(self.env.get(AUTH_ENV) or self.env.get(SIGNING_ENV))

    def selling(self) -> bool:
        """Whether a plan can be bought in the app now."""
        switches = self.svc.switches
        return self.configured and switches.get(SWITCH) and not switches.get("sales_stopped")

    def install(self, engine: Engine) -> None:
        engine.extra_jobs[STORE_SYNC_JOB] = self._sync_job
        engine.extra_jobs[STORE_FORGET_JOB] = self._forget_job
        engine.shop.stores[APP] = self.selling

    # -- who a buyer is ------------------------------------------------------------------------

    def store_users(self, player_id: str) -> list[str]:
        return [ext for platform, ext in self.svc.identities.identities_of(player_id)
                if platform == PLATFORM]  # fmt: skip

    def store_user(self, player_id: str) -> str:
        """The name this player buys under, made the first time it is asked for."""
        known = self.store_users(player_id)
        if known:
            return known[0]
        made = str(uuid.uuid4())
        self.svc.identities.attach(player_id, PLATFORM, made)
        return made

    # -- asking --------------------------------------------------------------------------------

    def _call(self, method: str, store_user: str) -> Any:
        key = self.env.get(KEY_ENV) or ""
        if not key:
            raise StoreUnreachable("no key for the purchase provider is set")
        url = f"{self.api}/v1/subscribers/{quote(store_user, safe='')}"
        try:
            status, _, body = self.http(
                method, url, headers={"Authorization": f"Bearer {key}"}, timeout=15.0
            )
        except HttpError as error:
            # Never the body: an error page is somebody else's words.
            raise StoreUnreachable(
                f"the purchase provider answered {error.status}", error.status
            ) from None
        except (HttpTimeout, HttpUnreachable):
            raise StoreUnreachable("the purchase provider did not answer") from None
        if status not in (200, 201):
            raise StoreUnreachable(f"the purchase provider answered {status}", status)
        return body

    def app_key(self) -> str:
        """The public key the app opens the store with. Not a secret: the app is handed it."""
        set_here = self.svc.config.section("apple").get("sdk_key")
        return str(self.env.get(APP_KEY_ENV) or set_here or "")

    def subscriber(self, store_user: str) -> dict[str, Any]:
        """What the provider holds on one buyer."""
        body = self._call("GET", store_user)
        held = body.get("subscriber") if isinstance(body, dict) else None
        if not isinstance(held, dict):
            raise StoreUnreachable("the purchase provider's answer was not understood")
        return held

    def _counts(self, entry: Mapping[str, Any]) -> bool:
        """Whether a purchase is a real one: Apple's own store, and not its sandbox."""
        return entry.get("store") == "app_store" and not entry.get("is_sandbox")

    def reconcile(
        self, store_user: str, *, worth: Mapping[str, float] | None = None,
        found_by: str = "sync",
    ) -> dict[str, int]:  # fmt: skip
        """Ask what one buyer holds, and make the books say the same. ``worth`` is what
        particular charges brought in, by the store's id for each, when a notice said."""
        svc, sales, catalogue = self.svc, self.svc.sales, self.svc.catalogue
        if svc.identities.find_player(PLATFORM, store_user) is None:
            return {"plans": 0, "once": 0, "ended": 0}
        held = self.subscriber(store_user)
        now = svc.clock.now()
        worth = worth or {}
        done = {"plans": 0, "once": 0, "ended": 0}
        listed: set[str] = set()
        plans = held.get("subscriptions")
        for store_product, entry in plans.items() if isinstance(plans, dict) else ():
            product = catalogue.from_apple(str(store_product))
            if product is None or not catalogue.is_plan(product) or not isinstance(entry, dict):
                continue
            counts = self._counts(entry)
            if not counts and not self.accept_sandbox:
                continue
            listed.add(str(store_product))
            paid_at = moment(entry.get("purchase_date"))
            expires_at = moment(entry.get("expires_date"))
            if paid_at is None or expires_at is None:
                continue  # not a plan that runs out: nothing here is sold that way
            grace = moment(entry.get("grace_period_expires_date"))
            refunded = moment(entry.get("refunded_at"))
            if refunded is not None:
                state = "refunded"
            elif max(expires_at, grace or 0.0) <= now:
                state = "ended"
            elif entry.get("billing_issues_detected_at"):
                state = "failed"
            elif entry.get("unsubscribe_detected_at"):
                state = "cancelled"
            else:
                state = "active"
            charge = str(entry.get("store_transaction_id") or "")
            made = sales.store_plan(
                PLATFORM, store_user, product, str(store_product),
                charge_id=f"apple:{charge or f'{store_user}:{store_product}:{paid_at:.0f}'}",
                paid_at=paid_at, expires_at=expires_at, state=state, grace_until=grace,
                usd=worth.get(charge), counts=counts, refunded_at=refunded, found_by=found_by,
            )  # fmt: skip
            done["plans"] += int(made is not None)
        # A plan the books hold that the store no longer lists has gone from this buyer:
        # moved to another, or made in the sandbox when the sandbox no longer counts.
        for plan in sales.store_plans(PLATFORM, store_user):
            if plan.status in LIVE and plan.payload not in listed:
                sales.store_plan(
                    PLATFORM, store_user, plan.product, plan.payload,
                    charge_id=plan.last_charge_id, paid_at=plan.started_at,
                    expires_at=min(plan.expires_at, now), state="ended", found_by=found_by,
                )  # fmt: skip
                done["ended"] += 1
        singles = held.get("non_subscriptions")
        for store_product, bought in singles.items() if isinstance(singles, dict) else ():
            product = catalogue.from_apple(str(store_product))
            if product is None or catalogue.is_plan(product) or not isinstance(bought, list):
                continue
            for one in bought:
                if not isinstance(one, dict):
                    continue
                counts = self._counts(one)
                if not counts and not self.accept_sandbox:
                    continue
                charge = str(one.get("store_transaction_id") or one.get("id") or "")
                paid_at = moment(one.get("purchase_date"))
                if not charge or paid_at is None:
                    continue
                done["once"] += int(
                    sales.store_once(
                        PLATFORM, store_user, product, str(store_product),
                        charge_id=f"apple:{charge}", paid_at=paid_at, usd=worth.get(charge),
                        counts=counts, found_by=found_by,
                    )
                )  # fmt: skip
        return done

    def sync(self, player_id: str) -> dict[str, int]:
        """The app asks, after a purchase or a restore: look now."""
        total = {"plans": 0, "once": 0, "ended": 0}
        for store_user in self.store_users(player_id):
            for key, count in self.reconcile(store_user).items():
                total[key] += count
        return total

    # -- listening -----------------------------------------------------------------------------

    def _verify(self, body: bytes, headers: Mapping[str, str]) -> None:
        """A notice is heard only if it proves where it came from, every way that is set."""
        auth, secret = self.env.get(AUTH_ENV) or "", self.env.get(SIGNING_ENV) or ""
        if not (auth or secret):
            raise NotHeard(404, "no notices are listened to here")
        given = {name.lower(): value for name, value in headers.items()}
        if auth and not _same(given.get("authorization", ""), auth):
            raise NotHeard(401, "not from the purchase provider")
        if not secret:
            return
        parts = dict(
            part.split("=", 1) for part in given.get(SIGNATURE_HEADER, "").split(",") if "=" in part
        )
        stamp, signature = parts.get("t", ""), parts.get("v1", "")
        if not stamp.isdigit() or not signature:
            raise NotHeard(401, "not signed")
        if abs(self.svc.clock.now() - int(stamp)) > TOLERANCE_SECONDS:
            raise NotHeard(401, "signed too long ago")
        wanted = signed(secret, body, int(stamp)).split("v1=", 1)[1]
        if not hmac.compare_digest(signature.encode(), wanted.encode()):
            raise NotHeard(401, "the signature does not match")

    def _note_refused(self, why: str) -> None:
        """Written down so that ``paracosm purchases`` can say a notice was turned away and
        why. At most once a minute: anybody at all can knock at this address."""
        now = self.svc.clock.now()
        if now - self._refused_noted < 60.0:
            return
        self._refused_noted = now
        self.svc.db.kv_set(REFUSED_KEY, json.dumps({"at": now, "why": why}))

    def _worth(self, event: Mapping[str, Any]) -> float | None:
        """What a charge brought in, by the notice's own figures: the price, less the
        store's share and the tax it kept."""
        price = event.get("price")
        if isinstance(price, bool) or not isinstance(price, int | float) or price <= 0:
            return None
        share = event.get("commission_percentage")
        tax = event.get("tax_percentage")
        share = float(share) if isinstance(share, int | float) else self.commission
        tax = float(tax) if isinstance(tax, int | float) else 0.0
        return round(float(price) * max(0.0, 1.0 - share - tax), 4)

    def hear(self, body: bytes, headers: Mapping[str, str]) -> str:
        """Take a notice from the provider. Returns what became of it: ``queued``,
        ``seen`` (it had come before), ``test`` or ``nobody`` (no buyer here is named)."""
        if len(body) > MAX_NOTICE_BYTES:
            raise NotHeard(413, "too large")
        try:
            self._verify(body, headers)
        except NotHeard as refused:
            if refused.status == 401:
                self._note_refused(str(refused))
            raise
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise NotHeard(400, "not JSON") from None
        event = parsed.get("event") if isinstance(parsed, dict) else None
        if not isinstance(event, dict):
            raise NotHeard(400, "no event")
        notice_id, kind = str(event.get("id") or ""), str(event.get("type") or "")
        if not notice_id or len(notice_id) > 200:
            raise NotHeard(400, "no id")
        # That one was heard at all is what the maker looks for after setting this up.
        self.svc.db.kv_set(HEARD_KEY, json.dumps({"at": self.svc.clock.now(), "kind": kind[:40]}))
        if kind == "TEST":
            return "test"
        named: list[str] = []
        for field in ("app_user_id", "original_app_user_id"):
            named.append(str(event.get(field) or ""))
        for field in ("aliases", "transferred_from", "transferred_to"):
            many = event.get(field)
            if isinstance(many, list):
                named.extend(str(one) for one in many if one)
        buyers = [
            user for user in dict.fromkeys(named)
            if user and self.svc.identities.find_player(PLATFORM, user) is not None
        ]  # fmt: skip
        charge = str(event.get("transaction_id") or "")
        payload: dict[str, Any] = {"kind": kind[:40]}
        worth = self._worth(event)
        if charge and worth is not None:
            payload["worth"] = {charge: worth}
        if charge and kind == "CANCELLATION" and event.get("cancel_reason") == REFUND_REASON:
            payload["refunded"] = charge
        with self.svc.db.tx() as conn:
            fresh = conn.execute(
                "INSERT OR IGNORE INTO store_notices (id, kind, received_at) VALUES (?, ?, ?)",
                (notice_id, kind[:40], self.svc.clock.now()),
            ).rowcount
            if not fresh:
                return "seen"
            for user in buyers:
                # Written down with the notice itself, so that a crash loses neither.
                self.jobs.add(
                    STORE_SYNC_JOB, payload={**payload, "store_user": user},
                    job_id=f"store:{notice_id}:{user}", priority=2,
                )  # fmt: skip
        self.svc.events.log("store.notice", kind=kind[:40], buyers=len(buyers))
        return "queued" if buyers else "nobody"

    # -- the work a notice asks for ------------------------------------------------------------

    def _sync_job(self, job: Job) -> None:
        store_user = str(job.payload.get("store_user") or "")
        if not store_user:
            return
        worth = job.payload.get("worth")
        try:
            self.reconcile(
                store_user, worth=worth if isinstance(worth, dict) else None,
                found_by=str(job.payload.get("found_by") or "notice"),
            )  # fmt: skip
        except StoreUnreachable as down:
            raise RetryLater(60.0 * (job.attempts + 1), str(down)) from None
        refunded = str(job.payload.get("refunded") or "")
        if not refunded:
            return
        # The store gave a charge back. For a plan, asking has already shown it. For
        # something bought once, the notice is the only word of it there is.
        sales = self.svc.sales
        charge_id = f"apple:{refunded}"
        payment = sales.payment(charge_id)
        if payment is None:
            player = self.svc.identities.find_player(PLATFORM, store_user)
            sales._note(
                player.id if player else None,
                "The App Store refunded a purchase the game has no record of. Nothing was "
                "taken back for it.",
                charge=charge_id,
            )
        elif payment.refunded_at is None:
            sales.refunded(PLATFORM, charge_id)

    def _forget_job(self, job: Job) -> None:
        """An account was deleted here: ask the provider to delete what it holds too."""
        store_user = str(job.payload.get("store_user") or "")
        if not store_user or not self.configured:
            return
        try:
            self._call("DELETE", store_user)
        except StoreUnreachable as down:
            raise RetryLater(300.0 * (job.attempts + 1), str(down)) from None

    def forget(self, store_users: Iterable[str]) -> None:
        for store_user in store_users:
            self.jobs.add(
                STORE_FORGET_JOB, payload={"store_user": store_user},
                job_id=f"store:forget:{store_user}", priority=6,
            )  # fmt: skip

    def due(self) -> int:
        """Ask again about every plan whose paid time has run out, once for each time it
        runs out. A renewal whose notice never came is found this way, before the plan
        is ended for want of it."""
        now = self.svc.clock.now()
        if not self.configured:
            return 0
        rows = self.svc.db.query(
            "SELECT id, external_user_id, expires_at FROM subscriptions WHERE platform = ? "
            "AND status IN (?, ?, ?) AND expires_at <= ?",
            (PLATFORM, *LIVE, now),
        )
        for row in rows:
            self.jobs.add(
                STORE_SYNC_JOB,
                payload={"store_user": str(row["external_user_id"]), "found_by": "sweep"},
                job_id=f"store:due:{row['id']}:{float(row['expires_at']):.0f}", priority=4,
            )  # fmt: skip
        return len(rows)

    # -- what the app's Plans screen is told ---------------------------------------------------

    def held(self, player_id: str) -> Subscription | None:
        """The plan this player is paying for now, wherever they bought it."""
        return self.svc.sales.current(player_id, IN_THE_WAY)
