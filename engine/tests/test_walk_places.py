"""A place the vendor built for a scene is kept there, and a later start opens it again.

Review 14, 28 December 2026. The maker asked for cheaper second tries: a start that came
to nothing was built again from nothing, at about half a minute of the vendor's clock
each time. The vendor keeps a built place, and opens it by a name that only the scene's
own page hears. So the page hands the name on, and the next start of the same scene opens
that place and builds nothing. Run against a stand-in vendor: no place was opened at the
real one.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, load_config
from paracosm.media.config import load_media
from paracosm.media.reactor import Reactor, VendorRefused
from paracosm.media.reactor_standin import DIRECTOR, KEY, Vendor
from paracosm.media.walk import (
    DONE,
    PLACE_KV,
    READY,
    TRY_MOMENT,
    asked_of,
    page_place,
    place_key,
    recent,
)
from test_media import ALICE
from test_walk_act import CAN, MOMENT, Acts
from test_walk_world import Travels

ACT = load_media().act
PLACE = "wld_9f3c2a7e5b1d4c6f8a0b"  # the vendor's name for a built place, as a page hands it on
OTHER = "wld_00aa11bb22cc33dd44ee"
KEPT = " It opened the place the vendor had kept from an earlier try, with no building."
GONE = (
    " The place the vendor had kept from an earlier try could not be opened, and its page"
    " built it again."
)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Acts:
    made = Acts(svc, tmp_path)
    made.walks.shows = frozenset(("keys", "world", "directed"))
    made.plan(ALICE, "architect")
    return made


@pytest.fixture
def story(svc: Services, tmp_path: Path) -> Travels:
    made = Travels(svc, tmp_path)
    made.plan(ALICE, "architect")
    return made


def kept(stage: Any) -> str | None:
    """The name kept for the newest scene's place."""
    found: str | None = stage.svc.db.kv_get(PLACE_KV + stage.walk().place_key)
    return found


def handed(stage: Any) -> list[str]:
    """The pictures handed to the vendor for the newest scene it was asked to start."""
    body = next(b for b in reversed(stage.video.sent) if "extra_configs" in b)
    found: list[str] = json.loads(body["extra_configs"].get("file_ids") or "[]")
    return found


def played(stage: Acts, place: str = PLACE) -> str:
    """One of the maker's tries, played to its end, its page having handed on its place's
    name. Returns the line the maker reads of it."""
    page = another(stage)
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture", place=place)
    stage.walks.act(page, 0)
    stage.walks.leave(page, place=place)
    stage.walk(DONE)
    return recent(stage.svc.db)[0]


def another(stage: Acts) -> str:
    """One more of the maker's tries, made a while after the last: its page's token."""
    stage.clock.advance(60)
    token: str = stage.walks.open(stage.trying())["token"]
    return token


def test_a_first_start_builds_its_place_and_takes_its_name_from_its_page(stage: Acts) -> None:
    page = stage.walks.open(stage.trying())["token"]
    stage.walks.enter(page, CAN)
    assert [told["command"] for told in stage.started()["commands"]] == ["create_world"]
    assert len(handed(stage)) == 1
    walk = stage.walk()
    assert walk.place_key == place_key(ACT.model, asked_of(TRY_MOMENT, ACT), MOMENT)
    assert not walk.place_kept and kept(stage) is None
    # Its page hands on the vendor's name for the place, once there is one.
    stage.walks.beat(page, at="built")
    assert kept(stage) is None
    stage.walks.beat(page, at="built", place=PLACE)
    assert kept(stage) == PLACE
    # Only what a name can look like is taken: anything else is dropped, and the name stands.
    for other in ("", "short", "a name with spaces", "<script>alert(1)</script>", 7, None,
                  [PLACE], {"id": PLACE}, "w" * 513, "wld_naïve-0123456789",
                  "wld_0123\n4567", 1234567890123456):  # fmt: skip
        assert page_place(other) == ""
        stage.walks.beat(page, at="built", place=other)
        assert kept(stage) == PLACE, other
    for name in (PLACE, "A-Za-z0-9_+/=.:~", "w" * 512, "12345678"):
        assert page_place(name) == name
    # A name that is already kept is not written again with every word from the page.
    written: list[str] = []
    write = stage.svc.db.kv_set
    stage.svc.db.kv_set = lambda key, value: (written.append(key), write(key, value))[1]  # type: ignore[method-assign]
    stage.walks.beat(page, at="built", place=PLACE)
    stage.walks.beat(page, at="built", place=PLACE)
    assert written == []
    # A page that built the place again hands on the new name, as it leaves too.
    stage.walks.leave(page, at="started", place=OTHER)
    assert kept(stage) == OTHER


def test_the_makers_next_try_opens_the_kept_place_and_builds_nothing(stage: Acts) -> None:
    first = played(stage)
    assert "kept from an earlier try" not in first
    files = len(stage.video.files)
    page = another(stage)
    stage.walks.enter(page, CAN)
    assert stage.started() == {
        "commands": [{"command": "attach_world", "data": {"encrypted_world_id": PLACE}}]
    }
    # Nothing is built, so no picture is handed over.
    assert handed(stage) == [] and len(stage.video.files) == files
    assert stage.walk().place_kept
    stage.walks.beat(page, live=True, at="picture", place=PLACE)
    stage.walks.leave(page, did="~|||sound=none")
    line = recent(stage.svc.db)[0]
    assert line.endswith(f"{KEPT} No act was tapped. No sound reached its page."), line
    # It played, so its place is still kept: the try after it opens it too.
    assert kept(stage) == PLACE
    assert played(stage).count(KEPT) == 1


def test_a_kept_place_that_was_opened_and_did_not_play_is_built_afresh_next_time(
    stage: Acts,
) -> None:
    played(stage)
    page = another(stage)
    stage.walks.enter(page, CAN)
    assert stage.walk().place_kept
    # Its picture never came: whatever the reason, that place is not opened again.
    stage.walks.leave(page, at="started", why="TRAVEL_FAILED")
    assert kept(stage) is None
    again = another(stage)
    stage.walks.enter(again, CAN)
    assert [told["command"] for told in stage.started()["commands"]] == ["create_world"]
    assert len(handed(stage)) == 1 and not stage.walk().place_kept
    # A start that built its place and did not play keeps the name its page handed on:
    # that place was built, and paid for, and the next start is spared the building.
    stage.walks.leave(again, at="built", place=OTHER)
    assert kept(stage) == OTHER
    last = another(stage)
    stage.walks.enter(last, CAN)
    assert stage.started()["commands"][0]["data"] == {"encrypted_world_id": OTHER}


def test_a_kept_place_that_was_not_there_is_said_to_the_maker(stage: Acts) -> None:
    played(stage)
    page = another(stage)
    stage.walks.enter(page, CAN)
    # The vendor no longer had it: the page found no place, built it itself, and hands
    # on the new one's name.
    stage.walks.beat(page, live=True, at="picture", why="built_by_page", place=OTHER)
    stage.walks.leave(page, at="picture", why="built_by_page", place=OTHER)
    line = recent(stage.svc.db)[0]
    assert GONE in line and KEPT not in line and "had to build the world itself" not in line
    assert kept(stage) == OTHER


def test_a_players_second_start_opens_the_place_the_first_one_built(story: Travels) -> None:
    page = story.walks.open(story.ready())["token"]
    story.walks.enter(page, CAN)
    assert [told["command"] for told in story.started()["commands"]] == ["create_world"]
    # The world was built, and its picture never reached the page.
    story.walks.leave(page, at="started", why="TRANSPORT_ERROR", place=PLACE)
    assert story.walk(READY).tries == 1 and kept(story) == PLACE
    story.walks.enter(page, CAN)
    assert story.started()["commands"] == [
        {"command": "attach_world", "data": {"encrypted_world_id": PLACE}}
    ]
    assert story.walk().place_kept and handed(story) == []
    # That start does not play either: the third builds afresh.
    story.walks.leave(page, at="started", why="TRANSPORT_ERROR")
    assert kept(story) is None
    story.walks.enter(page, CAN)
    assert [told["command"] for told in story.started()["commands"]] == ["create_world"]
    assert not story.walk().place_kept


def test_a_players_scene_that_is_over_keeps_its_place_no_longer(story: Travels) -> None:
    page = story.walks.open(story.ready())["token"]
    story.walks.enter(page, CAN)
    story.walks.beat(page, live=True, at="picture", place=PLACE)
    assert kept(story) == PLACE
    story.walks.leave(page)
    story.walk(DONE)
    # It played, and a scene is stepped into once: there is no later start to open it for.
    assert kept(story) is None


def test_a_place_is_known_by_what_it_was_built_from() -> None:
    asked = asked_of(TRY_MOMENT, ACT)
    key = place_key(ACT.model, asked, MOMENT)
    assert key == place_key(ACT.model, dict(reversed(list(asked.items()))), MOMENT)
    assert len(key) == 32 and all(letter in "0123456789abcdef" for letter in key)
    others = {
        place_key("reactor/another-model", asked, MOMENT),
        place_key(ACT.model, {**asked, "prompt": asked["prompt"] + " It rains."}, MOMENT),
        place_key(ACT.model, asked_of(TRY_MOMENT, replace(ACT, narrative="Calm")), MOMENT),
        place_key(ACT.model, asked, MOMENT + b"\x00"),
    }
    assert key not in others and len(others) == 4


def test_set_not_to_keep_places_every_start_builds_and_nothing_is_written_down(
    stage: Acts,
) -> None:
    played(stage)
    name = PLACE_KV + stage.walk().place_key
    stage.svc.config = replace(stage.svc.config, scenes_keep_places=False)
    page = another(stage)
    stage.walks.enter(page, CAN)
    assert [told["command"] for told in stage.started()["commands"]] == ["create_world"]
    walk = stage.walk()
    assert walk.place_key is None and not walk.place_kept
    stage.walks.beat(page, live=True, at="picture", place=OTHER)
    stage.walks.leave(page, place=OTHER)
    assert stage.svc.db.kv_get(name) == PLACE  # what was kept before is left as it was


def test_keeping_places_is_a_setting_of_its_own(tmp_path: Path, home: Path) -> None:
    from paracosm.admin import settings

    assert "scenes.keep_places" in settings.known()
    path = tmp_path / "plain.toml"
    path.write_text('[access]\nmode = "open"\n')
    assert load_config(path, home=home).scenes_keep_places is True
    path.write_text('[access]\nmode = "open"\n[scenes]\nkeep_places = false\n')
    assert load_config(path, home=home).scenes_keep_places is False
    path.write_text('[access]\nmode = "open"\n[scenes]\nkeep_places = "sometimes"\n')
    with pytest.raises(ConfigError, match="scenes.keep_places"):
        load_config(path, home=home)


def test_the_stand_in_vendor_opens_a_place_by_its_name_and_nothing_else(
    clock: FakeClock,
) -> None:
    vendor = Vendor(clock)
    reactor = Reactor(KEY, http=vendor.http, raw=vendor.raw, clock=clock)
    opening = [{"command": "attach_world", "data": {"encrypted_world_id": PLACE}}]
    assert reactor.create_session(DIRECTOR, commands=opening).id in vendor.sessions
    for data in ({}, {"encrypted_world_id": 7}, {"world_id": PLACE},
                 {"encrypted_world_id": PLACE, "prompt": "A lane."}):  # fmt: skip
        with pytest.raises(VendorRefused):
            reactor.create_session(DIRECTOR, commands=[{"command": "attach_world", "data": data}])
