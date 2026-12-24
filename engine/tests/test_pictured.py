"""A scene says when a picture of it is being made, and the picture says which scene it is
of: what the app needs to keep a picture's place over its scene from the start. And the
stand-in for the picture vendor, which the app's browser test watches a picture arrive from.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from helpers import make_bench
from paracosm.admin.cli import build_parser
from paracosm.api.front import AppFrontend
from paracosm.api.server import ApiServer
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.core.outcome import Reply
from paracosm.game.demo import DEMO_ID
from paracosm.media.fal import Fal, MediaRefused
from paracosm.media.fal_standin import KEY, WAIT_SECONDS, StandinPictures
from paracosm.media.prompts import ARCH, SEATED
from paracosm.media.studio import Studio
from paracosm.store.tables import TableStore
from test_api import TOKEN, Client, signed
from test_kept import Gallery
from test_media import ALICE
from test_party import BOB, GROUP, press, seat_users, table_library
from test_party import begin as seat_and_begin
from test_party import reply as say_to_the_table

STORY = "The Drowned Light"


def drawing(clock: FakeClock, count: int = 60) -> StandinPictures:
    """A vendor that draws at once and never the same picture twice. A picture is shown
    once by its address, as it is from the real vendor, whose every address is new."""
    made = [f"https://v3b.fal.media/files/standin/{n}.jpg" for n in range(count)]
    return StandinPictures(clock, made, wait_seconds=0)


def drawn(clock: FakeClock) -> Fal:
    return Fal(KEY, http=drawing(clock), clock=clock)


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\npages = ""\n'
        "new_installs_per_address = 0\n"
    )
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("app_devices", True)
    yield services
    services.close()


@pytest.fixture
def gallery(svc: Services, tmp_path: Path, clock: FakeClock) -> Iterator[Gallery]:
    made = Gallery(svc, tmp_path)
    made.studio.fal = drawn(clock)
    yield made
    made.api.stop()


def begin(gallery: Gallery, pictures: str = "") -> dict[str, Any]:
    """Begin the story and return its opening, as the move that began it was answered."""
    opening = gallery.app.tap(gallery.app.turn("start")["reply"], STORY)
    assert opening["reply"]["kind"] == "scene"
    if pictures:
        gallery.app.turn("text", text=f"ooc: {pictures} pictures")
    return opening


def scenes_and_pictures(
    gallery: Gallery,
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]]]:
    turns = gallery.app.feed(after=0)
    scenes = [turn for turn in turns if turn["reply"]["kind"] in ("scene", "ending")]
    photos = [turn for turn in turns if turn["reply"]["kind"] == "media"]
    assert all(turn["reply"]["media"] == "photo" for turn in photos)
    by_scene = {int(turn["reply"]["of"]): turn for turn in photos}
    assert len(by_scene) == len(photos)  # no two are of the one scene
    return scenes, by_scene


# -- what a scene says, and what its picture says --------------------------------------------------


def test_a_scene_that_is_to_have_a_picture_says_so_and_its_picture_says_which_scene_it_is_of(
    gallery: Gallery,
) -> None:
    gallery.plan("resident")
    opening = begin(gallery, "more")
    # The move that began the story is answered with it: the screen knows before it draws.
    assert opening["reply"]["pictured"] is True and opening["reply"]["of"] == 0
    reply = opening["reply"]
    for _ in range(4):
        gallery.settle()  # each picture is made while its scene is still the one on screen
        answer = gallery.app.tap(reply)
        reply = answer["reply"]
        assert reply["kind"] == "scene" and reply["pictured"] is True
    gallery.settle()

    scenes, by_scene = scenes_and_pictures(gallery)
    assert len(scenes) == 5 and sorted(by_scene) == [scene["seq"] for scene in scenes]
    for scene, after in zip(scenes, [*scenes[1:], None], strict=True):
        assert scene["reply"]["pictured"] is True
        photo = by_scene[scene["seq"]]
        # It comes after its own scene and before the next: of the scene on screen.
        assert scene["seq"] < photo["seq"] < (after["seq"] if after else 10**9)
        assert photo["reply"]["pictured"] is False  # a picture is not itself owed one


def test_in_the_app_a_scenes_picture_is_drawn_for_the_arch_it_stands_in(
    gallery: Gallery, clock: FakeClock
) -> None:
    """The app stands a scene's picture in a low arch, and says so to the studio: the
    picture is drawn at the arch's shape and told where its people go. A chat shows a
    picture whole and says nothing. (The owner, of a picture cut to the arch: "we should
    adjust the aspect ratio for a better positioning in the frame.")"""
    assert gallery.studio.frames == {"app": ARCH}
    asked: list[dict[str, Any]] = []
    pictures = drawing(clock)

    def watched(method: str, url: str, **more: Any) -> Any:
        if method == "POST":
            asked.append(more["body"])
        return pictures(method, url, **more)

    gallery.studio.fal = Fal(KEY, http=watched, clock=clock)
    gallery.plan("resident")
    reply = begin(gallery, "more")["reply"]
    gallery.settle()
    gallery.app.tap(reply)
    gallery.settle()
    scenes = [body for body in asked if "image_size" in body]
    assert scenes, asked
    for body in scenes:
        assert body["image_size"] == {"width": 1216, "height": 544}
        assert SEATED[ARCH] in body["prompt"]


def test_a_scene_between_two_pictures_says_nothing_and_gets_none(gallery: Gallery) -> None:
    gallery.plan("resident")
    reply = begin(gallery)["reply"]  # at the usual pace: the opening, then every third scene
    for _ in range(6):
        gallery.settle()
        reply = gallery.app.tap(reply)["reply"]
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    said = [scene["reply"]["pictured"] for scene in scenes]
    assert said[0] is True and True in said[1:] and False in said[1:]
    # The two always agree: a place is kept for exactly the pictures that come.
    assert [scene["seq"] for scene in scenes if scene["reply"]["pictured"]] == sorted(by_scene)


def test_a_visitors_story_opens_under_a_picture_and_no_later_scene_promises_one(
    gallery: Gallery,
) -> None:
    opening = begin(gallery, "more")  # no plan: a title picture, and that is all
    assert opening["reply"]["pictured"] is True
    reply = opening["reply"]
    for _ in range(3):
        gallery.settle()
        reply = gallery.app.tap(reply)["reply"]
        assert reply["pictured"] is False
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    assert list(by_scene) == [scenes[0]["seq"]]


@pytest.mark.parametrize("how", ["asked for none", "paused by the owner", "no key"])
def test_where_no_picture_will_be_made_no_scene_says_one_is_coming(
    gallery: Gallery, how: str
) -> None:
    gallery.plan("resident")
    if how == "paused by the owner":
        gallery.svc.switches.set("media_paused", True)
    if how == "no key":
        gallery.studio.fal = None
    opening = begin(gallery, "more")
    if how == "asked for none":
        # Asked once the story has begun: its opening picture was already on its way.
        assert opening["reply"]["pictured"] is True
        gallery.app.turn("text", text="ooc: no pictures")
    else:
        assert opening["reply"]["pictured"] is False
    reply = opening["reply"]
    for _ in range(3):
        gallery.settle()
        reply = gallery.app.tap(reply)["reply"]
        assert reply["kind"] == "scene" and reply["pictured"] is False
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    assert sorted(by_scene) == [s["seq"] for s in scenes if s["reply"]["pictured"]]
    assert len(by_scene) == (1 if how == "asked for none" else 0)


def test_the_same_picture_for_another_scene_is_shown_again_and_twice_for_one_scene_is_once(
    gallery: Gallery, clock: FakeClock
) -> None:
    """A starter story's own picture has one address however often the story is begun, and
    a job that ran twice shows what it made twice."""
    one = ["https://v3b.fal.media/files/standin/the-only-one.jpg"]
    gallery.studio.fal = Fal(KEY, http=StandinPictures(clock, one, wait_seconds=0), clock=clock)
    gallery.plan("resident")
    reply = begin(gallery, "more")["reply"]
    gallery.settle()
    first = gallery.app.tap(reply)
    gallery.settle()
    told = gallery.app.tap(first["reply"])
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    # Two scenes in the middle of the story, drawn the same picture at the same address:
    # each has its own picture's turn. (The opening's is kept by the game, under an
    # address of its own.)
    assert sorted(by_scene) == [scene["seq"] for scene in scenes] and len(scenes) == 3
    assert by_scene[first["seq"]]["reply"]["url"] == by_scene[told["seq"]]["reply"]["url"] == one[0]

    # Shown a second time for the same scene, as by a job that ran twice: still one item.
    again = gallery.front._show_media(gallery.install, "photo", one[0], "", "", of=told["seq"])
    assert again == one[0]
    gallery.settle()
    assert len([p for p in gallery.pictures() if p["url"] == one[0]]) == 2  # one for each scene


def test_a_picture_made_after_the_story_moved_on_is_never_shown(gallery: Gallery) -> None:
    """What the screen relies on to give a kept place up: once a newer scene is on the
    page, the scene before it will get no picture."""
    gallery.plan("resident")
    reply = begin(gallery, "more")["reply"]
    gallery.settle()
    left = gallery.app.tap(reply)  # this scene's picture is asked for...
    assert left["reply"]["pictured"] is True
    newer = gallery.app.tap(left["reply"])  # ...and the player has moved on before it is made
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    assert left["seq"] not in by_scene and newer["seq"] in by_scene
    row = gallery.svc.db.query_one(
        "SELECT status, detail FROM media WHERE table_id = ? AND seq = ?",
        (gallery.table(), left["seq"]),
    )
    assert row is not None and (row["status"], row["detail"]) == (
        "skipped", "the story had moved on",
    )  # fmt: skip


def test_an_ending_says_its_picture_is_coming_and_the_picture_is_of_the_ending(
    gallery: Gallery,
) -> None:
    gallery.plan("resident")
    gallery.play_to_the_end()
    scenes, by_scene = scenes_and_pictures(gallery)
    ending = scenes[-1]
    assert ending["reply"]["kind"] == "ending" and ending["reply"]["pictured"] is True
    assert by_scene[ending["seq"]]["reply"]["url"].startswith("/v1/kept/")


def test_a_scene_read_aloud_and_not_drawn_promises_no_picture(
    gallery: Gallery, clock: FakeClock
) -> None:
    """A scene may leave other work behind it than a picture. Only a picture is promised."""
    vendor = drawing(clock)
    gallery.studio.fal = Fal(KEY, http=vendor, clock=clock)
    gallery.plan("worldbuilder")
    opening = begin(gallery)
    gallery.settle()
    gallery.app.turn("text", text="ooc: voice on")
    gallery.app.turn("text", text="ooc: no pictures")
    drawn_before = len(vendor.asked)
    told = gallery.app.tap(opening["reply"])
    gallery.settle()
    assert told["reply"]["kind"] == "scene" and told["reply"]["pictured"] is False
    # It was to be read aloud: that was asked for, and no picture was.
    rows = gallery.svc.db.query(
        "SELECT kind FROM media WHERE table_id = ? AND seq = ?", (gallery.table(), told["seq"])
    )
    assert [row["kind"] for row in rows] == ["voice"] and len(vendor.asked) == drawn_before


def test_a_story_someone_describes_opens_with_its_picture_promised(gallery: Gallery) -> None:
    gallery.plan("resident")
    shelf = gallery.app.turn("start")["reply"]
    gallery.app.tap(shelf, "Build your own world")
    asked = gallery.app.turn("text", text="A harbour town where every bell rings under the tide.")
    opening = gallery.app.tap(asked["reply"], "Short")  # someone on a plan is asked how long
    assert opening["reply"]["kind"] == "scene" and opening["reply"]["goal"]
    assert opening["reply"]["pictured"] is True
    gallery.settle()
    scenes, by_scene = scenes_and_pictures(gallery)
    assert [scene["seq"] for scene in scenes] == [opening["seq"]] == list(by_scene)
    # The picture a story opens on is one the game keeps for its player.
    assert by_scene[opening["seq"]]["reply"]["url"].startswith("/v1/kept/")


def test_the_feed_says_the_time_by_the_games_own_clock(gallery: Gallery, clock: FakeClock) -> None:
    """How long ago a scene was told is then the same on every device, whatever its clock:
    a screen stops looking for a picture that is long overdue."""
    begin(gallery)
    clock.advance(75)
    status, body = gallery.app.call("GET", "/v1/feed?after=0")
    assert status == 200 and body["now"] == clock.now()
    assert [round(body["now"] - turn["at"]) for turn in body["turns"]][0] == 75
    stranger = gallery.client()
    stranger.sign_in()
    assert stranger.call("GET", "/v1/feed?after=0")[1]["now"] == clock.now()  # with no table yet


# -- in a chat, where a picture is a message of its own --------------------------------------------


def test_a_chats_scenes_promise_the_app_no_picture(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    """The page that shows a chat's story inside Telegram reads the chat's own turns. A
    picture went to the chat, as a message: it is no turn, and a place kept for it on the
    page would never be filled."""
    bench = make_bench(svc, plans=True)
    worlds = tmp_path / "worlds"
    (worlds / DEMO_ID).mkdir(parents=True)
    studio = Studio(bench.engine, drawn(clock), worlds_dir=worlds).install()
    bench.engine.studio = studio
    sent: list[tuple[str, int]] = []

    def to_the_chat(
        chat: str, kind: str, source: Any, caption: str, story: str = "", of: int = 0
    ) -> str:
        sent.append((kind, of))
        return ""

    studio.shows["telegram"] = to_the_chat
    api = ApiServer(AppFrontend(svc, bench.engine, worlds_dir=worlds)).start()
    try:
        bench.tg.add_user(ALICE, "Alice")
        svc.grants.give(svc.identities.player_for("telegram", ALICE).id, "plan:resident", "gift")
        bench.say(ALICE, ALICE, "/start")
        bench.tap_label(ALICE, ALICE, STORY)
        if bench.state_or_none(ALICE) is None:
            bench.tap(ALICE, ALICE, 0)
        bench.say(ALICE, ALICE, "ooc: more pictures")
        for _ in range(2):
            assert svc.queues.join(timeout=20)
            bench.run_jobs()
            bench.tap(ALICE, ALICE, 0)
        assert svc.queues.join(timeout=20)
        bench.run_jobs()
        assert svc.queues.join(timeout=20)

        # The chat was sent its pictures, and each scene was written down as owed one.
        table = svc.identities.find_table("telegram", str(ALICE))
        assert table is not None
        with TableStore(svc.config.home, table.id, svc.clock) as store:
            stored = [Reply.from_json(turn.reply or {}) for turn in store.turns_after(0, 100)]
        owed = [reply for reply in stored if reply.kind == "scene" and reply.extra.get("pictured")]
        assert len(owed) == 3 and [kind for kind, _ in sent] == ["photo"] * 3

        mini = Client(api.port)
        status, body = mini.call(
            "POST", "/v1/session/telegram", {"init_data": signed(ALICE, clock=clock)}
        )
        assert status == 200
        mini.token = body["token"]
        turns = mini.feed(after=0)
        scenes = [turn["reply"] for turn in turns if turn["reply"]["kind"] == "scene"]
        assert len(scenes) == 3 and not any(scene["pictured"] for scene in scenes)
        assert not any(turn["reply"]["kind"] == "media" for turn in turns)

        # What the chat shows as a card and the app has a tab for is no part of the story
        # there: the passport, asked for in the chat, is left out. Other cards are not.
        bench.say(ALICE, ALICE, "/passport")
        bench.say(ALICE, ALICE, "/help")
        assert bench.tg.bot_messages(ALICE)[-2].text.startswith("Your passport is empty.")
        said = [turn["reply"]["text"] for turn in mini.feed(after=turns[-1]["seq"])]
        assert len(said) == 1 and "Your passport" not in said[0]
        # With something in it, it is a card of endings in the chat, and still no part of
        # the story on the page.
        svc.passport.stamp(svc.identities.player_for("telegram", ALICE).id, world_id=DEMO_ID,
                           title="The Drowned Light", ending_id="e1", ending_title="An ending",
                           endings_total=2, turns=7)  # fmt: skip
        last = mini.feed(after=0)[-1]["seq"]
        bench.say(ALICE, ALICE, "/passport")
        assert bench.last(ALICE).text.startswith("🛂 Your passport")
        assert mini.feed(after=last) == []
    finally:
        api.stop()


def stored_scenes(svc: Services, chat: int) -> list[tuple[int, Reply]]:
    """Each scene a table has been told, as it is written down, by its place in the order."""
    table = svc.identities.find_table("telegram", str(chat))
    assert table is not None
    with TableStore(svc.config.home, table.id, svc.clock) as store:
        told = [(turn.seq, Reply.from_json(turn.reply or {})) for turn in store.turns_after(0, 100)]
    return [(seq, reply) for seq, reply in told if reply.kind == "scene"]


def test_a_table_of_several_says_the_same_of_its_scenes(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    """A table of several is played in a chat today, where nothing reads it. It is written
    down all the same, as at a table of one: whatever shows that table later finds it."""
    bench = make_bench(svc, allow=[GROUP], worlds=table_library(), plans=True)
    worlds = tmp_path / "worlds"
    (worlds / DEMO_ID).mkdir(parents=True)
    studio = Studio(bench.engine, drawn(clock), worlds_dir=worlds).install()
    bench.engine.studio = studio
    sent: list[int] = []

    def to_the_chat(
        chat: str, kind: str, source: Any, caption: str, story: str = "", of: int = 0
    ) -> str:
        sent.append(of)
        return ""

    studio.shows["telegram"] = to_the_chat
    seat_users(bench)
    svc.grants.give(svc.identities.player_for("telegram", ALICE).id, "plan:resident", "gift")
    seat_and_begin(bench, BOB)
    assert svc.queues.join(timeout=20)
    bench.run_jobs()
    ((opened_at, opening),) = stored_scenes(svc, GROUP)
    assert opening.extra.get("pictured") is True and sent == [opened_at]

    say_to_the_table(bench, ALICE, "ooc: more pictures")
    press(bench, ALICE, "Climb to the lamp room")
    press(bench, BOB, "Search the keeper's quarters")
    assert svc.queues.join(timeout=20)
    bench.run_jobs()
    assert svc.queues.join(timeout=20)
    # The round's own scene is the newest thing told: the scene before it, shown again as
    # each player moved, is not a new scene.
    told_at, told = stored_scenes(svc, GROUP)[-1]
    assert told.text != opening.text and told.extra.get("pictured") is True
    # Each picture went to the chat as the picture of its own scene.
    assert sent == [opened_at, told_at]


# -- the stand-in for the picture vendor -----------------------------------------------------------


def test_the_stand_in_hands_over_a_picture_only_after_its_wait(clock: FakeClock) -> None:
    standin = StandinPictures(clock, ["/v1/art/a/opening.jpg", "/v1/art/b/opening.jpg"])
    fal = Fal(KEY, http=standin, clock=clock)
    began = clock.monotonic()
    first = fal.run("vendor/some-model/text-to-image", {"prompt": "a bell", "num_images": 1})
    # The game's own client waited for it, as it waits for the vendor.
    assert clock.monotonic() - began >= standin.wait_seconds
    assert first["images"][0]["url"] == "/v1/art/a/opening.jpg"
    assert first["has_nsfw_concepts"] == [False]
    # Each picture asked for is the next of those it was given, and round again.
    urls = [fal.run("m", {"prompt": "x", "num_images": 1})["images"][0]["url"] for _ in range(3)]
    assert urls == ["/v1/art/b/opening.jpg", "/v1/art/a/opening.jpg", "/v1/art/b/opening.jpg"]
    assert [asked["prompt"] for asked in standin.asked] == ["a bell", "x", "x", "x"]


def test_the_stand_in_makes_pictures_and_refuses_anything_else(clock: FakeClock) -> None:
    standin = StandinPictures(clock, ["/v1/art/a/opening.jpg"], wait_seconds=0)
    fal = Fal(KEY, http=standin, clock=clock)
    with pytest.raises(MediaRefused):
        fal.run("vendor/some-model/image-to-video", {"prompt": "a bell rings", "image_url": "x"})
    with pytest.raises(MediaRefused):
        fal.run("vendor/some-voice", {"text": "The bell is silent."})
    assert standin.asked == []
    with pytest.raises(ValueError):
        StandinPictures(clock, [])


def test_a_picture_not_ready_in_time_is_given_up_and_the_stand_in_forgets_it(
    clock: FakeClock,
) -> None:
    standin = StandinPictures(clock, ["/v1/art/a/opening.jpg"], wait_seconds=600)
    fal = Fal(KEY, http=standin, clock=clock)
    with pytest.raises(Exception, match="not made within"):
        fal.run("m", {"prompt": "a bell", "num_images": 1}, wait_seconds=5)
    assert standin._ready == {}  # cancelled, as the client cancels work it stops waiting for


def test_the_api_can_be_run_with_stand_in_pictures_that_come_after_a_wait() -> None:
    parser = build_parser()
    assert parser.parse_args(["api", "--fake-llm"]).stand_in_pictures is None
    assert parser.parse_args(["api", "--fake-llm", "--stand-in-pictures"]).stand_in_pictures == (
        WAIT_SECONDS
    )
    asked = parser.parse_args(["api", "--fake-llm", "--stand-in-pictures", "3"])
    assert asked.stand_in_pictures == 3.0 and asked.stand_in_video is False
