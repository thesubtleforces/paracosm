"""Pictures, clips and voice: always behind the scene, made once, paid once, sent once."""

from __future__ import annotations

import base64
import io
import json
from collections import deque
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.core.jobs import Job
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.models import Met, dump_state, load_state
from paracosm.game.spine import SpinePerson
from paracosm.llm.costs import BudgetExceeded
from paracosm.media import faces, maps, styles
from paracosm.media.config import load_media
from paracosm.media.fal import Fal, MediaRefused, MediaUnavailable
from paracosm.media.prompts import (
    ARCH,
    COVER,
    FULL,
    MAX_CLIP_SCENE,
    MAX_CLIP_THEN,
    MAX_PROMPT,
    MOVES,
    NEVER,
    SEATED,
    at_rest,
    clip_prompt,
    closing_words,
    described,
    drawn_from,
    in_third_person,
    map_prompt,
    picture_prompt,
    portrait_prompt,
    short_look,
    without_names,
)
from paracosm.media.sequence import shot_list_request
from paracosm.media.studio import (
    CLIP_JOB,
    MAX_FACES_IN_FRAME,
    PICTURE_JOB,
    VOICE_JOB,
    Studio,
    _url_of,
)
from paracosm.net import HttpError, HttpUnreachable
from paracosm.paths import PROMPTS_DIR
from paracosm.store import mediastore
from paracosm.store.tables import TableStore
from paracosm.telegram.client import Upload, _form

FIXTURES = Path(__file__).parent / "fixtures" / "fal"
ALICE, BOB, GROUP = 111, 222, -100_777
STARTER_BYTES = b"\xff\xd8\xff\xe0 a starter world's own opening picture"


# Which recorded exchange answers which endpoint.
ENDPOINTS = (
    ("klein/text-to-image", "picture"), ("klein/edit-image", "consistent"),
    ("flux-3/text-to-image", "key_art"), ("image-to-video", "clip"), ("xai/tts", "voice"),
    ("any/endpoint", "picture"),
)  # fmt: skip


class Vendor:
    """fal.ai, answering exactly what it really answered when each fixture was recorded."""

    def __init__(self) -> None:
        self.script: deque[dict[str, Any]] = deque()
        self.sent: list[dict[str, Any]] = []
        self.down: Exception | None = None

    def will(self, *names: str) -> Vendor:
        for name in names:
            self.script.extend(json.loads((FIXTURES / f"{name}.json").read_text()))
        return self

    def __call__(
        self, method: str, url: str, *, body: Any = None, headers: Any = None,
        timeout: float = 20.0,
    ) -> tuple[int, dict[str, str], Any]:  # fmt: skip
        self.sent.append({"method": method, "url": url, "body": body, "headers": dict(headers)})
        if self.down is not None:
            raise self.down
        if not self.script and method == "POST":
            # Nothing was scripted: answer as the vendor really did for this endpoint.
            self.will(next(name for part, name in ENDPOINTS if part in url))
        assert self.script, f"the vendor was asked for something nobody expected: {method} {url}"
        step = self.script.popleft()
        assert step["method"] == method, (step["method"], method, url)
        if step["status"] >= 400:
            answer = step["answer"]
            raise HttpError(
                step["status"], answer if isinstance(answer, str) else json.dumps(answer)
            )
        return step["status"], {}, step["answer"]

    def asked_for(self) -> list[str]:
        """The endpoints work was submitted to, in order."""
        return [s["url"].split("fal.run/", 1)[1] for s in self.sent if s["method"] == "POST"]

    def prompts(self) -> list[str]:
        return [str(s["body"].get("prompt", "")) for s in self.sent if s["method"] == "POST"]


# -- the adapter, against what the vendor really answers -------------------------------------------


def test_a_picture_is_asked_for_waited_for_and_fetched(clock: FakeClock) -> None:
    vendor = Vendor().will("picture")
    fal = Fal("secret-key", http=vendor, clock=clock)

    result = fal.run("blackforestlabs/flux-3/klein/text-to-image", {"prompt": "a bell"},
                     expire_seconds=3600)  # fmt: skip

    assert _url_of(result).startswith("https://v3b.fal.media/files/")
    assert result["has_nsfw_concepts"] == [False]
    first = vendor.sent[0]
    assert first["url"] == "https://queue.fal.run/blackforestlabs/flux-3/klein/text-to-image"
    assert first["headers"]["Authorization"] == "Key secret-key"
    lifecycle = json.loads(first["headers"]["X-Fal-Object-Lifecycle-Preference"])
    assert lifecycle == {"expiration_duration_seconds": 3600}  # the vendor deletes it after
    assert first["headers"]["X-Fal-Store-IO"] == "0"  # and keeps no copy of the request
    assert [s["method"] for s in vendor.sent] == ["POST", "GET", "GET", "GET", "GET", "GET"]
    assert clock.slept and not vendor.script  # it waited between looks, and asked no more


@pytest.mark.parametrize("name", ["consistent", "key_art", "voice", "clip"])
def test_every_kind_of_answer_holds_a_file(name: str, clock: FakeClock) -> None:
    result = Fal("k", http=Vendor().will(name), clock=clock).run("any/endpoint", {})
    assert _url_of(result).startswith("https://v3b.fal.media/files/")


def test_work_the_vendor_accepts_and_then_refuses_is_a_refusal(clock: FakeClock) -> None:
    """The queue takes a request with a wrong setting, says it is COMPLETED, and refuses
    only when the result is fetched."""
    with pytest.raises(MediaRefused) as refused:
        Fal("k", http=Vendor().will("refused"), clock=clock).run("any/endpoint", {})
    assert "422" in str(refused.value) and "prompt_expansion_mode" in str(refused.value)


def test_a_slow_vendor_is_not_waited_for_and_the_work_is_cancelled(clock: FakeClock) -> None:
    calls: list[tuple[str, str]] = []

    def slow(method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        calls.append((method, url))
        ticket = {"status": "IN_QUEUE", "status_url": "https://q/s", "response_url": "https://q/r",
                  "cancel_url": "https://q/c"}  # fmt: skip
        return (200, {}, ticket) if method == "POST" else (202, {}, {"status": "IN_PROGRESS"})

    with pytest.raises(MediaUnavailable) as late:
        Fal("k", http=slow, clock=clock).run("any/endpoint", {}, wait_seconds=10)
    assert "10 seconds" in str(late.value)
    assert calls[-1] == ("PUT", "https://q/c")
    assert sum(clock.slept) >= 10 and len(calls) < 30  # it backed off; it did not hammer


def test_a_vendor_that_is_down_is_unavailable_and_a_bad_key_is_a_refusal(clock: FakeClock) -> None:
    vendor = Vendor()
    fal = Fal("k", http=vendor, clock=clock)
    for down in (HttpError(503, "busy"), HttpUnreachable("queue.fal.run")):
        vendor.down = down
        with pytest.raises(MediaUnavailable):
            fal.run("any/endpoint", {})
    vendor.down = HttpError(401, "bad key")
    with pytest.raises(MediaRefused):
        fal.run("any/endpoint", {})
    with pytest.raises(ValueError):
        Fal("")


def test_the_price_list_names_everything_the_studio_makes() -> None:
    media = load_media()
    for name in ("picture", "consistent", "portrait", "key_art", "cutscene", "narration"):
        piece = media.piece(name)
        assert piece is not None and piece.endpoint and piece.cost(1000) > 0, name
    assert media.piece("picture").cost() == 0.008  # type: ignore[union-attr]
    assert media.piece("narration").cost(2000) == 0.03  # type: ignore[union-attr]
    assert media.piece("cutscene").wait_seconds > media.piece("picture").wait_seconds  # type: ignore[union-attr]


# -- what is asked of the picture model ------------------------------------------------------------


def test_a_prompt_is_style_then_scene_then_looks_then_never_and_holds_no_name() -> None:
    looks = {
        "Ilse Brandt": "a slight young woman in a wool coat too big for her",
        "Constable Renn": "a broad, tidy man in a green uniform coat",
    }
    prompt = picture_prompt(
        "storybook gouache, alpine blues",
        "Ilse Brandt climbs while Constable Renn watches Ilse's hands, and Renn frowns",
        looks,
    )
    assert prompt.startswith("storybook gouache, alpine blues. a slight young woman")
    for name in ("Ilse", "Brandt", "Renn", "Constable"):
        assert name not in prompt
    assert "the slight young woman's hands" in prompt and "the broad, tidy man frowns" in prompt
    assert prompt.index("No text, no lettering") > prompt.index("frowns")
    assert prompt.endswith("Nothing gory, nothing explicit.")
    assert "Nothing gory" not in picture_prompt("ink", "a duel", rating="R")
    # Where the telling would run past what a prompt may hold, it is the telling that is
    # cut short. The rules every picture keeps are its last words, whole: cut from the end,
    # an over-long prompt lost "Nothing gory, nothing explicit" first.
    long = picture_prompt("s" * 900, "x" * 900)
    assert len(long) == MAX_PROMPT == 1600
    assert long.endswith(f" {FULL} {NEVER} Nothing gory, nothing explicit.")
    face = portrait_prompt("s" * 900, "x" * 900)
    assert len(face) <= MAX_PROMPT and face.endswith(f" {FULL} {NEVER}")


def test_every_picture_is_asked_for_painted_to_its_edges() -> None:
    """A hand-made picture is as often drawn with room round it, and the room showed as a
    gap down each side where the picture stood in an arch (the owner's first play-through,
    24 December 2026)."""
    assert FULL.startswith("The picture fills the whole frame, painted right to all four edges")
    for word in ("no border", "no margin", "no frame", "no vignette", "no blank paper"):
        assert word in FULL, word
    scene = picture_prompt("ink", "A dark stair")
    face = portrait_prompt("ink", "a wiry girl with a lantern")
    hers = portrait_prompt("ink", "a wiry girl with a lantern", hero=False)
    chart = map_prompt("ink", [("In the very middle", "a white lighthouse on a black rock")])
    for asked in (scene, face, hers, chart):
        assert f" {FULL}" in asked, asked
    # It comes after what is drawn, and before what must never be in a picture.
    assert scene.index("A dark stair") < scene.index(FULL) < scene.index(NEVER)
    assert face.index("Plain background") < face.index(FULL) < face.index(NEVER)


def test_a_picture_drawn_for_a_frame_is_told_how_to_sit_in_it() -> None:
    """The owner, of a scene cut to the app's low arch: "the post crop will not have the
    same center area of focus, we should adjust the aspect ratio for a better positioning
    in the frame." A picture for a frame is drawn at the frame's shape, and told where its
    subject goes."""
    assert set(SEATED) == {ARCH, COVER}
    plain = picture_prompt("ink", "Two men argue across a table")
    arch = picture_prompt("ink", "Two men argue across a table", frame=ARCH)
    cover = picture_prompt("ink", "A bell tower over a village", frame=COVER)
    assert SEATED[ARCH] not in plain and SEATED[COVER] not in plain
    assert SEATED[ARCH] in arch and SEATED[COVER] in cover
    assert "in the middle of the picture, shown whole" in SEATED[ARCH]
    assert "clear space above their heads" in SEATED[ARCH]
    assert "clear of the edges and of the corners" in SEATED[COVER]
    # A story's own picture shows nobody its words do not: its player may choose any of
    # six heroes, and a stranger drawn into it is none of them.
    assert "Nobody is in it who is not described." in SEATED[COVER]
    # After what is drawn, and before the rules every picture keeps.
    assert arch.index("argue across a table") < arch.index(SEATED[ARCH]) < arch.index(FULL)
    # A frame the game does not know asks for nothing.
    assert picture_prompt("ink", "A dark stair", frame="porthole") == picture_prompt(
        "ink", "A dark stair"
    )
    # The frame itself is never described: told of an arch's "rounded upper corners", the
    # picture came back with its own corners rounded off.
    for sentence in SEATED.values():
        for word in ("arch", "round", "frame", "crop", "trim"):
            assert word not in sentence.lower(), (sentence, word)


def test_someone_in_frame_but_unnamed_is_described_and_a_look_is_shortened() -> None:
    looks = {"Mira": "a wiry girl with a lantern"}
    assert "In frame: a wiry girl with a lantern." in picture_prompt(
        "ink", "A dark stair", looks, present=("Mira",)
    )
    assert short_look("a broad, tidy man in a green uniform coat") == "the broad, tidy man"
    assert short_look("an old sailor, one-eyed, with a parrot") == "the old sailor"
    assert "from the chest up" in portrait_prompt("ink", "a wiry girl with a lantern")
    assert "Mira" not in clip_prompt("Mira lifts the lantern", looks)


def test_a_clip_is_asked_for_as_the_scene_happening() -> None:
    """The owner's first play-through: "anything that's motion doesn't really have any
    action. It's maybe someone's arm moves or something, or the colors shift." A clip was
    asked for "slow, small movements: weather, light, breath", and that is what it gave.
    Six real clips of two stills (24 December 2026): asked for small movements, soldiers at
    a wall stood still for five seconds; told what happens, the ladder went over."""
    looks = {"Mira Voss": "a wiry keeper in an oilskin coat"}
    scene = "Mira Voss stands at the lamp with a lit taper"
    then = "You climb the last step beside Mira. The lamp catches at last! Light sweeps your reef."
    asked = clip_prompt(scene, looks, then)
    # What the still shows, then how the scene ends, then that it is to happen.
    assert asked.startswith(
        "a wiry keeper in an oilskin coat stands at the lamp with a lit taper. "
    )
    # Someone both parts name is described once, and shortly after that.
    assert "The hero climb the last step beside the wiry keeper." in asked
    assert asked.count("a wiry keeper in an oilskin coat") == 1
    assert "Light sweeps the hero's reef." in asked
    assert asked.endswith(MOVES)
    assert asked.index("lit taper") < asked.index("last step") < asked.index(MOVES)
    assert "people move, act and turn" in MOVES and "One continuous shot, no cuts." in MOVES
    assert "camera" in MOVES
    for word in ("Slow", "small movements", "breath"):
        assert word not in asked, word
    # No name reaches the vendor, from the scene or from how it ends.
    assert "Mira" not in asked and "Voss" not in asked
    # With no ending to tell, the still's own scene is what happens.
    bare = clip_prompt(scene, looks)
    assert bare == f"a wiry keeper in an oilskin coat stands at the lamp with a lit taper. {MOVES}"
    assert clip_prompt(scene, looks, "   ") == bare
    # Each part has a length, and the last words are always that it is to move.
    long = clip_prompt("x" * 900, None, "y" * 900)
    assert len(long) <= MAX_CLIP_SCENE + MAX_CLIP_THEN + len(MOVES) + 2 and long.endswith(MOVES)


def test_a_scenes_own_words_are_said_as_someone_watching_would_say_them() -> None:
    """A scene says "you". A clip's maker is shown a picture with several people in it and
    cannot know which of them that is."""
    assert in_third_person("You turn the key, and her hand closes over yours.") == (
        "The hero turn the key, and her hand closes over the hero's."
    )
    assert in_third_person("she hands you your lamp") == "She hands the hero the hero's lamp"
    assert in_third_person("You steady yourself.") == "The hero steady the hero."
    # Words that only hold the letters are left alone.
    assert in_third_person("The young yeoman and the bayou") == "The young yeoman and the bayou"
    assert in_third_person("") == ""


# -- the studio, at a table ------------------------------------------------------------------------


@pytest.fixture
def open_config(tmp_path: Path, home: Path) -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(open_config: Config, clock: FakeClock) -> Iterator[Services]:
    services = build_services(open_config, clock)
    yield services
    services.close()


class Table:
    """A bench with a studio on it, a vendor that replays, and a starter picture on disk."""

    def __init__(self, svc: Services, tmp_path: Path, *, key: bool = True) -> None:
        self.svc = svc
        self.bench: Bench = make_bench(svc, confirmed=[ALICE, BOB], plans=True)
        for user, name in ((ALICE, "Alice"), (BOB, "Bob")):
            self.bench.tg.add_user(user, name)
        self.vendor = Vendor()
        worlds = tmp_path / "worlds"
        (worlds / DEMO_ID).mkdir(parents=True)
        (worlds / DEMO_ID / "opening.jpg").write_bytes(STARTER_BYTES)
        # The faces of the people in the story's plan, as an update leaves them on a
        # machine with a picture key: so that what is counted here is a scene's own
        # pictures. (tests/test_faces.py has the story that draws a face as its person
        # is met.)
        drawn = faces.folder(svc.config.home / "worlds", DEMO_ID)
        drawn.mkdir(parents=True, exist_ok=True)
        for person in demo_spine().people:
            (drawn / faces.face_name(demo_world().style, person.look)).write_bytes(STARTER_BYTES)
        # And the story's map, which an update draws beside them. (tests/test_maps.py has
        # the story whose map is drawn for it alone.)
        charted = maps.folder(svc.config.home / "worlds", DEMO_ID)
        charted.mkdir(parents=True, exist_ok=True)
        (charted / maps.map_name(demo_world().style, demo_spine().places)).write_bytes(
            STARTER_BYTES
        )
        fal = Fal("k", http=self.vendor, clock=svc.clock) if key else None
        self.studio = Studio(self.bench.engine, fal, worlds_dir=worlds).install()
        send = self.bench.frontend.deliverer.media
        self.studio.shows["telegram"] = lambda chat, kind, source, caption, story="", of=0: send(
            chat, kind, source, caption
        )

    def plan(self, user: int, plan: str) -> None:
        player = self.svc.identities.player_for("telegram", user)
        self.svc.grants.give(player.id, f"plan:{plan}", "gift")

    def begin(self, user: int = ALICE) -> None:
        self.bench.say(user, user, "/start")
        self.bench.tap(user, user, 0)
        self.bench.answer_who(user, user)  # asked, from a second story on

    def media(self, chat: int = ALICE) -> list[str]:
        """What was sent to a chat as media, oldest first: "photo:<source>", ..."""
        return [m.media for m in self.bench.tg.bot_messages(chat) if m.media]

    def left(self, user: int, what: str) -> int:
        player = self.svc.identities.player_for("telegram", user)
        return self.svc.entitlements.standing(player).left(what)

    def spent(self, kind: str = "image") -> float:
        value = self.svc.db.scalar(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE kind = ?", (kind,)
        )
        return round(float(value or 0.0), 4)

    def rows(self) -> list[tuple[str, str]]:
        found = self.svc.db.query("SELECT kind, status FROM media ORDER BY created_at, id")
        return [(str(r["kind"]), str(r["status"])) for r in found]


@pytest.fixture
def table(svc: Services, tmp_path: Path) -> Table:
    return Table(svc, tmp_path)


def test_a_starter_world_opens_with_its_own_picture_for_anyone_and_it_costs_nothing(
    table: Table,
) -> None:
    table.begin(ALICE)  # a Visitor: no plan at all
    messages = table.bench.tg.bot_messages(ALICE)
    scene = next(i for i, m in enumerate(messages) if "<blockquote>" in m.text)
    picture = next(i for i, m in enumerate(messages) if m.media)
    assert picture > scene, "the picture came before the scene it belongs to"
    assert table.media(ALICE) == ["photo:upload:opening.jpg"]
    assert table.spent() == 0.0 and not table.vendor.sent

    table.begin(BOB)  # the second time Telegram is handed its own name for the file
    (again,) = table.media(BOB)
    assert again.startswith("photo:file-")
    assert table.rows() == [("starter", "sent"), ("starter", "sent")]


def test_a_starter_picture_telegram_no_longer_knows_is_handed_over_again(table: Table) -> None:
    table.begin(ALICE)
    table.bench.tg.files.clear()  # as after moving to a new bot
    table.begin(BOB)
    assert table.media(BOB) == ["photo:upload:opening.jpg"]


def test_without_a_key_the_game_is_words_and_its_starter_pictures(
    svc: Services, tmp_path: Path
) -> None:
    table = Table(svc, tmp_path, key=False)
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    for _ in range(4):
        table.bench.tap(ALICE, ALICE, 0)
    assert table.media(ALICE) == ["photo:upload:opening.jpg"]
    assert table.rows() == [("starter", "sent")]


def test_a_visitor_gets_no_turn_art_and_a_plan_gets_it_at_a_steady_pace(table: Table) -> None:
    table.begin(ALICE)
    for _ in range(4):
        table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 1 and not table.vendor.sent  # the opening, and no more

    table.plan(BOB, "resident")
    before = table.left(BOB, "pictures")
    table.vendor.will(*["picture"] * 8)
    table.begin(BOB)
    scenes = 0
    while not table.bench.state(BOB).ended:
        table.bench.tap(BOB, BOB, 0)
        scenes += 1
    sent = table.media(BOB)
    made = len(table.vendor.asked_for())
    assert sent[0].startswith("photo:file-")  # the opening, by Telegram's own name for it now
    assert all(s.startswith("photo:https://v3b.fal.media/") for s in sent[1:])
    assert len(sent) == 1 + made and 1 <= made < scenes  # some scenes, not every scene
    assert set(table.vendor.asked_for()) == {"blackforestlabs/flux-3/klein/text-to-image"}
    assert table.left(BOB, "pictures") == before - made  # counted once each
    assert table.spent() == round(0.008 * made, 4)
    for prompt in table.vendor.prompts():
        assert "No text, no lettering" in prompt and "Bob" not in prompt


@pytest.mark.parametrize(
    ("level", "beat", "since", "due"),
    [
        ("normal", "scene", 1, False), ("normal", "scene", 2, False), ("normal", "scene", 3, True),
        ("normal", "chapter", 1, True), ("normal", "ending", 1, True),
        ("more", "scene", 1, True),
        ("fewer", "scene", 9, False), ("fewer", "chapter", 1, True), ("fewer", "ending", 1, True),
        ("off", "ending", 9, False),
    ],
)  # fmt: skip
def test_the_pace_of_pictures(table: Table, level: str, beat: str, since: int, due: bool) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    state.settings.pictures = level
    state.turn = 10
    state.notes["art_last"] = 10 - since
    player = table.svc.identities.player_for("telegram", ALICE)
    action = table.bench.engine.system_action  # only the table and the player are read
    table_ref = table.svc.identities.find_table("telegram", ALICE)
    assert table_ref is not None

    class Asked:
        table_id, player_id = table_ref.id, player.id

    items = table.studio.after_scene(Asked(), state, "cp", 7, beat, "A lantern on a stair.")  # type: ignore[arg-type]
    assert bool(items) is due, (level, beat, since)
    assert action is not None


def test_the_player_sets_the_pace_and_can_turn_pictures_off(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("picture", "picture", "picture")
    for _ in range(3):
        table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 4  # the opening, then every scene

    table.bench.say(ALICE, ALICE, "ooc: no pictures")
    while not table.bench.state(ALICE).ended:
        table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 4 and not table.vendor.script

    # What they asked for holds for their next story too: no opening picture either.
    table.bench.say(ALICE, ALICE, "/new")
    table.begin(ALICE)
    assert table.bench.state(ALICE).settings.pictures == "off"
    assert len(table.media(ALICE)) == 4


def scene_bodies(table: Table) -> list[dict[str, Any]]:
    """What the vendor was sent for each picture asked of it, oldest first."""
    return [s["body"] for s in table.vendor.sent if s["method"] == "POST"]


def test_a_scenes_picture_is_drawn_at_the_shape_of_the_frame_it_will_stand_in(
    table: Table,
) -> None:
    """A chat shows a picture whole, and it is drawn four by three. Where a platform
    stands a scene's picture in a frame of its own (the app's low arch), the picture is
    drawn at that frame's shape and told how to sit in it: drawn four by three and cut to
    the arch, it lost its top and bottom fifths, and the heads of the people in it."""
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("picture", "picture")
    table.bench.tap(ALICE, ALICE, 0)
    (chat,) = scene_bodies(table)
    assert chat["image_size"] == {"width": 896, "height": 672}
    assert SEATED[ARCH] not in chat["prompt"] and FULL in chat["prompt"]

    # The same table, on a platform that says its scenes stand in the arch.
    assert table.studio.frames == {}
    table.studio.frames["telegram"] = ARCH
    table.bench.tap(ALICE, ALICE, 0)
    framed = scene_bodies(table)[-1]
    assert framed["image_size"] == {"width": 1216, "height": 544}
    assert SEATED[ARCH] in framed["prompt"] and FULL in framed["prompt"]
    # The arch is 100 wide to 45 high, and so, near enough, is the picture.
    assert abs(1216 / 544 - 100 / 45) < 0.02


def test_a_scene_drawn_from_a_portrait_is_drawn_for_its_frame_too(table: Table) -> None:
    table.plan(ALICE, "worldbuilder")
    table.studio.frames["telegram"] = ARCH
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("picture", "consistent")  # a portrait, then the scene drawn from it
    table.bench.tap(ALICE, ALICE, 0)
    portrait, scene = scene_bodies(table)
    assert portrait["image_size"] == {"width": 768, "height": 768}  # a face has its own shape
    assert SEATED[ARCH] not in portrait["prompt"]
    assert scene["image_size"] == {"width": 1216, "height": 544} and len(scene["image_urls"]) == 1
    assert SEATED[ARCH] in scene["prompt"]


def test_a_frame_the_price_list_has_no_size_for_is_drawn_at_the_usual_one(table: Table) -> None:
    piece = table.studio.config.piece("picture")
    assert piece is not None
    usual = table.studio._image_payload(piece, "a bell")["image_size"]
    assert usual == {"width": 896, "height": 672}
    assert table.studio._image_payload(piece, "a bell", frame="porthole")["image_size"] == usual
    assert table.studio._image_payload(piece, "a bell", frame=ARCH)["image_size"] == {
        "width": 1216, "height": 544,
    }  # fmt: skip
    # A story's own picture is asked for by its shape, which is that of the frames it
    # stands in: the shelf's, and the wide arch a story opens and ends under.
    cover = table.studio.config.piece("key_art")
    assert cover is not None
    asked = table.studio._image_payload(cover, "a bell", frame=COVER)
    assert asked["aspect_ratio"] == "16:9" and "image_size" not in asked


def test_a_picture_for_a_scene_the_story_has_left_is_neither_made_nor_sent(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.tg.tap_button(ALICE, ALICE, 0)
    table.bench.pump(jobs=False)  # the scene is out; its picture is still to be made
    table.bench.tg.tap_button(ALICE, ALICE, 0)
    table.bench.pump(jobs=False)  # and the player has already moved on
    table.vendor.will("picture")
    table.bench.run_jobs()
    assert ("picture", "skipped") in table.rows()
    assert len(table.vendor.asked_for()) == 1  # only the newest scene's picture was made
    assert table.spent() == 0.008


def test_a_job_that_runs_twice_pays_once_counts_once_and_sends_once(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("picture")
    table.bench.tap(ALICE, ALICE, 0)
    before = (len(table.media(ALICE)), table.spent(), table.left(ALICE, "pictures"))
    row = table.svc.db.query_one("SELECT * FROM jobs WHERE kind = ? ORDER BY created_at DESC",
                                 (PICTURE_JOB,))  # fmt: skip
    assert row is not None
    job = Job(id=row["id"], kind=PICTURE_JOB, table_id=row["table_id"],
              payload=json.loads(row["payload"]), priority=3, attempts=1)  # fmt: skip
    table.studio.picture_job(job)
    table.studio.picture_job(job)
    assert (len(table.media(ALICE)), table.spent(), table.left(ALICE, "pictures")) == before


def test_a_picture_made_but_not_yet_sent_is_sent_without_being_made_again(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.tg.tap_button(ALICE, ALICE, 0)
    table.bench.pump(jobs=False)
    table.bench.tg.fail_next("sendPhoto", "server")  # Telegram refuses the first send
    table.vendor.will("picture")
    table.bench.run_jobs()
    assert ("picture", "failed") in table.rows() and table.spent() == 0.008
    assert len(table.vendor.asked_for()) == 1 and not table.vendor.script


def test_a_vendor_that_is_down_costs_the_scene_nothing(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.down = HttpError(503, "busy")
    before = table.left(ALICE, "pictures")
    table.bench.tap(ALICE, ALICE, 0)
    scene = table.bench.scenes(ALICE)[-1]
    assert scene.buttons(), "the scene itself must be whole"
    assert len(table.media(ALICE)) == 1 and table.spent() == 0.0
    assert table.left(ALICE, "pictures") == before  # nothing was counted against the plan
    assert table.svc.events.count("media.failed") == 1
    assert ("picture", "failed") in table.rows()


def test_a_picture_the_vendors_checker_flags_is_paid_for_and_never_shown(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    flagged = json.loads((FIXTURES / "picture.json").read_text())
    flagged[-1]["answer"]["has_nsfw_concepts"] = [True]
    table.vendor.script.extend(flagged)
    table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 1 and table.spent() == 0.008
    assert ("picture", "failed") in table.rows()


def test_media_can_be_paused_and_has_a_ceiling_for_the_day(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.svc.switches.set("media_paused", True)
    table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 1 and not table.vendor.sent

    table.svc.switches.set("media_paused", False)
    table.svc.ledger.record(budget="pilot", kind="image", cost_usd=table.studio.config.daily_usd)
    table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 1 and not table.vendor.sent  # asked for, not made
    row = table.svc.db.query_one("SELECT detail FROM media WHERE status = 'failed'")
    assert row is not None and BudgetExceeded.__name__ in row["detail"]


def test_a_plan_with_consistent_characters_draws_scenes_from_the_heros_portrait(
    table: Table,
) -> None:
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("picture", "consistent", "consistent")  # a portrait, then two scenes
    table.bench.tap(ALICE, ALICE, 0)
    table.bench.tap(ALICE, ALICE, 0)
    asked = table.vendor.asked_for()
    assert asked == [
        "blackforestlabs/flux-3/klein/text-to-image",  # the portrait, once
        "blackforestlabs/flux-3/klein/edit-image",
        "blackforestlabs/flux-3/klein/edit-image",
    ]
    assert "from the chest up" in table.vendor.prompts()[0]
    scenes = [s["body"] for s in table.vendor.sent if s["method"] == "POST"][1:]
    assert all(len(body["image_urls"]) == 1 for body in scenes)
    assert len(table.media(ALICE)) == 3  # the portrait itself is never sent
    assert table.spent() == round(0.008 + 0.009 * 2, 4)


HERO_FACE = b"\xff\xd8\xff\xe0 the face a player chose their hero by"


def test_a_ready_heros_scenes_are_drawn_from_the_face_the_player_was_shown(
    table: Table, tmp_path: Path
) -> None:
    """The owner's first play-through: "check all the generated images for this run
    because the characters don't match". A story's ready hero has a face, shown where the
    player chooses who to play. Their scenes were drawn from a portrait made for the story
    from the same words, and never shown: in every picture the hero was somebody else
    than the face beside their name."""
    (tmp_path / "worlds" / DEMO_ID / faces.hero_file(0)).write_bytes(HERO_FACE)
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.vendor.will("consistent", "consistent")
    table.bench.tap(ALICE, ALICE, 0)
    table.bench.tap(ALICE, ALICE, 0)
    # No portrait is drawn for the story: its hero has a face already.
    assert table.vendor.asked_for() == ["blackforestlabs/flux-3/klein/edit-image"] * 2
    shown = "data:image/jpeg;base64," + base64.b64encode(HERO_FACE).decode("ascii")
    for body in scene_bodies(table):
        assert body["image_urls"] == [shown]
    assert table.spent() == round(0.009 * 2, 4)
    assert faces.hero_file(0) == "hero-1.jpg" and faces.hero_file(5) == "hero-6.jpg"


def test_only_a_storys_own_ready_hero_is_drawn_from_a_shipped_face(
    table: Table, tmp_path: Path
) -> None:
    folder = tmp_path / "worlds" / DEMO_ID
    folder.joinpath(faces.hero_file(0)).write_bytes(HERO_FACE)
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    hero = state.seats[0]
    assert table.studio._ready_face(state, hero).endswith(base64.b64encode(HERO_FACE).decode())
    # The second of the cast has no face on this machine.
    second = demo_world().cast[1]
    assert table.studio._ready_face(state, replace(hero, name=second.name, look=second.look)) == ""
    # Someone of the same name who looks otherwise is not the story's ready hero.
    assert table.studio._ready_face(state, replace(hero, look="somebody else entirely")) == ""
    # A file that is not a picture, or is a link to one, is no face.
    folder.joinpath(faces.hero_file(0)).write_bytes(b"not a picture at all")
    assert table.studio._ready_face(state, hero) == ""
    folder.joinpath(faces.hero_file(0)).unlink()
    folder.joinpath("real.jpg").write_bytes(HERO_FACE)
    folder.joinpath(faces.hero_file(0)).symlink_to(folder / "real.jpg")
    assert table.studio._ready_face(state, hero) == ""
    # And a story that is not on the shelf has no ready heroes.
    state.world_id = "w_described"
    assert table.studio._ready_face(state, hero) == ""


def a_picture_job(table: Table, looks: dict[str, str]) -> Job:
    campaign = table.bench.store(ALICE).campaign()
    assert campaign is not None
    ref = table.svc.identities.table_for("telegram", ALICE, "private")
    payload = {"campaign": campaign.id, "looks": looks}
    return Job(
        id="job_faces", kind=PICTURE_JOB, table_id=ref.id, payload=payload, priority=3, attempts=1
    )


def test_the_people_a_picture_shows_are_drawn_from_their_faces_too(table: Table) -> None:
    """A scene was drawn from its hero's portrait and from words for everyone else, so the
    people in it were not the people whose faces stand on the story's page. Drawn from
    all their faces, three people in one picture were each the one in their own face
    (24 December 2026)."""
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    brine, nell = demo_spine().people
    looks = {brine.name: brine.look, nell.name: nell.look}
    job = a_picture_job(table, looks)
    held = "data:image/jpeg;base64," + base64.b64encode(STARTER_BYTES).decode("ascii")
    both = "Aldous Brine bars the stair while Nell Harrow holds up a lantern."
    # Each face comes with how its person looks: the picture is told whose it is.
    assert table.studio._faces_in(job, state, both) == [(held, brine.look), (held, nell.look)]
    # Only those the picture's own sentence names: by their whole name or a part of it.
    alone = "Brine bars the stair, alone."
    assert table.studio._faces_in(job, state, alone) == [(held, brine.look)]
    assert table.studio._faces_in(job, state, "An empty stair in the dark.") == []
    # Someone whose face was never drawn is drawn from words, as before.
    stranger = {"Orla Finch": "a tall woman in a red scarf", brine.name: brine.look}
    job = a_picture_job(table, stranger)
    argue = "Orla Finch and Aldous Brine argue."
    assert table.studio._faces_in(job, state, argue) == [(held, brine.look)]
    # The hero's face and two more are as many as one picture is drawn from.
    assert MAX_FACES_IN_FRAME == 3
    third = SpinePerson(name="Ivo Marsh", role="a pilot", look="a lean man in a pea coat")
    drawn = faces.folder(table.svc.config.home / "worlds", DEMO_ID)
    (drawn / faces.face_name(state.style, third.look)).write_bytes(STARTER_BYTES)
    crowd = {**looks, third.name: third.look}
    job = a_picture_job(table, crowd)
    everyone = "Aldous Brine, Nell Harrow and Ivo Marsh stand on the gallery."
    assert len(table.studio._faces_in(job, state, everyone)) == 2
    # Where the maker has turned people's faces off, none is used.
    table.svc.config = replace(table.svc.config, people_faces=faces.OFF)
    assert table.studio._faces_in(a_picture_job(table, looks), state, both) == []


def test_a_face_drawn_when_someone_was_met_is_one_a_scene_is_drawn_from(table: Table) -> None:
    """In a story a player described, a face is drawn when its person is met, and kept
    beside that story alone. It is found there."""
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    home = table.svc.config.home
    look = "a tall woman in a red scarf"
    file = faces.face_name(state.style, look)
    job = a_picture_job(table, {"Orla Finch": look})
    campaign = job.payload["campaign"]
    assert table.studio._faces_in(job, state, "Orla Finch waits at the door.") == []
    kept = mediastore.keep(home, job.table_id or "", campaign, HERO_FACE, "image/jpeg")
    assert kept is not None
    with table.bench.store(ALICE) as store:
        store.meta_set(f"{faces.KEPT_KEY}{campaign}:{file}", kept)
    held = "data:image/jpeg;base64," + base64.b64encode(HERO_FACE).decode("ascii")
    assert table.studio._faces_in(job, state, "Orla Finch waits at the door.") == [(held, look)]


def test_someone_a_picture_calls_by_their_rank_is_drawn_from_their_face(table: Table) -> None:
    """A narrator writes "a broad-shouldered corporal" of someone the story names Corporal
    Hask. Who a picture shows is asked of everyone the story has met at once: of two
    corporals, "a corporal" is neither, and neither's face is handed over on a guess."""
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    brine, nell = demo_spine().people
    held = "data:image/jpeg;base64," + base64.b64encode(STARTER_BYTES).decode("ascii")
    scene = "A corporal bars the stair."
    assert not described(scene, brine.look) and not described(scene, nell.look)
    one = {"Corporal Brine": brine.look, nell.name: nell.look}
    assert table.studio._faces_in(a_picture_job(table, one), state, scene) == [(held, brine.look)]
    two = {"Corporal Brine": brine.look, "Corporal Harrow": nell.look}
    assert table.studio._faces_in(a_picture_job(table, two), state, scene) == []


def test_the_heros_face_is_handed_over_only_where_the_hero_is_in_the_picture(
    table: Table, tmp_path: Path
) -> None:
    """Handed the hero's face with a picture of someone else, the picture model put it on
    them: an old man alone at his bench wore the hero's coat and held what the hero
    carries (a real story, 24 December 2026). The hero is in a picture that names them, and
    may be in one that names nobody ("a sergeant hauls on the chain")."""
    (tmp_path / "worlds" / DEMO_ID / faces.hero_file(0)).write_bytes(HERO_FACE)
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    hero = state.seats[0]
    brine = demo_spine().people[0]
    looks = {hero.name: hero.look, brine.name: brine.look}
    job = a_picture_job(table, {brine.name: brine.look})
    mine = "data:image/jpeg;base64," + base64.b64encode(HERO_FACE).decode("ascii")
    with_them = f"{hero.name} and Aldous Brine face each other across the stair."
    assert table.studio._hero_in(job, state, with_them, looks) == [(mine, hero.look)]
    first = hero.name.split()[0]
    assert table.studio._hero_in(job, state, f"{first} climbs, alone.", looks) == [
        (mine, hero.look)
    ]
    nobody = "A sergeant hauls on the chain under a cracked portcullis."
    assert table.studio._hero_in(job, state, nobody, looks) == [(mine, hero.look)]
    # Someone else, and not the hero: the hero is who is looking.
    assert table.studio._hero_in(job, state, "Aldous Brine sits alone at his bench.", looks) == []
    # Someone the sentence calls by what their name says they are is someone else too.
    ranked = {hero.name: hero.look, "Corporal Brine": brine.look}
    alone = "A corporal sits alone at a bench."
    assert not described(alone, brine.look)
    assert table.studio._hero_in(job, state, alone, ranked) == []
    # Of two corporals it is one or the other, and either way it is not the hero.
    ranked["Corporal Harrow"] = demo_spine().people[1].look
    assert table.studio._hero_in(job, state, alone, ranked) == []
    # A hero whose face cannot be had is drawn from words, and the picture is told of no
    # face: it is not handed an empty one.
    had = table.studio._portrait
    table.studio._portrait = lambda job, state: ""  # type: ignore[method-assign]
    assert table.studio._hero_in(job, state, with_them, looks) == []
    table.studio._portrait = had  # type: ignore[method-assign]
    # A hero with no look has no face to be drawn from.
    state.seats[0] = replace(hero, look="")
    assert table.studio._hero_in(job, state, with_them, looks) == []


def test_the_look_on_a_face_is_left_out_wherever_a_look_stands_in_a_scene() -> None:
    """A starter hero's look said "an easy smile", and the look stood in for their name in
    the sentence of every picture: the owner's hero grinned through a robbery going
    wrong, and looked up and smiled for the whole of a clip."""
    for look, plain in (
        ("an elegant figure in a midnight suit, an easy smile, eyes that are always counting",
         "an elegant figure in a midnight suit, eyes that are always counting"),
        ("a wiry, grinning twenty-something in a patched climbing harness, chalk on their hands",
         "a wiry twenty-something in a patched climbing harness, chalk on their hands"),
        ("a lean man of forty with a greying beard and an easy grin, a striped apron",
         "a lean man of forty with a greying beard, a striped apron"),
        ("a poised woman in mourning silk, gloved hands folded, a smile that gives nothing away",
         "a poised woman in mourning silk, gloved hands folded"),
        ("a scowling ferryman with a crooked smile and a pole", "a ferryman with a pole"),
        ("an old sailor, one-eyed, laughing", "an old sailor, one-eyed"),
        ("a stocky, cheerful man in a patched coverall, a headlamp",
         "a stocky man in a patched coverall, a headlamp"),
        ("a cheerful, round man of thirty-five in a puffer jacket and a flat cap",
         "a round man of thirty-five in a puffer jacket and a flat cap"),
        # Nothing is taken from a look that says none, or that says nothing else.
        ("a heavy man of sixty in an oilskin coat, a burn across one hand",
         "a heavy man of sixty in an oilskin coat, a burn across one hand"),
        ("a broad smile", "a broad smile"),
        ("", ""),
    ):  # fmt: skip
        assert at_rest(look) == plain
    mira = (
        "a broad-shouldered woman of thirty-five with a black braid and an easy smile, an "
        "oilskin coat"
    )
    looks = {"Mira Voss": mira}
    scene = "Mira Voss braces the door against the sea."
    asked = picture_prompt("Ink.", scene, looks, rating="R", frame=ARCH, faces=[mira])
    assert "smile" not in asked
    assert "woman of thirty-five with a black braid, an oilskin coat braces the door" in asked
    # The picture still knows whose face it was handed, and is told the look is the scene's.
    assert (
        "The reference picture is of one person: the broad-shouldered woman of thirty-five."
        in asked
    )
    assert "That person is in this picture once, and nobody else in it has their face." in asked
    assert (
        "The look on every face is what this moment calls for, whatever it is in a "
        "reference picture."
    ) in asked
    # What a picture is told of the faces it is handed says no smile either.
    pip = "a wiry, grinning twenty-something in a patched climbing harness"
    assert drawn_from([pip]).startswith(
        "The reference picture is of one person: the wiry twenty-something. "
    )
    # Someone in frame whom the sentence does not name, a clip, and a clip's writer.
    unnamed = picture_prompt("Ink.", "A door in a storm.", looks, present=("Mira Voss",))
    assert "In frame: a broad-shouldered woman" in unnamed and "smile" not in unnamed
    assert "smile" not in clip_prompt(scene, looks, "She holds it shut.")
    told = shot_list_request(
        scene,
        "You brace the door.",
        looks,
        hero="Mira Voss",
        rating="PG-13",
        budget="pilot",
        timeout_s=10,
        meta={},
    ).user
    assert (
        "- Mira Voss: a broad-shouldered woman of thirty-five with a black braid, an oilskin"
        in told
    )
    assert "smile" not in told
    # Her face is what her scenes are drawn from, and the look on it goes into every one
    # of them: it is drawn at rest.
    face = portrait_prompt("Ink.", mira)
    assert "smile" not in face and "a black braid, an oilskin coat." in face
    assert "The face is calm and at rest, mouth closed, looking levelly out." in face


def test_whoever_writes_a_pictures_sentence_says_the_look_on_each_face() -> None:
    """Onlookers stood smiling in the picture of a scene that had them hostile (the
    owner's own story, 24 December 2026): told nothing of a face, a picture model draws
    a pleasant one."""
    for file, rule in (
        ("narrator.md", "Say how each person in it looks at this moment, as the scene has them"),
        ("narrator.md", "gives a pleasant smile to any face it is told nothing about"),
        (
            "opening.md",
            'A "picture" with people in it says what is on their faces and how they stand',
        ),
        ("chronicle.md", "(a painter told nothing paints a smile)"),
        # And a look is what stays the same about someone: it says no smile to begin with.
        ("planner.md", "it says nothing of the look on their face (no smile, no scowl)"),
        # Nor anything that passes: someone's face was drawn as they were at one moment,
        # bound, because their look said so (the maker's own story, the same day).
        ("planner.md", "nothing of a state that passes (no wound, no bonds, no tears"),
        ("hero.md", "Nothing of the look on their face (no smile, no scowl)"),
    ):
        assert rule in (PROMPTS_DIR / file).read_text(encoding="utf-8"), (file, rule)


def test_a_picture_is_told_whose_face_each_one_is() -> None:
    """One face and no word about it, and every soldier on a wall was the story's hero."""
    mira = "a broad-shouldered woman of thirty-five with a black braid, an oilskin coat"
    kell = "a lean man of fifty in a patched pea coat"
    one = drawn_from([mira])
    assert one == (
        "The reference picture is of one person: the broad-shouldered woman of thirty-five. "
        "That person is in this picture once, and nobody else in it has their face. The look "
        "on every face is what this moment calls for, whatever it is in a reference picture."
    )
    # Told that "everyone else in it has a face of their own", the picture model took it
    # for news of other people, and stood a hero who was alone among five strangers.
    assert "Everyone else" not in one
    # Where the picture's sentence names nobody, nothing says the hero is in it.
    unsure = drawn_from([mira], named=False)
    assert "If that person is in this picture, they are in it once, and nobody else" in unsure
    assert "That person is in this picture once" not in unsure
    two = drawn_from([mira, kell])
    assert two == (
        "The reference pictures are of 2 people: the first is the broad-shouldered woman of "
        "thirty-five; the second is the lean man of fifty. Each is in this picture once, "
        "with the face, the hair and the clothes of their own reference picture, and nobody "
        "else in it has any of those faces. The look on every face is what this moment calls "
        "for, whatever it is in a reference picture."
    )
    assert drawn_from([]) == "" and drawn_from(["", " "]) == ""
    assert drawn_from([mira, kell, mira, kell, mira]).count(" is the ") == 4
    # In a prompt it stands with the rules, after what is told and before the frame's.
    looks = {"Mira Voss": mira, "Tobias Kell": kell}
    scene = "Mira Voss braces the door while Tobias Kell runs for the stair."
    asked = picture_prompt("Ink.", scene, looks, rating="R", frame=ARCH, faces=[mira, kell])
    assert asked.endswith(f"{two} {SEATED[ARCH]} {FULL} {NEVER}")
    solo = picture_prompt("Ink.", scene, looks, rating="R", faces=[mira])
    assert solo.endswith(f"{one} {FULL} {NEVER}")
    empty = "An empty gatehouse at dawn."
    quiet = picture_prompt("Ink.", empty, looks, rating="R", faces=[mira])
    assert quiet.endswith(f"{unsure} {FULL} {NEVER}")
    assert "reference picture" not in picture_prompt("Ink.", scene, looks)


def test_a_scene_is_drawn_from_the_faces_of_those_it_names_and_told_whose_they_are(
    table: Table, tmp_path: Path
) -> None:
    """The whole way through: the Game Master's sentence for a picture, the faces found
    for those it names, the hero's first, and the words that say whose each is."""
    (tmp_path / "worlds" / DEMO_ID / faces.hero_file(0)).write_bytes(HERO_FACE)
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    hero = state.seats[0]
    brine = demo_spine().people[0]
    campaign = table.bench.store(ALICE).campaign()
    assert campaign is not None
    ref = table.svc.identities.table_for("telegram", ALICE, "private")
    mine = "data:image/jpeg;base64," + base64.b64encode(HERO_FACE).decode("ascii")
    theirs = "data:image/jpeg;base64," + base64.b64encode(STARTER_BYTES).decode("ascii")

    def drawn(sentence: str) -> tuple[list[str], str]:
        payload = {"campaign": campaign.id, "looks": {brine.name: brine.look}, "scene": sentence}
        job = Job(
            id=f"job_{len(table.vendor.sent)}", kind=PICTURE_JOB, table_id=ref.id,
            payload=payload, priority=3, attempts=1,
        )  # fmt: skip
        table.vendor.will("consistent")
        made = table.studio._picture(job, state, "consistent")
        assert made is not None
        body = scene_bodies(table)[-1]
        return list(body.get("image_urls") or []), str(body["prompt"])

    asked_of_it = (PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8")
    for said in (
        "Name everyone in it by the name the story knows them by",
        "the hero by their own name from CAST when they are in the picture",
        "A name is all you write of how they are built, coloured and dressed",
        "no name reaches whoever draws it, and each is put in by their own look and their own face",
        "Described in your own words instead, they are drawn as a stranger.",
        "Add to a name only what this moment changes",
        "Someone with no name yet is said by what can be seen of them.",
        "one sentence, of at most 45 words",
        "Begin with whoever the scene is about.",
        "Say where it is and what the light is (night, rain, a lamp), every time",
        "Say plainly what each thing is, in words a stranger to the story would picture rightly",
    ):
        assert said in asked_of_it, said

    both, told = drawn(f"{hero.name} and Aldous Brine face each other across the stair.")
    assert both == [mine, theirs]
    assert drawn_from([hero.look, brine.look]) in told and hero.name not in told
    only_him, told = drawn("Aldous Brine sits alone at his bench.")
    assert only_him == [theirs] and drawn_from([brine.look]) in told
    nobody, told = drawn("A lamp burns low on an empty stair.")
    assert nobody == [mine] and drawn_from([hero.look], named=False) in told

    # A narrator told to name people describes them instead, often enough: in the maker's
    # own story a man the player had met was himself in three pictures of seven, drawn
    # from the words that described him, and not from his face.
    # Someone a sentence plainly describes is drawn from their face all the same.
    described_him, told = drawn(
        f"{hero.name} faces a heavyset man in an oilskin coat across the stair."
    )
    assert described_him == [mine, theirs] and drawn_from([hero.look, brine.look]) in told
    # And he counts as someone in the picture: one that describes him and does not name
    # the hero is one the hero is looking at, as when he is named.
    him_alone, _ = drawn("A heavyset man with a grey beard sits alone at his bench.")
    assert him_alone == [theirs]
    # What someone wears is not who they are. The hero in a coat like his is not him.
    in_his_coat, _ = drawn(f"{hero.name} pulls on a tarred oilskin coat with lamp-black hands.")
    assert in_his_coat == [mine]
    assert described("A heavyset man in an oilskin coat.", brine.look)
    assert not described(
        "A man in a tarred oilskin coat, grey beard, lamp-black hands.", brine.look
    )
    assert not described("A heavyset door of oak.", brine.look)
    # A look that says only what anyone might be is known by three things of its own.
    plain = "a man of fifty in a grey coat, a silver watch chain, a limp"
    assert described("A man in a grey coat with a silver watch chain.", plain)
    assert not described("A man in a grey coat.", plain)


def test_a_picture_is_sent_every_face_it_is_drawn_from_and_none_that_is_empty(
    table: Table,
) -> None:
    piece = table.studio.config.piece("consistent")
    assert piece is not None
    assert table.studio._image_payload(piece, "x", ["a", "", "b"])["image_urls"] == ["a", "b"]
    assert table.studio._image_payload(piece, "x", "a")["image_urls"] == ["a"]
    for nothing in ("", [], [""]):
        assert "image_urls" not in table.studio._image_payload(piece, "x", nothing)


def to_the_ending(table: Table, user: int = ALICE) -> int:
    """Play to the ending with nothing made on the way. Returns how many pieces the chat
    had been sent by then, so that what the ending adds can be told apart."""
    table.begin(user)
    for _ in range(14):
        if table.bench.state(user).ended:
            break
        tap_only(table, user)
    assert table.bench.state(user).ended
    return len(table.media(user))


def pieces(table: Table, since: int, user: int = ALICE) -> list[str]:
    return [m.split(":", 1)[0] for m in table.media(user)[since:]]


def test_in_a_chat_an_ending_is_shown_by_its_clip_and_not_by_its_picture_as_well(
    table: Table,
) -> None:
    """From the private test: the ending came with a picture and then a clip of the same
    scene. A clip begins on its picture, so in a chat that was the scene twice over."""
    table.plan(ALICE, "worldbuilder")
    before = table.left(ALICE, "cutscenes")
    shown = to_the_ending(table)

    table.bench.run_jobs()

    assert pieces(table, shown) == ["video"]
    assert table.left(ALICE, "cutscenes") == before - 1
    assert table.spent("video") == 0.20
    # The picture was made all the same: the clip begins from it, and an ending's is kept.
    clip = next(s["body"] for s in table.vendor.sent
                if s["method"] == "POST" and "image-to-video" in s["url"])  # fmt: skip
    assert clip["image_url"].startswith("https://v3b.fal.media/")
    assert clip["prompt_expansion_mode"] == "disabled" and clip["duration"] == 5
    # It is asked for as the scene happening: how the ending ended, in its own words, and
    # that it is to move. Never for "small movements", which is what a clip then had.
    ended = closing_words(table.bench.state(ALICE).scene.last_narration)
    assert ended and in_third_person(ended).split(".")[0] in clip["prompt"]
    assert clip["prompt"].endswith(MOVES) and "small movements" not in clip["prompt"]
    statuses = [status for _, status in table.rows()]
    assert statuses.count("held") == 1 and ("clip", "sent") in table.rows()


def test_a_clip_that_cannot_be_made_gives_the_place_back_to_its_picture(table: Table) -> None:
    table.plan(ALICE, "worldbuilder")
    shown = to_the_ending(table)
    until_a_clip_is_asked_for(table)
    assert pieces(table, shown) == []  # the picture is made, and waits with the clip's job
    table.vendor.down = HttpError(503, "busy")

    table.bench.run_jobs()

    assert pieces(table, shown) == ["photo"]
    assert ("clip", "failed") in table.rows()
    assert table.spent("video") == 0.0


def test_a_clip_whose_ending_words_the_game_would_not_draw_is_made_from_its_picture_alone(
    table: Table,
) -> None:
    """How a scene ends is the narrator's own words, and a clip is now told them. They
    pass the same check a picture's words pass: where they would not, the clip is asked
    for with what its picture was drawn from, and is not lost."""
    table.plan(ALICE, "worldbuilder")
    to_the_ending(table)
    until_a_clip_is_asked_for(table)
    row = table.svc.db.query_one("SELECT * FROM jobs WHERE kind = ? ORDER BY created_at DESC",
                                 (CLIP_JOB,))  # fmt: skip
    assert row is not None
    payload = json.loads(row["payload"])
    assert payload["then"]  # how the ending ended, carried with the clip's job
    payload["then"] = "how do I hang myself"  # what the game's own check stops, anywhere
    job = Job(id=row["id"], kind=CLIP_JOB, table_id=row["table_id"], payload=payload,
              priority=7, attempts=1)  # fmt: skip
    table.studio.clip_job(job)
    clip = next(s["body"] for s in table.vendor.sent
                if s["method"] == "POST" and "image-to-video" in s["url"])  # fmt: skip
    assert "hang" not in clip["prompt"]
    assert clip["prompt"] == clip_prompt(payload["scene"], {})  # the still's scene, and to move
    assert ("clip", "sent") in table.rows()


def test_no_name_the_story_knows_reaches_whoever_draws_or_films_it(table: Table) -> None:
    """A clip was told its scene with the heroes' names taken out and nobody else's. Once
    a clip was also told how its scene ended, and a picture's sentence named everyone in
    it, two real clips went to their maker naming three people (24 December 2026)."""
    table.plan(ALICE, "worldbuilder")
    to_the_ending(table)
    until_a_clip_is_asked_for(table)
    row = table.svc.db.query_one("SELECT * FROM jobs WHERE kind = ? ORDER BY created_at DESC",
                                 (CLIP_JOB,))  # fmt: skip
    assert row is not None
    brine = demo_spine().people[0]
    hero = table.bench.state(ALICE).seats[0]
    payload = json.loads(row["payload"])
    payload["looks"] = {brine.name: brine.look}
    payload["scene"] = f"Aldous Brine hauls on the bell rope while {hero.name} holds the lamp."
    payload["then"] = "Brine lets the rope run through his hands. You set the lamp down."
    job = Job(id=row["id"], kind=CLIP_JOB, table_id=row["table_id"], payload=payload,
              priority=7, attempts=1)  # fmt: skip
    table.studio.clip_job(job)
    clip = next(s["body"] for s in table.vendor.sent
                if s["method"] == "POST" and "image-to-video" in s["url"])  # fmt: skip
    told = clip["prompt"]
    for name in ("Aldous", "Brine", *hero.name.split()):
        assert name not in told, name
    assert told.startswith(f"{brine.look} hauls on the bell rope while {hero.look} holds")
    assert f"{short_look(brine.look)} lets the rope run" in told

    # Everyone a picture or a clip may name: the heroes, those met as their faces show
    # them, and anyone met whom the plan gives no look, whose name is taken out as well.
    state = table.bench.state(ALICE)
    state.people["Orla Finch"] = Met(place="the stair", chapter=1, order=9)
    looks = table.studio._looks(job, state)
    assert looks[brine.name] == brine.look and looks[hero.name] == hero.look
    assert looks["Orla Finch"] == "" and list(looks)[0] == brine.name
    job.payload["looks"] = {hero.name: "somebody else's idea of them", "Nobody": ""}
    again = table.studio._looks(job, state)
    assert again[hero.name] == hero.look and "Nobody" not in again  # a hero's own look wins
    job.payload["looks"] = "not a list of looks at all"
    assert table.studio._looks(job, state)[hero.name] == hero.look

    scene = "Orla Finch waits by the door. Orla turns, and Finch's lamp gutters."
    assert without_names(scene, looks) == (
        "someone waits by the door. the same figure turns, and the same figure's lamp gutters.",
        [],
    )
    both = "Orla Finch and Aldous Brine argue; Brine leaves."
    said, used = without_names(both, looks)
    assert said == f"someone and {brine.look} argue; {short_look(brine.look)} leaves."
    assert used == [brine.look]
    # A picture that names someone with no look, and not the hero, is not of the hero.
    assert table.studio._hero_in(job, state, scene, looks) == []


def test_a_clip_nobody_has_left_gives_the_place_back_to_its_picture(table: Table) -> None:
    table.plan(ALICE, "worldbuilder")
    shown = to_the_ending(table)
    until_a_clip_is_asked_for(table)
    player = table.svc.identities.player_for("telegram", ALICE)
    table.svc.entitlements.record(player.id, "cutscenes", table.left(ALICE, "cutscenes"), "spent")

    table.bench.run_jobs()

    assert pieces(table, shown) == ["photo"]
    assert ("clip", "skipped") in table.rows()


def test_where_a_scene_is_drawn_under_its_picture_the_picture_is_shown_and_then_the_clip(
    table: Table, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a chat shows a scene by one piece. Anywhere else the picture is part of the
    page, and the clip comes under it."""
    from paracosm.media import studio

    monkeypatch.setattr(studio, "ONE_PIECE", ())
    table.plan(ALICE, "worldbuilder")
    shown = to_the_ending(table)

    table.bench.run_jobs()

    assert pieces(table, shown) == ["photo", "video"]
    assert "held" not in [status for _, status in table.rows()]


def tap_only(table: Table, user: int = ALICE) -> None:
    """A move, with nothing made behind it yet: pictures and clips wait until asked for."""
    table.bench.tg.tap_button(user, user, 0)
    table.bench.pump(jobs=False)


def play_to_a_chapters_close(table: Table, user: int = ALICE) -> int:
    """Tap until a chapter closes with the story still going. Returns the chapter it opens."""
    table.begin(user)
    opened = table.bench.state(user).chapter
    for _ in range(12):
        tap_only(table, user)
        state = table.bench.state(user)
        if state.chapter != opened and not state.ended:
            return int(state.chapter)
    raise AssertionError("no chapter closed")


def test_the_top_plan_follows_a_chapters_picture_with_a_clip_out_of_the_same_ten(
    table: Table,
) -> None:
    table.plan(ALICE, "architect")
    before = table.left(ALICE, "cutscenes")

    play_to_a_chapters_close(table)
    table.bench.run_jobs()

    assert table.media(ALICE)[-2].startswith("photo:") and table.media(ALICE)[-1].startswith(
        "video:"
    )
    assert table.left(ALICE, "cutscenes") == before - 1 and table.spent("video") == 0.20
    clip = next(m for m in reversed(table.bench.tg.bot_messages(ALICE)) if m.media)
    assert clip.text == "🎬 As the chapter closed."


def test_a_picture_to_keep_is_drawn_for_the_frames_a_storys_own_picture_stands_in(
    table: Table,
) -> None:
    """An ending's picture is one to keep. On a plan that keeps its people recognisable it
    is drawn from their faces, as every scene was: made by the model that makes a story's
    own, without them, the last picture of the maker's own story showed its hero as a
    different woman (24 December 2026). It is asked for at the shape of the frames such a
    picture stands in, and told to keep its subject clear of their edges."""
    table.plan(ALICE, "architect")
    to_the_ending(table)
    table.bench.run_jobs()
    assert not [s for s in table.vendor.sent if s["url"].endswith("flux-3/text-to-image")]
    kept = [s["body"] for s in table.vendor.sent
            if s["method"] == "POST" and s["url"].endswith("flux-3/klein/edit-image")]  # fmt: skip
    assert kept, table.vendor.asked_for()
    assert kept[-1]["image_size"] == {"width": 1360, "height": 768} and kept[-1]["image_urls"]
    assert SEATED[COVER] in kept[-1]["prompt"] and SEATED[ARCH] not in kept[-1]["prompt"]


def test_which_model_draws_a_storys_first_and_last_picture(table: Table) -> None:
    """A story's own picture is drawn by the best model there is, where the plan has such
    pictures: nobody in it has a face yet. Its last is drawn from its people's faces where
    the plan keeps them, and by the best model only where it does not."""
    table.plan(ALICE, "architect")
    table.begin(ALICE)
    state = table.bench.state(ALICE)
    state.world_id = "a-world-somebody-described"  # one with no picture made beforehand
    payer = table.svc.identities.player_for("telegram", ALICE).id
    kind = table.studio._picture_kind
    assert kind(state, payer, "opening", "a bell") == "key_art"
    assert kind(state, payer, "ending", "a bell") == "consistent"
    assert kind(state, payer, "chapter", "a bell") == "consistent"
    # A plan with kept pictures that does not keep faces: its ending is one of them.
    held = table.svc.entitlements.standing(table.svc.identities.get_player(payer))
    assert held.plan is not None and held.left("key_art") > 0

    class Plain:
        plan = replace(held.plan, consistent_characters=False)
        left = staticmethod(held.left)

    table.svc.entitlements.standing = lambda player: Plain()  # type: ignore[method-assign,assignment,return-value]
    assert kind(state, payer, "opening", "a bell") == "key_art"
    assert kind(state, payer, "ending", "a bell") == "key_art"
    assert kind(state, payer, "chapter", "a bell") == "picture"


def test_a_plan_without_them_gets_a_chapters_picture_and_no_clip(table: Table) -> None:
    table.plan(ALICE, "worldbuilder")  # three cutscenes a month, for endings
    before = table.left(ALICE, "cutscenes")

    play_to_a_chapters_close(table)
    table.bench.run_jobs()

    assert not [m for m in table.media(ALICE) if m.startswith("video:")]
    assert table.left(ALICE, "cutscenes") == before and table.spent("video") == 0


def moved_on(table: Table, user: int = ALICE, *, chapters: int = 0) -> None:
    """The story as it stands one move later, and that many chapters later, without
    playing it: how far a chapter runs is the story's business, not these tests'."""
    found = table.svc.identities.find_table("telegram", user)
    assert found is not None
    with TableStore(table.svc.config.home, found.id, table.svc.clock) as store:
        campaign = store.campaign()
        assert campaign is not None
        state = load_state(campaign.state)
        state.pending_seq += 1
        state.chapter += chapters
        store.save_state(campaign.id, dump_state(state))


def until_a_clip_is_asked_for(table: Table) -> None:
    """Make what is waiting to be made, one piece at a time, up to the moment the
    chapter's picture has been shown and its clip is next."""
    for _ in range(20):
        asked = table.svc.db.scalar(
            "SELECT COUNT(*) FROM jobs WHERE kind = ? AND status = 'pending'", (CLIP_JOB,)
        )
        if asked:
            return
        assert table.bench.jobs.run_one(), "no clip was asked for"
        assert table.svc.queues.join(timeout=20)
    raise AssertionError("no clip was asked for")


def test_a_chapters_clip_still_arrives_for_a_player_who_played_on(table: Table) -> None:
    """A clip takes the best part of a minute. Whoever plays on meanwhile is shown it
    in the chapter that follows, where a turn's picture would be thrown away."""
    table.plan(ALICE, "architect")
    play_to_a_chapters_close(table)
    until_a_clip_is_asked_for(table)
    moved_on(table)  # another move, while the clip is still to be made

    table.bench.run_jobs()

    assert [m.split(":", 1)[0] for m in table.media(ALICE)].count("video") == 1
    assert ("clip", "sent") in table.rows()


def test_a_chapters_clip_is_not_made_once_the_next_chapter_has_closed_too(table: Table) -> None:
    table.plan(ALICE, "architect")
    before = table.left(ALICE, "cutscenes")
    play_to_a_chapters_close(table)
    until_a_clip_is_asked_for(table)
    moved_on(table, chapters=1)

    table.bench.run_jobs()

    assert not [m for m in table.media(ALICE) if m.startswith("video:")]
    assert ("clip", "skipped") in table.rows()
    # Nothing was made for it, so nothing was taken for it.
    assert table.left(ALICE, "cutscenes") == before and table.spent("video") == 0


def test_scenes_are_read_aloud_only_when_asked_and_while_the_plan_allows(table: Table) -> None:
    table.plan(ALICE, "worldbuilder")
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: no pictures")
    table.bench.tap(ALICE, ALICE, 0)
    assert table.media(ALICE) == ["photo:upload:opening.jpg"] and not table.vendor.sent

    table.bench.say(ALICE, ALICE, "ooc: voice on")
    assert "read aloud" in table.bench.last(ALICE).text
    before = table.left(ALICE, "voice")
    table.vendor.will("voice")
    table.bench.tap(ALICE, ALICE, 0)
    assert table.media(ALICE)[-1].startswith("voice:https://v3b.fal.media/")
    assert table.left(ALICE, "voice") == before - 1
    spoken = next(s["body"] for s in table.vendor.sent if s["method"] == "POST")
    assert spoken["text"] and "<" not in spoken["text"] and spoken["language"] == "en"
    assert 0 < table.spent("voice") < 0.02

    table.bench.say(ALICE, ALICE, "ooc: voice off")
    table.bench.tap(ALICE, ALICE, 0)
    assert len([m for m in table.media(ALICE) if m.startswith("voice:")]) == 1


def test_a_plan_whose_pictures_are_used_up_gets_no_more(table: Table) -> None:
    table.plan(ALICE, "resident")
    player = table.svc.identities.player_for("telegram", ALICE)
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.engine.record_use(player.id, "pictures", table.left(ALICE, "pictures"), "all")
    assert table.left(ALICE, "pictures") == 0
    table.bench.tap(ALICE, ALICE, 0)
    assert len(table.media(ALICE)) == 1 and not table.vendor.sent


# -- sending a file ------------------------------------------------------------------------------


def test_a_file_is_sent_to_telegram_as_a_form_upload() -> None:
    body, content_type = _form(
        {"chat_id": 42, "photo": Upload("opening.jpg", STARTER_BYTES, "image/jpeg"),
         "reply_markup": {"inline_keyboard": []}}
    )  # fmt: skip
    boundary = content_type.split("boundary=", 1)[1]
    assert content_type.startswith("multipart/form-data")
    assert body.count(f"--{boundary}".encode()) == 4 and body.endswith(
        f"--{boundary}--\r\n".encode()
    )
    assert b'name="photo"; filename="opening.jpg"\r\nContent-Type: image/jpeg' in body
    assert STARTER_BYTES in body and b'name="chat_id"\r\n\r\n42\r\n' in body
    assert b'{"inline_keyboard": []}' in body


def test_an_upload_reaches_a_real_web_server_whole() -> None:
    """The real client, a real HTTP request, and a MIME parser that is not ours."""
    from paracosm.telegram.client import BotAPI
    from paracosm.telegram.standin import StandIn

    token = "7000001:AAEmedia_test_token_that_is_long_enough_01234"
    standin = StandIn(token=token).start()
    try:
        standin.telegram.add_user(5, "Ada")
        client = BotAPI(token, standin.base)
        picture = Upload("opening.jpg", STARTER_BYTES + bytes(range(256)) * 40, "image/jpeg")
        sent = client.call(
            "sendPhoto",
            {"chat_id": 5, "photo": picture, "caption": "A <b>bell</b> & a hook",
             "parse_mode": "HTML"},
        )  # fmt: skip
        file_id = sent["photo"][-1]["file_id"]
        (message,) = standin.telegram.bot_messages(5)
        assert message.media == "photo:upload:opening.jpg" and "bell" in message.text
        assert client.call("sendPhoto", {"chat_id": 5, "photo": file_id})["photo"]
    finally:
        standin.stop()


def test_a_form_upload_is_read_back_byte_for_byte_by_a_standard_parser() -> None:
    from paracosm.telegram.standin import read_form

    data = bytes(range(256)) * 3 + b"\r\n--not-a-boundary\r\n"
    body, content_type = _form(
        {"chat_id": -100123, "photo": Upload("a b.jpg", data, "image/jpeg"),
         "caption": "caf\u00e9 \u2014 two\nlines", "reply_markup": {"inline_keyboard": [[]]}}
    )  # fmt: skip
    read = read_form(body, content_type)
    assert read["chat_id"] == -100123 and read["caption"] == "caf\u00e9 \u2014 two\nlines"
    assert read["reply_markup"] == {"inline_keyboard": [[]]}
    assert read["photo"] == Upload("a b.jpg", data, "image/jpeg")


def test_nothing_is_made_for_a_table_nobody_here_can_show_it_to(table: Table) -> None:
    table.plan(ALICE, "resident")
    table.studio.shows.clear()  # as at a terminal
    table.begin(ALICE)
    table.bench.say(ALICE, ALICE, "ooc: more pictures")
    table.bench.tap(ALICE, ALICE, 0)
    assert table.media(ALICE) == [] and table.rows() == [] and not table.vendor.sent


def test_the_three_jobs_are_the_engines_to_run(table: Table) -> None:
    handlers = table.bench.engine.job_handlers()
    assert {PICTURE_JOB, CLIP_JOB, VOICE_JOB} <= set(handlers)


# -- a table of several, the maker's commands, and tidying up ----------------------------------


def test_a_tables_pictures_count_against_its_host(table: Table) -> None:
    bench, tg = table.bench, table.bench.tg
    tg.add_group(GROUP, "The table")
    table.plan(ALICE, "resident")
    before = (table.left(ALICE, "pictures"), table.left(BOB, "pictures"))
    bench.say(GROUP, ALICE, "/start")
    bench.tap(GROUP, ALICE, 0)  # Alice hosts a starter story
    bench.say(GROUP, BOB, "/join")
    host = table.svc.identities.player_for("telegram", ALICE)
    table_ref = table.svc.identities.find_table("telegram", GROUP)
    assert table_ref is not None and table_ref.host_player_id == host.id

    class Guest:
        table_id = table_ref.id
        player_id = table.svc.identities.player_for("telegram", BOB).id

    state = bench.state(GROUP)
    state.turn, state.settings.pictures = 5, "more"
    (item,) = table.studio.after_scene(Guest(), state, "cp", 3, "scene", "A lantern.")  # type: ignore[arg-type]
    assert item["payload"]["player"] == host.id  # the guest moved; the host's plan pays
    assert (table.left(ALICE, "pictures"), table.left(BOB, "pictures")) == before


def test_the_starter_pictures_are_made_once_and_kept(table: Table, tmp_path: Path) -> None:
    from paracosm.game.demo import demo_library
    from paracosm.tools.starterart import make_starter_art

    worlds = tmp_path / "made"
    fal = Fal("k", http=table.vendor, clock=table.svc.clock)
    said: list[str] = []
    args = (table.svc, demo_library(), fal, load_media(), worlds)
    made = make_starter_art(*args, download=lambda url: STARTER_BYTES, say=said.append)
    # The story's opening picture, and the face of each of its two ready heroes.
    assert [(a.world_id, a.file, a.status) for a in made] == [
        (DEMO_ID, "opening.jpg", "made"), (DEMO_ID, "hero-1.jpg", "made"),
        (DEMO_ID, "hero-2.jpg", "made"),
    ]  # fmt: skip
    for file in ("opening.jpg", "hero-1.jpg", "hero-2.jpg"):
        assert (worlds / DEMO_ID / file).read_bytes() == STARTER_BYTES
    portrait = "blackforestlabs/flux-3/klein/text-to-image"
    assert table.vendor.asked_for() == ["blackforestlabs/flux-3/text-to-image", portrait, portrait]
    opening, mira, tobias = table.vendor.prompts()
    assert "No text, no lettering" in opening
    # A story's own picture stands in the shelf's frame and under its opening: it is asked
    # for at their shape, and told to keep its subject clear of the edges. A face is not.
    assert SEATED[COVER] in opening and SEATED[COVER] not in mira
    cover = next(s["body"] for s in table.vendor.sent if s["method"] == "POST")
    assert cover["aspect_ratio"] == "16:9"
    # A face is asked for in the story's own style, close, and from the hero's own look.
    cast = demo_library().all()[0].cast
    for asked, hero in ((mira, cast[0]), (tobias, cast[1])):
        assert asked.startswith(styles.HOUSE["ink"] + ". The palette leans to ")
        assert "A bust portrait of an adult, from the chest up" in asked
        assert hero.look in asked and hero.name not in asked  # a look, never a name
    assert table.svc.ledger.line("starter_content").used == pytest.approx(0.048 + 2 * 0.008)
    assert said == [f"{DEMO_ID}/opening.jpg: made (0 KB)", f"{DEMO_ID}/hero-1.jpg: made (0 KB)",
                    f"{DEMO_ID}/hero-2.jpg: made (0 KB)"]  # fmt: skip

    again = make_starter_art(*args, download=lambda url: b"x", say=said.append)
    assert [a.status for a in again] == ["kept"] * 3 and len(table.vendor.asked_for()) == 3

    # Either kind alone, when that is what is asked for.
    (worlds / DEMO_ID / "hero-2.jpg").unlink()
    only = make_starter_art(*args, openings=False, download=lambda url: b"again", say=said.append)
    assert [(a.file, a.status) for a in only] == [("hero-1.jpg", "kept"), ("hero-2.jpg", "made")]
    assert (worlds / DEMO_ID / "hero-2.jpg").read_bytes() == b"again"
    only = make_starter_art(*args, faces=False, download=lambda url: b"x", say=said.append)
    assert [(a.file, a.status) for a in only] == [("opening.jpg", "kept")]

    table.vendor.down = HttpError(503, "busy")
    failed = make_starter_art(*args, force=True, download=lambda url: b"x", say=said.append)
    assert [a.status for a in failed] == ["failed"] * 3
    assert (worlds / DEMO_ID / "opening.jpg").read_bytes() == STARTER_BYTES  # the old one stands
    assert (worlds / DEMO_ID / "hero-1.jpg").read_bytes() == STARTER_BYTES


def test_a_face_is_trimmed_of_its_paper_edge_and_kept_small() -> None:
    """A hand-made style draws its own margins: the edge of the paper, the border of a
    print. A face is shown in an arch, cut to the arch's edge, so they are trimmed away."""
    pillow = pytest.importorskip("PIL.Image")
    from paracosm.tools.starterart import FACE_QUALITY, FACE_TRIM, FACE_WIDTH, lighter

    # A white sheet with a face-sized block of ink well inside its margins.
    sheet = pillow.new("RGB", (768, 768), (255, 255, 255))
    sheet.paste((20, 30, 60), (62, 62, 706, 706))
    raw = io.BytesIO()
    sheet.save(raw, "JPEG", quality=95)
    kept = pillow.open(io.BytesIO(lighter(raw.getvalue(), FACE_WIDTH, FACE_QUALITY, FACE_TRIM)))
    assert kept.size == (FACE_WIDTH, FACE_WIDTH)
    # Nothing of the white margin is left at any edge.
    for corner in (
        (2, 2),
        (FACE_WIDTH - 3, 2),
        (2, FACE_WIDTH - 3),
        (FACE_WIDTH - 3, FACE_WIDTH - 3),
    ):
        assert sum(kept.getpixel(corner)) < 200, corner
    # A face keeps its top, where the head is: the sides lose their margin, the bottom
    # loses the top's share with its own, and the face is still square.
    faced = pillow.open(
        io.BytesIO(lighter(raw.getvalue(), FACE_WIDTH, FACE_QUALITY, FACE_TRIM, keep_top=True))
    )
    assert faced.size == (FACE_WIDTH, FACE_WIDTH)
    assert sum(faced.getpixel((FACE_WIDTH // 2, 2))) > 700  # the paper's top edge is still there
    for corner in ((2, FACE_WIDTH // 2), (FACE_WIDTH - 3, FACE_WIDTH // 2), (2, FACE_WIDTH - 3)):
        assert sum(faced.getpixel(corner)) < 200, corner
    # An opening is kept whole.
    whole = pillow.open(io.BytesIO(lighter(raw.getvalue())))
    assert whole.size == (768, 768) and sum(whole.getpixel((2, 2))) > 700


def test_the_tool_trims_the_faces_it_keeps_and_cuts_only_a_sliver_from_the_openings(
    table: Table, tmp_path: Path
) -> None:
    pillow = pytest.importorskip("PIL.Image")
    from paracosm.game.demo import demo_library
    from paracosm.tools.starterart import FACE_WIDTH, OPENING_TRIM, make_starter_art

    sheet = pillow.new("RGB", (768, 768), (255, 255, 255))
    sheet.paste((20, 30, 60), (62, 62, 706, 706))
    raw = io.BytesIO()
    sheet.save(raw, "JPEG", quality=95)
    worlds = tmp_path / "made"
    fal = Fal("k", http=table.vendor, clock=table.svc.clock)
    make_starter_art(table.svc, demo_library(), fal, load_media(), worlds,
                     download=lambda url: raw.getvalue(), say=lambda line: None)  # fmt: skip
    face = pillow.open(worlds / DEMO_ID / "hero-1.jpg")
    assert face.size == (FACE_WIDTH, FACE_WIDTH)
    # Trimmed at its sides, and not at its top: a head was cut there once.
    assert sum(face.getpixel((2, FACE_WIDTH // 2))) < 200
    assert sum(face.getpixel((FACE_WIDTH // 2, 2))) > 700
    # A story's own picture loses a sliver at every side, top included: the thin border a
    # print is drawn with, which a chat would show. Nothing like a face's margin.
    opening = pillow.open(worlds / DEMO_ID / "opening.jpg")
    cut = round(768 * OPENING_TRIM)
    assert OPENING_TRIM == 0.02 and opening.size == (768 - 2 * cut, 768 - 2 * cut)
    assert sum(opening.getpixel((2, 2))) > 700  # what was 62 wide is still there


def test_every_starter_world_ships_with_its_opening_picture() -> None:
    from paracosm.paths import WORLDS_DIR

    worlds = [p.parent for p in WORLDS_DIR.glob("*/world.toml")]
    assert len(worlds) == 8
    for world in worlds:
        picture = world / "opening.jpg"
        assert picture.is_file(), f"{world.name} has no opening picture"
        data = picture.read_bytes()
        assert data[:3] == b"\xff\xd8\xff" and 60_000 < len(data) < 400_000, world.name


def test_media_records_go_with_their_table_and_after_a_month(table: Table) -> None:
    from paracosm.admin.retention import MEDIA_DAYS, sweep

    table.begin(ALICE)
    table.begin(BOB)
    assert len(table.rows()) == 2
    alice = table.svc.identities.find_table("telegram", ALICE)
    assert alice is not None
    table.svc.identities.drop_table(alice.id)
    assert len(table.rows()) == 1
    table.svc.clock.advance((MEDIA_DAYS + 1) * 86_400)  # type: ignore[attr-defined]
    assert sweep(table.svc.db, table.svc.clock).media == 1 and table.rows() == []


def test_the_doctor_says_what_there_is_by_way_of_pictures(table: Table) -> None:
    from paracosm.admin import doctor as doctoring
    from paracosm.admin.cli import load_library

    library = load_library(table.svc)

    def said(env: dict[str, str]) -> dict[str, str]:
        checks = doctoring.Doctor(table.svc, library, env=env).run()
        return {c.name: f"{c.status} {c.detail}" for c in checks}

    without = said({})
    assert without["starter pictures"] == "PASS 8 of 8 worlds open with one"
    assert without["pictures"].startswith("PASS no FAL_KEY") and "media on" in without["pictures"]
    assert "pictures, clips" not in without.get("never run for real", "")
    with_key = said({"FAL_KEY": "k"})
    assert with_key["pictures"].startswith("PASS a key is set")
    assert "pictures, clips and voice" in with_key["never run for real"]


def test_the_media_command_pauses_and_says_what_was_made(
    table: Table, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin.cli import main

    monkeypatch.delenv("FAL_KEY", raising=False)
    table.begin(ALICE)
    home = ["--config", str(table.svc.config.home.parent / "paracosm.toml"),
            "--home", str(table.svc.config.home)]  # fmt: skip
    assert main([*home, "media"]) == 0
    out = capsys.readouterr().out
    assert "starter pictures only (no key)" in out and "starter     sent     1" in out
    assert main([*home, "media", "off"]) == 0
    assert table.svc.switches.get("media_paused")
    assert main([*home, "media"]) == 0
    assert "Media: paused." in capsys.readouterr().out


def test_the_maker_hears_once_when_media_reaches_its_ceiling_for_the_day(table: Table) -> None:
    from paracosm.admin.alarms import Alarms

    told: list[str] = []
    alarms = Alarms(table.svc, told.append)
    assert alarms.check() == [] and not told
    table.svc.ledger.record(budget="pilot", kind="video", cost_usd=table.studio.config.daily_usd)
    assert "media_ceiling" in alarms.check()
    assert "carries on in words until tomorrow" in told[0]
    assert alarms.check() == [] and len(told) == 1  # once a day, not once a check
