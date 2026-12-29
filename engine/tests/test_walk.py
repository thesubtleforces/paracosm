"""Stepping inside a finished story: every part of a scene's life is the engine's to decide."""

from __future__ import annotations

import json
import threading
import tomllib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, build_config, load_config
from paracosm.llm.base import LLMRequest
from paracosm.media import funds
from paracosm.media.config import WalkConfig
from paracosm.media.reactor import Reactor
from paracosm.media.reactor_standin import KEY, KEY_ID
from paracosm.media.reactor_standin import Vendor as Projector
from paracosm.media.walk import (
    CREDIT,
    DONE,
    ENTERED,
    FAILED,
    LIVE,
    READY,
    SOUNDS,
    Rehearsal,
    WalkRefused,
    Walks,
    answer_drift,
    drift_words,
    held_since,
    recent,
    rehearse,
)
from paracosm.media.walk_scene import CAMERA_STILL
from paracosm.store.tables import TableStore
from test_keepsake import Desk
from test_media import ALICE, BOB

SITE = "https://play.test"
WIDE = b"\xff\xd8\xff\xe0 a wide still of the story's last place"
SECRET_IN_THE_PLAN = "the-drowned-bell-rings-thrice"
WALK_MODEL = "reactor/lingbot-world-2"
# These tests are of a scene's whole life, and of the first kind of model: a picture kept
# moving by its words, which the vendor records. The settings are that model's own, as
# they were when it ran scenes. A world's differences are in test_walk_world.py.
KEYS = WalkConfig(
    model=WALK_MODEL, seconds=90, attach_seconds=40, record_seconds=30, grace_seconds=30,
    usd_per_second=0.007, daily_usd=15.0,
)  # fmt: skip


class Stage(Desk):
    """A table with a studio, a video vendor that keeps its own books, and scenes."""

    config: WalkConfig = KEYS

    def __init__(self, svc: Services, tmp_path: Path, **kw: Any) -> None:
        super().__init__(svc, tmp_path, **kw)
        self.clock: FakeClock = svc.clock  # type: ignore[assignment]
        self.video = Projector(self.clock)
        self.reactor = Reactor(KEY, http=self.video.http, raw=self.video.raw, clock=svc.clock)
        self.studio.fetch = lambda url, **kwargs: (WIDE, "image/jpeg")
        self.walks = Walks(self.studio, self.reactor, site=SITE).install()
        self.walks.config = self.config
        self.walks.shows = frozenset(("keys", "world"))  # its pages are today's
        svc.switches.set("walks", True)
        self.asked: list[LLMRequest] = []
        models = self.bench.engine.models
        call = models.call

        def recorded(role: str, request: LLMRequest, **kwargs: Any) -> Any:
            self.asked.append(request)
            return call(role, request, **kwargs)

        models.call = recorded  # type: ignore[method-assign]

    # -- what a player does --------------------------------------------------------------------

    def player(self, user: int = ALICE) -> str:
        return self.svc.identities.player_for("telegram", user).id

    def step_inside(self, user: int = ALICE, *, jobs: bool = True) -> str:
        """Tap "Step inside" on the card the story ended on. Returns what was said."""
        card = self.ending_card(user)
        data = next((b["callback_data"] for b in card.buttons() if b["text"].endswith("inside")),
                    None)  # fmt: skip
        if data is None:
            return "no button"
        self.bench.tg.user_taps(user, user, card.message_id, data)
        self.bench.pump(jobs=jobs)
        return self.said(user)

    def said(self, user: int = ALICE) -> str:
        return next(m.text for m in reversed(self.bench.tg.bot_messages(user)) if not m.media)

    def secret(self, user: int = ALICE) -> str:
        """Tap the ready card's button and take the pass out of the link it answers with."""
        self.bench.tap_label(user, user, "Step inside")
        link = self.bench.link(user)
        assert link.startswith(f"{SITE}/walk#")
        return link.split("#", 1)[1]

    def ready(self, user: int = ALICE) -> str:
        """A finished story, a scene asked for and built, and the pass that opens it."""
        self.finish(user)
        assert self.step_inside(user).startswith("🌄 Your scene from The Drowned Light is ready")
        return self.secret(user)

    def walk(self, status: str | None = None) -> Any:
        found = self.walks._where("1 = 1 ORDER BY created_at DESC LIMIT 1")
        assert found, "no scene was made"
        if status is not None:
            assert found[0].status == status, found[0]
        return found[0]

    def table_id(self, user: int = ALICE) -> str:
        found = self.svc.identities.find_table("telegram", str(user))
        assert found is not None
        return found.id

    def table_meta(self, user: int = ALICE) -> dict[str, Any]:
        """What a table keeps beside the story its newest scene is of."""
        walk = self.walk()
        with TableStore(self.svc.config.home, walk.table_id, self.svc.clock) as store:
            kept = store.meta_get(f"walk:{walk.campaign_id}")
        assert kept, "nothing was kept for the scene"
        found: dict[str, Any] = json.loads(kept)
        return found

    def booked(self) -> list[tuple[float, float, int]]:
        rows = self.svc.db.query(
            "SELECT cost_usd, units, ok FROM usage_ledger WHERE kind = 'walk' ORDER BY id"
        )
        return [(round(r["cost_usd"], 4), float(r["units"]), int(r["ok"])) for r in rows]

    def give_credit(self, user: int = ALICE) -> None:
        held = len(self.svc.allowances.credits(self.player(user), CREDIT))
        assert self.svc.allowances.add_credit(
            f"walk-charge-{user}-{held}", self.player(user), CREDIT
        )

    def pass_time(self, seconds: float, *, page: str = "", every: float = 5.0) -> None:
        """Let time go by, with the engine looking and the page saying it is there."""
        gone = 0.0
        while gone < seconds:
            step = min(every, seconds - gone)
            self.clock.advance(step)
            gone += step
            if page:
                try:
                    self.walks.beat(page)
                except WalkRefused:
                    page = ""
            self.walks.tick()
        self.bench.pump()

    def playing(self, user: int = ALICE) -> tuple[str, str]:
        """A scene opened, entered and seen to be playing. Returns (page token, session)."""
        page = self.walks.open(self.ready(user))["token"]
        go = self.walks.enter(page)
        self.video.play(go["session"], 5.0)
        self.walks.beat(page, live=True)
        self.walks.tick()
        self.walk(LIVE)
        return page, go["session"]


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


# -- asked for, built, opened, played, ended, booked ---------------------------------------------


def test_a_scene_is_built_from_the_story_opened_once_played_and_booked(stage: Stage) -> None:
    secret = stage.ready()
    assert stage.left(ALICE, "walks") == 2 and stage.booked() == []  # nothing taken to build it
    assert stage.table_meta()["still"] and stage.spent("image") > 0
    opened = stage.walks.open(secret)
    assert opened["title"] == "The Drowned Light" and opened["seconds"] == 90
    scene = opened["scene"]
    assert scene["camera"]["still"] == CAMERA_STILL.format(subject="the lone traveller")
    assert [act["label"] for act in scene["acts"]] == ["Light the lamp", "Untie the boat"]
    go = stage.walks.enter(opened["token"])
    assert go["status"] == "go" and go["seconds"] == 90
    # The scene was started by the engine, with its picture and its words in place, by a
    # token that reaches that one scene and sets the length the vendor ends it at.
    held = stage.video.sessions[go["session"]]
    assert held["by"] == go["jwt"] != KEY and held["max_seconds"] == 40 + 90 + 30
    assert stage.video.files[held["files"][0]]["data"] == WIDE
    assert held["starting"]["state"]["prompt"].startswith("A lone traveller in a weathered coat")
    assert held["starting"]["commands"] == [
        {"command": "set_image", "data": {"image": {"upload_id": held["files"][0]}}}
    ]
    assert stage.video.tokens[go["jwt"]]["left"] == 0  # and can start no second
    stage.walk(ENTERED)
    assert stage.left(ALICE, "walks") == 2  # still nothing taken: it has not played
    stage.walks.tick()
    stage.walk(ENTERED)
    stage.video.play(go["session"], 5.0)  # the vendor's own recording shows it playing
    stage.walks.beat(opened["token"], live=True)
    stage.walks.tick()
    assert stage.walk(LIVE).live_at is not None and stage.left(ALICE, "walks") == 1
    stage.pass_time(84, page=opened["token"])
    stage.walk(LIVE)
    stage.pass_time(8, page=opened["token"])
    over = stage.walk(DONE)
    ended = stage.video.sessions[go["session"]]
    assert ended["state"] == "CLOSED" and ended["ended"]["message"] == "its time was up"
    seconds = ended["updated_at"] - ended["created_at"]
    assert 90 <= seconds <= 96
    # Booked at the vendor's own count of seconds, times the vendor's own price.
    assert stage.booked() == [(round(seconds * 0.007, 4), seconds, 1)]
    assert over.seconds == seconds and over.session_id is None and over.token is None
    assert stage.said() == "You are back. The story is as you left it."
    assert stage.left(ALICE, "walks") == 1  # paid for once, however often it is looked at
    stage.walks.tick()
    assert len(stage.booked()) == 1


def test_the_hidden_plan_never_leaves_the_engine(stage: Stage) -> None:
    stage.finish()
    home, table_id = stage.svc.config.home, stage.table_id()
    with TableStore(home, table_id, stage.svc.clock) as store:
        row = next(c for c in store.campaigns() if c.spine)
        spine = dict(row.spine)
        spine["truth"] = SECRET_IN_THE_PLAN
        spine["endings"] = [{**e, "title": SECRET_IN_THE_PLAN} for e in spine.get("endings", [])]
        store.save_spine(row.id, spine)
    stage.asked.clear()
    assert stage.step_inside().startswith("🌄 Your scene")
    page = stage.walks.open(stage.secret())
    stage.walks.enter(page["token"])
    writers = [r for r in stage.asked if r.meta.get("context", {}).get("kind") == "walk"]
    assert len(writers) == 1 and "The Drowned Light" in writers[0].user
    everything = json.dumps(
        [writers[0].user, [b.text for b in writers[0].system], stage.vendor.prompts(),
         stage.video.sent, page, stage.table_meta()]
    )  # fmt: skip
    assert SECRET_IN_THE_PLAN not in everything


def test_a_second_scene_of_the_same_story_is_the_same_place_and_is_not_written_twice(
    stage: Stage,
) -> None:
    stage.pass_time(0)
    page, _ = stage.playing()
    stage.walks.leave(page)
    stage.walk(DONE)
    written = len([r for r in stage.asked if r.meta.get("context", {}).get("kind") == "walk"])
    drawn = stage.spent("image")
    stage.bench.say(ALICE, ALICE, "/saves")
    stage.bench.tap_label(ALICE, ALICE, "1. ")
    stage.bench.tap_label(ALICE, ALICE, "Step inside")
    assert stage.said().startswith("🌄 Your scene from The Drowned Light is ready")
    assert (
        len([r for r in stage.asked if r.meta.get("context", {}).get("kind") == "walk"]) == written
    )
    assert stage.spent("image") == drawn


# -- the pass ------------------------------------------------------------------------------------


def test_a_pass_opens_once_and_a_stale_forged_or_replaced_one_does_not(stage: Stage) -> None:
    first = stage.ready()
    second = stage.secret()  # asking again makes a new pass, and ends the first
    for bad, code in ((first, "pass_used"), ("made-up-by-someone", "pass_used"), ("", "pass_used")):
        with pytest.raises(WalkRefused) as refused:
            stage.walks.open(bad)
        assert refused.value.code == code
    opened = stage.walks.open(second)
    with pytest.raises(WalkRefused) as again:
        stage.walks.open(second)
    assert again.value.code == "pass_used"
    # Whoever holds a pass that opens nothing is told the way back to one that does.
    assert "tap “Step inside” for a fresh one" in again.value.words
    # A pass left unused runs out.
    third = stage.secret()
    with pytest.raises(WalkRefused):
        stage.walks.enter(opened["token"])  # the new pass signed the old page out
    stage.clock.advance(121)
    with pytest.raises(WalkRefused) as stale:
        stage.walks.open(third)
    assert stale.value.code == "pass_stale"
    # Neither a pass nor a page's token is written down: only what they hash to.
    row = stage.svc.db.query_one("SELECT * FROM walks")
    assert row is not None
    for secret in (first, second, third, opened["token"]):
        assert secret not in json.dumps(dict(row))


def test_two_pages_showing_one_pass_in_the_same_instant_and_only_one_gets_in(stage: Stage) -> None:
    secret = stage.ready()
    results: list[Any] = []
    start = threading.Barrier(2)

    def show() -> None:
        start.wait()
        try:
            results.append(stage.walks.open(secret)["token"])
        except WalkRefused as refused:
            results.append(refused)

    threads = [threading.Thread(target=show) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(type(r).__name__ for r in results) == ["WalkRefused", "str"]


def test_only_its_buyer_can_make_a_pass(stage: Stage) -> None:
    stage.finish()
    stage.step_inside()
    ready = next(m for m in reversed(stage.bench.tg.bot_messages(ALICE)) if m.buttons())
    data = ready.buttons()[0]["callback_data"]
    stage.bench.say(BOB, BOB, "/start")
    stage.bench.pump()
    theirs = stage.bench.last(BOB)
    stage.bench.tg.user_taps(BOB, BOB, theirs.message_id, data)
    stage.bench.pump()
    assert stage.said(BOB).startswith("That scene is no longer here to open")
    assert not any("url" in b for m in stage.bench.tg.bot_messages(BOB) for b in m.buttons())


# -- nothing is taken for a scene that does not play ---------------------------------------------


def test_a_scene_that_never_begins_costs_its_player_nothing_and_can_be_opened_again(
    stage: Stage,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    first = stage.walks.enter(page)["session"]
    stage.pass_time(45, page=page)  # the page is there, and nothing ever plays
    walk = stage.walk(READY)
    assert stage.video.sessions[first]["ended"]["message"] == "it never began"
    assert walk.tries == 1 and stage.left(ALICE, "walks") == 2
    assert stage.booked()[0][2] == 0  # booked as a cost to the game, and as nothing played
    assert stage.said().startswith("The scene did not start. Nothing was taken for it")
    # The same page asks again, and gets a scene of its own again.
    second = stage.walks.enter(page)["session"]
    assert second != first and stage.walk(ENTERED).tries == 2
    stage.pass_time(45, page=page)
    stage.walks.enter(page)
    stage.pass_time(45, page=page)
    assert stage.walk(FAILED).tries == 3 and stage.left(ALICE, "walks") == 2
    assert stage.said().startswith("The scene would not start, three times over")
    with pytest.raises(WalkRefused):
        stage.walks.enter(page)
    assert len(stage.booked()) == 3 and not stage.video.open_sessions()


# -- a scene that does not play says how far it got ----------------------------------------------


def test_a_page_says_how_far_it_got_and_that_is_all_it_may_say(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    stage.walks.beat(page, at="ready")
    assert (stage.walk().page_step, stage.walk().page_why) == ("ready", "")
    # A step from the list and a short code: nothing a browser makes up is written down.
    stage.walks.beat(page, at="<script>alert(1)</script>", why="x")
    assert stage.walk().page_step == "ready"
    stage.walks.beat(page, at="armed", why="DROP TABLE walks; --")
    assert (stage.walk().page_step, stage.walk().page_why) == ("armed", "")
    stage.walks.beat(page, at=7, why=["no_image"])
    assert stage.walk().page_step == "armed"
    stage.walks.beat(page, at="armed", why="no_image")
    assert stage.walk().page_why == "no_image"
    # A page that gives up says where it had got to as it leaves.
    stage.clock.advance(12)
    stage.walks.leave(page, at="started", why="TRANSPORT_ERROR")
    walk = stage.walk(READY)
    assert (walk.page_step, walk.page_why) == ("started", "TRANSPORT_ERROR")
    failed = stage.svc.db.query("SELECT props FROM events WHERE name = 'walk.failed'")[-1]
    said = json.loads(failed["props"])
    assert (said["page"], said["why"]) == ("started", "TRANSPORT_ERROR")
    # A new start begins with nothing said.
    stage.walks.enter(page)
    assert stage.walk(ENTERED).page_step is None and stage.walk().page_why is None


def test_a_scene_its_page_is_showing_is_given_time_for_the_vendors_recording(
    stage: Stage,
) -> None:
    # The game believes a scene has begun when the vendor's recording shows it, and the
    # recording runs behind the picture. Any scene not yet recorded was ended forty seconds
    # after it was started, whoever was watching it.
    page = stage.walks.open(stage.ready())["token"]
    session = stage.walks.enter(page)["session"]
    stage.pass_time(35, page=page)
    stage.walks.beat(page, live=True, at="picture")  # a picture is on the page at 35 seconds
    stage.pass_time(10, page=page)  # 45: past the forty, and the record shows nothing yet
    assert stage.walk(ENTERED).session_id == session and stage.left(ALICE, "walks") == 2
    stage.video.play(session, 5.0)  # now the vendor's recording shows it
    stage.pass_time(5, page=page)
    assert stage.walk(LIVE).live_at is not None
    assert stage.left(ALICE, "walks") == 1  # and only now is anything taken
    started = stage.svc.db.query("SELECT props FROM events WHERE name = 'walk.started'")[-1]
    assert json.loads(started["props"])["behind"] == 15.0  # the record ran this far behind


def test_a_page_cannot_hold_a_scene_by_its_own_word_past_the_wait_for_the_recording(
    stage: Stage,
) -> None:
    page = stage.walks.open(stage.ready())["token"]
    session = stage.walks.enter(page)["session"]
    stage.pass_time(20, page=page)
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(25, page=page)  # 45: thirty seconds from its first picture are not up
    stage.walk(ENTERED)
    stage.pass_time(10, page=page)  # 55: they are, and the vendor recorded nothing
    walk = stage.walk(READY)
    assert stage.video.sessions[session]["ended"]["message"] == "it never began"
    assert stage.left(ALICE, "walks") == 2  # nothing is taken on a page's word alone
    assert (walk.page_step, walk.vendor_state) == ("picture", "ACTIVE")


def test_a_page_says_what_its_buttons_did_in_one_form_and_no_other(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    assert stage.walk().page_did is None
    did = "dash,jump,crouch,attack|Attack=3,Jump=1|10010001=3"
    stage.walks.beat(page, live=True, at="picture", did=did)
    assert stage.walk().page_did == did
    # Anything in another form is dropped, and what was written stands.
    for made_up in ("<script>", "attack|Attack=3", "attack|Attack=3|x=1|more", "a|Attack=many|",
                    "attack|Attack=1234|", ",".join(["attack"] * 13) + "||", 7, ["attack||"],
                    "attack|Attack=1;DROP TABLE walks|"):  # fmt: skip
        stage.walks.beat(page, live=True, at="picture", did=made_up)
        assert stage.walk().page_did == did, made_up
    # A world that never said what it could do, one that listed nothing, and one whose list
    # was not words, are each said in their own way.
    for said in ("~||", "-||", "?,?||", "~|Jump=2|unknown=1"):
        stage.walks.beat(page, live=True, at="picture", did=said)
        assert stage.walk().page_did == said
    # Last may come what the page noted of the scene itself: how its sound stood, and when a
    # directed scene showed its act. Each has its own few forms, in that order, and no other.
    for noted in ("~|||sound=none", "-|||sound=came", "attack|Attack=1|x=2|sound=on,shown=12-16",
                  "~|||sound=off,shown=?", "~|||shown=0-4", "-||unknown=1|shown=?",
                  "~|||held=pause", "~|||sound=on,held=no", "~|||shown=?,held=pause",
                  "~|||shown=12-16,mark=executed", "~|||mark=pending,held=pause",
                  "-||x=1|sound=none,shown=3-7,mark=un_known,held=stuck"):  # fmt: skip
        stage.walks.beat(page, live=True, at="picture", did=noted)
        assert stage.walk().page_did == noted
    for made_up in ("~|||", "~|||sound=loud", "~|||shown=12-16,sound=on", "~|||sound=on,sound=off",
                    "~|||shown=1234-1238", "~|||shown=12", "~|||sound=on|more", "~|||sound=on,",
                    "~|||sound=on,shown=12-16,x=1", "~|||heard=yes", "~||| sound=on",
                    "~|||held=yes", "~|||held=pause,sound=on", "~|||held=pause,held=no",
                    "~|||mark=EXECUTED", "~|||mark=", "~|||mark=two words", "~|||mark=done.",
                    "~|||mark=" + "a" * 17, "~|||held=pause,mark=done", "~|||mark=a,shown=1-2",
                    "~|||sound", "~|||=on", "~|||sound=", "~||||sound=on",
                    "~|sound=on"):  # fmt: skip
        stage.walks.beat(page, live=True, at="picture", did=made_up)
        assert stage.walk().page_did == noted, made_up
    # It is said once more as the page leaves.
    stage.clock.advance(12)
    stage.walks.leave(page, at="started", why="TRANSPORT_ERROR", did="attack|Attack=4|")
    assert stage.walk(READY).page_did == "attack|Attack=4|"
    # The same scene begun again starts with nothing said of its buttons.
    stage.walks.enter(page)
    assert stage.walk(ENTERED).page_did is None


def test_a_scene_that_played_says_what_its_buttons_did(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    stage.video.play(stage.walk().session_id, 5.0)
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(20, page=page)
    stage.walks.leave(page)
    # A page that said nothing of its buttons: the line is as it was.
    plain = recent(stage.svc.db)[0]
    assert plain.endswith(f"at the vendor, ${stage.walk(DONE).cost_usd:.2f}.")
    told = {
        "dash,jump,crouch,attack|Attack=3,Jump=1,open_close_door=2|10010001=3,unknown=1": (
            " Its world listed dash, jump, crouch, attack; pressed: Attack 3 times, Jump once, "
            "open_close_door twice; the model refused 3 times (10010001), once (unknown)."
        ),
        "attack||": " Its world listed attack; no button was pressed.",
        "~|Attack=1|": " Its world never said what it could do; pressed: Attack once.",
        "-||": " Its world listed no actions; no button was pressed.",
        # Whatever is in the row that is not in the one form is not read out.
        "attack|<b>|": "",
    }
    for did, words in told.items():
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET page_did = ?", (did,))
        assert recent(stage.svc.db)[0] == plain + words, did
    # And it is said by the page itself, as it leaves a scene that played.
    again = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(again)
    stage.video.play(stage.walk(ENTERED).session_id, 5.0)
    stage.walks.beat(again, live=True, at="picture")
    stage.pass_time(20, page=again)
    stage.walks.leave(again, did="attack|Attack=2|")
    assert recent(stage.svc.db)[0].endswith(" Its world listed attack; pressed: Attack twice.")
    # How its sound stood is said after its buttons, in the words for what a page can know:
    # the sound is played by the vendor's code, and a browser does not say when it kept it.
    buttons = " Its world never said what it could do; no button was pressed."
    heard = {
        "none": " No sound reached its page.",
        "came": (
            " A sound track reached its page, and nobody touched the page after that: some"
            " browsers keep a scene silent until its page is touched."
        ),
        "on": " It had sound.",
        "off": " It had sound, and its player turned it off.",
    }
    assert heard == SOUNDS
    for sound, words in heard.items():
        with stage.svc.db.tx() as conn:
            conn.execute("UPDATE walks SET page_did = ?", (f"~|||sound={sound}",))
        assert recent(stage.svc.db)[0].endswith(f"{buttons}{words}"), sound
    # A world's page notes no time for an act: it has none. Only its sound is said.
    with stage.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET page_did = ?", ("attack|Attack=1||sound=on,shown=3-7",))
    assert recent(stage.svc.db)[0].endswith(
        " Its world listed attack; pressed: Attack once. It had sound."
    )
    with stage.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET page_did = ?", ("attack|Attack=1||shown=3-7",))
    assert recent(stage.svc.db)[0].endswith(" Its world listed attack; pressed: Attack once.")


def test_what_became_of_the_last_scenes_is_said_in_a_line_each(stage: Stage) -> None:
    assert recent(stage.svc.db) == []
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    assert recent(stage.svc.db)[0].endswith("a player's scene: running now.")
    stage.walks.beat(page, at="started", why="TRANSPORT_ERROR")
    stage.pass_time(45, page=page)
    line = recent(stage.svc.db)[0]
    assert ("did not play. The model began, and no picture reached the page (TRANSPORT_ERROR). "
            "1 start, 40 seconds at the vendor, $0.28, booked to the game and not to the "
            "player.") in line  # fmt: skip
    # A page that said nothing: what the vendor saw is all there is to go on.
    stage.walks.enter(page)
    stage.pass_time(45)
    line = recent(stage.svc.db)[0]
    assert "Its page never said it had reached the scene; the vendor had it running." in line
    assert "2 starts in all, 65 seconds at the vendor" in line  # forty, and twenty-five
    # One that plays.
    stage.walks.enter(page)
    session = stage.walk(ENTERED).session_id
    stage.video.play(session, 5.0)
    stage.walks.beat(page, live=True, at="picture")
    stage.pass_time(20, page=page)
    stage.walks.leave(page)
    line = recent(stage.svc.db)[0]
    cost = stage.walk(DONE).cost_usd
    assert line.endswith(
        f"a player's scene: played. 3 starts in all, 85 seconds at the vendor, ${cost:.2f}."
    )
    # Safe to paste: nobody's id, no session's name, no page's token.
    walk = stage.walk()
    for secret in (walk.id, walk.player_id, walk.table_id, walk.campaign_id, session, page):
        assert secret and secret not in line


def _rehearse(stage: Stage) -> tuple[Rehearsal, list[dict[str, Any]]]:
    booked: list[dict[str, Any]] = []
    shown = rehearse(stage.svc.db, stage.clock, stage.walks.config, stage.reactor,
                     lambda **row: booked.append(row))  # fmt: skip
    return shown, booked


def test_the_games_own_half_of_a_scene_is_run_with_nobody_watching(stage: Stage) -> None:
    shown, booked = _rehearse(stage)
    assert shown.ok and shown.done == (
        "the still was handed to the vendor",
        "a token was made",
        "a scene was started with the token",
        "the token read its own scene",
        "the model ran its three steps and stopped",
        "the vendor's recording shows it playing",
    )
    # The token was used as itself, which could not be done where the game was built: the
    # scene was started by it and not by the account's key, and it read the scene back.
    (session,) = stage.video.sessions.values()
    assert session["by"] in stage.video.tokens and session["by"] != stage.reactor._key
    assert session["steps"] == 3 and session["state"] == "CLOSED"
    # It is given its words and its picture, and told to begin, before anyone could watch.
    told = [command["command"] for command in session["starting"]["commands"]]
    assert told == ["set_image", "start"] and session["starting"]["state"]["prompt"]
    # It is booked once, and written down as a run of the game's own: the day's count
    # beside the vendor's still agrees.
    assert len(booked) == 1 and booked[0]["ok"] is True
    assert booked[0]["cost_usd"] == shown.cost_usd == round(shown.seconds * 0.007, 6)
    run = stage.svc.db.query_one("SELECT * FROM vendor_runs")
    assert run is not None and run["what"] == "rehearsal" and run["closed"] == 1
    assert run["seconds"] == shown.seconds > 0
    day = datetime.fromtimestamp(stage.clock.now(), tz=UTC).date()
    assert stage.walks.audit(day)["drift"] == []
    assert stage.walks.orphans() == 0 and not stage.video.open_sessions()


def test_a_rehearsal_says_which_step_failed_and_what_the_vendor_answered(stage: Stage) -> None:
    stage.video.funds = False
    shown, booked = _rehearse(stage)
    assert not shown.ok and shown.failed == "start a scene with that token"
    assert shown.answer.startswith("402") and booked == []
    assert shown.done == ("the still was handed to the vendor", "a token was made")
    assert stage.svc.db.query("SELECT 1 FROM vendor_runs") == []
    stage.video.funds = True
    # The step that was never run for real until the maker's own machine: a token, as itself.
    stage.video.token_starts = False
    shown, booked = _rehearse(stage)
    assert shown.failed == "start a scene with that token" and shown.answer.startswith("403")
    stage.video.token_starts = True
    # The model will not take what it was given: no scene would play, so this is a failure.
    stage.video.moderates = True
    shown, booked = _rehearse(stage)
    assert shown.failed == "have the model take its picture and its words"
    assert shown.answer.startswith("MODERATED") and booked[0]["ok"] is False
    stage.video.moderates = False
    # What was not seen in time is said, and stops nothing: how long the vendor takes over
    # these was never measured, and a wrong guess must not keep the maker from trying a scene.
    stage.video.stalls = True  # a run that does not finish is ended, and what it ran is booked
    shown, booked = _rehearse(stage)
    assert shown.ok and shown.done[-1] == "the token read its own scene"
    assert shown.doubts == (
        "the model had not finished its three steps after 45 seconds (the vendor had the "
        "scene as ACTIVE), so it was ended",
    )
    assert not stage.video.open_sessions() and booked[0]["cost_usd"] > 0
    stage.video.stalls = False
    stage.video.blank = True  # a recording that has not appeared
    shown, booked = _rehearse(stage)
    assert shown.ok and shown.done[-1] == "the model ran its three steps and stopped"
    assert shown.doubts[0].startswith("the vendor's recording had not shown the scene 30 seconds")
    stage.video.blank = False
    # A model that keeps no recording is no doubt at all: there the page's word is taken.
    stage.video.records = False
    shown, booked = _rehearse(stage)
    assert shown.ok and shown.doubts == ()
    assert shown.done[-1].startswith("the model keeps no recording")
    # Whatever happened, nothing was left running and every run is written down as closed.
    assert not stage.video.open_sessions()
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM vendor_runs WHERE closed = 0") == 0
    # With the vendor away, it says so at the first step.
    stage.video.down = True
    shown, booked = _rehearse(stage)
    assert shown.failed == "hand the vendor the still" and shown.done == () and booked == []


class _Beside:
    """The game's clock, with the running game's own sweep for runs nothing holds made at
    every wait: what a rehearsal meets when it is run beside a game that is up."""

    def __init__(self, stage: Stage, on_sleep: Any = None) -> None:
        self.stage, self.on_sleep, self.swept = stage, on_sleep, 0

    def now(self) -> float:
        return self.stage.clock.now()

    def monotonic(self) -> float:
        return self.stage.clock.monotonic()

    def sleep(self, seconds: float) -> None:
        if self.on_sleep is not None:
            self.on_sleep()
        self.stage.clock.sleep(seconds)
        self.swept += self.stage.walks.orphans()


def test_a_rehearsal_in_progress_is_not_taken_for_a_run_nothing_holds(stage: Stage) -> None:
    # The rehearsal is the maker's command, run beside the game, and its run has no scene
    # to name it. The game's sweep looks every twenty seconds for exactly that. It would
    # have ended the rehearsal half-way and booked it a second time, as a run gone astray.
    beside = _Beside(stage)
    booked: list[dict[str, Any]] = []
    shown = rehearse(stage.svc.db, beside, stage.walks.config, stage.reactor,
                     lambda **row: booked.append(row))  # fmt: skip
    assert shown.ok and shown.doubts == () and beside.swept == 0
    assert shown.done[-1] == "the vendor's recording shows it playing"
    (session,) = stage.video.sessions.values()
    assert session["ended"]["reason"] == "STOPPED"  # it ran its steps: nobody cut it short
    assert len(booked) == 1
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM usage_ledger WHERE idem LIKE 'orphan:%'") == 0


def test_a_rehearsal_that_is_stopped_half_way_leaves_nothing_running_and_is_booked(
    stage: Stage,
) -> None:
    def stopped() -> None:
        raise KeyboardInterrupt  # the maker presses Ctrl+C while it waits

    booked: list[dict[str, Any]] = []
    with pytest.raises(KeyboardInterrupt):
        rehearse(stage.svc.db, _Beside(stage, stopped), stage.walks.config, stage.reactor,
                 lambda **row: booked.append(row))  # fmt: skip
    assert not stage.video.open_sessions() and len(booked) == 1
    run = stage.svc.db.query_one("SELECT * FROM vendor_runs")
    assert run is not None and run["closed"] == 1


def test_a_rehearsal_the_games_sweep_has_closed_is_not_booked_a_second_time(
    stage: Stage,
) -> None:
    # A rehearsal that hangs for minutes (a vendor that barely answers) is, to the game's
    # sweep, a command that died. The sweep ends and books it. When the rehearsal comes
    # back to tidy up, there is nothing left of it to book.
    def hang() -> None:
        stage.clock.advance(200)

    beside = _Beside(stage, hang)
    booked: list[dict[str, Any]] = []
    rehearse(stage.svc.db, beside, stage.walks.config, stage.reactor,
             lambda **row: booked.append(row))  # fmt: skip
    assert beside.swept == 1 and booked == []
    rows = stage.svc.db.query("SELECT idem FROM usage_ledger WHERE kind = 'walk'")
    assert len(rows) == 1 and rows[0]["idem"].startswith("orphan:")
    assert not stage.video.open_sessions()


def test_a_rehearsal_whose_command_died_is_ended_and_booked_once_by_the_game(
    stage: Stage,
) -> None:
    # A command that is killed outright can clean up nothing. Its run is written down the
    # moment it starts, so the game's sweep finds it, once it is older than a rehearsal
    # can be, and does what the command would have done.
    token = stage.reactor.mint_token(WALK_MODEL, lasts=600, session_seconds=600)
    left = stage.reactor.create_session(WALK_MODEL, token=token)
    with stage.svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO vendor_runs (session_id, model, what, made_at) "
            "VALUES (?, ?, 'rehearsal', ?)",
            (left.id, WALK_MODEL, stage.clock.now()),
        )
    stage.clock.advance(60)
    assert stage.walks.orphans() == 0 and stage.video.open_sessions() == [left.id]
    stage.clock.advance(130)
    assert stage.walks.orphans() == 1 and not stage.video.open_sessions()
    rows = stage.svc.db.query("SELECT budget, cost_usd, idem FROM usage_ledger WHERE kind = 'walk'")
    assert [(row["budget"], row["idem"]) for row in rows] == [("media_tests", f"orphan:{left.id}")]
    assert stage.walks.orphans() == 0  # and it is not found a second time


def test_after_three_starts_that_came_to_nothing_none_is_made_until_tomorrow(stage: Stage) -> None:
    """Each start holds a place at the vendor, which the game pays for and the player does
    not. On a connection that cannot carry the picture they would go on for ever."""
    page = stage.walks.open(stage.ready())["token"]
    for _ in range(3):
        stage.walks.enter(page)
        stage.pass_time(45, page=page)
    stage.walk(FAILED)
    assert stage.walks.misses_today(stage.player()) == 3
    written = len(stage.asked)

    said = stage.step_inside()

    assert said.startswith("A scene would not start for you three times today")
    assert "try again tomorrow" in said
    # Nothing was built for a scene that would not have started: no writer, no still.
    assert len(stage.asked) == written and len(stage.walks._where("1 = 1")) == 1
    assert stage.left(ALICE, "walks") == 2
    # Tomorrow it is asked for again, and made.
    stage.clock.advance(86_400)
    assert stage.step_inside().startswith("🌄 Your scene from The Drowned Light is ready")


def test_a_scene_still_good_is_kept_through_the_day_its_player_ran_out_of_starts(
    stage: Stage,
) -> None:
    from dataclasses import replace

    stage.walks.config = replace(stage.walks.config, misses_a_day=2)
    page = stage.walks.open(stage.ready())["token"]
    for _ in range(2):
        stage.walks.enter(page)
        stage.pass_time(45, page=page)
    stage.walk(READY)  # it has a try left of its own

    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page)

    assert (refused.value.code, refused.value.status) == ("not_today", 429)
    assert "yours is kept" in refused.value.words
    assert not stage.video.open_sessions() and len(stage.booked()) == 2
    stage.clock.advance(86_400)
    assert stage.walks.enter(page)["status"] == "go"


def test_the_makers_own_test_scene_is_not_counted_against_anyone(stage: Stage) -> None:
    from dataclasses import replace

    stage.walks.config = replace(stage.walks.config, misses_a_day=1)
    for _ in range(2):
        page = stage.walks.open(stage.walks.try_it().split("#", 1)[1])["token"]
        stage.walks.enter(page)
        stage.pass_time(45, page=page)
    assert len(stage.booked()) == 2


def test_two_looks_that_find_a_scene_over_in_the_same_moment_close_it_once(stage: Stage) -> None:
    """A page that leaves and the watcher's own look can both find the scene over. On a
    real run both said so: the same ending was written down twice."""
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page)
    held = stage.walk(ENTERED)  # the scene as both looks saw it, before either closed it
    stage.video.close(go["session"], "USER_REQUEST", "its player left")
    over = stage.reactor.session(go["session"])

    stage.walks._close(held, over)
    stage.walks._close(held, over)
    stage.bench.pump()

    assert stage.walk(READY).tries == 1 and len(stage.booked()) == 1
    ended = stage.svc.db.scalar("SELECT COUNT(*) FROM events WHERE name = 'walk.failed'")
    assert ended == 1
    told = [m.text for m in stage.bench.tg.bot_messages(ALICE) if not m.media]
    assert sum(1 for text in told if text.startswith("The scene did not start")) == 1


def test_a_page_that_asks_twice_at_once_starts_one_scene(stage: Stage) -> None:
    """A second tap, or a reload, while the first ask is still at the vendor. The second
    ask used to start a scene of its own: the first played on at the vendor to the
    vendor's limit, with nothing to end it and nothing to book it."""
    page = stage.walks.open(stage.ready())["token"]
    answers: list[dict[str, Any]] = []
    create = stage.reactor.create_session
    second: list[threading.Thread] = []

    def slow(*args: Any, **kwargs: Any) -> Any:
        if not second:  # the first ask is at the vendor: the second arrives now
            second.append(threading.Thread(target=lambda: answers.append(stage.walks.enter(page))))
            second[0].start()
            second[0].join(0.3)  # it waits its turn behind the first, and is not done
        return create(*args, **kwargs)

    stage.reactor.create_session = slow  # type: ignore[method-assign]
    answers.append(stage.walks.enter(page))
    second[0].join(10)

    assert len(answers) == 2 and answers[0]["status"] == answers[1]["status"] == "go"
    assert answers[0]["session"] == answers[1]["session"]
    assert len(stage.video.sessions) == 1 and stage.walk(ENTERED).tries == 1
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM vendor_runs") == 1


def test_a_scene_taken_from_its_page_while_it_was_being_started_is_ended_and_booked(
    stage: Stage,
) -> None:
    """A newer link is made in the moment the scene is being started for the older page.
    What was started is ended at once and booked to the game, and to no player."""
    page = stage.walks.open(stage.ready())["token"]
    create = stage.reactor.create_session
    newer: list[str] = []

    def taken(*args: Any, **kwargs: Any) -> Any:
        made = create(*args, **kwargs)
        if not newer:
            newer.append(stage.walks.pass_for(stage.walk(READY)))
        stage.clock.advance(3)
        return made

    stage.reactor.create_session = taken  # type: ignore[method-assign]
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page)
    assert refused.value.code == "signed_out"

    assert stage.video.open_sessions() == [] and len(stage.video.sessions) == 1
    run = stage.svc.db.query_one("SELECT * FROM vendor_runs")
    assert run is not None and run["closed"] == 1 and run["seconds"] == 3.0
    row = stage.svc.db.query_one("SELECT * FROM usage_ledger WHERE kind = 'walk'")
    assert row is not None and row["idem"].startswith("orphan:") and row["player_id"] is None
    assert round(row["cost_usd"], 4) == 0.021 and row["ok"] == 0
    assert stage.walks.misses_today(stage.player()) == 0  # it is nobody's start gone wrong
    assert stage.walk(READY).tries == 0
    # The newer link is good, and its scene plays.
    fresh = stage.walks.open(newer[0].split("#", 1)[1])["token"]
    go = stage.walks.enter(fresh)
    stage.video.play(go["session"], 5.0)
    stage.walks.tick()
    stage.walk(LIVE)


def test_no_pass_is_made_for_a_scene_that_has_begun(stage: Stage) -> None:
    """A new pass signs the old page out. Made for a scene already running, it would leave
    that scene with no page to end it."""
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    assert stage.walks.pass_for(stage.walk(ENTERED)) == ""
    assert stage.walks.beat(page)["status"] == "live"  # its page still holds it
    stage.bench.tap_label(ALICE, ALICE, "Step inside")
    assert stage.said().endswith("is open now, in your browser.")


def test_a_look_that_finds_it_playing_after_its_page_left_marks_and_takes_nothing(
    stage: Stage,
) -> None:
    """The watcher reads a scene, asks the vendor, and in that moment the page leaves and
    the scene is closed as one that never played. The watcher's look then found the
    recording and marked the scene playing: paid for, and held as running for good with
    nothing at the vendor."""
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page)
    held = stage.walk(ENTERED)
    playing = stage.walks._playing

    def meanwhile(walk: Any) -> bool:
        found = playing(walk)
        stage.video.close(go["session"], "USER_REQUEST", "its player left")
        stage.walks._close(held, stage.reactor.session(go["session"]))
        return found

    stage.video.play(go["session"], 5.0)
    stage.walks._playing = meanwhile  # type: ignore[method-assign]
    stage.walks._watch(held)
    stage.walks._playing = playing  # type: ignore[method-assign]
    stage.bench.pump()

    walk = stage.walk(READY)
    assert walk.live_at is None and walk.session_id is None and walk.tries == 1
    assert stage.left(ALICE, "walks") == 2  # nothing was taken
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM events WHERE name = 'walk.started'") == 0
    assert stage.booked() == [(0.0, 0.0, 0)] and stage.walks.tick() == 0


def test_a_scene_is_closed_by_what_is_true_of_it_and_not_by_what_its_caller_saw(
    stage: Stage,
) -> None:
    """The page leaves having read the scene before the watcher saw it play. Closed by the
    page's old copy, a scene that played and was paid for was booked as one that never
    began."""
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page)
    before = stage.walk(ENTERED)  # as the page's leaving read it
    stage.video.play(go["session"], 5.0)
    stage.walks.tick()  # the watcher sees it play: it is paid for
    stage.walk(LIVE)
    assert stage.left(ALICE, "walks") == 1
    stage.clock.advance(10)
    stage.video.close(go["session"], "USER_REQUEST", "its player left")

    stage.walks._close(before, stage.reactor.session(go["session"]))
    stage.bench.pump()

    assert stage.walk(DONE).seconds == 10 and stage.booked() == [(0.07, 10.0, 1)]
    assert stage.left(ALICE, "walks") == 1
    assert stage.said().startswith("You are back")


def test_a_run_at_the_vendor_that_nothing_holds_is_ended_and_booked(stage: Stage) -> None:
    """There should be none. If there is one, it is found within the half minute, ended,
    and booked to the game, so the day's count beside the vendor's still agrees."""
    lost = stage.reactor.create_session(WALK_MODEL)
    now = stage.clock.now()
    with stage.svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO vendor_runs (session_id, model, what, walk_id, made_at) "
            "VALUES (?, ?, 'walk', 'wk_gone', ?)",
            (lost.id, WALK_MODEL, now),
        )
    stage.clock.advance(30)
    stage.walks.tick()

    assert stage.video.sessions[lost.id]["ended"]["message"] == "nothing holds it"
    run = stage.svc.db.query_one("SELECT * FROM vendor_runs WHERE session_id = ?", (lost.id,))
    assert run is not None and run["closed"] == 1 and run["seconds"] == 30.0
    assert stage.booked() == [(0.21, 30.0, 0)]
    row = stage.svc.db.query_one("SELECT * FROM usage_ledger WHERE kind = 'walk'")
    assert row is not None and row["player_id"] is None and row["idem"] == f"orphan:{lost.id}"
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM events WHERE name = 'walk.orphan'") == 1
    stage.clock.advance(60)
    stage.walks.tick()
    assert len(stage.booked()) == 1  # once


def test_a_scene_that_is_held_and_a_cutscene_still_being_made_are_not_taken_for_lost(
    stage: Stage,
) -> None:
    page, session = stage.playing()
    clip = stage.reactor.create_session("reactor/helios")
    with stage.svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO vendor_runs (session_id, model, what, made_at) VALUES (?, ?, 'clip', ?)",
            (clip.id, "reactor/helios", stage.clock.now()),
        )
    assert stage.walks.orphans() == 0
    assert sorted(stage.video.open_sessions()) == sorted([session, clip.id])
    # Half an hour on, nobody can still be making that cutscene: its run is ended, and
    # booked at what the vendor says it ran, which is what the vendor will bill.
    stage.walks.leave(page)
    stage.clock.advance(1900)
    assert stage.walks.orphans() == 1 and stage.video.open_sessions() == []
    booked = "SELECT * FROM usage_ledger WHERE idem = ?"
    row = stage.svc.db.query_one(booked, (f"orphan:{clip.id}",))
    assert row is not None and row["kind"] == "video" and row["model"] == "reactor/helios"
    assert row["units"] == 1900.0 and round(row["cost_usd"], 4) == round(1900 * 0.0017, 4)


def test_a_lost_run_waits_for_a_vendor_that_cannot_be_reached_and_is_booked_in_the_end(
    stage: Stage,
) -> None:
    lost = stage.reactor.create_session(WALK_MODEL)
    with stage.svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO vendor_runs (session_id, model, what, made_at) VALUES (?, ?, 'walk', ?)",
            (lost.id, WALK_MODEL, stage.clock.now()),
        )
    stage.video.down = True
    stage.clock.advance(60)
    assert stage.walks.orphans() == 0 and stage.booked() == []
    stage.clock.advance(300)  # past the vendor's own limit: it has ended it by now
    assert stage.walks.orphans() == 1
    assert stage.booked() == [(1.12, 160.0, 0)]


def test_where_the_vendor_keeps_no_recording_the_pages_word_is_what_there_is(stage: Stage) -> None:
    stage.video.records = False
    page = stage.walks.open(stage.ready())["token"]
    stage.walks.enter(page)
    stage.walks.tick()
    stage.walk(ENTERED)
    stage.walks.beat(page, live=True)
    stage.walks.tick()
    stage.walk(LIVE)
    assert stage.left(ALICE, "walks") == 1


# -- it ends at its time, however the page behaves -----------------------------------------------


def test_a_page_that_goes_quiet_has_its_scene_ended(stage: Stage) -> None:
    _, session = stage.playing()
    stage.pass_time(25)  # no word from the page
    assert stage.video.sessions[session]["ended"]["message"] == "its page went away"
    assert stage.walk(DONE).seconds <= 30


def test_a_player_who_leaves_ends_the_scene_at_once(stage: Stage) -> None:
    page, session = stage.playing()
    stage.clock.advance(12)
    assert stage.walks.leave(page) == {"ok": True}
    assert stage.video.sessions[session]["ended"]["message"] == "its player left"
    assert stage.walk(DONE).seconds == 12 and stage.booked() == [(0.084, 12.0, 1)]
    assert stage.walks.beat(page) == {"status": "over", "left": 0}


def test_a_page_that_lies_about_when_it_began_gains_nothing(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    go = stage.walks.enter(page)
    stage.video.play(go["session"], 5.0)
    stage.walks.tick()  # the recording shows it playing; the page has said nothing
    stage.walk(LIVE)
    # It is ended ninety seconds from when it was seen to play, whatever the page says.
    stage.pass_time(86, page=page)
    stage.walk(LIVE)
    stage.pass_time(6, page=page)
    assert stage.walk(DONE).seconds <= 96


def test_an_engine_that_restarts_mid_scene_picks_it_up_and_ends_it_on_time(stage: Stage) -> None:
    page, session = stage.playing()
    stage.pass_time(30, page=page)
    again = Walks(stage.studio, stage.reactor, site=SITE)  # the engine has come back
    stage.walks = again
    stage.pass_time(62, page=page)
    assert stage.video.sessions[session]["ended"]["message"] == "its time was up"
    assert stage.walk(DONE).seconds <= 96


def test_with_the_engine_down_the_vendor_ends_the_scene_by_itself(stage: Stage) -> None:
    _, session = stage.playing()
    stage.clock.advance(400)  # nobody is looking
    stage.walks.tick()
    ended = stage.video.sessions[session]
    assert ended["ended"]["reason"] == "MAX_DURATION_EXCEEDED"
    assert stage.walk(DONE).ended_reason == "MAX_DURATION_EXCEEDED"
    assert stage.booked()[0][1] == 400.0  # booked at what the vendor counted


def test_a_vendor_that_cannot_be_read_is_asked_again_and_given_up_on_only_long_after(
    stage: Stage,
) -> None:
    _, session = stage.playing()
    stage.video.down = True
    stage.clock.advance(60)
    stage.walks.tick()
    stage.walk(LIVE)  # not known to be over: it is asked again
    stage.clock.advance(300)
    stage.walks.tick()
    assert stage.walk(DONE).ended_reason == "unknown"
    assert stage.booked()[0][1] <= 160 + 300  # at most what the vendor's own limit allows


# -- the line ------------------------------------------------------------------------------------


def test_scenes_beyond_the_places_free_wait_in_order(stage: Stage) -> None:
    stage.video.quota = 3
    stage.walks.refresh(force=True)
    assert stage.walks.places() == 2  # the vendor's own limit, less one
    pages = []
    for _ in range(4):
        secret = stage.walks.try_it().split("#", 1)[1]
        pages.append(stage.walks.open(secret)["token"])
    assert [stage.walks.enter(p)["status"] for p in pages[:2]] == ["go", "go"]
    assert stage.walks.enter(pages[2]) == {"status": "wait", "ahead": 0, "again_in": 4}
    stage.clock.advance(2)
    assert stage.walks.enter(pages[3]) == {"status": "wait", "ahead": 1, "again_in": 4}
    stage.walks.leave(pages[0])
    # A place is free, and it is the one who has waited longest who gets it.
    assert stage.walks.enter(pages[3])["status"] == "wait"
    assert stage.walks.enter(pages[2])["status"] == "go"
    assert stage.walks.enter(pages[3])["status"] == "wait"
    stage.walks.leave(pages[1])
    assert stage.walks.enter(pages[3])["status"] == "go"
    # One who stops asking has left the line: nobody waits behind an empty place.
    late = stage.walks.open(stage.walks.try_it().split("#", 1)[1])["token"]
    gone = stage.walks.open(stage.walks.try_it().split("#", 1)[1])["token"]
    assert stage.walks.enter(gone)["status"] == "wait"
    stage.clock.advance(1)
    assert stage.walks.enter(late) == {"status": "wait", "ahead": 1, "again_in": 4}
    stage.clock.advance(15)
    stage.walks.leave(pages[2])
    assert stage.walks.enter(late)["status"] == "go"


def test_a_busy_vendor_is_a_wait_and_a_vendor_that_is_away_takes_nothing(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.video.busy = 1
    assert stage.walks.enter(page) == {"status": "wait", "ahead": 0, "again_in": 6}
    stage.video.down = True
    with pytest.raises(WalkRefused) as away:
        stage.walks.enter(page)
    assert away.value.code == "vendor_away" and away.value.status == 503
    walk = stage.walk(READY)
    assert walk.tries == 0 and stage.booked() == [] and stage.left(ALICE, "walks") == 2
    # Nor does a refusal that is not about money: it says nothing of the account.
    stage.video.down, stage.video.token_starts = False, False
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page)
    assert refused.value.code == "vendor_away"
    assert stage.svc.switches.get("walks") and not funds.dry(stage.svc)  # nothing was closed
    stage.video.token_starts = True
    assert stage.walks.enter(page)["status"] == "go"


def alarms(stage: Stage) -> list[dict[str, Any]]:
    rows = stage.svc.db.query("SELECT props FROM events WHERE name = 'alarm.raised' ORDER BY id")
    return [json.loads(row["props"]) for row in rows]


def test_an_account_with_no_credit_closes_scenes_and_the_maker_is_told_once(stage: Stage) -> None:
    """The owner's first scene was ended by the vendor because the game's account there
    had run dry, and after that nothing would start. The game went on offering scenes
    that "could not be started just now", and nobody was told."""
    page = stage.walks.open(stage.ready())["token"]
    stage.video.funds = False
    with pytest.raises(WalkRefused) as away:
        stage.walks.enter(page)
    # The player is told what they were always told, and nothing was taken.
    assert away.value.code == "vendor_away" and away.value.status == 503
    assert stage.walk(READY).tries == 0 and stage.booked() == []
    assert stage.left(ALICE, "walks") == 2
    # Nothing more can start there: scenes are closed, and it is written down.
    assert stage.svc.switches.get("walks") is False and funds.dry(stage.svc)
    assert alarms(stage) == [{"alarm": "vendor_funds", "where": "start"}]
    # The maker is told once, with the one thing to do.
    # The vendor gives that answer for three things, each put right another way, and does
    # not say which: all three are said, and not only the first.
    told = funds.tell(stage.svc)
    assert told == (
        "The video vendor refused to start a scene, answering that payment is required. "
        "Scenes to step into are closed, and a clip is made the short way, until that is put "
        "right. It gives that answer for three things and does not say which. The account "
        "has no credit left: add credit there. Or the key the game holds has reached a "
        "spending limit of its own, which adding credit does not lift: make a new key there "
        "and give it to the game with `paracosm walks on --again`. Or billing is not set up "
        "there yet: finish it. Then `paracosm walks on` opens scenes again."
    )
    assert funds.tell(stage.svc) is None
    # Found again before the maker has done anything, it is not written down again.
    funds.ran_dry(stage.svc, "clip")
    assert funds.tell(stage.svc) is None and len(alarms(stage)) == 1
    with pytest.raises(WalkRefused, match="not open"):
        stage.walks.enter(page)
    # The maker adds credit and opens scenes again: it is forgotten, and a scene starts.
    stage.video.funds = True
    assert funds.back(stage.svc) and not funds.dry(stage.svc) and not funds.back(stage.svc)
    stage.svc.switches.set("walks", True)
    assert stage.walks.enter(page)["status"] == "go"
    # So the next time is told anew, and says what found it out.
    funds.ran_dry(stage.svc, "clip")
    assert str(funds.tell(stage.svc)).startswith(
        "The video vendor refused to make a longer clip, answering that payment is required. "
    )
    assert alarms(stage)[-1] == {"alarm": "vendor_funds", "where": "clip"}
    assert funds.tell(stage.svc) is None and funds.dry(stage.svc)


def test_scenes_that_were_never_open_are_not_said_to_have_been_closed(stage: Stage) -> None:
    def closed_by_the_vendor() -> list[str]:
        rows = stage.svc.db.query("SELECT props FROM events WHERE name = 'ops.switch' ORDER BY id")
        found = [json.loads(row["props"]) for row in rows]
        return [str(one["reason"]) for one in found if one.get("by") == "vendor"]

    stage.svc.switches.set("walks", False, by="cli", reason="paracosm walks off")
    funds.ran_dry(stage.svc, "clip")
    assert closed_by_the_vendor() == []  # the maker's own closing stands as it was
    assert funds.back(stage.svc)
    stage.svc.switches.set("walks", True)
    funds.ran_dry(stage.svc, "clip")
    assert closed_by_the_vendor() == ["the video vendor asks to be paid"]
    assert stage.svc.switches.get("walks") is False


def test_scenes_rest_when_the_day_has_cost_enough(stage: Stage) -> None:
    page = stage.walks.open(stage.ready())["token"]
    stage.svc.ledger.record(budget="free_play", kind="walk", cost_usd=14.5)
    with pytest.raises(WalkRefused) as resting:
        stage.walks.enter(page)
    assert resting.value.code == "resting" and "kept" in resting.value.words
    assert stage.walk(READY).tries == 0 and not stage.video.sessions


# -- how it is paid for --------------------------------------------------------------------------


def test_a_scene_bought_on_its_own_is_spent_when_it_plays_and_one_refunded_is_not_opened(
    svc: Services, tmp_path: Path
) -> None:
    stage = Stage(svc, tmp_path)  # a Visitor: no plan
    stage.finish()
    assert stage.step_inside() == "no button"  # nothing to open one with, and none on sale
    stage.give_credit()
    stage.bench.say(ALICE, ALICE, "/saves")
    stage.bench.tap_label(ALICE, ALICE, "1. ")
    stage.bench.tap_label(ALICE, ALICE, "Step inside")
    assert stage.said().startswith("🌄 Your scene from The Drowned Light is ready")
    page = stage.walks.open(stage.secret())["token"]
    credit = stage.svc.allowances.credits(stage.player(), CREDIT)[0]
    assert stage.svc.allowances.revoke_credit(credit.id)  # its payment was refunded
    with pytest.raises(WalkRefused) as nothing:
        stage.walks.enter(page)
    assert nothing.value.code == "no_means" and not stage.video.sessions
    stage.give_credit()
    go = stage.walks.enter(page)
    assert stage.svc.allowances.unused(stage.player(), CREDIT) == 1
    stage.video.play(go["session"], 5.0)
    stage.walks.tick()
    assert stage.svc.allowances.unused(stage.player(), CREDIT) == 0


def test_one_scene_is_built_on_the_strength_of_one(stage: Stage, svc: Services) -> None:
    stage.plan(BOB, "resident")  # a plan with no scenes in it
    stage.finish(BOB)
    assert stage.step_inside(BOB) == "no button"
    stage.give_credit(BOB)
    stage.bench.say(BOB, BOB, "/saves")
    stage.bench.tap_label(BOB, BOB, "1. ")
    stage.bench.tap_label(BOB, BOB, "Step inside")
    assert stage.said(BOB).startswith("🌄 Your scene")
    assert stage.walks._means(stage.player(BOB), None) == ""  # the one credit is spoken for


def test_a_scene_cut_short_because_the_account_ran_dry_is_given_back_and_the_maker_told(
    stage: Stage,
) -> None:
    _, session = stage.playing()
    assert stage.left(ALICE, "walks") == 1
    stage.clock.advance(8)
    stage.video.close(session, "CREDIT_EXHAUSTION")
    stage.walks.tick()
    stage.bench.pump()
    # It is not the player's doing, or their loss.
    assert stage.walk(FAILED).ended_reason == "CREDIT_EXHAUSTION"
    assert stage.left(ALICE, "walks") == 2
    assert stage.said() == (
        "The scene was cut short by the video service, through no doing of yours. Nothing "
        "was taken for it."
    )
    assert stage.booked() == [(0.056, 8.0, 1)]  # the game still paid for those seconds
    # Nothing more will start there, so scenes are closed and the maker is told why.
    assert stage.svc.switches.get("walks") is False
    assert alarms(stage) == [{"alarm": "vendor_funds", "where": "scene"}]
    assert str(funds.tell(stage.svc)).startswith(
        "The video vendor ended a scene while it was playing: the game's account there has no"
    )


def test_a_scene_the_vendors_checker_stops_is_given_back(stage: Stage) -> None:
    page, session = stage.playing()
    assert stage.left(ALICE, "walks") == 1
    stage.walks.beat(page, live=True, at="picture", did="attack|Attack=1|")
    stage.clock.advance(8)
    stage.video.close(session, "MODERATED")
    stage.walks.tick()
    stage.bench.pump()
    assert stage.walk(FAILED).ended_reason == "MODERATED" and stage.left(ALICE, "walks") == 2
    # Its line says what its buttons had done by then, as one that played out does.
    line = recent(stage.svc.db)[0]
    assert "played, and the vendor's own checker stopped it." in line
    assert line.endswith(" Its world listed attack; pressed: Attack once.")
    assert stage.said().startswith("The scene was stopped by the video service's own checker")
    assert stage.booked() == [(0.056, 8.0, 1)]  # the game still paid for those seconds


# -- in a pilot, with nothing on sale -------------------------------------------------------------


@pytest.fixture
def pilot(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Stage]:
    """A pilot as the maker runs one: the doors closed, payments off, nobody on a plan that
    includes scenes, and two scenes a month put in the pilot's plan."""
    path = tmp_path / "pilot.toml"
    path.write_text(f'[access]\nmode = "allowlist"\nowner_telegram_id = {ALICE}\npilot_walks = 2\n')
    services = build_services(load_config(path, home=home), clock)
    services.identities.allow("telegram", BOB)
    yield Stage(services, tmp_path)
    services.close()


def test_in_a_pilot_everyone_let_in_is_offered_a_scene_with_payments_off(pilot: Stage) -> None:
    """Scenes belong to the top plan, which a pilot does not sell, and one bought on its
    own needs payments, which a pilot has off. On the maker's own machine scenes were open
    and nobody could be offered one, the maker included."""
    svc = pilot.svc
    assert not svc.sales.open_for_business() and not svc.catalogue.on_sale_now("walk")
    for user in (ALICE, BOB):  # the maker, and someone they let in
        assert pilot.left(user, "walks") == 2 and pilot.left(user, "premium_turns") > 0

    page, _ = pilot.playing(BOB)  # the button was there, and nothing was asked for
    assert pilot.walk(LIVE).means == "plan"
    assert pilot.left(BOB, "walks") == 1 and pilot.left(ALICE, "walks") == 2
    pilot.pass_time(120, page=page)
    pilot.walk(DONE)
    pilot.bench.say(BOB, BOB, "/plans")
    assert "Scenes to step into left: 1." in pilot.said(BOB)

    pilot.playing(BOB)
    assert pilot.left(BOB, "walks") == 0
    pilot.pass_time(120)
    pilot.finish(BOB)  # a third story this month: nothing to offer, and nothing to sell
    assert pilot.step_inside(BOB) == "no button"
    pilot.clock.advance(31 * 86_400)  # a new month of the pilot
    assert pilot.left(BOB, "walks") == 2


def test_the_pilots_scenes_are_the_makers_number_and_end_when_the_doors_open(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    people = iter(range(5000, 5100))  # someone new each time: grants stay with a player

    def standing_of(settings: str, grant: str = "", plan: str = "worldbuilder") -> int:
        path = tmp_path / "some.toml"
        path.write_text(settings)
        services = build_services(load_config(path, home=home), clock)
        try:
            player = services.identities.player_for("telegram", next(people))
            if grant:
                services.grants.give(player.id, f"plan:{plan}", grant)
            return services.entitlements.standing(player).allowance("walks")
        finally:
            services.close()

    closed = '[access]\nmode = "allowlist"\n'
    assert standing_of(closed) == 0  # none unless the maker says so
    assert standing_of(closed + "pilot_walks = 3\n") == 3
    # While the doors are closed nobody let in has less than the pilot's plan gives: not
    # someone given that plan to keep, and not someone given or sold another.
    assert standing_of(closed + "pilot_walks = 3\n", grant="pilot") == 3
    assert standing_of(closed + "pilot_walks = 3\n", grant="gift") == 3
    assert standing_of(closed + "pilot_walks = 3\n", grant="gift", plan="resident") == 3
    # A plan with scenes of its own keeps the larger number.
    assert standing_of(closed + "pilot_walks = 1\n", grant="gift", plan="architect") == 2
    assert standing_of(closed + 'pilot_plan = "architect"\npilot_walks = 1\n') == 2
    # With the doors open there is no pilot's plan, whatever the number still says.
    opened = '[access]\nmode = "open"\npilot_walks = 3\n'
    assert standing_of(opened) == 0 and standing_of(opened, grant="pilot") == 0

    for wrong in ("-1", "31", "true", '"2"', "1.5"):
        with pytest.raises(ConfigError, match="access.pilot_walks must be a whole number"):
            build_config({"access": {"pilot_walks": tomllib.loads(f"v = {wrong}")["v"]}})
    assert build_config({"access": {"pilot_walks": 30}}).pilot_walks == 30


# -- where it is not offered ---------------------------------------------------------------------


def test_with_the_switch_off_nothing_is_offered_opened_or_started(stage: Stage) -> None:
    secret = stage.ready()
    stage.svc.switches.set("walks", False)
    with pytest.raises(WalkRefused) as shut:
        stage.walks.open(secret)
    assert shut.value.code == "not_open"
    stage.bench.tap_label(ALICE, ALICE, "Step inside")
    assert stage.said() == "Stepping inside a scene is not open yet."
    stage.finish(BOB)
    assert stage.step_inside(BOB) == "no button"
    stage.svc.switches.set("walks", True)
    page = stage.walks.open(stage.secret())["token"]
    stage.svc.switches.set("walks", False)
    with pytest.raises(WalkRefused):
        stage.walks.enter(page)
    assert not stage.video.sessions


def test_without_a_key_or_an_address_for_the_page_there_are_no_scenes(stage: Stage) -> None:
    assert Walks(stage.studio, None, site=SITE).on() is False
    assert Walks(stage.studio, stage.reactor, site="").on() is False
    assert stage.walks.on() is True


def test_a_scene_whose_story_is_deleted_is_gone(stage: Stage) -> None:
    secret = stage.ready()
    stage.bench.say(ALICE, ALICE, "/saves")
    stage.bench.tap_label(ALICE, ALICE, "1. ")
    stage.bench.tap_label(ALICE, ALICE, "Delete it")
    stage.bench.tap_label(ALICE, ALICE, "Delete it")  # and again, to the question "delete?"
    with pytest.raises(WalkRefused) as gone:
        stage.walks.open(secret)
    assert gone.value.code == "gone" and stage.walk().status == "expired"


def test_a_deleted_account_has_its_scene_ended_and_its_rows_go(stage: Stage) -> None:
    _, session = stage.playing()
    stage.walks.forget(stage.player())
    assert stage.video.sessions[session]["state"] == "CLOSED"
    assert stage.svc.db.scalar("SELECT COUNT(*) FROM walks") == 0
    assert len(stage.booked()) == 1  # what it cost stays on the books, under a bare id


def test_a_scene_never_opened_is_let_go_after_a_week(stage: Stage) -> None:
    secret = stage.ready()
    stage.clock.advance(8 * 86_400)
    assert stage.walks.sweep() == 1 and stage.walk().status == "expired"
    # Its pass and its page's token are let go with it.
    kept = stage.svc.db.query_one("SELECT pass_hash, page_hash FROM walks")
    assert (kept["pass_hash"], kept["page_hash"]) == (None, None)
    with pytest.raises(WalkRefused):
        stage.walks.open(secret)
    assert stage.left(ALICE, "walks") == 2


# -- the day's count, beside the vendor's --------------------------------------------------------


def test_each_day_the_vendors_count_is_set_beside_the_games(stage: Stage) -> None:
    page, _ = stage.playing()
    stage.pass_time(20, page=page)
    stage.walks.leave(page)
    day = datetime.fromtimestamp(stage.clock.now(), tz=UTC).date()
    found = stage.walks.audit(day)
    mine = found["models"][WALK_MODEL]
    assert found["drift"] == [] and mine["sessions"] == mine["vendor_sessions"] == 1
    assert mine["seconds"] == mine["vendor_seconds"] == 20
    assert stage.svc.switches.get("walks") is True
    # A scene the game knows nothing of, run on the same key.
    stray = stage.reactor.create_session(WALK_MODEL)
    stage.clock.advance(200)
    stage.reactor.end(stray.id)
    found = stage.walks.audit(day)
    assert found["drift"] == [WALK_MODEL]
    assert stage.svc.switches.get("walks") is False  # scenes pause until the maker has looked
    raised = stage.svc.db.query("SELECT props FROM events WHERE name = 'alarm.raised'")
    assert any("walk_drift" in str(row["props"]) for row in raised)


def _midday(stage: Stage, days: int = 1) -> None:
    """Move to noon (UTC), so many days on: well after a day's last scenes have closed."""
    now = datetime.fromtimestamp(stage.clock.now(), tz=UTC)
    noon = datetime(now.year, now.month, now.day, 12, tzinfo=UTC).timestamp()
    stage.clock.advance(noon + days * 86_400 - stage.clock.now())


def _stray(stage: Stage, seconds: float = 200.0) -> None:
    """A scene the game's own key started and the game knows nothing of. The game knows
    how the vendor names its key, as it does once it has run anything at all."""
    stage.svc.db.kv_set("walk.key", KEY_ID)
    made = stage.reactor.create_session(WALK_MODEL)
    stage.clock.advance(seconds)
    stage.reactor.end(made.id)


def test_a_machine_new_to_scenes_is_not_judged_on_what_its_account_did_before(
    stage: Stage,
) -> None:
    # Seen on the maker's own machine: the account had run scenes the day before the game
    # was given its key, and the game closed its own scenes over them at every start.
    _stray(stage)
    _midday(stage)
    assert stage.walks.daily_check() is None  # the key was not here for the whole of that day
    _midday(stage)
    assert stage.walks.daily_check() is None  # nor for the whole of the day it arrived
    assert stage.svc.switches.get("walks") is True
    assert stage.svc.db.kv_get("walk.audit") is None
    _midday(stage)
    found = stage.walks.daily_check()  # the first whole day: this one is the game's to count
    assert found is not None and found["drift"] == []
    assert stage.svc.switches.get("walks") is True


def test_a_day_is_checked_once_so_a_difference_answered_does_not_close_scenes_again(
    stage: Stage,
) -> None:
    assert stage.walks.daily_check() is None  # the key is noted as here from now
    _midday(stage, 2)
    _stray(stage)
    _midday(stage)
    found = stage.walks.daily_check()
    assert found is not None and found["drift"] == [WALK_MODEL] and found["seen"] is False
    assert stage.svc.switches.get("walks") is False
    told = drift_words(found)
    assert "the vendor counted 1 started and 200 seconds, the game 0 started and 0 seconds" in told
    assert "`paracosm walks on` opens scenes again" in told and "--again" in told
    # The maker looks, and opens scenes again. The game restarts, any number of times.
    assert answer_drift(stage.svc.db) is True
    stage.svc.switches.set("walks", True)
    for _ in range(3):
        assert stage.walks.daily_check() is None
        stage.clock.advance(3600)
    assert stage.svc.switches.get("walks") is True
    # Asked outright for the same day, it is still the difference already answered.
    day = datetime.fromtimestamp(stage.clock.now(), tz=UTC).date() - timedelta(days=1)
    again = stage.walks.audit(day)
    assert again["drift"] == [WALK_MODEL] and again["seen"] is True
    assert stage.svc.switches.get("walks") is True
    raised = stage.svc.db.query("SELECT props FROM events WHERE name = 'alarm.raised'")
    assert sum("walk_drift" in str(row["props"]) for row in raised) == 1


def test_the_next_days_difference_closes_scenes_again(stage: Stage) -> None:
    stage.walks.daily_check()
    _midday(stage, 2)
    _stray(stage)
    _midday(stage)
    assert stage.walks.daily_check() is not None
    answer_drift(stage.svc.db)
    stage.svc.switches.set("walks", True)
    _stray(stage)  # and another, the day after
    _midday(stage)
    found = stage.walks.daily_check()
    assert found is not None and found["drift"] == [WALK_MODEL] and found["seen"] is False
    assert stage.svc.switches.get("walks") is False


def test_the_running_game_tells_its_maker_once_and_starting_again_changes_nothing(
    stage: Stage,
) -> None:
    from paracosm.admin.cli import build_chores

    def start() -> None:
        """The game starts: every chore is due at once, the day's check among them."""
        build_chores(stage.svc, stage.bench.frontend, stage.bench.poller).tick()

    def told() -> list[str]:
        return [t for t in stage.bench.tg.texts(999) if "the video vendor counted more" in t]

    def told_of_funds() -> list[str]:
        return [t for t in stage.bench.tg.texts(999) if "has no credit left" in t]

    stage.bench.tg.add_user(999, "The Maker")
    stage.bench.say(999, 999, "/start")  # the maker's own chat with the bot
    start()  # its first start with the key: there is no whole day of its own to check yet
    _midday(stage, 2)
    _stray(stage)
    _midday(stage)
    start()
    assert len(told()) == 1 and stage.svc.switches.get("walks") is False
    assert "the vendor counted 1 started and 200 seconds, the game 0 started" in told()[0]
    assert "Scenes are closed." in told()[0] and "`paracosm walks on`" in told()[0]
    # `paracosm walks on` marks it as seen, opens scenes and restarts the game. Before, the
    # restarted game made the check again and closed them, every time.
    assert answer_drift(stage.svc.db)
    stage.svc.switches.set("walks", True)
    for _ in range(3):
        start()
    assert len(told()) == 1 and stage.svc.switches.get("walks") is True
    # The same chores tell the maker, once, when the vendor's account has run dry.
    assert told_of_funds() == []
    funds.ran_dry(stage.svc, "scene")
    for _ in range(3):
        start()
    (words,) = told_of_funds()
    assert words.startswith("The video vendor ended a scene while it was playing: ")


def test_a_day_is_not_checked_while_its_last_scenes_may_still_be_closing(stage: Stage) -> None:
    stage.walks.daily_check()
    _midday(stage, 2)
    now = datetime.fromtimestamp(stage.clock.now(), tz=UTC)
    midnight = datetime(now.year, now.month, now.day, tzinfo=UTC).timestamp() + 86_400
    stage.clock.advance(midnight + 600 - stage.clock.now())  # ten minutes into the next day
    assert stage.walks.daily_check() is None
    stage.clock.advance(1800)
    assert stage.walks.daily_check() is not None


def test_a_key_of_another_account_starts_the_count_afresh(stage: Stage) -> None:
    now = stage.clock.now()
    assert held_since(stage.svc.db, now, "account-one") == now
    stage.clock.advance(5 * 86_400)
    assert held_since(stage.svc.db, stage.clock.now(), "account-one") == now
    assert held_since(stage.svc.db, stage.clock.now()) == now
    later = stage.clock.now()
    assert held_since(stage.svc.db, later, "account-two") == later


def test_the_vendors_own_price_is_what_is_booked_once_it_has_been_read(stage: Stage) -> None:
    assert stage.walks.price() == 0.007
    stage.video.prices[WALK_MODEL] = "0.0090"
    stage.walks.refresh()
    assert stage.walks.price() == 0.009
    stage.video.prices[WALK_MODEL] = "0.0100"
    stage.walks.refresh()  # read a few times a day, not at every look
    assert stage.walks.price() == 0.009
    stage.clock.advance(7 * 3600)
    stage.video.down = True
    stage.walks.refresh()  # a vendor that is away changes nothing
    assert stage.walks.price() == 0.009
    stage.video.down = False
    stage.walks.refresh()
    assert stage.walks.price() == 0.01


def test_the_maker_can_open_a_scene_with_no_story_behind_it(stage: Stage) -> None:
    link = stage.walks.try_it()
    assert link.startswith(f"{SITE}/walk#")
    opened = stage.walks.open(link.split("#", 1)[1])
    assert opened["title"] == "A test scene" and len(opened["scene"]["acts"]) == 2
    go = stage.walks.enter(opened["token"])
    stage.video.play(go["session"], 5.0)
    stage.walks.tick()
    stage.pass_time(95, page=opened["token"])
    assert stage.walk(DONE).means == "maker"
    assert stage.left(ALICE, "walks") == 2  # nobody's plan pays for the maker's test
    standing = stage.walks.standing()
    assert standing["runs_today"] == 1 and standing["held"] == 0 and standing["switch"] is True
