"""A directed scene (HappyOyster Directing): a moment that waits, and the acts its player
may tap. What differs from a world that is walked is here. The rest of a scene's life is
the same, and is in test_walk.py and test_walk_world.py.

Nothing here reaches the vendor: none of this has been seen to play."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media.config import (
    ACT_MODEL,
    DIRECTED,
    KEYS,
    WORLD,
    WalkConfig,
    kind_of,
    load_media,
)
from paracosm.media.shape import opening_trouble
from paracosm.media.walk import (
    DONE,
    LIVE,
    TRY_MOMENT,
    TRY_MOMENT_ART,
    WalkRefused,
    asked_of,
    pages_show,
    price_booked,
    price_key,
    recent,
    rehearse,
    starting,
    try_link,
    try_place,
)
from paracosm.media.walk_scene import (
    FRAME_HELD,
    MAX_DEED_LABEL,
    MAX_DEEDS,
    MAX_DOES,
    MAX_PROMPT,
    MIN_DEEDS,
    WAITING,
    Moment,
    place_from_json,
)
from paracosm.paths import WORLDS_DIR
from test_media import ALICE
from test_walk import SITE, Stage
from test_walk_world import OYSTER, Travels, jpeg

CAN = ["world", "directed"]  # what a page of today says it can show
MEDIA = load_media()
ACT = MEDIA.act
MOMENT = (WORLDS_DIR / "silent-bell" / TRY_MOMENT_ART).read_bytes()


class Acts(Travels):
    """The game as it ships: stories on a world that is walked, and the directed scene
    for its maker to try."""

    def trying(self) -> str:
        """The maker's own try of a directed scene: its pass."""
        link = try_link(self.svc.db, self.svc.clock, ACT, SITE)
        return link.split("#", 1)[1]

    def waiting(self) -> tuple[str, dict[str, Any]]:
        """A directed scene whose picture has arrived, waiting for a tap. Returns its
        page's token and what the first beat was told."""
        page = self.walks.open(self.trying())["token"]
        self.walks.enter(page, CAN)
        beat = self.walks.beat(page, live=True, at="picture")
        self.walk(LIVE)
        return page, beat

    def events(self, name: str) -> list[dict[str, Any]]:
        rows = self.svc.db.query("SELECT props FROM events WHERE name = ? ORDER BY id", (name,))
        return [json.loads(row["props"] or "{}") for row in rows]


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
    made.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    made.plan(ALICE, "architect")
    return made


# -- the settings --------------------------------------------------------------------------------


def test_a_directing_model_is_a_kind_of_its_own_with_settings_of_its_own() -> None:
    assert kind_of(ACT_MODEL) == DIRECTED and kind_of(OYSTER) == WORLD
    assert kind_of("reactor/lingbot-world-2") == KEYS
    # Stories keep the scene they have: the directed scene is beside it, on its own model.
    assert MEDIA.walk.model == OYSTER and MEDIA.walk.kind == WORLD
    assert ACT.model == ACT_MODEL == "reactor/happy-oyster-director" and ACT.kind == DIRECTED
    assert ACT.built and MEDIA.walk.built and not WalkConfig(model="reactor/lingbot-world-2").built
    # Its length is its wait and its act together, and nothing else sets it.
    assert (ACT.wait_seconds, ACT.act_seconds, ACT.seconds) == (45, 20, 65)
    assert (ACT.layout, ACT.narrative, ACT.resolution) == ("Stable", "Normal", "720p")
    # It is dearer by the second, and what one costs is said from its own figures: its
    # building, a third of its wait, and its act.
    assert ACT.usd_per_second == 0.035 and MEDIA.walk.usd_per_second == 0.0278
    assert ACT.usual == ACT.build_seconds + 15 + 20 == 80
    assert MEDIA.walk.usual == MEDIA.walk.seconds + MEDIA.walk.build_seconds
    # Whatever is not said for it is as the scene's own settings have it.
    assert (ACT.places, ACT.tries, ACT.daily_usd) == (
        MEDIA.walk.places, MEDIA.walk.tries, MEDIA.walk.daily_usd,
    )  # fmt: skip


def test_a_scene_runs_under_the_settings_of_the_model_it_was_made_for() -> None:
    assert MEDIA.walk_on(None) is MEDIA.walk and MEDIA.walk_on("") is MEDIA.walk
    assert MEDIA.walk_on(OYSTER) is MEDIA.walk and MEDIA.walk_on(ACT_MODEL) is ACT
    # One made for a model the game ran scenes on once keeps that model, under today's rest.
    old = MEDIA.walk_on("reactor/lingbot-world-2")
    assert old.model == "reactor/lingbot-world-2" and old.kind == KEYS
    assert old.places == MEDIA.walk.places


def test_a_directed_scenes_settings_are_kept_inside_what_its_maker_allows(tmp_path: Path) -> None:
    path = tmp_path / "media.toml"
    path.write_text(
        '[walk]\nmodel = "reactor/happy-oyster-adventure"\n[walk.act]\nwait_seconds = 900\n'
        'act_seconds = 1\nlayout = "Sideways"\nnarrative = "Dramatic"\nresolution = "4k"\n'
    )
    act = load_media(path).act
    assert (act.wait_seconds, act.act_seconds, act.seconds) == (120, 8, 128)
    # A word its maker does not know is not sent: the usual one is.
    assert (act.layout, act.narrative, act.resolution) == ("Stable", "Dramatic", "720p")
    assert act.model == ACT_MODEL and act.usd_per_second == 0.035
    # And a game set to run directed scenes throughout has the same length for them.
    path.write_text('[walk]\nmodel = "reactor/happy-oyster-director"\nseconds = 90\n')
    whole = load_media(path).walk
    assert whole.kind == DIRECTED and whole.seconds == whole.wait_seconds + whole.act_seconds


# -- the moment, and its words ---------------------------------------------------------------------


def test_the_test_moment_opens_on_its_own_picture_and_waits_in_its_words() -> None:
    assert opening_trouble(MOMENT) == ""
    place, art = try_place(None, ACT, "", WORLDS_DIR)  # type: ignore[arg-type]
    assert place is TRY_MOMENT and art.name == "moment.jpg"
    words = TRY_MOMENT.prompt()
    assert 400 < len(words) <= MAX_PROMPT
    assert words.startswith(f"{TRY_MOMENT.style} A young woman")
    # What keeps it waiting is said in the model maker's own form, by how the hero is
    # spoken of in every act, and the words close on the camera the scene is asked for.
    assert WAITING.format(subject=TRY_MOMENT.subject) in words
    assert "From 0 to 180 seconds, the woman in the grey coat stays in place, waiting" in words
    assert words.endswith(FRAME_HELD) and "fixed, steady frame" in FRAME_HELD
    # Its maker: a thing named is a thing shown, so nothing is said to be absent.
    low = f" {words.lower()} "
    assert not any(f" {word} " in low for word in ("no", "without", "nobody", "never", "not"))
    # A painter is asked for the same moment, in the frame the scene will hold.
    assert TRY_MOMENT.who in TRY_MOMENT.still and TRY_MOMENT.around in TRY_MOMENT.still
    assert TRY_MOMENT.still.startswith("A wide shot from well back, at eye level: every figure")


def test_each_act_is_a_buttons_words_and_one_sentence_about_the_hero() -> None:
    deeds = TRY_MOMENT.deeds
    assert MIN_DEEDS <= len(deeds) <= MAX_DEEDS
    assert [deed.label for deed in deeds] == ["Ring the bell", "Leave it silent"]
    for deed in deeds:
        assert len(deed.label) <= MAX_DEED_LABEL and len(deed.does) <= MAX_DOES
        # One actor, named as the opening shot named them; one action; one outcome.
        assert deed.does.startswith("The woman in the grey coat ")
        assert deed.does.count(". ") == 0 and deed.does.endswith(".")
        assert deed.key
    # Nothing an act speaks of is missing from the moment it plays in.
    told = TRY_MOMENT.prompt().lower()
    assert all(thing in told for thing in ("rope", "bell", "tower", "square", "meltwater"))
    assert TRY_MOMENT.asks.endswith("?")


def test_a_moment_is_kept_and_read_back_as_it_was() -> None:
    kept = json.loads(json.dumps(TRY_MOMENT.to_json()))
    assert kept["kind"] == "directed"
    again = place_from_json(kept)
    assert isinstance(again, Moment) and again == TRY_MOMENT
    assert again.deeds[0].key == "ring"


# -- starting one ----------------------------------------------------------------------------------


def test_a_directed_scene_is_told_to_build_itself_and_how_it_is_filmed(stage: Acts) -> None:
    opened = stage.walks.open(stage.trying())
    go = stage.walks.enter(opened["token"], CAN)
    assert go["status"] == "go" and go["kind"] == "directed" and go["model"] == ACT_MODEL
    assert go["seconds"] == 65
    session = stage.video.sessions[go["session"]]
    assert session["model"]["name"] == ACT_MODEL
    command = stage.started()["commands"][0]
    assert command["command"] == "create_world"
    data = command["data"]
    assert data["prompt"] == TRY_MOMENT.prompt()
    assert (data["layout"], data["narrative"], data["resolution"]) == ("Stable", "Normal", "720p")
    # It is not told a world's view, which its maker does not take.
    assert "perspective" not in data
    # Its picture is the one drawn for it: the scene's first frame as it stands.
    assert stage.video.files[data["first_frame_image"]["upload_id"]]["data"] == MOMENT
    # The run is in the game's books under its own model, for the day's count.
    run = stage.svc.db.query_one("SELECT model, what FROM vendor_runs")
    assert (run["model"], run["what"]) == (ACT_MODEL, "test")
    assert stage.walk().model == ACT_MODEL


def test_how_it_is_filmed_is_the_settings_to_say_wherever_it_is_started(stage: Acts) -> None:
    media = stage.walks.studio.config
    filmed = replace(media.act, narrative="Dramatic", resolution="480p", layout="Fast")
    stage.walks.studio.config = replace(media, act=filmed)
    opened = stage.walks.open(stage.trying())
    assert opened["scene"]["narrative"] == "Dramatic"
    stage.walks.enter(opened["token"], CAN)
    data = stage.started()["commands"][0]["data"]
    assert (data["layout"], data["narrative"], data["resolution"]) == ("Fast", "Dramatic", "480p")
    # And where the game's own half is run with nobody watching, before a link is made.
    shown = rehearse(stage.svc.db, stage.clock, filmed, stage.reactor, lambda **row: None)
    assert shown.ok, shown.failed
    assert stage.started()["commands"][0]["data"]["narrative"] == "Dramatic"


def test_a_directed_scene_is_never_asked_for_a_recording(svc: Services, tmp_path: Path) -> None:
    # Whatever the game runs its own scenes on: here a model the vendor does record.
    recorded = Stage(svc, tmp_path)
    recorded.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    link = try_link(svc.db, svc.clock, ACT, SITE)
    page = recorded.walks.open(link.split("#", 1)[1])["token"]
    recorded.walks.enter(page, CAN)
    recorded.video.calls.clear()
    recorded.walks.beat(page, live=True)
    recorded.walks.tick()
    recorded.walk(LIVE)
    assert ("GET", "/sessions") in {(how, path[:9]) for how, path in recorded.video.calls}
    assert ("GET", "/clips") not in recorded.video.calls


def test_what_a_scene_is_started_with_follows_its_kind() -> None:
    directed = starting(TRY_MOMENT, "file-1", ACT)["commands"][0]["data"]
    assert sorted(directed) == ["first_frame_image", "layout", "narrative", "prompt", "resolution"]
    world = try_place(None, MEDIA.walk, "", WORLDS_DIR)[0]  # type: ignore[arg-type]
    walked = starting(world, "file-1", MEDIA.walk)["commands"][0]["data"]
    assert sorted(walked) == ["first_frame_image", "perspective", "prompt"]
    assert asked_of(TRY_MOMENT, ACT)["resolution"] == "720p"


def test_stories_keep_the_scene_they_have_beside_the_makers_try(stage: Acts) -> None:
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page, CAN)
    assert go["kind"] == "world" and go["model"] == OYSTER
    assert stage.started()["commands"][0]["data"]["perspective"] == "third_person"
    assert stage.walk().model is None
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("no_acts", 409)


def test_the_page_is_handed_what_the_moment_asks_and_its_acts(stage: Acts) -> None:
    opened = stage.walks.open(stage.trying())
    assert opened["kind"] == "directed" and opened["model"] == ACT_MODEL
    assert opened["title"] == "A test scene" and opened["seconds"] == 65
    assert opened["scene"] == {
        "prompt": TRY_MOMENT.prompt(), "layout": "Stable", "narrative": "Normal",
        "resolution": "720p",
    }  # fmt: skip
    tap = opened["tap"]
    # ``clip``: the maker's test scene is asked to record its act (test_walk_clips.py).
    assert sorted(tap) == ["asks", "clip", "deeds", "story"] and tap["story"] is False
    assert tap["asks"] == "The rope is in your hands. Ring the bell, or leave it silent?"
    assert tap["deeds"] == [{"label": deed.label, "does": deed.does} for deed in TRY_MOMENT.deeds]
    # Which choice an act stands for is the game's own, and no page is told it.
    assert "key" not in json.dumps(opened) and "aim" not in opened


def test_a_page_that_cannot_show_a_directed_scene_is_turned_away_before_anything_starts(
    stage: Acts,
) -> None:
    page = stage.walks.open(stage.trying())["token"]
    for old in (["world"], ["keys", "world"], None):
        with pytest.raises(WalkRefused) as refused:
            stage.walks.enter(page, old)
        assert refused.value.code == "old_page"
    assert not stage.video.sessions and stage.walk().tries == 0
    assert stage.walks.enter(page, CAN)["status"] == "go"


def test_the_web_build_says_whether_its_page_can_show_a_directed_scene(tmp_path: Path) -> None:
    said = tmp_path / "can.json"
    said.write_text('{"walk": ["keys", "world", "directed", "something else"]}')
    assert pages_show(tmp_path) == frozenset(("keys", "world", "directed"))
    said.write_text('{"walk": ["keys", "world"]}')
    assert DIRECTED not in pages_show(tmp_path)
    # Where the game serves no pages itself, nothing is held back.
    assert DIRECTED in pages_show(None)


def test_a_picture_a_directed_scene_cannot_open_on_starts_nothing(
    stage: Acts, tmp_path: Path
) -> None:
    # Its maker takes a first frame only of a certain shape, as a world's does.
    shelf = tmp_path / "worlds" / "silent-bell"
    shelf.mkdir(parents=True)
    (shelf / TRY_MOMENT_ART).write_bytes(jpeg(800, 800))
    stage.walks.worlds_dir = tmp_path / "worlds"
    page = stage.walks.open(stage.trying())["token"]
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page, CAN)
    assert (refused.value.code, refused.value.status) == ("gone", 409)
    assert not stage.video.sessions and not stage.video.files


def test_a_directed_scene_is_watched_under_its_own_settings(stage: Acts) -> None:
    media = stage.walks.studio.config
    stage.walks.studio.config = replace(media, act=replace(media.act, quiet_seconds=40))
    page, _ = stage.waiting()
    # Its page says nothing for half a minute: by the scene's own settings that is not
    # yet a page that has gone, though by the game's settings for a world it would be.
    assert stage.walks.config.quiet_seconds == 20
    stage.pass_time(30)
    assert stage.walk().status == LIVE
    stage.pass_time(12)
    assert stage.walk(DONE).ended_reason


# -- the wait, and the tap -------------------------------------------------------------------------


def test_the_moment_waits_only_so_long_and_then_ends_with_nothing_chosen(stage: Acts) -> None:
    page, beat = stage.waiting()
    assert beat == {"status": "live", "left": 45}
    stage.pass_time(40, page=page)
    assert stage.walk().status == LIVE and stage.walks.beat(page)["left"] == 5
    stage.pass_time(6, page=page)
    walk = stage.walk(DONE)
    assert walk.deed is None and walk.deed_at is None
    assert stage.walks.beat(page) == {"status": "over", "left": 0}
    assert not stage.events("walk.acted")
    line = recent(stage.svc.db)[0]
    assert "your test scene: played." in line and line.endswith(" No act was tapped.")
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("over", 410)


def test_a_tapped_act_stands_and_the_scene_ends_when_it_has_played(stage: Acts) -> None:
    page, _ = stage.waiting()
    stage.pass_time(10, page=page)
    assert stage.walks.act(page, 0) == {"status": "live", "deed": 0, "left": 20}
    walk = stage.walk(LIVE)
    assert walk.deed == 0 and walk.ends_at == stage.clock.now() + 20
    stage.pass_time(5, page=page)
    # Told a second time, or told another: the first stands, and its time is not begun again.
    assert stage.walks.act(page, 1) == {"status": "live", "deed": 0, "left": 15}
    assert stage.walks.act(page, 0) == {"status": "live", "deed": 0, "left": 15}
    assert stage.events("walk.acted") == [{"walk": walk.id, "deed": 0, "waited": 10.0}]
    stage.pass_time(14, page=page)
    assert stage.walk().status == LIVE
    stage.pass_time(2, page=page)
    done = stage.walk(DONE)
    assert done.deed == 0
    line = recent(stage.svc.db)[0]
    assert line.endswith(" Act 1 was tapped, 10 seconds in.")
    assert "world" not in line and "button" not in line  # a world's own words are not said of it
    # Once it is over there is nothing left to tap, whatever was tapped while it played.
    with pytest.raises(WalkRefused) as late:
        stage.walks.act(page, 0)
    assert (late.value.code, late.value.status) == ("over", 410)


def test_a_sentence_the_scene_would_not_take_is_said_with_the_vendors_code(stage: Acts) -> None:
    page, _ = stage.waiting()
    stage.walks.act(page, 1)
    # Its page lists nothing and presses nothing: it counts only what the scene refused.
    stage.walks.beat(page, did="-||INSTRUCT_REQUEST_FAILED=1")
    stage.walks.leave(page, did="-||INSTRUCT_REQUEST_FAILED=1")
    line = recent(stage.svc.db)[0]
    assert line.endswith(
        " Act 2 was tapped, 0 seconds in. The scene would not take the sentence for it "
        "(INSTRUCT_REQUEST_FAILED)."
    )
    assert "listed" not in line


def test_when_the_scene_showed_the_act_and_how_its_sound_stood_are_said(stage: Acts) -> None:
    page, _ = stage.waiting()
    stage.clock.advance(9)
    stage.walks.act(page, 0)
    tapped = " Act 1 was tapped, 9 seconds in."
    # The seconds are the model's own word, counted on the scene's own picture from where
    # it began: set beside when the tap came, they say how long the act took to be shown.
    told = {
        "~|||sound=on,shown=12-16": (
            f"{tapped} The scene showed it from 12 to 16 seconds of its own picture. It had sound."
        ),
        "~|||sound=none,shown=?": (
            f"{tapped} The scene took the sentence, and named no time for showing it."
            " No sound reached its page."
        ),
        "-||INSTRUCT_REQUEST_FAILED=1|sound=came": (
            f"{tapped} The scene would not take the sentence for it (INSTRUCT_REQUEST_FAILED)."
            " A sound track reached its page, and nobody touched the page after that: some"
            " browsers keep a scene silent until its page is touched."
        ),
        "~|||shown=8-12": f"{tapped} The scene showed it from 8 to 12 seconds of its own picture.",
        # The model's own word for how the sentence stands is said as its word, and no more
        # is made of it: its maker lists no such words for this kind of scene.
        "~|||sound=on,shown=12-16,mark=executed": (
            f"{tapped} The scene showed it from 12 to 16 seconds of its own picture. The"
            ' model\'s last word on that sentence was "executed". It had sound.'
        ),
        "~|||shown=?,mark=pending": (
            f"{tapped} The scene took the sentence, and named no time for showing it. The"
            ' model\'s last word on that sentence was "pending".'
        ),
        "~|||sound=off": f"{tapped} It had sound, and its player turned it off.",
        # A page from before this was built says none of it, and the line is as it was.
        "~||": tapped,
    }
    stage.walks.leave(page, did="~|||sound=on,shown=12-16")
    for did, words in told.items():
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET page_did = ?", (did,))
        line = recent(stage.svc.db)[0]
        assert line.endswith(words), (did, line)
        assert "listed" not in line
    # A moment nobody tapped has no act to have been shown: only its sound is said.
    again, _ = stage.waiting()
    stage.walks.leave(again, did="~|||sound=none,shown=3-7")
    assert recent(stage.svc.db)[0].endswith(" No act was tapped. No sound reached its page.")


def test_a_moment_is_held_by_its_words_unless_the_maker_asks_for_the_models_pause(
    stage: Acts,
) -> None:
    # As the game ships, the page is told nothing of holding: the moment's words hold it.
    tap = stage.walks.open(stage.trying())["tap"]
    assert "hold" not in tap
    # Set to the model's own pause, the page is told to ask for it.
    stage.svc.config = replace(stage.svc.config, scenes_hold="pause")
    opened = stage.walks.open(stage.trying())
    assert opened["tap"]["hold"] == "pause"
    assert {key: value for key, value in opened["tap"].items() if key != "hold"} == tap
    # And what became of the pause is said to the maker, in the page's own word for it:
    # after the act that was tapped, and for a moment nobody tapped as well.
    page = opened["token"]
    stage.walks.enter(page, CAN)
    stage.walks.beat(page, live=True, at="picture")
    stage.clock.advance(12)
    stage.walks.act(page, 1)
    stage.walks.leave(page, did="~|||sound=on,shown=4-8,held=pause")
    tapped = " Act 2 was tapped, 12 seconds in."
    shown = " The scene showed it from 4 to 8 seconds of its own picture."
    told = {
        "~|||sound=on,shown=4-8,held=pause": (
            f"{tapped}{shown} The moment was held by the model's own pause. It had sound."
        ),
        "~|||held=no": (
            f"{tapped} The model would not pause: the moment was held by its words alone."
        ),
        "-||TIMEOUT=1|held=stuck": (
            f"{tapped} The scene would not take the sentence for it (TIMEOUT)."
            " The model paused and would not go on, so the act was not shown."
        ),
    }
    for did, words in told.items():
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET page_did = ?", (did,))
        assert recent(stage.svc.db)[0].endswith(words), did
    again, _ = stage.waiting()
    stage.walks.leave(again, did="~|||sound=none,held=pause")
    assert recent(stage.svc.db)[0].endswith(
        " No act was tapped. The moment was held by the model's own pause."
        " No sound reached its page."
    )


def test_an_act_tapped_as_the_wait_runs_out_is_still_left_its_time_to_play(stage: Acts) -> None:
    page, _ = stage.waiting()
    stage.pass_time(44, page=page, every=4)
    assert stage.walks.act(page, 1)["left"] == 20
    stage.pass_time(18, page=page)
    assert stage.walk().status == LIVE  # sixty-two seconds in: past its wait, inside its act
    stage.pass_time(3, page=page)
    assert stage.walk(DONE).deed == 1
    assert recent(stage.svc.db)[0].endswith(" Act 2 was tapped, 44 seconds in.")


def test_an_act_is_taken_only_from_a_scene_that_is_playing_and_only_one_of_its_own(
    stage: Acts,
) -> None:
    page = stage.walks.open(stage.trying())["token"]
    stage.walks.enter(page, CAN)
    for wrong in (2, -1, "0", None, True, 0.0, [0]):
        with pytest.raises(WalkRefused) as refused:
            stage.walks.act(page, wrong)
        assert (refused.value.code, refused.value.status) == ("no_such_act", 400)
    # A tap that is none of its acts says nothing of its picture either.
    assert stage.walk().deed is None and stage.walk().page_live is None
    with pytest.raises(WalkRefused):
        stage.walks.act("not-a-page", 0)
    # A scene that is over takes none: the test scene here, told by its page to end.
    stage.walks.leave(page)
    with pytest.raises(WalkRefused) as late:
        stage.walks.act(page, 0)
    assert (late.value.code, late.value.status) == ("over", 410)


def test_a_tap_that_comes_before_the_pages_word_on_its_picture_is_that_word(stage: Acts) -> None:
    """The buttons are shown once the picture is, and the page says once that it is. That
    one word can be lost, or come after a quick tap: the tap was refused as "over", the
    page left, and a scene its player was looking at was closed as one that never began
    (an independent read, 25 December 2026)."""
    page = stage.walks.open(stage.trying())["token"]
    stage.walks.enter(page, CAN)
    stage.clock.advance(30)
    stage.walks.beat(page, at="built")  # the page is there, and has not yet said "live"
    assert stage.walk().page_live is None
    assert stage.walks.act(page, 1) == {"status": "live", "deed": 1, "left": 20}
    walk = stage.walk(LIVE)
    assert walk.deed == 1 and walk.page_live == walk.deed_at == walk.live_at


def test_a_tap_that_arrives_as_its_scene_is_begun_again_is_written_on_neither(stage: Acts) -> None:
    page, _ = stage.waiting()
    material = stage.walks._material

    def begun_again(walk: Any) -> Any:
        # While the tap is being answered, the scene it was made in gives way to another.
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET session_id = 'another-run' WHERE id = ?", (walk.id,))
        return material(walk)

    stage.walks._material = begun_again  # type: ignore[method-assign]
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("over", 410)
    assert stage.walk().deed is None and not stage.events("walk.acted")


def test_a_scene_begun_again_has_no_act_left_over_from_its_last_try(stage: Acts) -> None:
    page = stage.walks.open(stage.trying())["token"]
    go = stage.walks.enter(page, CAN)
    with stage.svc.db.tx() as conn:  # as if a tap had been written for a try that then failed
        conn.execute("UPDATE walks SET deed = 1, deed_at = 5.0")
    stage.video.close(go["session"], "ERROR", "the machine went away")
    stage.walks.tick()
    assert stage.walks.enter(page, CAN)["status"] == "go"
    walk = stage.walk()
    assert walk.tries == 2 and walk.deed is None and walk.deed_at is None


# -- what it costs ---------------------------------------------------------------------------------


def test_a_directed_scene_is_booked_at_its_own_models_price(stage: Acts) -> None:
    db = stage.svc.db
    # Before the vendor's list has been read, each kind has the settings' own figure.
    assert price_booked(db, ACT) == 0.035 and price_booked(db, MEDIA.walk) == 0.0278
    stage.video.prices[ACT_MODEL] = "0.0400"
    stage.walks.refresh(force=True)
    assert db.kv_get(price_key(ACT_MODEL)).split("|")[0] == "0.04"
    assert db.kv_get(price_key(OYSTER)).split("|")[0] == "0.0278"
    assert price_booked(db, ACT) == 0.04 and stage.walks.price() == 0.0278
    page, _ = stage.waiting()
    stage.walks.act(page, 0)
    stage.pass_time(21, page=page)
    stage.walk(DONE)
    row = db.query_one(
        "SELECT cost_usd, units, model, budget FROM usage_ledger WHERE kind = 'walk'"
    )
    assert row["model"] == ACT_MODEL and row["budget"] == "media_tests"
    assert round(row["cost_usd"], 4) == round(row["units"] * 0.04, 4) > 0
    run = db.query_one("SELECT seconds, cost_usd FROM vendor_runs")
    assert round(run["cost_usd"], 4) == round(run["seconds"] * 0.04, 4)


def test_a_directed_scene_is_let_in_only_if_its_longest_run_fits_the_day(stage: Acts) -> None:
    # Its longest run is priced at its own model's figure, which is the dearer one.
    worst = ACT.longest * 0.035
    assert worst > ACT.longest * 0.0278
    stage.walks.studio.config = _with_day(stage, worst - 0.01)
    page = stage.walks.open(stage.trying())["token"]
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page, CAN)
    assert refused.value.code == "resting" and not stage.video.sessions
    stage.walks.studio.config = _with_day(stage, worst + 0.01)
    assert stage.walks.enter(page, CAN)["status"] == "go"


def _with_day(stage: Acts, usd: float) -> Any:
    media = stage.walks.studio.config
    return replace(media, act=replace(media.act, daily_usd=usd))


# -- until stories have one ------------------------------------------------------------------------


def test_a_game_set_to_run_directed_scenes_offers_no_story_one_yet(stage: Acts) -> None:
    stage.walks.config = ACT
    assert stage.walks.on() and not stage.walks.can_make("telegram")
    stage.finish(ALICE)
    assert stage.step_inside() == "no button"
    # Its maker can still try one.
    page = stage.walks.open(stage.trying())["token"]
    assert stage.walks.enter(page, CAN)["kind"] == "directed"
