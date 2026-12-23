"""Pictures, clips and voice: always behind the scene, made once, paid once, sent once."""

from __future__ import annotations

import io
import json
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.core.jobs import Job
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.models import dump_state, load_state
from paracosm.llm.costs import BudgetExceeded
from paracosm.media import faces, maps
from paracosm.media.config import load_media
from paracosm.media.fal import Fal, MediaRefused, MediaUnavailable
from paracosm.media.prompts import clip_prompt, picture_prompt, portrait_prompt, short_look
from paracosm.media.studio import CLIP_JOB, PICTURE_JOB, VOICE_JOB, Studio, _url_of
from paracosm.net import HttpError, HttpUnreachable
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
    assert len(picture_prompt("s" * 900, "x" * 900)) <= 1400


def test_someone_in_frame_but_unnamed_is_described_and_a_look_is_shortened() -> None:
    looks = {"Mira": "a wiry girl with a lantern"}
    assert "In frame: a wiry girl with a lantern." in picture_prompt(
        "ink", "A dark stair", looks, present=("Mira",)
    )
    assert short_look("a broad, tidy man in a green uniform coat") == "the broad, tidy man"
    assert short_look("an old sailor, one-eyed, with a parrot") == "the old sailor"
    assert "from the chest up" in portrait_prompt("ink", "a wiry girl with a lantern")
    assert "Mira" not in clip_prompt("Mira lifts the lantern", looks)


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
    # A face is asked for in the story's own style, close, and from the hero's own look.
    cast = demo_library().all()[0].cast
    for asked, hero in ((mira, cast[0]), (tobias, cast[1])):
        assert asked.startswith("Pen and ink drawing with watercolour wash")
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


def test_the_tool_trims_the_faces_it_keeps_and_not_the_openings(
    table: Table, tmp_path: Path
) -> None:
    pillow = pytest.importorskip("PIL.Image")
    from paracosm.game.demo import demo_library
    from paracosm.tools.starterart import FACE_WIDTH, make_starter_art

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
    opening = pillow.open(worlds / DEMO_ID / "opening.jpg")
    assert opening.size == (768, 768) and sum(opening.getpixel((2, 2))) > 700


def test_every_starter_world_ships_with_its_opening_picture() -> None:
    from paracosm.paths import WORLDS_DIR

    worlds = [p.parent for p in WORLDS_DIR.glob("*/world.toml")]
    assert len(worlds) == 6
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
    assert without["starter pictures"] == "PASS 6 of 6 worlds open with one"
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
