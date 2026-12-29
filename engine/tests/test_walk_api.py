"""The page of a scene being stepped into, over HTTP: five requests, and nobody's session."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from paracosm.api.front import AppFrontend
from paracosm.api.server import ApiServer
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media.config import load_media
from paracosm.media.walk import DONE, LIVE, PLACE_KV, try_link
from test_api import Client
from test_media import ALICE
from test_walk import SITE, Stage


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Stage:
    made = Stage(svc, tmp_path)
    made.plan(ALICE, "architect")
    return made


@pytest.fixture
def page(stage: Stage) -> Iterator[Client]:
    api = ApiServer(AppFrontend(stage.svc, stage.bench.engine)).start()
    yield Client(api.port)
    api.stop()


def test_a_page_trades_its_pass_begins_says_it_is_there_and_leaves(
    stage: Stage, page: Client
) -> None:
    secret = stage.ready()
    status, opened = page.call("POST", "/v1/walk/open", {"pass": secret})
    assert status == 200 and opened["title"] == "The Drowned Light" and opened["seconds"] == 90
    assert len(opened["scene"]["acts"]) == 2 and "idle" in opened["scene"]
    assert page.headers["Cache-Control"] == "no-store"
    status, again = page.call("POST", "/v1/walk/open", {"pass": secret})
    assert (status, again["error"]) == (403, "pass_used")
    # Without the token the pass was traded for, a page is nobody.
    status, nobody = page.call("POST", "/v1/walk/enter", {})
    assert (status, nobody["error"]) == (401, "signed_out")
    page.token = opened["token"]
    status, go = page.call("POST", "/v1/walk/enter", {})
    assert status == 200 and go["status"] == "go" and go["session"] in stage.video.sessions
    assert go["jwt"] in stage.video.tokens and go["jwt"] != stage.reactor._key
    stage.video.play(go["session"], 5.0)
    status, beat = page.call("POST", "/v1/walk/beat", {"live": True})
    assert status == 200 and beat["status"] == "live" and 85 <= beat["left"] <= 90
    stage.walks.tick()
    stage.walk(LIVE)
    # A page that is closing cannot set a header: its token comes in the body.
    page.token = ""
    stage.clock.advance(10)
    status, left = page.call("POST", "/v1/walk/leave", {"token": opened["token"]})
    assert (status, left) == (200, {"ok": True})
    assert stage.walk(DONE).seconds == 10
    assert stage.video.sessions[go["session"]]["state"] == "CLOSED"
    status, over = page.call("POST", "/v1/walk/beat", {"token": opened["token"]})
    assert (status, over) == (200, {"status": "over", "left": 0})


def test_a_page_says_how_far_it_got_as_it_says_it_is_there_and_as_it_leaves(
    stage: Stage, page: Client
) -> None:
    opened = page.call("POST", "/v1/walk/open", {"pass": stage.ready()})[1]
    page.token = opened["token"]
    page.call("POST", "/v1/walk/enter", {})
    status, beat = page.call("POST", "/v1/walk/beat", {"at": "ready"})
    assert status == 200 and beat["status"] == "live" and stage.walk().page_step == "ready"
    # What is not a step from the list is not an error and is not written down.
    status, _ = page.call("POST", "/v1/walk/beat", {"at": {"$ne": 1}, "why": "<b>x</b>"})
    assert status == 200 and (stage.walk().page_step, stage.walk().page_why) == ("ready", "")
    # What its buttons did goes the same way: in its one form it is kept, and otherwise not.
    status, _ = page.call("POST", "/v1/walk/beat", {"at": "ready", "did": "attack|Attack=2|"})
    assert status == 200 and stage.walk().page_did == "attack|Attack=2|"
    status, _ = page.call("POST", "/v1/walk/beat", {"at": "ready", "did": {"$ne": 1}})
    assert status == 200 and stage.walk().page_did == "attack|Attack=2|"
    status, left = page.call(
        "POST", "/v1/walk/leave", {"at": "armed", "why": "no_image", "did": "attack|Attack=3|"}
    )
    assert (status, left) == (200, {"ok": True})
    walk = stage.walk()
    assert (walk.status, walk.page_step, walk.page_why) == ("ready", "armed", "no_image")
    assert walk.page_did == "attack|Attack=3|"


def test_a_page_says_which_act_was_tapped_and_is_told_how_long_it_has_to_play(
    stage: Stage, page: Client
) -> None:
    stage.walks.shows = frozenset(("keys", "world", "directed"))
    link = try_link(stage.svc.db, stage.svc.clock, load_media().act, SITE)
    status, opened = page.call("POST", "/v1/walk/open", {"pass": link.split("#", 1)[1]})
    assert status == 200 and opened["kind"] == "directed"
    assert [deed["label"] for deed in opened["tap"]["deeds"]] == [
        "Ring the bell",
        "Leave it silent",
    ]
    page.token = opened["token"]
    status, go = page.call("POST", "/v1/walk/enter", {"can": ["world", "directed"]})
    assert status == 200 and go["kind"] == "directed"
    status, beat = page.call("POST", "/v1/walk/beat", {"live": True})
    assert (status, beat) == (200, {"status": "live", "left": 45})
    status, wrong = page.call("POST", "/v1/walk/act", {"deed": 7})
    assert (status, wrong["error"]) == (400, "no_such_act")
    status, wrong = page.call("POST", "/v1/walk/act", {})
    assert (status, wrong["error"]) == (400, "no_such_act")
    status, acted = page.call("POST", "/v1/walk/act", {"deed": 1})
    assert (status, acted) == (200, {"status": "live", "deed": 1, "left": 20})
    assert stage.walk(LIVE).deed == 1
    # Without the page's token nobody may say what was tapped.
    page.token = ""
    status, nobody = page.call("POST", "/v1/walk/act", {"deed": 0})
    assert (status, nobody["error"]) == (401, "signed_out")
    status, same = page.call("POST", "/v1/walk/act", {"deed": 0, "token": opened["token"]})
    assert status == 200 and same["deed"] == 1


def test_a_page_hands_on_the_name_the_vendor_gave_the_place_it_built(
    stage: Stage, page: Client
) -> None:
    stage.walks.shows = frozenset(("keys", "world", "directed"))
    link = try_link(stage.svc.db, stage.svc.clock, load_media().act, SITE)
    _, opened = page.call("POST", "/v1/walk/open", {"pass": link.split("#", 1)[1]})
    page.token = opened["token"]
    page.call("POST", "/v1/walk/enter", {"can": ["world", "directed"]})
    kept = PLACE_KV + stage.walk().place_key
    status, _ = page.call("POST", "/v1/walk/beat", {"at": "built", "place": "wld_0123456789abcdef"})
    assert status == 200 and stage.svc.db.kv_get(kept) == "wld_0123456789abcdef"
    # Anything that is not a name is dropped, over this door as at the game's own.
    status, _ = page.call("POST", "/v1/walk/beat", {"at": "built", "place": {"name": "x" * 20}})
    assert status == 200 and stage.svc.db.kv_get(kept) == "wld_0123456789abcdef"
    leaving = {"at": "started", "place": "wld_fedcba9876543210"}
    status, _ = page.call("POST", "/v1/walk/leave", leaving)
    assert status == 200 and stage.svc.db.kv_get(kept) == "wld_fedcba9876543210"


def test_the_pages_routes_are_those_five_and_nothing_else(stage: Stage, page: Client) -> None:
    for method, path in (("GET", "/v1/walk/open"), ("POST", "/v1/walk"),
                         ("POST", "/v1/walk/open/extra"), ("POST", "/v1/walk/delete")):  # fmt: skip
        status, body = page.call(method, path, {} if method == "POST" else None)
        assert status == 401 and body["error"] == "signed_out", (method, path)
    status, body = page.call("POST", "/v1/walk/open", {"pass": "made-up"})
    assert (status, body["error"]) == (403, "pass_used")
    stage.svc.switches.set("walks", False)
    status, body = page.call("POST", "/v1/walk/open", {"pass": "made-up"})
    assert (status, body["error"]) == (404, "not_open")


def test_a_game_with_no_scenes_has_no_such_address(svc: Services, tmp_path: Path) -> None:
    from helpers import make_bench

    bench = make_bench(svc)
    api = ApiServer(AppFrontend(svc, bench.engine)).start()
    try:
        status, body = Client(api.port).call("POST", "/v1/walk/open", {"pass": "x"})
        assert (status, body["error"]) == (404, "not_found")
    finally:
        api.stop()


def test_the_page_of_a_world_is_handed_its_picture_by_its_own_token_and_nobody_else(
    svc: Services, tmp_path: Path
) -> None:
    from test_walk_world import LANE, Travels

    stage = Travels(svc, tmp_path)
    stage.plan(ALICE, "architect")
    api = ApiServer(AppFrontend(stage.svc, stage.bench.engine)).start()
    try:
        page = Client(api.port)
        status, opened = page.call("POST", "/v1/walk/open", {"pass": stage.ready()})
        assert status == 200 and opened["kind"] == "world"
        assert set(opened["scene"]) == {"prompt", "perspective"}
        status, picture = page.call("POST", "/v1/walk/still", {"token": opened["token"]}, raw=True)
        assert status == 200 and picture == LANE
        assert page.headers["Content-Type"] == "image/jpeg"
        assert page.headers["Cache-Control"] == "private, no-store"
        status, nobody = page.call("POST", "/v1/walk/still", {"token": "x" * 40})
        assert (status, nobody["error"]) == (401, "signed_out")
        status, nobody = page.call("POST", "/v1/walk/still", {})
        assert (status, nobody["error"]) == (401, "signed_out")
        # A page from before the game's last update does not say it can show a world.
        status, old = page.call("POST", "/v1/walk/enter", {"token": opened["token"]})
        assert (status, old["error"]) == (409, "old_page")
        # It says what it can show, and that it was opened in the browser inside a chat app.
        status, go = page.call(
            "POST", "/v1/walk/enter",
            {"token": opened["token"], "can": ["world"], "in": "telegram"},
        )  # fmt: skip
        assert status == 200 and (go["status"], go["kind"]) == ("go", "world")
        assert stage.walk().page_in == "telegram"
    finally:
        api.stop()
