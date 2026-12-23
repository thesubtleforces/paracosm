"""The app's API: signing in, turns by id, the feed, the views, and joining a Telegram account."""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import secrets
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.admin.cli import main
from paracosm.api.front import AppFrontend
from paracosm.api.server import ADDRESS_PER_MINUTE, ApiServer, version_tuple
from paracosm.api.sessions import Sessions, device_id, telegram_user
from paracosm.app import Services, build_services
from paracosm.clock import Clock, FakeClock, SystemClock
from paracosm.config import load_config
from paracosm.game.demo import DEMO_ID, DEMO_LOOK, demo_spine, demo_world
from paracosm.game.models import load_state
from paracosm.game.worlds import WorldLibrary
from paracosm.store.tables import TableStore
from test_party import CARA, GROUP, begin, seat_users, table_library

ALICE, BOB = 111, 222
TOKEN = "123456:TEST-token-for-the-mini-app"
ORIGIN = "https://play.example"
ART = b"\xff\xd8\xff\xe0 the demonstration world's own opening picture"
SNOW_AND_LANTERN = {
    "ground": "#0F1B2B", "surface": "#182842", "line": "#2A3F60", "text": "#EAF0F6",
    "muted": "#9FB0C4", "accent": "#F2C879", "on_accent": "#1A1508",
}  # fmt: skip


class Client:
    """One install of the app, talking to the API over HTTP."""

    def __init__(self, port: int, install: str | None = None, version: str = "") -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.install = install or secrets.token_hex(24)
        self.token = ""
        self.version = version
        self.last_seq = 0

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, *,
        headers: dict[str, str] | None = None, raw: bool = False,
    ) -> tuple[int, Any]:  # fmt: skip
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310
        request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        if self.version:
            request.add_header("X-App-Version", self.version)
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=40) as response:  # noqa: S310
                payload = response.read()
                self.headers = dict(response.headers)
                return response.status, payload if raw else (
                    json.loads(payload) if payload else None
                )
        except urllib.error.HTTPError as error:
            payload = error.read()
            self.headers = dict(error.headers)
            return error.code, json.loads(payload) if payload else None
        except (http.client.RemoteDisconnected, ConnectionError):
            return 0, None  # the process died before it could answer

    def sign_in(self, source: str = "") -> dict[str, Any]:
        status, body = self.call("POST", "/v1/session/device",
                                 {"install": self.install, "source": source})  # fmt: skip
        assert status == 200, body
        self.token = body["token"]
        return body

    def turn(self, kind: str, **fields: Any) -> dict[str, Any]:
        body = {"id": fields.pop("id", None) or secrets.token_hex(8), "kind": kind, **fields}
        status, made = self.call("POST", "/v1/turns", body)
        assert status in (200, 202), made
        if made.get("seq"):
            self.last_seq = max(self.last_seq, made["seq"])
        return made

    def tap(self, reply: dict[str, Any], label: str = "", index: int = 0) -> dict[str, Any]:
        choices = [c for c in reply["choices"] if c["data"]]
        choice = next((c for c in choices if label and label in c["label"]), choices[index])
        return self.turn("tap", data=choice["data"])

    def feed(self, after: int | None = None) -> list[dict[str, Any]]:
        status, body = self.call(
            "GET", f"/v1/feed?after={self.last_seq if after is None else after}"
        )
        assert status == 200
        self.last_seq = max(self.last_seq, body["last_seq"])
        return list(body["turns"])


class Rig:
    def __init__(self, svc: Services, tmp_path: Path, **bench_args: Any) -> None:
        self.svc = svc
        self.bench: Bench = make_bench(svc, **bench_args)
        worlds = tmp_path / "worlds"
        (worlds / DEMO_ID).mkdir(parents=True)
        (worlds / DEMO_ID / "opening.jpg").write_bytes(ART)
        self.front = AppFrontend(svc, self.bench.engine, worlds_dir=worlds)
        self.api = ApiServer(self.front).start()

    def client(self, **kw: Any) -> Client:
        return Client(self.api.port, **kw)

    def restart(self, *clients: Client, **engine_args: Any) -> None:
        """A new process over the same data: a new engine and a new API on a new port."""
        self.api.stop()
        self.bench = self.bench.restart(**engine_args)
        self.front = AppFrontend(self.svc, self.bench.engine, worlds_dir=self.front.worlds_dir)
        self.api = ApiServer(self.front).start()
        for client in clients:
            client.base = f"http://127.0.0.1:{self.api.port}"

    def settle(self) -> None:
        assert self.svc.queues.join(timeout=20)
        self.bench.run_jobs()

    def state(self, client: Client) -> Any:
        external = device_id(client.install)
        table = self.svc.identities.find_table("app", external or "")
        assert table is not None
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            campaign = store.campaign()
            assert campaign is not None
            return load_state(campaign.state)


def config_text(extra: str = "") -> str:
    # ``pages = ""``: the API alone, with no web build beside it (``test_site.py`` has one).
    # Every test here plays from one address, so the day's cap on new players from one
    # address is off (``test_account.py`` has it on).
    return (
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\n'
        f'origins = ["{ORIGIN}"]\npages = ""\nnew_installs_per_address = 0\n{extra}'
    )


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(config_text())
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("app_devices", True)  # the app is open, as it is after its launch
    yield services
    services.close()


@pytest.fixture
def rig(svc: Services, tmp_path: Path) -> Iterator[Rig]:
    made = Rig(svc, tmp_path)
    yield made
    made.api.stop()


def play_out(rig: Rig, app: Client, reply: dict[str, Any]) -> dict[str, Any]:
    for _ in range(40):
        if reply["kind"] == "ending":
            return reply
        reply = app.tap(reply)["reply"]
    raise AssertionError("the story never ended")


# -- the door ------------------------------------------------------------------------------------


def test_health_needs_no_sign_in_and_everything_else_does(rig: Rig) -> None:
    app = rig.client()
    assert app.call("GET", "/v1/health") == (200, {"ok": True, "version": "0.1.0",
                                                   "min_app_version": ""})  # fmt: skip
    for method, path in (("GET", "/v1/home"), ("GET", "/v1/table"), ("GET", "/v1/feed"),
                         ("POST", "/v1/turns"), ("POST", "/v1/link")):  # fmt: skip
        status, body = app.call(method, path, {} if method == "POST" else None)
        assert status == 401 and body["error"] == "signed_out"
    app.token = "not-a-token"
    assert app.call("GET", "/v1/home")[0] == 401
    assert app.call("GET", "/v1/nothing")[0] == 404 and app.call("GET", "/etc/passwd")[0] == 404
    assert app.call("GET", "/v1/art/..%2F..%2Fetc/passwd")[0] == 404
    # The answer says nothing about what it is built on.
    assert app.headers.get("Server") == "paracosm"


def test_a_device_signs_in_with_its_own_secret_and_is_the_same_player_next_time(rig: Rig) -> None:
    app = rig.client()
    first = app.sign_in()
    assert first["new"] is True and len(first["token"]) >= 40
    again = rig.client(install=app.install)
    again.sign_in()
    assert again.token != app.token
    one = rig.front.session(app.token)
    two = rig.front.session(again.token)
    assert one.player_id == two.player_id and one.external_id.startswith("dev_")
    # The secret itself is nowhere in the database, and neither is a token.
    dump = "\n".join(
        str(tuple(row)) for table in ("sessions", "identities", "players")
        for row in rig.svc.db.query(f"SELECT * FROM {table}")
    )  # fmt: skip
    assert app.install not in dump and app.token not in dump and again.token not in dump
    for bad in ("", "short", "x" * 300, "é" * 40):
        assert (
            rig.client(install=bad).call("POST", "/v1/session/device", {"install": bad})[0] == 400
        )
    assert app.call("POST", "/v1/session/end")[0] == 200
    assert app.call("GET", "/v1/home")[0] == 401


def test_until_the_maker_opens_the_app_a_new_install_needs_an_invitation(
    rig: Rig, clock: FakeClock
) -> None:
    svc = rig.svc
    regular = rig.client()
    regular.sign_in()
    svc.switches.set("app_devices", False)
    identities = svc.db.scalar("SELECT COUNT(*) FROM identities")

    def knock(app: Client, source: str = "") -> tuple[int, Any]:
        clock.advance(20)  # unhurried: this is not about how many sign-ins a minute
        body = {"install": app.install, "source": source}
        return app.call("POST", "/v1/session/device", body)

    stranger = rig.client()
    status, body = knock(stranger)
    assert status == 403 and body["error"] == "devices_closed"
    nobodys = knock(stranger, "inv-0000000000")  # an invitation nobody made
    assert nobodys[0] == 403 and "invitation" in nobodys[1]["message"]
    assert "invitation" not in body["message"]
    assert knock(stranger, "s_some_card")[0] == 403  # a card passed on is not an invitation
    assert svc.db.scalar("SELECT COUNT(*) FROM identities") == identities  # and nobody was made
    assert rig.client().call("GET", "/v1/site")[1]["devices"] is False

    # Someone who already plays here is not shut out by the door closing.
    assert knock(regular)[0] == 200

    # An invitation lets one new install in, and that install stays in.
    invite = svc.invites.new(uses=1, note="a tester")
    guest = rig.client()
    assert knock(guest, f"inv-{invite.code}")[0] == 200
    assert svc.identities.is_allowed("app", [device_id(guest.install) or ""])
    assert knock(guest)[0] == 200 and knock(guest, f"inv-{invite.code}")[0] == 200
    # Its one place is taken: the next stranger with the same link is refused.
    assert knock(stranger, f"inv-{invite.code}")[0] == 403
    again = svc.invites.new(uses=1)
    svc.invites.revoke(again.code)
    assert knock(stranger, f"inv-{again.code}")[0] == 403

    svc.switches.set("app_devices", True)
    assert knock(stranger)[0] == 200


def test_an_invitation_is_one_code_with_a_link_for_each_door(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text(config_text())
    assert main(["--config", str(path), "--home", str(home), "invite", "new"]) == 0
    telegram, app, phone = capsys.readouterr().out.splitlines()
    code = app.rsplit("=", 1)[1]
    assert app == f"The app:  https://play.example/?s={code}" and code.startswith("inv-")
    # A web link cannot open the iPhone app, so there the same code is pasted.
    assert phone == f"On an iPhone, in the app: paste {code} on its first screen"
    assert telegram.startswith("Telegram: ") and f"?start={code}" in telegram
    services = build_services(load_config(path, home=home), FakeClock())
    rig = Rig(services, tmp_path)
    try:
        # The app's door is shut, as it ships, and the link opens it for its holder.
        stranger = rig.client()
        assert stranger.call("POST", "/v1/session/device", {"install": stranger.install})[0] == 403
        rig.client().sign_in(source=code)
    finally:
        rig.api.stop()
        services.close()


def test_the_sites_front_page_is_told_where_the_game_can_be_played(rig: Rig) -> None:
    visitor = rig.client()
    status, facts = visitor.call("GET", "/v1/site")
    assert status == 200
    legal = facts.pop("legal")
    words = facts.pop("words")
    assert facts == {"version": "0.1.0", "telegram": "https://t.me/paracosm_test_bot",
                     "ios": "", "devices": True}  # fmt: skip
    # What the front page says, before anyone is signed in: the game's own words, so a
    # page and a chat begin the same way.
    strings = rig.svc.strings
    assert words == {
        "opening": "The ferryman said three coins. You have two.",
        "welcome": strings.t("lobby.welcome"),
        "word": "n. a richly detailed imaginary world.",
        "promise": "Many endings. Find yours.",
        "promise_more": "What you choose, and how your luck runs, decides which ending you find.",
        "plain": "An AI writes the story. This game is for adults.",
    }
    assert words["welcome"].startswith("Welcome in. I'm the Game Master: an AI,")
    # What fills the blanks in the app's own pages of terms and notices.
    assert legal["seller"] == "the maker of Paracosm" and legal["version"] == "draft-1"
    assert legal["draft"] is True and legal["contact"] == "/support in the game"
    status, terms = visitor.call("GET", "/v1/legal/terms")
    assert status == 200 and terms["title"] == "Paracosm terms of use" and terms["draft"] is True
    assert "offered by the maker of Paracosm" in terms["markdown"] and "{{" not in terms["markdown"]
    assert visitor.call("GET", "/v1/legal/privacy")[1]["markdown"].startswith("# Paracosm privacy")
    assert visitor.call("GET", "/v1/legal/secrets")[0] == 404
    assert visitor.call("GET", "/v1/legal/..%2Fterms")[0] == 404


def test_too_many_sign_ins_from_one_address_are_refused(rig: Rig) -> None:
    statuses = []
    for _ in range(8):
        fresh = {"install": secrets.token_hex(24)}
        statuses.append(rig.client().call("POST", "/v1/session/device", fresh)[0])
    assert statuses[:6] == [200] * 6 and statuses[6:] == [429, 429]
    # The address is the one the tunnel names, when the request comes from this machine.
    other = rig.client()
    status, _ = other.call("POST", "/v1/session/device", {"install": other.install},
                           headers={"CF-Connecting-IP": "203.0.113.9"})  # fmt: skip
    assert status == 200


def test_several_people_at_one_address_can_all_play_and_a_script_is_still_stopped(
    rig: Rig, clock: FakeClock
) -> None:
    """One address is often several people: a household, an office, a phone network. As
    first set, the game answered an address sixty times a minute, which two people playing
    at a quick pace reach between them (a browser test playing two people found it)."""
    # Someone playing quickly asks about forty times a minute: room for a dozen of them.
    assert ADDRESS_PER_MINUTE >= 12 * 40
    home, away = rig.client(), rig.client()
    home.sign_in()
    away.sign_in()
    for _ in range(80):  # a minute of two people at one address, each asking forty times
        assert home.call("GET", "/v1/feed?after=0")[0] == 200
        assert away.call("GET", "/v1/feed?after=0")[0] == 200
    # The limit is still there, for whatever asks without pause...
    statuses = {home.call("GET", "/v1/health")[0] for _ in range(ADDRESS_PER_MINUTE)}
    assert statuses == {200, 429}
    assert home.call("GET", "/v1/feed?after=0")[0] == 429
    # ...and it is that address's alone, and only for the minute.
    elsewhere = {"CF-Connecting-IP": "203.0.113.9"}
    assert away.call("GET", "/v1/feed?after=0", headers=elsewhere)[0] == 200
    clock.advance(61)
    assert home.call("GET", "/v1/feed?after=0")[0] == 200


def test_an_app_too_old_is_told_to_update_and_nothing_else(tmp_path: Path, home: Path) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text(config_text('min_app_version = "1.2.0"\n'))
    services = build_services(load_config(path, home=home), FakeClock())
    services.switches.set("app_devices", True)
    rig = Rig(services, tmp_path)
    try:
        old = rig.client(version="1.1.9")
        status, body = old.call("POST", "/v1/session/device", {"install": old.install})
        assert status == 426 and body["error"] == "update_needed"
        assert old.call("GET", "/v1/health")[0] == 200  # so that it can find out why
        new = rig.client(version="1.2.0")
        assert new.call("POST", "/v1/session/device", {"install": new.install})[0] == 200
        assert version_tuple("1.10.0") > version_tuple("1.9.3") and version_tuple("") == ()
    finally:
        rig.api.stop()
        services.close()


def test_only_the_sites_named_may_call_it_from_a_browser(rig: Rig) -> None:
    app = rig.client()
    app.call("GET", "/v1/health", headers={"Origin": ORIGIN})
    assert app.headers["Access-Control-Allow-Origin"] == ORIGIN
    app.call("OPTIONS", "/v1/turns", headers={"Origin": ORIGIN})
    assert "Authorization" in app.headers["Access-Control-Allow-Headers"]
    app.call("GET", "/v1/health", headers={"Origin": "https://elsewhere.example"})
    assert "Access-Control-Allow-Origin" not in app.headers


def test_a_request_that_is_too_big_or_not_json_is_refused(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    status, body = app.call("POST", "/v1/turns", {"id": "a" * 12, "kind": "text",
                                                  "text": "x" * 40_000})  # fmt: skip
    assert status == 413 and body["error"] == "too_large"
    request = urllib.request.Request(app.base + "/v1/turns", data=b"{not json", method="POST")  # noqa: S310
    request.add_header("Authorization", f"Bearer {app.token}")
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(request, timeout=10)  # noqa: S310
    assert refused.value.code == 400
    for body in ({"kind": "text", "text": "hello"}, {"id": "short", "kind": "text"},
                 {"id": "a" * 12, "kind": "teleport"}, {"id": "a" * 12, "kind": "command",
                                                        "name": "DROP TABLE"}):  # fmt: skip
        assert app.call("POST", "/v1/turns", body)[0] == 400


# -- playing ---------------------------------------------------------------------------------------


def test_a_story_is_played_through_the_api_from_the_shelf_to_its_ending(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    status, home = app.call("GET", "/v1/home")
    assert status == 200 and home["player"]["new"] is True and home["open"] is None
    (world,) = home["worlds"]
    heroes, worn = world.pop("heroes"), world.pop("look")
    assert world == {
        "id": DEMO_ID, "title": "The Drowned Light", "emoji": "🗼",
        "pitch": (
            "You are the lighthouse keeper's apprentice on the night the lamp goes dark. "
            "A ship is feeling its way toward the reef with forty people aboard. Relight "
            "the lamp before it strikes."
        ),
        "genre": "storm-night mystery",
        # Its own two lines, to stand on its card under its name.
        "hook": "The lamp has gone dark. Out past the reef, a ship is still coming.",
        "art": f"/v1/art/{DEMO_ID}/opening.jpg", "data": f"c1:0:start:{DEMO_ID}",
    }  # fmt: skip
    # Who can be played, and the colours worn while one is chosen (more of both below).
    assert [hero["name"] for hero in heroes] == ["Mira Voss", "Tobias Kell"]
    assert worn == {**DEMO_LOOK, "light": False}
    assert app.call("GET", home["worlds"][0]["art"], raw=True) == (200, ART)
    # The app's first screen says what the stories are before it shows them, as the chat does.
    assert home["words"]["shelf"].startswith("One story is ready, and it has more than one ending.")
    assert home["words"]["welcome"].startswith("Welcome in. I'm the Game Master: an AI,")
    # The shelf opens on the Game Master: no lines of a story are sent to stand above it.
    assert "opening" not in home["words"]
    assert home["words"]["word"] == "n. a richly detailed imaginary world."

    shelf = app.turn("start")
    assert shelf["status"] == "done" and shelf["reply"]["kind"] == "card"
    assert "By choosing one you confirm you are 18 or older" in shelf["reply"]["text"]
    scene = app.tap(shelf["reply"], "The Drowned Light")["reply"]
    assert scene["kind"] == "scene" and scene["text"].startswith("Rain comes sideways")
    assert scene["goal"] == "🎯 Goal: Relight the lamp before the supply ship reaches the reef."
    assert scene["status"].startswith("Chapter 1 of 3") and scene["hero"].startswith("🎭 You are")
    assert [c["key"] for c in scene["choices"]][:3] == ["1", "2", "3"]
    assert all(c["data"] for c in scene["choices"])
    # Each choice says the chance that it works and what it risks, before it is tapped;
    # one that is not rolled for says neither.
    assert [(c["chance"], c["risk"]) for c in scene["choices"][:3]] == [
        (70, "harm"), (75, "time"), (None, ""),
    ]  # fmt: skip
    # And what kind of thing it is, for the app to draw: the emoji beside it is a chat's.
    assert [(c["kind"], c["emoji"]) for c in scene["choices"][:3]] == [
        ("climb", "🧗"), ("search", "🔎"), ("use", "🎒"),
    ]  # fmt: skip
    assert scene["roll"] is None  # nothing has been rolled yet

    second = app.tap(scene, index=1)
    assert second["reply"]["kind"] == "scene"
    # The roll comes as the line a chat shows, and as the numbers the app draws it from.
    roll = second["reply"]["roll"]
    assert second["reply"]["dice"].startswith(
        f"🎲 Search the keeper's quarters: needed 9, rolled {roll['rolled']}. "
    )
    assert roll["what"] == "Search the keeper's quarters"  # what was tried, for the app to draw
    assert (roll["stat"], roll["chance"], roll["needed"], roll["works_from"]) == ("Wits", 75, 9, 6)
    assert (
        roll["works"] is (roll["rolled"] >= 6)
        and roll["verdict"] in second["reply"]["dice"].lower()
    )
    typed = app.turn("text", text="search the stair for the keeper's lantern")["reply"]
    assert typed["kind"] == "scene" and rig.state(app).turn == 2
    # The story's standing, for the map, the sheet, the bag and the quest log.
    status, view = app.call("GET", "/v1/table")
    story, hero = view["story"], view["heroes"][0]
    assert story["title"] == "The Drowned Light" and story["chapter"]["of"] == 3
    state = rig.state(app)
    now = state.chapters[state.chapter].objectives[0].label
    assert story["chapter"]["objectives"][0]["label"] == now  # the chapter the story stands in
    assert story["places"] and story["here"] == story["places"][-1]
    assert hero["name"] == "Mira Voss" and hero["mine"] and "tinderbox" in hero["inventory"]
    # Her five strengths as lines to read: what comes most easily first, each with what
    # it is in plain words. (The numbers alone are still sent, for an app that draws them.)
    assert hero["strengths"] == [
        {"stat": "Wits", "value": 2, "what": "sharp eyes, quick thinking"},
        {"stat": "Agility", "value": 1, "what": "speed and balance"},
        {"stat": "Spirit", "value": 1, "what": "nerve and will"},
        {"stat": "Might", "value": 0, "what": "strength and force"},
        {"stat": "Presence", "value": 0, "what": "winning people over"},
    ]
    assert hero["stats"] == {"might": 0, "agility": 1, "wits": 2, "presence": 0, "spirit": 1}
    assert view["words"] == {"strengths": "What each strength adds to a roll:"}
    # Nothing of the plan behind the story is in what the app is given.
    told = json.dumps(view) + json.dumps(typed)
    assert "Aldous Brine put the lamp out" not in told and "truth" not in told

    ending = play_out(rig, app, typed)
    assert ending["title"] and ending["stats"] and rig.state(app).ended
    # How many of the story's endings are found now, as numbers for the app to draw and
    # in the game's own words. A scene has no such count.
    assert ending["endings"] == {"found": 1, "of": 2, "words": "1 of 2 endings"}
    assert scene["endings"] is None and typed["endings"] is None
    # The line beside it says the same count in words, for a chat, which has no arches to
    # draw. The app relies on that: where it draws the count it leaves this line out.
    assert ending["hint"] == "Well played. That is one of this story's two endings."
    labels = [c["label"] for c in ending["choices"]]
    assert "Tell another story" in labels
    rig.settle()
    # What the game said unasked after the ending is in the feed, in order.
    later = app.feed()
    card = next(t for t in later if t["reply"]["text"].startswith("🎴"))
    assert card["id"] == "" and "https://play.example/?s=s_" in card["reply"]["text"]
    assert app.call("GET", "/v1/home")[1]["player"]["stories_finished"] == 1


def two_stories() -> WorldLibrary:
    """The demonstration story in colours of its own, and a second that has none."""
    library = WorldLibrary()
    coloured = demo_world()
    coloured.look = dict(SNOW_AND_LANTERN)
    library.add(coloured, demo_spine())
    plain = demo_world("second-light", "The Second Light")
    plain.look = {}
    library.add(plain, demo_spine())
    return library


def test_the_shelf_says_who_can_be_played_and_a_story_begins_as_the_one_chosen(rig: Rig) -> None:
    """In the app a story from the shelf asks who will be played before it begins. A chat
    begins as the first of them, in one tap."""
    folder = rig.front.worlds_dir / DEMO_ID
    (folder / "hero-2.jpg").write_bytes(b"\xff\xd8\xff the pilot's face")
    (folder / "hero-3.jpg").write_bytes(b"\xff\xd8\xff nobody's face")  # the story has two
    app = rig.client()
    app.sign_in()
    home = app.call("GET", "/v1/home")[1]
    mira, tobias = home["worlds"][0]["heroes"]
    assert mira == {
        "name": "Mira Voss", "concept": "the keeper's apprentice", "best": "Wits",
        # The same in a sentence, with what the strength is: said under the faces.
        "means": "Mira is best at Wits: sharp eyes, quick thinking.",
        "look": demo_world().cast[0].look, "face": "",  # hers was never drawn
        # A hero's button always names them, the first as much as any other: so that
        # "the first, chosen" is never taken for "nobody chosen yet".
        "data": f"c1:0:start:{DEMO_ID}:0",
    }  # fmt: skip
    assert (tobias["name"], tobias["best"]) == ("Tobias Kell", "Might")
    assert tobias["means"] == "Tobias is best at Might: strength and force."
    assert tobias["face"] == f"/v1/art/{DEMO_ID}/hero-2.jpg"
    assert tobias["data"] == f"c1:0:start:{DEMO_ID}:1"
    # The words the screen says are the game's own, each with a blank for the app to fill.
    assert home["words"]["hero"] == {
        "ask": "Who will you be?",
        "line": "{count} people it could happen to. The story is the same; "
                "what comes easily is not.",
        "best": "Best at {stat}", "begin": "Begin as {name}",
        # And for a hero of the player's own (tests/test_own_hero.py).
        "yours": "Yours", "write": "Describe someone of your own",
        # This phone has yet to say its holder may play, so the button says it too.
        "write_again": "Describe someone else", "make": "Make them (I am 18 or over)",
        "agree": True,
        "write_ask": "Who would you play? Tell me in a sentence: who they are and what "
                     "they are like.",
        "placeholder": "A retired lighthouse keeper with a bad knee",
    }  # fmt: skip

    # A face is the story's own picture, served as its opening is: to anyone, and nothing
    # beside it. A file for a hero the story does not have is not served.
    stranger = rig.client()
    assert stranger.call("GET", tobias["face"], raw=True) == (200, b"\xff\xd8\xff the pilot's face")
    for name in (
        "hero-1.jpg",
        "hero-3.jpg",
        "hero-0.jpg",
        "hero-2.png",
        "hero-22.jpg",
        "world.toml",
    ):
        assert stranger.call("GET", f"/v1/art/{DEMO_ID}/{name}")[0] == 404, name

    scene = app.turn("tap", data=tobias["data"])["reply"]
    assert scene["kind"] == "scene" and scene["text"].startswith("Rain comes sideways")
    assert scene["hero"] == (
        "🎭 You are Tobias Kell, a pilot off the harbour boats. Best at Might: strength and force."
    )
    played = rig.state(app).seats
    assert [seat.name for seat in played] == ["Tobias Kell"] and played[0].stats["might"] == 2
    # The table's sheet shows the hero's own face, and says how they look.
    table = app.call("GET", "/v1/table")[1]
    (sheet,) = table["heroes"]
    assert sheet["face"] == tobias["face"] and sheet["look"] == demo_world().cast[1].look
    # And the clock in the words the line under every scene says it in.
    assert table["story"]["clock"] == {
        "left": 3, "unit": "hours", "until": "the ship reaches the reef",
        "words": "3 hours until the ship reaches the reef",
    }  # fmt: skip

    # The first by name, the shelf's own button, and anyone the story does not have, are
    # all the first of them.
    for data in (mira["data"], f"c1:0:start:{DEMO_ID}", f"c1:0:start:{DEMO_ID}:7",
                 f"c1:0:start:{DEMO_ID}:x"):  # fmt: skip
        other = rig.client()
        other.sign_in()
        opened = other.turn("tap", data=data)["reply"]
        assert opened["hero"] == (
            "🎭 You are Mira Voss, the keeper's apprentice. "
            "Best at Wits: sharp eyes, quick thinking."
        ), data
        (sheet,) = other.call("GET", "/v1/table")[1]["heroes"]
        assert sheet["face"] == ""  # no face was drawn for her

    # The app asks who is played on a screen of its own, every time. So the game never
    # asks an app's player, however many stories they have finished: the shelf's own
    # button begins the story, as it does for an older app that knows no other.
    ending = play_out(rig, app, scene)
    assert ending["kind"] == "ending"
    rig.settle()
    assert app.call("GET", "/v1/home")[1]["player"]["stories_finished"] == 1
    again = app.turn("tap", data=f"c1:0:start:{DEMO_ID}")["reply"]
    assert again["kind"] == "scene" and again["hero"].startswith("🎭 You are Mira Voss")


def test_the_app_is_told_a_storys_colours_and_told_again_when_another_story_begins(
    svc: Services, tmp_path: Path
) -> None:
    rig = Rig(svc, tmp_path, worlds=two_stories())
    try:
        app = rig.client()
        app.sign_in()
        assert app.call("GET", "/v1/feed?after=0")[1]["look"] is None  # no story: the quiet look
        shelf = app.turn("start")["reply"]
        scene = app.tap(shelf, "The Drowned Light")["reply"]
        worn = {**SNOW_AND_LANTERN, "light": False}
        # With the story on the shelf, with its table, and with the feed the story screen
        # asks for after every move.
        assert app.call("GET", "/v1/home")[1]["open"]["look"] == worn
        assert app.call("GET", "/v1/table")[1]["story"]["look"] == worn
        fed = app.call("GET", "/v1/feed?after=0")[1]
        # With the colours, the story's own picture: an ending stands under it.
        assert fed["look"] == worn and fed["art"] == f"/v1/art/{DEMO_ID}/opening.jpg"
        assert "look" not in scene  # not said again with every scene

        ending = play_out(rig, app, scene)
        assert app.call("GET", "/v1/feed?after=0")[1]["look"] == worn  # an ending is the story's
        again = app.tap(ending, "Tell another story")["reply"]
        app.tap(again, "The Second Light")
        assert rig.state(app).title == "The Second Light"
        # A story with no colours of its own, and no picture: the quiet look again.
        fed = app.call("GET", "/v1/feed?after=0")[1]
        assert fed["look"] is None and fed["art"] == ""
        assert app.call("GET", "/v1/home")[1]["open"]["look"] is None
    finally:
        rig.api.stop()


def test_the_passport_is_sent_as_arches_to_draw_and_is_each_players_own(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    status, empty = app.call("GET", "/v1/passport")
    assert status == 200 and empty["found"] == 0 and empty["endings"] == [] == empty["unfound"]
    assert empty["keepsakes"] == [] and empty["of"] == 2  # the story on the shelf has two
    # A collection shows what it has room for: a place for the one story on the shelf.
    assert empty["to_keep"] == [
        {"story": "The Drowned Light", "art": f"/v1/art/{DEMO_ID}/opening.jpg",
         "look": {**DEMO_LOOK, "light": False}}
    ]  # fmt: skip
    assert empty["words"]["empty"].startswith("Your passport is empty.")

    scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
    ending = play_out(rig, app, scene)
    rig.settle()
    status, book = app.call("GET", "/v1/passport")
    assert status == 200 and (book["found"], book["of"]) == (1, 2)
    (found,) = book["endings"]
    assert found["world"] == DEMO_ID and found["story"] == "The Drowned Light"
    assert found["title"] == ending["title"] and found["turns"] == rig.state(app).turn
    # Drawn with its story's own picture and colours.
    assert found["art"] == f"/v1/art/{DEMO_ID}/opening.jpg"
    assert found["look"] == {**DEMO_LOOK, "light": False}
    # The other ending is an empty arch, and tapping it begins the story again.
    (left,) = book["unfound"]
    assert (left["story"], left["left"]) == ("The Drowned Light", 1) and left["art"] == found["art"]
    again = app.turn("tap", data=left["data"])["reply"]
    assert again["kind"] == "scene" and again["text"].startswith("Rain comes sideways")
    # What was kept, and the words the screen says, which are the game's own.
    (kept,) = book["keepsakes"]
    assert kept["story"] == "The Drowned Light" and kept["item"]
    assert kept["art"] == found["art"] and kept["look"] == found["look"]  # in its story's colours
    assert book["to_keep"] == []  # its place is filled
    words = book["words"]
    assert words["kept_how"].startswith("One thing from each story you finish.")
    assert words["kept_none"] == "Nothing kept yet"
    assert words["count"] == "Endings found · 1 of 2" and words["not_yet"] == "Not found yet"
    assert words["kept_from"] == "Kept from {title}" and words["founder"] == ""
    assert "door" not in json.dumps(book).lower()  # a story is never called one
    # Nothing of which ending is left, or of the plan behind the story.
    assert set(found) == {"world", "story", "title", "turns", "art", "look"}  # no hidden id
    assert "Aldous Brine put the lamp out" not in json.dumps(book)

    # The same ending found a second time is still one arch, and a story of the player's
    # own, which is on no shelf, has an arch with no picture and nothing left to find.
    player = rig.svc.identities.find_player("app", device_id(app.install) or "")
    assert player is not None
    (first,) = rig.svc.passport.stamps(player.id)
    second = next(e for e in demo_spine().endings if e.id != first.ending_id)
    rig.svc.passport.stamp(player.id, world_id=DEMO_ID, title="The Drowned Light",
                           ending_id=second.id, ending_title=second.title,
                           endings_total=2, turns=9)  # fmt: skip
    rig.svc.passport.stamp(player.id, world_id=DEMO_ID, title="The Drowned Light",
                           ending_id=first.ending_id, ending_title=first.ending_title,
                           endings_total=2, keepsake="a brass whistle", turns=12)  # fmt: skip
    # (It had three endings. It cannot be gone back to, so the other two are not counted
    # among the ones there are to find.)
    rig.svc.passport.stamp(player.id, world_id="w_own", title="A Story Of Their Own",
                           ending_id="home", ending_title="Home by the long way",
                           endings_total=3, keepsake="a shell", turns=11)  # fmt: skip
    book = app.call("GET", "/v1/passport")[1]
    titles = [(e["story"], e["title"]) for e in book["endings"]]
    assert ("A Story Of Their Own", "Home by the long way") in titles
    # Two endings of it, found three times in all.
    assert sum(1 for story, _ in titles if story == "The Drowned Light") == 2
    assert (book["found"], book["of"]) == (3, 3)
    own = next(e for e in book["endings"] if e["world"] == "w_own")
    assert own["art"] == "" and own["look"] is None
    assert book["unfound"] == []  # both of the shelf story's endings are found now
    # One thing from each story, the newest first; a story of their own has no picture.
    assert book["keepsakes"][0] == {
        "item": "a shell", "story": "A Story Of Their Own", "art": "", "look": None,
    }  # fmt: skip
    assert [k["story"] for k in book["keepsakes"]] == ["A Story Of Their Own", "The Drowned Light"]
    # A story finished twice has one place, and the newest thing kept from it is in it.
    assert book["keepsakes"][1]["item"] == "a brass whistle"


def test_an_ending_found_under_an_earlier_plan_is_kept_and_not_counted_toward_todays(
    rig: Rig,
) -> None:
    """A story's plan is written again now and then. What a player found before is still
    theirs; what there is to find is what the story has today."""
    app = rig.client()
    app.sign_in()
    app.turn("start")
    player = rig.svc.identities.find_player("app", device_id(app.install) or "")
    assert player is not None
    rig.svc.passport.stamp(player.id, world_id=DEMO_ID, title="The Drowned Light",
                           ending_id="as_it_was_told_last_year", ending_title="The lamp stays dark",
                           endings_total=2, turns=14)  # fmt: skip
    book = app.call("GET", "/v1/passport")[1]
    # One arch for what was found. Both of today's endings are still to find, and the
    # count is of all of them: the one found, and the two there are.
    found = [(e["story"], e["title"]) for e in book["endings"]]
    assert found == [("The Drowned Light", "The lamp stays dark")]
    assert (book["found"], book["of"]) == (1, 3)
    (left,) = book["unfound"]
    assert (left["story"], left["left"]) == ("The Drowned Light", 2)
    assert book["words"]["count"] == "Endings found · 1 of 3"

    # Playing it today finds one of today's two: one of them is left, and nothing is lost.
    scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
    ending = play_out(rig, app, scene)
    assert ending["endings"] == {"found": 1, "of": 2, "words": "1 of 2 endings"}
    rig.settle()
    book = app.call("GET", "/v1/passport")[1]
    assert (book["found"], book["of"]) == (2, 3)
    assert [each["left"] for each in book["unfound"]] == [1]

    other = rig.client()
    other.sign_in()
    assert other.call("GET", "/v1/passport")[1]["endings"] == []  # each player's own
    assert rig.client().call("GET", "/v1/passport")[0] == 401  # and nobody's without signing in


def test_asking_twice_for_the_same_turn_returns_the_same_turn(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
    first = app.turn("tap", id="turn-0000001", data=scene["choices"][0]["data"])
    again = app.turn("tap", id="turn-0000001", data=scene["choices"][0]["data"])
    assert again == first and rig.state(app).turn == 1
    # Fetched by its id, it is the same record once more.
    assert app.call("GET", "/v1/turns/turn-0000001") == (200, first)
    # A choice from a scene that has passed is refused politely, and plays nothing.
    stale = app.turn("tap", data=scene["choices"][1]["data"])
    assert stale["status"] == "stale" and rig.state(app).turn == 1
    assert app.call("GET", "/v1/turns/never-asked-for")[0] == 202


def test_looking_while_a_move_is_being_written_never_loses_the_scene(
    svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found by playing a real story in a browser, where a scene takes seconds to write.
    The app looks again a moment after every move. If that look fell while the next move
    was being written, it was told the place the unwritten scene would take, asked only
    for what came after it from then on, and never showed the scene: every button under
    the scene before it was "a moment that has passed" until the player left and came
    back. Models that answer at once could never show this."""
    import time

    from paracosm.api import front
    from paracosm.llm.base import FakeLLM
    from paracosm.llm.fakes import fake_narrator, fake_planner, fake_referee

    # A request waits a while for its turn before answering "still coming". Here, not long.
    monkeypatch.setattr(front, "WAIT_SECONDS", 0.3)
    writing, may_finish = threading.Event(), threading.Event()
    may_finish.set()

    def narrator(request: Any) -> dict[str, Any]:
        writing.set()
        assert may_finish.wait(20)
        return fake_narrator(request)

    model = FakeLLM({"referee": fake_referee, "narrator": narrator, "planner": fake_planner})
    rig = Rig(svc, tmp_path, models={"fake": model})
    try:
        app = rig.client()
        app.sign_in()
        scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
        app.feed()
        has = app.last_seq
        # A move, and the scene it asks for is not written yet.
        writing.clear()
        may_finish.clear()
        asked = app.turn("tap", id="slow-move-0001", data=scene["choices"][0]["data"])
        assert asked["status"] == "pending" and writing.wait(10)
        # The app looks, as it does a moment after every move. There is nothing new, and it
        # is not told of a place in the story it has not been shown.
        status, body = app.call("GET", f"/v1/feed?after={has}")
        assert status == 200 and body == {
                "turns": [], "last_seq": has, "look": {**DEMO_LOOK, "light": False},
                "art": f"/v1/art/{DEMO_ID}/opening.jpg", "faces": {}, "now": svc.clock.now(),
            }  # fmt: skip
        may_finish.set()
        for _ in range(40):  # unhurried: the API limits how fast one install may ask
            status, done = app.call("GET", "/v1/turns/slow-move-0001")
            if status == 200 and done["status"] == "done":
                break
            time.sleep(0.25)
        assert done["status"] == "done" and done["reply"]["kind"] == "scene"
        # Asking from where it really is, the app is shown the scene.
        status, body = app.call("GET", f"/v1/feed?after={has}")
        assert [turn["seq"] for turn in body["turns"]] == [done["seq"]]
        assert body["last_seq"] == done["seq"]
        # And the scene's own buttons are live: the next move is played, not refused.
        assert app.tap(done["reply"])["status"] != "stale"
    finally:
        may_finish.set()
        rig.api.stop()


def test_the_feed_is_a_tables_turns_in_order_and_resumes_where_the_app_left_off(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
    app.tap(scene)
    everything = app.feed(after=0)
    assert [t["seq"] for t in everything] == sorted(t["seq"] for t in everything)
    assert [t["reply"]["kind"] for t in everything] == ["card", "scene", "scene"]
    assert app.feed(after=everything[-1]["seq"]) == []
    assert [t["seq"] for t in app.feed(after=everything[0]["seq"])] == [
        t["seq"] for t in everything[1:]
    ]


def test_everything_the_game_answers_with_is_there_for_the_app_to_draw(rig: Rig) -> None:
    app = rig.client()
    app.sign_in()
    app.tap(app.turn("start")["reply"], "The Drowned Light")
    for name, opening in (("passport", "Your passport is empty."), ("saves", "📚 Your stories"),
                          ("board", "📋 The board"), ("me", "🪪 You, here"), ("about", "Paracosm"),
                          ("help", "How we play")):  # fmt: skip
        reply = app.turn("command", name=name)["reply"]
        assert opening in reply["text"], name
    # A note to the maker reaches the desk with where it came from.
    app.turn("command", name="feedback", text="the dice feel fair")
    (item,) = rig.svc.desk.items()
    assert item.text == "the dice feel fair"
    # Deleting the account from inside the app signs it out.
    asked = app.turn("command", name="deletemydata")["reply"]
    assert "cannot be undone" in asked["text"]
    app.tap(asked, "Delete everything")
    rig.settle()
    assert app.call("GET", "/v1/home")[0] == 401
    assert rig.svc.db.query("SELECT * FROM sessions") == []


def test_two_installs_never_see_each_others_stories(rig: Rig) -> None:
    one, two = rig.client(), rig.client()
    one.sign_in()
    two.sign_in()
    first = one.tap(one.turn("start")["reply"], "The Drowned Light")["reply"]
    one.turn("text", text="shout CANARY-ONE into the dark of the stair")
    assert two.call("GET", "/v1/table")[1] == {"story": None}
    assert two.feed(after=0) == []
    # One install cannot play another's choice, or fetch another's turn.
    stolen = two.turn("tap", data=first["choices"][0]["data"])
    assert stolen["status"] in ("stale", "done") and rig.state(one).turn == 1
    assert "CANARY-ONE" not in json.dumps(two.feed(after=0))


def test_while_the_doors_are_closed_the_app_is_refused_in_the_games_own_words(
    tmp_path: Path, home: Path
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "allowlist"\n')
    services = build_services(load_config(path, home=home), FakeClock())
    services.switches.set("app_devices", True)
    rig = Rig(services, tmp_path)
    try:
        app = rig.client()
        app.sign_in()
        refused = app.turn("start")
        assert refused["status"] == "refused" and refused["reply"]["kind"] == "notice"
        assert refused["reply"]["text"] == services.strings.t("access.closed")
        # An invitation, opened in the app, lets that install in.
        invite = services.invites.new(1, "a friend")
        guest = rig.client()
        guest.sign_in(source=invite.payload)
        assert guest.turn("start")["status"] == "done"
    finally:
        rig.api.stop()
        services.close()


CRASH_POINTS = ["accepted", "begun", "rolled", "played", "committed", "shown", "delivered"]


@pytest.mark.parametrize("point", CRASH_POINTS)
def test_a_crash_at_any_step_of_an_app_turn_leaves_one_turn_and_asking_again_returns_it(
    svc: Services, tmp_path: Path, point: str
) -> None:
    rig = Rig(svc, tmp_path, dice=FixedDice([13]))
    try:
        app = rig.client()
        app.sign_in()
        scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]

        class Crash(BaseException):
            """The process dies here."""

        def die(step: str) -> None:
            if step == point:
                raise Crash(step)

        rig.bench.engine.checkpoint = die
        move = {"id": "the-move-0001", "kind": "tap", "data": scene["choices"][1]["data"]}
        status, body = app.call("POST", "/v1/turns", move)
        assert status == 0, body  # the process died: the app was told nothing
        assert rig.svc.queues.join(timeout=20)

        # A new process starts over the same data, and the app asks again with the same id.
        rolled = point not in ("accepted", "begun")
        dice = FixedDice([1] if rolled else [13])
        rig.restart(app, dice=dice)
        rig.bench.engine.recover()
        assert rig.svc.queues.join(timeout=20)
        made = app.turn("tap", id="the-move-0001", data=scene["choices"][1]["data"])
        assert made["status"] == "done" and made["reply"]["kind"] == "scene"
        assert "rolled 13" in made["reply"]["dice"]  # the roll that was made stands
        assert made["reply"]["roll"]["rolled"] == 13
        if rolled:
            assert dice.rolled == [], "the dice were rolled again after a crash"
        assert rig.state(app).turn == 1
        # Once more, for good measure: the same record, and still one turn.
        assert app.turn("tap", id="the-move-0001", data=scene["choices"][1]["data"]) == made
        scenes = [t for t in app.feed(after=0) if t["reply"]["kind"] == "scene"]
        assert len(scenes) == 2 and rig.state(app).turn == 1
    finally:
        rig.api.stop()


def test_what_the_game_says_late_still_reaches_an_app_that_has_read_past_its_place(
    svc: Services, tmp_path: Path
) -> None:
    """The game has something to say unasked ("your scene is ready"), and saying it
    fails once. The player plays on, and the app reads the new scene. When the game comes
    back and says it at last, it was said in the place it had been given the first time:
    behind what the app had already read, where the app never looks again. Found by the
    drill, once in two runs at full size."""
    from paracosm.core.commons import SAY

    rig = Rig(svc, tmp_path, dice=FixedDice([13]))
    try:
        app = rig.client()
        app.sign_in()
        scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
        read_to = max(turn["seq"] for turn in app.feed(after=0))
        table = rig.svc.identities.find_table("app", device_id(app.install) or "")
        assert table is not None

        class Broke(Exception):
            """Something went wrong while the game was speaking."""

        def breaks(step: str) -> None:
            if step == "played":
                raise Broke(step)

        engine = rig.bench.engine
        engine.checkpoint = breaks
        engine.system_action(table.id, SAY, key="said-late", data={"say": "walk.failed"})
        assert rig.svc.queues.join(timeout=20)
        engine.checkpoint = lambda step: None

        # The player plays on, and the app reads what is new.
        assert app.turn("tap", data=scene["choices"][1]["data"])["status"] == "done"
        new = app.feed(after=read_to)
        assert [turn["reply"]["kind"] for turn in new] == ["scene"]
        read_to = new[-1]["seq"]

        # The game comes back, and says what it had to say.
        rig.restart(app)
        rig.bench.engine.recover()
        assert rig.svc.queues.join(timeout=20)

        late = app.feed(after=read_to)
        assert [turn["reply"]["kind"] for turn in late] == ["notice"]
        assert late[0]["reply"]["text"].startswith("The scene could not be built")
        assert late[0]["seq"] > read_to
        # Read whole, the table is in order and holds it once.
        whole = app.feed(after=0)
        seqs = [turn["seq"] for turn in whole]
        assert seqs == sorted(set(seqs))
        assert sum(1 for turn in whole if turn["reply"]["kind"] == "notice") == 1
        # Picked up once more, nothing is said twice and nothing moves again.
        rig.bench.engine.recover()
        assert rig.svc.queues.join(timeout=20)
        assert app.feed(after=0) == whole
    finally:
        rig.api.stop()


# -- Telegram's own sign-in ----------------------------------------------------------------------


def signed(
    user_id: int, token: str = TOKEN, *, age: float = 0.0, clock: Clock | None = None
) -> str:
    now = (clock or SystemClock()).now()
    fields = {"auth_date": str(int(now - age)), "query_id": "AAE",
              "user": json.dumps({"id": user_id, "first_name": "Alice"})}  # fmt: skip
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_data_signed_by_telegram_names_its_user_and_anything_else_names_nobody(
    clock: FakeClock,
) -> None:
    now = clock.now()
    good = signed(ALICE, clock=clock)
    user = telegram_user(good, TOKEN, now)
    assert user is not None and user["id"] == ALICE
    assert telegram_user(good, "999:another-bots-token", now) is None
    assert telegram_user(good.replace("Alice", "Mallory"), TOKEN, now) is None
    assert telegram_user(good.replace(str(ALICE), str(BOB)), TOKEN, now) is None
    assert telegram_user(signed(ALICE, clock=clock, age=2 * 86_400), TOKEN, now) is None
    assert telegram_user(signed(ALICE, clock=clock, age=-600), TOKEN, now) is None
    assert telegram_user("user=%7B%22id%22%3A1%7D", TOKEN, now) is None  # no signature at all
    assert telegram_user(good, "", now) is None and telegram_user("", TOKEN, now) is None


def test_inside_telegram_the_app_shows_the_chats_own_story_and_plays_nothing(
    rig: Rig, clock: FakeClock
) -> None:
    bench = rig.bench
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    if bench.state_or_none(ALICE) is None:
        bench.tap(ALICE, ALICE, 0)
    bench.tap(ALICE, ALICE, 0)
    mini = rig.client()
    status, body = mini.call(
        "POST", "/v1/session/telegram", {"init_data": signed(ALICE, clock=clock)}
    )
    assert status == 200
    mini.token = body["token"]
    view = mini.call("GET", "/v1/table")[1]
    assert view["story"]["title"] == "The Drowned Light" and view["story"]["turn"] == 1
    assert mini.call("GET", "/v1/home")[1]["open"]["title"] == "The Drowned Light"
    refused = mini.call("POST", "/v1/turns", {"id": "a" * 12, "kind": "start"})
    assert refused[0] == 403 and refused[1]["error"] == "play_in_chat"
    assert mini.call("POST", "/v1/session/telegram", {"init_data": "hash=abc"})[0] == 401


def test_a_groups_table_is_shown_to_those_seated_at_it_and_to_nobody_else(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    rig = Rig(svc, tmp_path, worlds=table_library())
    try:
        bench = rig.bench
        seat_users(bench)
        begin(bench, BOB)  # Alice hosts, Bob takes the second hero, and the story begins
        table = svc.identities.find_table("telegram", GROUP)
        assert table is not None

        def mini(user: int) -> Client:
            clock.advance(20)  # unhurried: this is not about how many sign-ins a minute
            app = rig.client()
            status, body = app.call(
                "POST", "/v1/session/telegram", {"init_data": signed(user, clock=clock)}
            )
            assert status == 200
            app.token = body["token"]
            return app

        alice, bob = mini(ALICE), mini(BOB)
        status, view = alice.call("GET", f"/v1/table?at={table.id}")
        assert status == 200
        assert view["story"]["title"] == "The Drowned Light" and view["story"]["party"] is True
        assert len(view["heroes"]) == 2
        state = bench.state(GROUP)
        hers = state.seat_of(svc.identities.player_for("telegram", ALICE).id)
        assert hers is not None
        assert [h["name"] for h in view["heroes"] if h["mine"]] == [hers.name]
        his = [h["name"] for h in bob.call("GET", f"/v1/table?at={table.id}")[1]["heroes"]
               if h["mine"]]  # fmt: skip
        assert his == ["Tobias Kell"]
        # Her own chat with the game has no story, and the group's is not shown as hers.
        assert alice.call("GET", "/v1/table")[1] == {"story": None}

        # Someone in no seat is told there is no such table, in the same words as for a
        # table that does not exist. So is an app install, and so is a made-up name.
        bench.tg.add_user(CARA, "Cara")
        bench.say(CARA, CARA, "/start")
        cara = mini(CARA)
        outsider = cara.call("GET", f"/v1/table?at={table.id}")
        nowhere = cara.call("GET", "/v1/table?at=tb_0000000000000000")
        assert outsider[0] == 404 and outsider == nowhere
        install = rig.client()
        install.sign_in()
        assert install.call("GET", f"/v1/table?at={table.id}") == outsider
        for bad in ("..%2F..%2Fetc", "tb_", "x" * 80, GROUP):
            assert alice.call("GET", f"/v1/table?at={bad}")[0] == 404
    finally:
        rig.api.stop()


# -- joining the app to a Telegram account -------------------------------------------------------


def test_a_code_from_telegram_joins_the_apps_account_to_it(rig: Rig) -> None:
    bench, svc = rig.bench, rig.svc
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    telegram = svc.identities.find_player("telegram", ALICE)
    assert telegram is not None
    svc.grants.give(telegram.id, "plan:worldbuilder", "gift")
    svc.passport.stamp(telegram.id, world_id=DEMO_ID, title="The Drowned Light", ending_id="saved")

    app = rig.client()
    app.sign_in()
    scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
    app.tap(scene)
    before = rig.front.session(app.token).player_id
    assert before != telegram.id

    assert app.call("POST", "/v1/link", {"code": "ZZZZ-ZZZZ"})[0] == 400
    bench.say(ALICE, ALICE, "/link")
    said = bench.last(ALICE).text
    code = said.split("Your code is ", 1)[1].split(".", 1)[0]
    assert len(code) == 9 and "within ten minutes" in said
    assert app.call("POST", "/v1/link", {"code": code.lower()}) == (200, {"linked": True})
    assert app.call("POST", "/v1/link", {"code": code})[0] == 400  # it works once

    # The same token is now the Telegram account's, with its plan and its passport.
    assert rig.front.session(app.token).player_id == telegram.id
    home = app.call("GET", "/v1/home")[1]
    assert home["player"]["plan"] == "Worldbuilder" and home["player"]["linked"] == [
        "app",
        "telegram",
    ]
    assert "The Drowned Light" in app.turn("command", name="passport")["reply"]["text"]
    # The story begun in the app is still the app's, and its hero is still theirs to play.
    assert home["open"]["turn"] == 1
    assert app.tap(app.turn("text", text="look")["reply"])["reply"]["kind"] == "scene"
    assert rig.state(app).seats[0].player_id == telegram.id and rig.state(app).turn == 2
    # The account that was folded in names nobody now.
    assert svc.identities.identities_of(before) == []
    assert Sessions(svc.db, svc.clock).redeem(code) is None


# -- together with Telegram ----------------------------------------------------------------------


def test_app_installs_and_telegram_chats_play_at_once_without_a_word_crossing(rig: Rig) -> None:
    bench = rig.bench
    chats = [1000 + n for n in range(6)]
    for chat in chats:
        bench.tg.add_user(chat, f"Player {chat}")
        bench.say(chat, chat, "/start")
        bench.tap_label(chat, chat, "The Drowned Light")
        if bench.state_or_none(chat) is None:
            bench.tap(chat, chat, 0)
    apps = [rig.client() for _ in range(6)]
    told: dict[int, list[str]] = {}

    def play(index: int, app: Client) -> None:
        app.sign_in()
        scene = app.tap(app.turn("start")["reply"], "The Drowned Light")["reply"]
        said = [scene["text"]]
        for step in range(4):
            reply = app.turn("text", text=f"call out APP-CANARY-{index} at step {step}")["reply"]
            said.append(json.dumps(reply))
        told[index] = said

    threads = [threading.Thread(target=play, args=(i, app)) for i, app in enumerate(apps)]
    for thread in threads:
        thread.start()
    for step in range(4):
        for chat in chats:
            bench.tg.user_says(chat, chat, f"call out TG-CANARY-{chat} at step {step}")
        bench.pump(jobs=False)
    for thread in threads:
        thread.join(timeout=120)
        assert not thread.is_alive()
    bench.pump()
    assert len(told) == 6
    for index, app in enumerate(apps):
        seen = json.dumps(app.feed(after=0)) + "".join(told[index])
        assert "TG-CANARY" not in seen
        assert not any(f"APP-CANARY-{other}" in seen for other in range(6) if other != index)
        assert rig.state(app).turn == 4
    for chat in chats:
        seen = "\n".join(bench.tg.texts(chat))
        assert "APP-CANARY" not in seen
        assert not any(f"TG-CANARY-{other}" in seen for other in chats if other != chat)
        assert bench.state(chat).turn == 4
