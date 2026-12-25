"""A scene on a world model (HappyOyster): built once from a picture and a paragraph, then
travelled. What differs from a picture kept moving by its words is here. The rest of a
scene's life is the same, and is in test_walk.py."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media.config import WalkConfig, load_media
from paracosm.media.reactor_standin import KEY_ID, standin_reactor
from paracosm.media.shape import opening_trouble
from paracosm.media.walk import (
    ENTERED,
    FAILED,
    LIVE,
    READY,
    TRY_PLACES,
    WalkRefused,
    Walks,
    pages_folder,
    pages_show,
    recent,
    try_link,
    try_place,
)
from paracosm.media.walk_scene import VIEW, World
from paracosm.paths import WORLDS_DIR
from test_media import ALICE
from test_walk import KEYS, SECRET_IN_THE_PLAN, SITE, WALK_MODEL, Stage, _midday

OYSTER = "reactor/happy-oyster-adventure"
CAN = ["world"]  # what a page of today says it can show
LANE = (WORLDS_DIR / "silent-bell" / "scene.jpg").read_bytes()
PRICE = 0.0278


def jpeg(wide: int, high: int, padding: int = 0) -> bytes:
    """The first bytes of a JPEG that says it is this big, and as many more as asked."""
    frame = b"\xff\xc0\x00\x11\x08" + high.to_bytes(2, "big") + wide.to_bytes(2, "big")
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 9 + frame + b"\x00" * (12 + padding)


class Travels(Stage):
    """The same table, with scenes run as the game ships them: on a world model."""

    config: WalkConfig = load_media().walk

    def __init__(self, svc: Services, tmp_path: Path, **kw: Any) -> None:
        super().__init__(svc, tmp_path, **kw)
        self.studio.fetch = lambda url, **kwargs: (LANE, "image/jpeg")

    def started(self) -> dict[str, Any]:
        """What the vendor was told to start the newest scene with."""
        body = next(b for b in reversed(self.video.sent) if "extra_configs" in b)
        found: dict[str, Any] = json.loads(body["extra_configs"]["starting_input"])
        return found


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


def test_the_game_ships_with_scenes_on_the_world_model() -> None:
    config = load_media().walk
    assert (config.model, config.kind, config.seconds) == (OYSTER, "world", 60)
    assert config.usd_per_second == PRICE
    # Joining, building and the first picture are given two and a half minutes, and the
    # vendor ends a scene by itself a little after that and its minute.
    assert (config.attach_seconds, config.longest) == (150, 230)
    assert config.usual == 105  # what one that plays is held for, about
    assert KEYS.kind == "keys" and KEYS.usual == 105


# -- built: one paragraph and one picture, from the same parts -----------------------------------


def test_a_world_is_written_in_its_makers_form_and_never_from_the_hidden_plan(
    stage: Travels,
) -> None:
    stage.ready()
    asked = next(r for r in stage.asked if r.schema_name == "walk_world")
    assert "A world model will build the place once" in asked.system[0].text
    assert sorted(asked.schema["required"]) == [
        "aim", "around", "deed", "light", "moves", "stands", "to_do", "who",
    ]  # fmt: skip
    assert SECRET_IN_THE_PLAN not in asked.user
    kept = stage.table_meta()["scene"]
    assert kept["kind"] == "world" and kept["view"] == "third_person"
    assert kept["who"].startswith("a lone traveller")
    place = World.from_json(kept)
    words = place.prompt()
    # The story's own style first, then the view, then who is played and where.
    assert words.index(kept["style"]) == 0 and kept["style"].endswith(".")
    assert f"{VIEW}, a lone traveller" in words and len(words) <= 2000
    assert words.index(kept["around"]) < words.index(kept["moves"]) < words.index(kept["light"])
    # And the one thing to do there, told to the model with what it does when it is done.
    assert kept["to_do"] == "Walk down the quay and light the lamp."
    assert words.index(kept["around"]) < words.index(kept["aim"]) < words.index(kept["moves"])
    # The picture is asked for from the same parts, so the two cannot disagree.
    painted = stage.vendor.prompts()[-1]
    assert "over the shoulder: a lone traveller" in painted and kept["around"] in painted
    assert kept["light"] in painted and kept["moves"] not in painted


def test_a_world_is_told_to_build_itself_as_its_scene_is_started(stage: Travels) -> None:
    opened = stage.walks.open(stage.ready())
    assert opened["kind"] == "world" and opened["seconds"] == 60
    assert set(opened["scene"]) == {"prompt", "perspective"}
    # The page is told what there is to do there, and what its button reads.
    assert opened["aim"] == {"line": "Walk down the quay and light the lamp.",
                             "label": "Light the lamp"}  # fmt: skip
    go = stage.walks.enter(opened["token"], CAN)
    assert (go["status"], go["kind"], go["model"]) == ("go", "world", OYSTER)
    told = stage.started()
    assert "state" not in told and [one["command"] for one in told["commands"]] == ["create_world"]
    data = told["commands"][0]["data"]
    assert data["prompt"] == opened["scene"]["prompt"] and data["perspective"] == "third_person"
    # The model is told what the thing does, in its paragraph, and is sent nothing else new.
    assert "the lamp catches and burns gold" in data["prompt"]
    assert set(data) == {"prompt", "perspective", "first_frame_image"}
    # Its picture went up first, and is named to the world by the name the vendor gave it.
    held = stage.video.files[data["first_frame_image"]["upload_id"]]
    assert held["data"] == LANE and held["mime_type"] == "image/jpeg"
    assert SECRET_IN_THE_PLAN not in json.dumps(stage.video.sent)
    # The vendor ends it by itself, whatever the game does, after its longest possible run.
    assert stage.video.sessions[go["session"]]["max_seconds"] == stage.walks.config.longest


def test_a_picture_a_world_cannot_open_on_fails_the_build_and_holds_nothing(
    stage: Travels,
) -> None:
    stage.studio.fetch = lambda url, **kwargs: (jpeg(768, 1360), "image/jpeg")  # a tall one
    stage.finish(ALICE)
    assert stage.step_inside(ALICE).startswith("The scene could not be built this time.")
    stage.walk(FAILED)
    assert ("POST", "/sessions") not in stage.video.calls and stage.booked() == []


def test_a_scene_kept_for_the_other_kind_of_model_is_made_again(stage: Travels) -> None:
    stage.walks.config = KEYS
    stage.ready()
    assert stage.table_meta()["scene"]["kind"] == "keys"
    writes = len([r for r in stage.asked if r.schema_name.startswith("walk")])
    # The game is moved to the world model. The story's kept scene was written for the
    # other: its words and its picture are both made again, in the new one's form.
    stage.walks.config = Travels.config
    with stage.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET status = 'expired'")
    assert stage.step_inside(ALICE).startswith("🌄 Your scene from The Drowned Light is ready")
    assert stage.table_meta()["scene"]["kind"] == "world"
    assert len([r for r in stage.asked if r.schema_name.startswith("walk")]) == writes + 1
    assert stage.asked[-1].schema_name == "walk_world"


# -- played: the page's word, and the engine's clock ---------------------------------------------


def test_a_world_is_paid_for_when_its_page_says_a_picture_arrived_and_not_before(
    stage: Travels,
) -> None:
    stage.give_credit()
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    # Its world is building: the page says how far it has got, and nothing is taken.
    for step in ("join", "ready", "building", "built", "started"):
        stage.clock.advance(8)
        assert stage.walks.beat(page, at=step)["status"] == "live"
        stage.walks.tick()
        assert stage.walk(ENTERED).page_step == step
    assert stage.left(ALICE, "walks") == 2 and stage.booked() == []
    # A picture of real size is on the page.
    stage.clock.advance(2)
    stage.walks.beat(page, live=True, at="picture")
    stage.walks.tick()
    stage.walk(LIVE)
    assert stage.left(ALICE, "walks") == 1  # one of the plan's two, once
    # The vendor keeps no recording of a world, and is not asked for one.
    assert not any(path.startswith("/clips") for _, path in stage.video.calls)


def test_a_scene_says_when_its_page_had_to_build_the_world_itself(stage: Travels) -> None:
    note = "Its page had to build the world itself: the model had not taken the game's own word to."
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    # The model knew of no world when the page joined, and the page built it. A trouble
    # that comes after does not hide that: both are kept, in one short code.
    stage.walks.beat(page, at="building", why="built_by_page")
    stage.pass_time(30, page=page)
    stage.walks.leave(page, at="built", why="built_by_page:403005")
    line = recent(stage.svc.db)[0]
    assert "did not play. The world was built, and its picture was never opened (403005)." in line
    assert line.endswith(note)
    # And so does a scene that played.
    stage.walks.enter(page, CAN)
    stage.pass_time(40, page=page)
    stage.walks.beat(page, live=True, at="picture", why="built_by_page")
    stage.pass_time(70, page=page)
    line = recent(stage.svc.db)[0]
    assert ": played. 2 starts in all, " in line and line.endswith(note)
    # A scene whose page was handed a built world says nothing of the kind.
    with stage.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET page_why = 'TRANSPORT_ERROR'")
    assert "build the world itself" not in recent(stage.svc.db)[0]


def test_a_scene_says_where_its_page_was_opened(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN, "telegram")
    assert stage.walk(ENTERED).page_in == "telegram"
    stage.walks.leave(page, at="join", why="NETWORK_ERROR")
    assert recent(stage.svc.db)[0].endswith("It was opened in the browser inside Telegram.")
    # A page may say one of two words. Anything else it sends is not written down, and a
    # new try says afresh where it is.
    stage.walks.enter(page, CAN, "<b>anywhere</b>")
    assert stage.walk(ENTERED).page_in is None
    stage.walks.leave(page)
    assert "It was opened in" not in recent(stage.svc.db)[0]
    # A scene that played there says so too: that is how its maker learns where scenes
    # play, and where they do not.
    stage.walks.enter(page, CAN, "app")
    stage.pass_time(40, page=page)
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(70, page=page)
    line = recent(stage.svc.db)[0]
    assert ": played. 3 starts in all, " in line
    assert line.endswith("It was opened in a browser inside another app.")


def test_a_page_is_told_when_no_vendor_stands_behind_its_scene(stage: Travels) -> None:
    # A game that holds the vendor's key never says it: this stage's client is made the
    # way a running game's is.
    page = stage.walks.open(stage.ready())["token"]
    assert "standin" not in stage.walks.enter(page, CAN)
    stage.walks.leave(page)
    # A game run for its own tests, or for the app's browser test, is on a stand-in for
    # the vendor. Its page is told so, and draws a picture of its own.
    stood, vendor = standin_reactor(stage.clock)
    stage.walks.reactor, stage.video = stood, vendor
    go = stage.walks.enter(page, CAN)
    assert go["standin"] is True and go["session"] in vendor.sessions


def test_a_world_left_the_moment_its_picture_arrived_was_still_stepped_into(
    stage: Travels,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    stage.clock.advance(40)
    stage.walks.beat(page, at="started")
    stage.walk(ENTERED)
    stage.clock.advance(1)
    assert stage.walks.beat(page, live=True, at="picture")["left"] == 60
    # The watcher has not come round since. The page's word is the scene's beginning: it
    # is playing, and paid for, from that word, once.
    assert stage.walk(LIVE).live_at == stage.clock.now()
    assert stage.left(ALICE, "walks") == 1
    stage.clock.advance(2)
    stage.walks.leave(page)  # the player looks, and leaves at once
    stage.bench.pump()
    walk = stage.walk()
    assert walk.status == "done" and stage.left(ALICE, "walks") == 1
    assert stage.video.open_sessions() == []
    assert ": played. 43 seconds at the vendor" in recent(stage.svc.db)[0]
    assert stage.said() == "You are back. The story is as you left it."
    # The watcher's own look afterwards changes nothing, and takes nothing more.
    stage.walks.tick()
    assert stage.walk().status == "done" and stage.left(ALICE, "walks") == 1


def test_a_world_plays_for_its_minute_from_when_its_picture_arrived(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page, CAN)
    assert go["left"] == 150 + 60  # until it shows a picture, its whole allowance stands
    stage.pass_time(40, page=page)  # joining, building, opening its picture
    left = stage.walks.beat(page, live=True, at="picture")["left"]
    assert left == 60
    stage.pass_time(55, page=page)
    stage.walk(LIVE)
    stage.pass_time(10, page=page)
    walk = stage.walk()
    assert walk.status == "done" and walk.ended_reason == "USER_REQUEST"
    assert stage.video.open_sessions() == []
    # Booked at the seconds the vendor held it, the building among them.
    ((cost, seconds, played),) = stage.booked()
    assert played == 1 and 100 <= seconds <= 106
    assert cost == pytest.approx(seconds * PRICE, abs=1e-4)
    assert stage.said() == "You are back. The story is as you left it."


def test_a_world_that_shows_no_picture_in_time_is_ended_and_costs_its_player_nothing(
    stage: Travels,
) -> None:
    stage.give_credit()
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, at="building")
    stage.pass_time(145, page=page)
    stage.walk(ENTERED)  # a slow build is waited for: two minutes is its maker's own limit
    stage.pass_time(10, page=page)
    walk = stage.walk(READY)  # ended, and it may be opened again
    assert walk.tries == 1 and walk.page_step == "building"
    assert stage.video.open_sessions() == []
    ((cost, seconds, played),) = stage.booked()
    assert played == 0 and 150 <= seconds <= 160
    assert cost == pytest.approx(seconds * PRICE, abs=1e-4)
    assert stage.left(ALICE, "walks") == 2
    assert stage.svc.allowances.unused(stage.player(), "walk") == 1
    assert stage.said().startswith("The scene did not start. Nothing was taken for it")


def test_a_page_that_goes_quiet_while_its_world_builds_gives_its_scene_up(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    stage.pass_time(15, page=page)
    stage.pass_time(25)  # and then nothing from the page
    walk = stage.walk(READY)
    assert stage.video.open_sessions() == [] and walk.tries == 1
    ((_, seconds, played),) = stage.booked()
    assert played == 0 and seconds < 50


# -- the picture, for a page that has to hand it over itself -------------------------------------


def test_the_page_that_holds_a_scene_may_have_its_picture_and_nobody_else(stage: Travels) -> None:
    page = stage.walks.open(stage.ready())["token"]
    assert stage.walks.still(page) == (LANE, "image/jpeg")
    stage.walks.enter(page, CAN)
    assert stage.walks.still(page)[0] == LANE  # while it is held, too
    with pytest.raises(WalkRefused) as nobody:
        stage.walks.still("not-a-page's-token")
    assert nobody.value.status == 401
    stage.walks.leave(page)
    stage.pass_time(5)
    for _ in range(3):  # until it can be opened no more
        if stage.walk().status != READY:
            break
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET tries = 3, status = 'failed'")
    with pytest.raises(WalkRefused) as over:
        stage.walks.still(page)
    assert over.value.status == 410


# -- the maker's own test places ------------------------------------------------------------------


def test_the_test_places_are_ones_a_world_can_open_on_and_their_words_are_in_form() -> None:
    for name, place in TRY_PLACES.values():
        picture = (WORLDS_DIR / "silent-bell" / name).read_bytes()
        assert opening_trouble(picture) == ""
        words = place.prompt()
        assert 400 < len(words) <= 2000 and place.view == "third_person"
        assert words.startswith(place.style) and f" {VIEW}, a" in words
        # Its maker: a thing named is a thing painted, so nothing is said to be absent.
        low = f" {words.lower()} "
        assert not any(f" {word} " in low for word in ("no", "without", "empty", "never"))
    assert TRY_PLACES[""][1].style.startswith("Hand-painted")
    # The maker's own test place has its one thing to do, as a story's scene has.
    for _, place in TRY_PLACES.values():
        assert place.to_do_there() == {
            "line": "Walk up to the bell tower and ring the bell.", "label": "Ring the bell",
        }  # fmt: skip
        assert "when she strikes it, it swings wide and rings" in place.prompt()
    assert TRY_PLACES["photo"][1].style == "Realistic cinematic game visuals."


def test_the_maker_may_open_the_test_place_painted_or_like_a_photograph(stage: Travels) -> None:
    db, clock, config = stage.svc.db, stage.svc.clock, stage.walks.config
    painted = try_link(db, clock, config, SITE).split("#", 1)[1]
    photo = try_link(db, clock, config, SITE, "photo").split("#", 1)[1]
    assert stage.walks.open(painted)["scene"]["prompt"].startswith("Hand-painted storybook")
    opened = stage.walks.open(photo)
    assert opened["scene"]["prompt"].startswith("Realistic cinematic game visuals.")
    stage.walks.enter(opened["token"], CAN)
    frame = stage.started()["commands"][0]["data"]["first_frame_image"]["upload_id"]
    sent = stage.video.files[frame]
    assert sent["data"] == (WORLDS_DIR / "silent-bell" / "scene-photo.jpg").read_bytes()
    # A look that is not one of them is the painted one, and the first model has its own.
    place, art = try_place(db, config, "", WORLDS_DIR)
    assert art.name == "scene.jpg" and place is TRY_PLACES[""][1]
    assert try_place(db, KEYS, "", WORLDS_DIR)[1].name == "opening.jpg"


# -- the day's count: the game's own scenes, and nothing else on the account ----------------------


def _today(stage: Stage) -> Any:
    return datetime.fromtimestamp(stage.clock.now(), tz=UTC).date()


def test_other_use_of_the_vendors_account_is_counted_apart_and_closes_nothing(
    stage: Travels,
) -> None:
    # Seen on the maker's own account: models tried on the vendor's site, and tests run
    # with another key, closed the game's scenes at the next day's check.
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(30, page=page)
    stage.walks.leave(page)
    stage.video.elsewhere(OYSTER, 400)  # played on the vendor's own site: no key at all
    stage.video.elsewhere(OYSTER, 90, key="0f0f0f0f-0000-4000-8000-00000000000b")
    stage.video.elsewhere(WALK_MODEL, 131, key="0f0f0f0f-0000-4000-8000-00000000000b")
    found = stage.walks.audit(_today(stage))
    mine = found["models"][OYSTER]
    assert found["drift"] == [] and stage.svc.switches.get("walks") is True
    assert (mine["sessions"], mine["vendor_sessions"], mine["strays"]) == (1, 1, 0)
    assert mine["seconds"] == mine["vendor_seconds"] and mine["seconds"] >= 30
    assert (mine["other_sessions"], mine["other_seconds"]) == (2, 490)
    other = found["models"][WALK_MODEL]
    assert (other["other_sessions"], other["other_seconds"], other["sessions"]) == (1, 131, 0)
    # The game learned how the vendor names its key from the scene of its own.
    assert stage.svc.db.kv_get("walk.key") == KEY_ID


def test_a_scene_the_games_own_key_started_and_the_game_never_booked_closes_scenes(
    stage: Travels,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page, CAN)
    stage.walks.leave(page)
    stage.pass_time(5)
    _midday(stage, 2)  # a later day, on which the game itself ran nothing
    stage.video.elsewhere(OYSTER, 200, key=KEY_ID, ago=3600)
    assert stage.svc.db.kv_get("walk.key") is None
    found = stage.walks.audit(_today(stage))
    # It reads its key's name off the newest scene in its own books, from days before.
    assert stage.svc.db.kv_get("walk.key") == KEY_ID
    row = found["models"][OYSTER]
    assert found["drift"] == [OYSTER] and (row["strays"], row["vendor_seconds"]) == (1, 200)
    assert stage.svc.switches.get("walks") is False


def test_until_the_game_has_run_anything_nothing_can_be_pinned_to_its_key(stage: Travels) -> None:
    stage.video.elsewhere(OYSTER, 200, key=KEY_ID)
    found = stage.walks.audit(_today(stage))
    assert found["drift"] == [] and found["models"][OYSTER]["other_sessions"] == 1
    assert stage.svc.switches.get("walks") is True


def test_a_world_costs_what_the_day_allows_for(stage: Travels) -> None:
    # A scene is let in only if its longest possible run still fits in the day's ceiling.
    config = stage.walks.config
    worst = config.longest * PRICE
    stage.walks.config = replace(config, daily_usd=worst * 1.2)
    page = stage.walks.open(stage.ready())["token"]
    assert stage.walks.enter(page, CAN)["status"] == "go"
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(70, page=page)
    assert isinstance(stage.walks, Walks) and stage.walk().status == "done"
    again = try_link(stage.svc.db, stage.svc.clock, config, SITE).split("#", 1)[1]
    with pytest.raises(WalkRefused) as resting:
        stage.walks.enter(stage.walks.open(again)["token"], CAN)
    assert resting.value.code == "resting"


# -- a page from before the game was brought up to date -------------------------------------------


def test_a_page_that_cannot_show_a_world_is_turned_away_before_anything_is_started(
    stage: Travels,
) -> None:
    # A browser keeps a page it has loaded before. One from before scenes moved to the
    # world model says nothing of what it can show, and would join a scene it cannot play.
    page = stage.walks.open(stage.ready())["token"]
    for old in ((), None, ["keys"], "world"):
        with pytest.raises(WalkRefused) as turned_away:
            stage.walks.enter(page, old)
        assert (turned_away.value.code, turned_away.value.status) == ("old_page", 409)
    assert ("POST", "/sessions") not in stage.video.calls and stage.booked() == []
    walk = stage.walk(READY)
    assert walk.tries == 0 and stage.walks.misses_today(stage.player()) == 0
    # The same scene opens for a page of today.
    assert stage.walks.enter(page, CAN)["status"] == "go"
    # A picture kept moving by its words is one every page can show.
    stage.walks.leave(page)
    stage.pass_time(5)
    stage.walks.config = KEYS
    first = try_link(stage.svc.db, stage.svc.clock, KEYS, SITE).split("#", 1)[1]
    assert stage.walks.enter(stage.walks.open(first)["token"])["kind"] == "keys"


# -- pages that are behind the engine --------------------------------------------------------------


def test_the_web_build_says_which_kinds_of_scene_its_page_can_show(tmp_path: Path) -> None:
    both = frozenset(("keys", "world"))
    # A build from before there were two kinds says nothing, and shows the first.
    assert pages_show(tmp_path) == {"keys"}
    (tmp_path / "can.json").write_text('{"walk": ["keys", "world"]}')
    assert pages_show(tmp_path) == both
    (tmp_path / "can.json").write_text('{"walk": ["world", "something-new"]}')
    assert pages_show(tmp_path) == {"world"}  # only what the engine knows of
    for junk in ("", "not json", "[]", '{"walk": "world"}', '{"walk": []}', '{"other": 1}'):
        (tmp_path / "can.json").write_text(junk)
        assert pages_show(tmp_path) == {"keys"}
    # A game that serves no pages of its own cannot look: nothing is held back.
    assert pages_show(None) == both | {"directed"}
    assert pages_folder({"pages": ""}) is None and pages_folder({"pages": "  "}) is None
    assert pages_folder({"pages": str(tmp_path)}) == tmp_path
    assert pages_folder({}) is not None  # the build that ships with the game


def test_an_engine_ahead_of_its_pages_offers_and_starts_no_scene(stage: Travels) -> None:
    # The engine is brought up to date and its pages are not: they cannot show a world.
    stage.walks.shows = frozenset(("keys",))
    assert stage.walks.on() is False
    stage.finish(ALICE)
    assert stage.step_inside(ALICE) == "no button"  # nobody is offered what cannot play
    link = try_link(stage.svc.db, stage.svc.clock, stage.walks.config, SITE)
    with pytest.raises(WalkRefused) as closed:
        stage.walks.open(link.split("#", 1)[1])
    assert closed.value.code == "not_open"
    assert ("POST", "/sessions") not in stage.video.calls and stage.booked() == []
    # With pages that can, the same game is open.
    stage.walks.shows = frozenset(("keys", "world"))
    assert stage.walks.on() is True


def test_a_place_being_built_when_the_game_stopped_is_built_once_it_is_back(stage: Travels) -> None:
    """A scene's row is written inside the turn that asks for it, and its job is left for
    when the turn is done. A game that stopped between the two told the turn again, found
    the row, and said the scene was being built: with no job, for an hour, at every tap
    (an independent read, 25 December 2026, of the same fault in a newer kind of scene)."""

    class Stopped(BaseException):
        """The process dies here."""

    stage.finish()
    engine = stage.bench.engine
    checkpoint = engine.checkpoint

    def die(step: str) -> None:
        if step == "played":
            raise Stopped(step)

    engine.checkpoint = die  # type: ignore[method-assign]
    card = stage.ending_card()
    data = next(b["callback_data"] for b in card.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, card.message_id, data)
    stage.bench.poller.poll_once(timeout=0)
    assert stage.svc.queues.join(timeout=20)
    assert stage.walk("building").seq is None  # written down before it stopped
    assert not stage.svc.db.query("SELECT id FROM jobs WHERE kind = 'walk'")
    engine.checkpoint = checkpoint  # type: ignore[method-assign]
    engine.recover()
    stage.bench.pump()
    assert stage.walk("ready").tries == 0
    # Asked for again while it was being built, it would still have been built once.
    (job,) = stage.svc.db.query("SELECT id FROM jobs WHERE kind = 'walk'")
    assert job["id"] == f"walk:{stage.walk().id}"
