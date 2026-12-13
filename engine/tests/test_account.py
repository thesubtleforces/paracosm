"""Keeping an account: Sign in with Apple, the store's age signal, how many new players one
connection may make, and what deleting says."""

from __future__ import annotations

import base64
import hashlib
import json
import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.api import apple_id
from paracosm.api.sessions import Newcomers, device_id
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.net import HttpUnreachable
from test_api import TOKEN, Client, Rig

BUNDLE = "app.paracosm.game"
SMALL_PRIMES = (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73)


# -- a key pair made here, each run, from a fixed seed: no key is kept in the repository ----------


def _probably_prime(n: int, rng: random.Random) -> bool:
    if any(n % p == 0 for p in SMALL_PRIMES):
        return False
    d, r = n - 1, 0
    while d % 2 == 0:
        d, r = d // 2, r + 1
    for _ in range(12):
        x = pow(rng.randrange(2, n - 1), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits: int, rng: random.Random) -> int:
    while True:
        n = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if _probably_prime(n, rng):
            return n


def make_key(bits: int, seed: int) -> tuple[int, int, int]:
    """A public modulus and exponent, and the private exponent that signs for them."""
    rng = random.Random(seed)
    while True:
        p, q = _prime(bits // 2, rng), _prime(bits // 2, rng)
        if p != q and (p * q).bit_length() == bits:
            return p * q, 65537, pow(65537, -1, (p - 1) * (q - 1))


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def rs256(message: bytes, modulus: int, private: int) -> bytes:
    size = (modulus.bit_length() + 7) // 8
    digest = apple_id.SHA256_PREFIX + hashlib.sha256(message).digest()
    padded = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return pow(int.from_bytes(padded, "big"), private, modulus).to_bytes(size, "big")


class Apple:
    """Apple, as far as signing in goes: a key it publishes, and tokens signed with it."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.modulus, self.exponent, self.private = KEY
        self.kid = "TESTKID1"
        self.asked = 0
        self.down = False

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        self.asked += 1
        if self.down:
            raise HttpUnreachable(url)
        size = (self.modulus.bit_length() + 7) // 8
        key = {"kty": "RSA", "kid": self.kid, "use": "sig", "alg": "RS256",
               "n": b64(self.modulus.to_bytes(size, "big")), "e": b64(b"\x01\x00\x01")}  # fmt: skip
        return 200, {}, {"keys": [key, {"kty": "EC", "kid": "not-this-kind"}]}

    @property
    def keys(self) -> dict[str, tuple[int, int]]:
        return {self.kid: (self.modulus, self.exponent)}

    def token(self, who: str = "000123.abcdef.4567", *, head: dict[str, Any] | None = None,
              private: tuple[int, int] | None = None, **claims: Any) -> str:  # fmt: skip
        now = int(self.clock.now())
        body = {"iss": apple_id.ISSUER, "aud": BUNDLE, "exp": now + 600, "iat": now, "sub": who,
                **claims}  # fmt: skip
        first = b64(json.dumps({"alg": "RS256", "kid": self.kid, **(head or {})}).encode())
        second = b64(json.dumps(body).encode())
        modulus, secret = private or (self.modulus, self.private)
        return f"{first}.{second}." + b64(rs256(f"{first}.{second}".encode(), modulus, secret))


KEY = make_key(2048, seed=20261213)
OTHER = make_key(2048, seed=7)
WEAK = make_key(1024, seed=11)


@pytest.fixture
def apple(clock: FakeClock) -> Apple:
    return Apple(clock)


# -- the signature and the token -------------------------------------------------------------------


def test_a_signature_holds_only_for_its_own_message_under_its_own_key() -> None:
    modulus, exponent, private = KEY
    signature = rs256(b"the words that were signed", modulus, private)
    assert apple_id.signature_holds(b"the words that were signed", signature, modulus, exponent)
    assert not apple_id.signature_holds(b"the words that were signeD", signature, modulus, exponent)
    spoiled = bytes([signature[0] ^ 1]) + signature[1:]
    assert not apple_id.signature_holds(b"the words that were signed", spoiled, modulus, exponent)
    assert not apple_id.signature_holds(b"the words that were signed", signature, OTHER[0], 65537)
    assert not apple_id.signature_holds(
        b"the words that were signed", signature[1:], modulus, 65537
    )
    too_big = (modulus + 5).to_bytes(256, "big")
    assert not apple_id.signature_holds(b"anything", too_big, modulus, exponent)
    # A key too short to trust is not believed, however well it signs.
    weak = rs256(b"the words that were signed", WEAK[0], WEAK[2])
    assert not apple_id.signature_holds(b"the words that were signed", weak, WEAK[0], WEAK[1])


def test_a_token_names_someone_only_if_everything_about_it_is_right(apple: Apple) -> None:
    now = apple.clock.now()

    def who(token: str, **kw: Any) -> str | None:
        return apple_id.verify(token, apple.keys, **{"audience": BUNDLE, "now": now, **kw})

    assert who(apple.token()) == "000123.abcdef.4567"
    assert who(apple.token(nonce="made-for-this-install"), nonce="made-for-this-install")
    wrong = {
        "made for another app": apple.token(aud="com.someone.else"),
        "not from Apple": apple.token(iss="https://appleid.apple.com.evil.example"),
        "out of date": apple.token(exp=int(now) - 120),
        "dated in the future": apple.token(iat=int(now) + 3600),
        "no end date": apple.token(exp=None),
        "names nobody": apple.token(who=""),
        "signed by someone else": apple.token(private=(OTHER[0], OTHER[2])),
        "signed with a key Apple never published": apple.token(head={"kid": "ANOTHER"}),
        "claims to need no signature": apple.token(head={"alg": "none"}),
        "signed another way": apple.token(head={"alg": "HS256"}),
        "made for another sign-in": apple.token(nonce="somebody-elses"),
    }
    for why, token in wrong.items():
        nonce = "made-for-this-install" if why == "made for another sign-in" else ""
        assert who(token, nonce=nonce) is None, why
    # A token whose words were changed after it was signed.
    first, second, third = apple.token().split(".")
    forged = b64(json.dumps({"iss": apple_id.ISSUER, "aud": BUNDLE, "exp": int(now) + 600,
                             "sub": "somebody.else"}).encode())  # fmt: skip
    assert who(f"{first}.{forged}.{third}") is None
    for broken in ("", "a.b", "a.b.c.d", f"{first}.{second}.!!!", f"!!.{second}.{third}",
                   f"{b64(b'[1]')}.{second}.{third}", "x" * 5000):  # fmt: skip
        assert who(broken) is None
    assert who(apple.token(), audience="") is None  # with no app named, nothing is believed


def test_apples_keys_are_fetched_once_a_day_and_again_for_a_key_not_known(apple: Apple) -> None:
    clock = apple.clock
    keys = apple_id.AppleKeys(clock, http=apple)
    token = apple.token()
    assert apple_id.verify(token, keys.for_token(token), audience=BUNDLE, now=clock.now())
    keys.for_token(token)
    assert apple.asked == 1  # held, not asked for again
    # Apple changes its key. The new one is asked for when a token names it, but a flood of
    # tokens naming keys that do not exist cannot make the game ask Apple every time.
    apple.kid = "TESTKID2"
    fresh = apple.token()
    assert keys.for_token(fresh) == {"TESTKID1": apple.keys["TESTKID2"]} and apple.asked == 1
    clock.advance(61)
    assert "TESTKID2" in keys.for_token(fresh) and apple.asked == 2
    junk = apple.token(head={"kid": "NOPE"})
    keys.for_token(junk)
    assert apple.asked == 2
    # If Apple cannot be reached, the keys already held are still Apple's.
    apple.down = True
    clock.advance(2 * 86_400)
    assert "TESTKID2" in keys.for_token(fresh) and apple.asked == 3


# -- through the app's API -------------------------------------------------------------------------


def config(extra: str = "") -> str:
    return (
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\npages = ""\n'
        f'new_installs_per_address = 0\n[apple]\nbundle_id = "{BUNDLE}"\n{extra}'
    )


def services(tmp_path: Path, home: Path, clock: FakeClock, text: str) -> Services:
    path = tmp_path / "paracosm.toml"
    path.write_text(text)
    made = build_services(load_config(path, home=home), clock)
    made.switches.set("app_devices", True)
    return made


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    made = services(tmp_path, home, clock, config())
    yield made
    made.close()


@pytest.fixture
def rig(svc: Services, tmp_path: Path, apple: Apple) -> Iterator[Rig]:
    made = Rig(svc, tmp_path)
    made.front.apple_keys = apple_id.AppleKeys(svc.clock, http=apple)
    yield made
    made.api.stop()


def nonce(app: Client) -> str:
    status, body = app.call("GET", "/v1/session/nonce")
    assert status == 200
    return str(body["nonce"])


def with_apple(app: Client, token: str) -> tuple[int, Any]:
    return app.call("POST", "/v1/session/apple", {"identity_token": token})


def test_an_account_kept_with_an_apple_id_is_found_again_from_a_new_phone(
    rig: Rig, apple: Apple
) -> None:
    svc = rig.svc
    old = rig.client()
    old.sign_in()
    scene = old.tap(old.turn("start")["reply"], "The Drowned Light")["reply"]
    old.tap(scene)
    first = rig.front.session(old.token).player_id
    assert with_apple(old, apple.token(nonce=nonce(old))) == (200, {"kept": True, "found": False})
    assert svc.identities.find_player("appleid", "000123.abcdef.4567").id == first  # type: ignore[union-attr]
    # Done again, it is the same account still.
    assert with_apple(old, apple.token(nonce=nonce(old)))[1] == {"kept": True, "found": False}
    # A new phone: a new install, a new account, nothing in it yet.
    new = rig.client()
    new.sign_in()
    second = rig.front.session(new.token).player_id
    assert second != first
    assert new.call("GET", "/v1/home")[1]["open"] is None
    assert with_apple(new, apple.token(nonce=nonce(new))) == (
        200, {"kept": True, "found": True, "stories": "here"},
    )  # fmt: skip
    # The new phone is the old account now: its story is there, to carry on.
    assert rig.front.session(new.token).player_id == first
    home = new.call("GET", "/v1/home")[1]
    assert home["open"]["title"] == "The Drowned Light"
    assert sorted(home["player"]["linked"]) == ["app", "appleid"]
    assert svc.identities.get_player(second).status == "blocked"  # type: ignore[union-attr]
    # The old phone still works, as the same account, and a move made on one is seen on
    # the other: it is one table.
    assert old.call("GET", "/v1/home")[1]["open"]["title"] == "The Drowned Light"
    before = len(old.feed(after=0))
    scene = [turn["reply"] for turn in new.feed(after=0) if turn["reply"]["choices"]][-1]
    new.tap(scene)
    assert len(old.feed(after=0)) == before + 1


def test_while_the_doors_are_closed_an_invited_players_new_phone_is_let_in_with_them(
    tmp_path: Path, home: Path, clock: FakeClock, apple: Apple, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pilot and the beta: only the invited play. Someone who was let in is still let
    in when they find their account from a new phone."""
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    svc = services(tmp_path, home, clock, config().replace('"open"', '"allowlist"'))
    rig = Rig(svc, tmp_path)
    rig.front.apple_keys = apple_id.AppleKeys(svc.clock, http=apple)
    try:
        old = rig.client()
        old.sign_in()
        svc.identities.allow("app", device_id(old.install) or "", note="invited")
        old.tap(old.turn("start")["reply"], "The Drowned Light")
        assert with_apple(old, apple.token(nonce=nonce(old)))[1] == {"kept": True, "found": False}

        new = rig.client()
        new.sign_in()
        refused = new.turn("start")
        assert refused["status"] == "refused"  # nobody invited this phone
        assert with_apple(new, apple.token(nonce=nonce(new)))[1]["stories"] == "here"
        scene = [turn["reply"] for turn in new.feed(after=0) if turn["reply"]["choices"]][-1]
        assert new.tap(scene)["status"] == "done"
        # A phone that finds nobody's account is as shut out as before.
        other = rig.client()
        other.sign_in()
        stranger = apple.token("000999.fedcba.0001", nonce=nonce(other))
        assert with_apple(other, stranger)[1] == {"kept": True, "found": False}
        assert other.turn("start")["status"] == "refused"
    finally:
        rig.api.stop()
        svc.close()


def test_stories_begun_on_a_new_phone_before_signing_in_stay_on_that_phone(
    rig: Rig, apple: Apple
) -> None:
    old = rig.client()
    old.sign_in()
    old.tap(old.turn("start")["reply"], "The Drowned Light")
    with_apple(old, apple.token(nonce=nonce(old)))
    new = rig.client()
    new.sign_in()
    new.tap(new.turn("start")["reply"], "The Drowned Light")  # played first, signed in after
    told = with_apple(new, apple.token(nonce=nonce(new)))[1]
    assert told == {"kept": True, "found": True, "stories": "apart"}
    # One account now (one plan, one passport), and neither phone's story was lost or
    # swapped for the other's.
    assert rig.front.session(new.token).player_id == rig.front.session(old.token).player_id
    assert len(new.feed(after=0)) == len(old.feed(after=0)) >= 2
    new_table = rig.front._table(rig.front.session(new.token), rig.front._player(
        rig.front.session(new.token)), create=False)  # fmt: skip
    old_table = rig.front._table(rig.front.session(old.token), rig.front._player(
        rig.front.session(old.token)), create=False)  # fmt: skip
    assert new_table is not None and old_table is not None and new_table.id != old_table.id


def test_a_token_from_anywhere_else_signs_nobody_in(rig: Rig, apple: Apple) -> None:
    app, other = rig.client(), rig.client()
    app.sign_in()
    other.sign_in()
    stolen = apple.token(nonce=nonce(other))  # Apple's own, but made for another install
    assert with_apple(app, stolen) == (
        401, {"error": "bad_apple_token", "message": "that did not come from Apple, or is old"},
    )  # fmt: skip
    assert with_apple(app, apple.token())[0] == 401  # made for no install in particular
    assert with_apple(app, apple.token(nonce=nonce(app), aud="com.someone.else"))[0] == 401
    assert with_apple(app, "not.a.token")[0] == 401
    assert rig.svc.identities.find_player("appleid", "000123.abcdef.4567") is None
    # Nobody is signed in by a token alone: the app must already be an install of its own.
    stranger = rig.client()
    assert with_apple(stranger, apple.token())[0] == 401


def test_where_the_apps_own_id_is_not_set_there_is_no_sign_in_with_apple(
    tmp_path: Path, home: Path, clock: FakeClock, apple: Apple, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    svc = services(tmp_path, home, clock, config().replace(f'bundle_id = "{BUNDLE}"', ""))
    rig = Rig(svc, tmp_path)
    try:
        app = rig.client()
        app.sign_in()
        assert with_apple(app, apple.token(nonce=nonce(app)))[0] == 404
    finally:
        rig.api.stop()
        svc.close()


def test_the_stores_word_that_someone_is_under_18_stops_the_account(rig: Rig) -> None:
    svc = rig.svc
    app = rig.client()
    app.sign_in()
    app.turn("start")
    assert app.call("POST", "/v1/session/age", {"lower": 18}) == (
        200, {"adult": True, "message": ""},
    )  # fmt: skip
    assert app.call("POST", "/v1/session/age", {"lower": 21})[1]["adult"]
    for wrong in ({}, {"lower": "13"}, {"lower": True}, {"lower": -1}, {"lower": 400}):
        assert app.call("POST", "/v1/session/age", wrong)[0] == 400
    player = rig.front.session(app.token).player_id
    assert svc.identities.get_player(player).status == "active"  # type: ignore[union-attr]
    status, told = app.call("POST", "/v1/session/age", {"lower": 13})
    assert status == 200 and not told["adult"]
    assert told["message"].startswith("Paracosm is only for adults, 18 and over. This device says")
    assert svc.identities.get_player(player).status == "restricted"  # type: ignore[union-attr]
    assert svc.flags.get(player, "restricted_for") == "minor"
    logged = svc.db.query("SELECT props FROM events WHERE name = 'safety.minor'")
    assert len(logged) == 1 and '"where": "store"' in logged[0]["props"]
    # The game itself now says no, in its own words, whatever the app does.
    refused = app.turn("start")
    assert refused["status"] == "refused" and "cannot play" in refused["reply"]["text"].lower()


def test_one_connection_may_make_only_so_many_new_players_in_a_day(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    text = config().replace("new_installs_per_address = 0", "new_installs_per_address = 3")
    svc = services(tmp_path, home, clock, text)
    rig = Rig(svc, tmp_path)
    try:
        apps = [rig.client() for _ in range(4)]
        for app in apps[:3]:
            app.sign_in()
            clock.advance(15)  # under the limit on sign-ins in a minute, which is its own
        status, body = apps[3].call("POST", "/v1/session/device", {"install": apps[3].install})
        assert status == 429 and body["error"] == "too_many_installs"
        # Said inside the app too, so it points at no other place to play.
        assert body["message"].endswith("Try again tomorrow") and "Telegram" not in body["message"]
        assert svc.db.scalar("SELECT COUNT(*) FROM players") == 3  # the fourth was not made
        # Someone who already plays from here is never counted, and never turned away.
        clock.advance(15)
        apps[0].sign_in()
        # The next day there is room again.
        clock.advance(86_400)
        apps[3].sign_in()
        # An invitation is its own proof: the cap is for arrivals nobody vouched for.
        svc.switches.set("app_devices", False)
        for _ in range(4):
            clock.advance(15)
            invited = rig.client()
            invited.sign_in(svc.invites.new(1, "a friend").payload)
    finally:
        rig.api.stop()
        svc.close()


def test_no_address_is_kept_and_a_home_on_ipv6_is_one_connection(clock: FakeClock) -> None:
    seen = Newcomers(clock, 2)
    assert seen.allow("203.0.113.7") and seen.allow("203.0.113.7")
    assert not seen.allow("203.0.113.7") and seen.allow("203.0.113.8")
    # One home's many IPv6 addresses share their first half.
    assert seen.allow("2001:db8:aa:bb:1::1") and seen.allow("2001:db8:aa:bb:ffff::2")
    assert not seen.allow("2001:db8:aa:bb:3::3") and seen.allow("2001:db8:aa:cc::1")
    assert seen.allow("")  # with no address to go by, nobody is turned away
    assert all("203.0.113" not in name and "2001" not in name for name in seen.seen)
    assert Newcomers(clock, 2).salt != seen.salt  # and the hash is salted afresh each start
    assert all(Newcomers(clock, 0).allow("203.0.113.7") for _ in range(50))  # 0: no limit
    clock.advance(86_401)
    assert seen.allow("203.0.113.7")


def test_deleting_tells_the_app_to_clear_the_phone_and_warns_of_a_plan_it_cannot_end(
    rig: Rig,
) -> None:
    svc = rig.svc
    app = rig.client()
    app.sign_in()
    app.turn("start")
    player = rig.front.session(app.token).player_id
    asked = app.turn("command", name="deletemydata")["reply"]
    assert (
        asked["text"] == "This deletes your stories and your account for good. It cannot be undone."
    )
    # With a plan the App Store renews, they are told that deleting will not end it.
    svc.identities.attach(player, "apple", "su_test")
    svc.sales.store_plan(
        "apple", "su_test", "plan:resident", "paracosm.resident.monthly", charge_id="apple:1",
        paid_at=svc.clock.now(), expires_at=svc.clock.now() + 30 * 86_400, state="active",
    )  # fmt: skip
    asked = app.turn("command", name="deletemydata")["reply"]
    assert "Deleting does not cancel a plan bought in the App Store" in asked["text"]
    assert "Settings on your iPhone, your name, Subscriptions" in asked["text"]
    gone = app.tap(asked, "Delete everything")["reply"]
    assert gone["open"] == "deleted" and gone["text"].startswith("Your stories and your account")
    rig.settle()
    assert app.call("GET", "/v1/home")[0] == 401
