"""The video vendor retires a model a scene runs on. Found on 28 December 2026: the model
the walked scene ran on had been retired the day before, every scene on it was refused,
and the game went on offering one to each player whose story ended."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media import retired
from paracosm.media.config import load_media
from paracosm.media.reactor import Reactor, VendorRefused, VendorUnavailable
from paracosm.media.reactor_standin import DIRECTOR, KEY, Vendor
from paracosm.media.walk import READY, WalkRefused, offered, scene_kinds
from test_media import ALICE
from test_walk_cli import Terminal, terminal
from test_walk_decision import Finale
from test_walk_world import CAN, OYSTER, Travels

SITE = "https://play.example"


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Travels:
    made = Travels(svc, tmp_path)
    made.plan(ALICE, "architect")
    return made


def alarms(svc: Services) -> list[dict[str, Any]]:
    rows = svc.db.query("SELECT props FROM events WHERE name = 'alarm.raised' ORDER BY id")
    return [json.loads(row["props"]) for row in rows]


def test_the_game_ships_with_each_scene_on_a_model_of_its_own() -> None:
    media = load_media()
    assert (media.walk.model, media.act.model) == (OYSTER, DIRECTOR)


def test_a_scene_whose_model_was_retired_is_refused_and_its_kind_is_offered_no_more(
    stage: Travels,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    assert stage.walks.can_make("telegram")
    stage.video.retired.add(OYSTER)
    with pytest.raises(WalkRefused) as away:
        stage.walks.enter(page, can=CAN)
    # The player is told what they were always told, and nothing was taken.
    assert away.value.code == "vendor_away" and away.value.status == 503
    assert stage.walk(READY).tries == 0 and stage.booked() == []
    assert stage.left(ALICE, "walks") == 2
    # It is written down once, and the walked scene is offered to nobody from here on.
    assert retired.gone(stage.svc, OYSTER) and not retired.gone(stage.svc, DIRECTOR)
    assert alarms(stage.svc) == [{"alarm": "vendor_model_gone", "model": OYSTER, "where": "start"}]
    assert not stage.walks.can_make("telegram")
    with pytest.raises(WalkRefused):
        stage.walks.enter(page, can=CAN)
    assert len(alarms(stage.svc)) == 1
    # Scenes as a whole are not closed: the other kind runs on a model of its own.
    assert stage.svc.switches.get("walks") is True and stage.walks.on()


def test_a_story_that_ends_after_that_carries_no_button_to_a_scene_that_cannot_open(
    stage: Travels,
) -> None:
    retired.is_gone(stage.svc, OYSTER, "list")
    stage.finish(ALICE)
    assert stage.step_inside(ALICE) == "no button"


def test_a_last_decision_is_not_staged_once_its_own_model_is_retired(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    path = tmp_path / "decision.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n[scenes]\nat = "decision"\n')
    services = build_services(load_config(path, home=home), clock)
    try:
        finale = Finale(services, tmp_path)
        finale.walks.shows = frozenset(("world", "directed"))
        assert finale.walks.can_stage("telegram")
        retired.is_gone(services, OYSTER)  # the walked scene's model is not this scene's
        assert finale.walks.can_stage("telegram")
        retired.is_gone(services, DIRECTOR)
        assert not finale.walks.can_stage("telegram")
        # And it is what stands in the way, in the maker's words.
        missing = offered(services, {})[1]
        assert any(f"the story's last act runs on ({DIRECTOR})" in line for line in missing)
    finally:
        services.close()


def test_a_refusal_that_is_not_a_retirement_retires_nothing(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.video.token_starts = False  # refused, with 403
    with pytest.raises(WalkRefused):
        stage.walks.enter(page, can=CAN)
    assert retired.state_of(stage.svc, OYSTER) == "" and alarms(stage.svc) == []
    assert stage.walks.can_make("telegram")
    assert not retired.refused_as_gone(VendorRefused("403 forbidden", 403, "forbidden"))
    assert not retired.refused_as_gone(VendorUnavailable("410"))
    assert retired.refused_as_gone(VendorRefused("410 gone", 410, "gone"))


def test_the_vendors_notice_on_a_scene_it_started_is_heard_while_the_model_still_works(
    stage: Travels,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.video.retiring.add(OYSTER)
    assert stage.walks.enter(page, can=CAN)["status"] == "go"
    assert retired.state_of(stage.svc, OYSTER) == "going" and not retired.gone(stage.svc, OYSTER)
    assert alarms(stage.svc) == [{"alarm": "vendor_model_going", "model": OYSTER, "where": "start"}]
    assert stage.walks.can_make("telegram")  # it still works, and is still offered


def test_a_scene_started_with_no_notice_says_nothing(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    assert stage.walks.enter(page, can=CAN)["status"] == "go"
    assert retired.state_of(stage.svc, OYSTER) == "" and stage.reactor.warned == set()


def test_the_vendors_own_list_is_read_a_few_times_a_day(stage: Travels) -> None:
    def asked() -> int:
        return sum(1 for method, path in stage.video.calls if path == "/models")

    stage.walks.refresh()
    assert asked() == 2 and retired.state_of(stage.svc, OYSTER) == ""  # one look for each model
    stage.video.retiring.add(OYSTER)
    stage.walks.refresh()
    assert asked() == 2  # not again so soon
    stage.clock.advance(6 * 3600 + 1)
    stage.walks.refresh()
    assert asked() == 4 and retired.state_of(stage.svc, OYSTER) == "going"
    assert alarms(stage.svc) == [{"alarm": "vendor_model_going", "model": OYSTER, "where": "list"}]
    # Retired: found on the next look, and at once when the maker asks.
    stage.video.retiring.clear()
    stage.video.retired.add(OYSTER)
    stage.walks.refresh(force=True)
    assert retired.gone(stage.svc, OYSTER) and not stage.walks.can_make("telegram")
    assert retired.state_of(stage.svc, DIRECTOR) == ""


def test_a_vendor_that_cannot_be_reached_or_does_not_list_a_model_says_nothing(
    stage: Travels,
) -> None:
    stage.video.retired.add(OYSTER)
    stage.video.down = True
    stage.walks.refresh(force=True)
    assert retired.state_of(stage.svc, OYSTER) == ""
    stage.video.down = False
    del stage.video.prices[OYSTER]  # no longer in its list at all
    stage.walks.refresh(force=True)
    assert retired.state_of(stage.svc, OYSTER) == ""
    retired.look(stage.svc, None, (OYSTER,))  # a game with no key for the vendor
    assert retired.state_of(stage.svc, OYSTER) == ""


def test_the_client_reads_the_list_and_the_notice(clock: FakeClock) -> None:
    vendor = Vendor(clock)
    reactor = Reactor(KEY, http=vendor.http, raw=vendor.raw, clock=clock)
    assert reactor.standing(OYSTER) == "active" and reactor.standing(DIRECTOR) == "active"
    vendor.retiring.add(OYSTER)
    vendor.retired.add(DIRECTOR)
    assert (reactor.standing(OYSTER), reactor.standing(DIRECTOR)) == ("deprecated", "disabled")
    # A name that is only part of another's is not that model.
    assert reactor.standing("reactor/happy-oyster") == ""
    assert reactor.standing("reactor/no-such-model") == ""
    reactor.create_session(OYSTER)
    assert reactor.warned == {OYSTER}
    with pytest.raises(VendorRefused) as gone:
        reactor.create_session(DIRECTOR)
    assert gone.value.status == 410 and reactor.warned == {OYSTER}


def test_the_maker_is_told_once_of_each_and_what_to_do(svc: Services) -> None:
    kinds = scene_kinds(svc)
    assert list(kinds) == [DIRECTOR, OYSTER]
    assert retired.tell(svc, kinds) == []
    retired.is_going(svc, OYSTER, "list")
    retired.is_going(svc, OYSTER, "start")  # the same news twice is one piece of news
    told = retired.tell(svc, kinds)
    assert told == [
        "The video vendor says it will retire the model that the scene a player walks in runs "
        f"on ({OYSTER}). It still works today. The vendor gives the date at "
        "https://docs.reactor.inc/deprecations. The other kind, the story's last act, runs on "
        "a model the vendor still serves: `paracosm walks try act` shows you one, and "
        "`paracosm set scenes.at decision` gives it to stories."
    ]
    assert retired.tell(svc, kinds) == [] and len(alarms(svc)) == 1
    # When it goes, that is news again, and said once.
    retired.is_gone(svc, OYSTER)
    told = retired.tell(svc, scene_kinds(svc))
    assert len(told) == 1 and told[0].startswith(
        "The video vendor has retired the model that the scene a player walks in runs on "
        f"({OYSTER}): a scene of that kind can no longer be started. The game has stopped "
        "offering it, so nobody is sent to a scene that cannot open. The other kind, the "
        "story's last act, runs on a model the vendor still serves: `paracosm walks try act`"
    )
    assert retired.tell(svc, scene_kinds(svc)) == []
    # A retired model stays retired, whatever is heard afterwards.
    retired.is_going(svc, OYSTER)
    assert retired.gone(svc, OYSTER) and retired.tell(svc, scene_kinds(svc)) == []
    # With the last act's model gone too, neither kind is pointed at the other.
    retired.is_gone(svc, DIRECTOR)
    both = retired.tell(svc, scene_kinds(svc))
    assert len(both) == 1 and "story's last act runs on" in both[0]
    assert both[0].endswith("`paracosm update` brings one when there is.")
    assert scene_kinds(svc)[OYSTER][1] == "`paracosm update` brings another when there is one."
    # A model the game runs nothing on is nobody's news.
    retired.is_gone(svc, "reactor/some-other-model")
    assert retired.tell(svc, scene_kinds(svc)) == []


def test_what_is_kept_of_it_that_cannot_be_read_is_taken_for_nothing(svc: Services) -> None:
    svc.db.kv_set(retired.KEY, "not json")
    assert not retired.gone(svc, OYSTER)
    svc.db.kv_set(retired.KEY, "[]")
    assert retired.state_of(svc, OYSTER) == ""
    retired.is_gone(svc, "")  # no model, nothing written
    assert alarms(svc) == []


@pytest.fixture
def desk(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Iterator[Terminal]:  # fmt: skip
    made, services = terminal(tmp_path, home, clock, monkeypatch, capsys, SITE)
    yield made
    services.close()


def test_it_is_said_where_the_maker_looks_and_in_what_stands_in_the_way(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    code, said = desk.run()
    assert code == 0 and "retire" not in said
    retired.is_going(desk.svc, OYSTER, "list")
    whole = " ".join(desk.run()[1].split())
    assert (
        f"says it will retire the model that the scene a player walks in runs on ({OYSTER})"
        in whole
    )
    retired.is_gone(desk.svc, OYSTER)
    whole = " ".join(desk.run()[1].split())
    assert "Scenes: open." in whole
    assert f"has retired the model that the scene a player walks in runs on ({OYSTER})" in whole
    assert "`paracosm set scenes.at decision` gives it to stories." in whole
    # And it is one of the things that stand between a player and a scene.
    who, missing = offered(desk.svc, {})
    assert any(line.startswith("The video vendor has retired the model") for line in missing)
