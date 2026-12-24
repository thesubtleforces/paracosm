"""The longer cutscene, made at the video vendor: tried first, never the only way."""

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
from paracosm.core.jobs import Job
from paracosm.game.demo import demo_spine
from paracosm.llm.costs import BudgetExceeded
from paracosm.media import funds
from paracosm.media.mp4 import boxes
from paracosm.media.prompts import closing_words
from paracosm.media.reactor import Reactor
from paracosm.media.reactor_standin import KEY
from paracosm.media.reactor_standin import Vendor as Projector
from paracosm.media.sequence import (
    CAMERA,
    MAX_TOLD,
    shot_list_from,
    shot_list_request,
    turns,
)
from paracosm.media.steered import SWITCH, Steered, SteeredFailed
from paracosm.media.studio import CLIP_JOB
from paracosm.media.walk import Walks
from paracosm.media.walk_scene import SceneInvalid
from paracosm.paths import PROMPTS_DIR
from test_media import ALICE, Table

PIECES = (Path(__file__).parent / "fixtures" / "clip-in-pieces.mp4").read_bytes()
STILL = b"\xff\xd8\xff\xe0 the picture the story ended on"
CLIP_MODEL = "reactor/helios"


def in_pieces(data: bytes) -> tuple[bytes, list[bytes]]:
    """A recording the way the vendor keeps one: an opening piece, and the pieces after."""
    top = boxes(data, 0, len(data))
    first = next(index for index, one in enumerate(top) if one.kind == b"moof")
    starts = [one.start for one in top[first:] if one.kind == b"moof"] + [len(data)]
    return data[: top[first].start], [data[a:b] for a, b in zip(starts, starts[1:], strict=False)]


class Stage(Table):
    """A table with a studio, the picture vendor, and the video vendor with its own books."""

    def __init__(self, svc: Services, tmp_path: Path) -> None:
        super().__init__(svc, tmp_path)
        self.video = Projector(svc.clock)
        self.video.recording = in_pieces(PIECES)
        self.reactor = Reactor(KEY, http=self.video.http, raw=self.video.raw, clock=svc.clock)
        self.studio.fetch = lambda url, **kwargs: (STILL, "image/jpeg")
        self.steered = Steered(self.studio, self.reactor).install()
        svc.switches.set(SWITCH, True)
        self.plan(ALICE, "worldbuilder")  # three cutscenes a month
        self.files: list[bytes] = []  # what was handed to the chat as a file, as it was then
        send = self.studio.shows["telegram"]

        def show(
            chat: str, kind: str, source: Any, caption: str, story: str = "", of: int = 0
        ) -> str | None:
            if isinstance(source, Path) and source.suffix == ".mp4":
                self.files.append(source.read_bytes())
            return send(chat, kind, source, caption, story, of=of)

        self.studio.shows["telegram"] = show

    def end_a_story(self, user: int = ALICE, *, jobs: bool = True) -> None:
        self.begin(user)
        self.bench.say(user, user, "ooc: fewer pictures")
        for _ in range(12):
            if self.bench.state(user).ended:
                break
            self.bench.tg.tap_button(user, user, 0)
            self.bench.pump(jobs=False)
        assert self.bench.state(user).ended
        if jobs:
            self.bench.run_jobs()

    def videos(self, user: int = ALICE) -> list[str]:
        return [m for m in self.media(user) if m.startswith("video:")]

    def clip_runs(self) -> list[tuple[float, float, int]]:
        rows = self.svc.db.query(
            "SELECT cost_usd, units, ok FROM usage_ledger WHERE kind = 'video' AND model = ? "
            "ORDER BY id", (CLIP_MODEL,)
        )  # fmt: skip
        return [(round(r["cost_usd"], 6), float(r["units"]), int(r["ok"])) for r in rows]

    def outbox(self) -> list[Path]:
        return list(self.svc.config.home.rglob("outbox/*"))


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Stage:
    return Stage(svc, tmp_path)


def test_with_its_switch_off_a_cutscene_is_the_short_kind(stage: Stage) -> None:
    stage.svc.switches.set(SWITCH, False)

    stage.end_a_story()

    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:https://v3b.fal.media/")
    assert stage.video.calls == [] and stage.spent("video") == 0.20


def test_an_endings_clip_is_told_a_start_and_each_thing_that_happens_and_sent_as_one_file(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner's first three longer clips were told two things, what the picture shows
    and the scene's last sentence, and nothing happened in them for twenty seconds. The
    model's maker says how it is to be told: a start, then one thing at a time."""
    before = stage.left(ALICE, "cutscenes")
    asked: list[tuple[str, Any, dict[str, Any]]] = []
    models = stage.bench.engine.models
    answer = models.call

    def call(role: str, request: Any, **how: Any) -> Any:
        asked.append((role, request, how))
        return answer(role, request, **how)

    monkeypatch.setattr(models, "call", call)

    stage.end_a_story()

    # One clip, handed over as a file: an ordinary MP4, its index before its pictures.
    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:upload:")
    assert stage.videos()[0].endswith(".mp4")
    (sent,) = stage.files
    assert [one.kind for one in boxes(sent, 0, len(sent))] == [b"ftyp", b"moov", b"mdat"]
    assert stage.outbox() == []  # and once sent, the game keeps no copy
    # A writer was asked what happens in it: from the sentence its picture was drawn
    # from and the scene as its reader read it, and from nothing of the story's plan.
    ((role, request, how),) = [one for one in asked if one[1].schema_name == "clip_sequence"]
    assert (role, how["tier"]) == ("planner", "premium")
    scene = " ".join(stage.bench.state(ALICE).scene.last_narration.split())
    assert "THE PICTURE: A lone figure by lantern light in The lamp room." in request.user
    assert f"<<<SCENE\n{scene}\nSCENE>>>" in request.user and len(scene) > 200
    hero = stage.bench.state(ALICE).players()[0]
    assert f'The reader\'s hero ("you" in the scene): Mira Voss, {hero.look}\n' in request.user
    assert f"- Mira Voss: {hero.look}\n" in request.user and "Rating: PG-13\n" in request.user
    player = stage.svc.identities.find_player("telegram", ALICE)
    assert request.budget == stage.bench.engine.line_for(player)
    assert request.meta["table_id"] and request.meta["turn_id"].startswith("clip:")
    assert demo_spine().truth not in request.user and "truth" not in request.user.lower()
    # The vendor was handed the still, how the clip starts, and each thing that happens
    # at a step of its own, and left to run with nobody watching.
    (run,) = stage.video.sessions.values()
    assert run["model"]["name"] == CLIP_MODEL and run["steps"] == 12
    told = run["starting"]["commands"]
    assert [one["command"] for one in told] == [
        "set_conditioning", "schedule_prompt", "schedule_prompt", "schedule_prompt", "start",
    ]  # fmt: skip
    (still,) = run["files"]
    assert told[0]["data"]["image"] == {"upload_id": still}
    assert stage.video.files[still]["data"] == STILL
    assert [one["data"]["chunk"] for one in told[1:4]] == [1, 4, 7]
    start, *beats = (one["data"]["prompt"] for one in told[:4])
    # The start sets down who is there (by her look, never her name), where, in what
    # light and in what style.
    look = stage.bench.state(ALICE).players()[0].look
    assert start.startswith(f"{look} stands at the foot of the lamp, a lantern in one hand. ")
    assert "The lamp room of a lighthouse" in start and "A held breath" in start
    assert " Pen and ink drawing in full watercolour" in start and start.endswith(CAMERA)
    # Each thing that happens says again who is where, then one new thing, then the same
    # light, then the same camera, word for word.
    light = "Cold storm light through the glass, and the lantern's small gold flame."
    again = f"{look} stands at the foot of the lamp."
    assert [beat.startswith(again + " Now ") for beat in beats] == [True, False, False]
    assert (
        beats[1] == f"{again} Then the wick catches. Gold light climbs the brass. {light} {CAMERA}"
    )
    assert [beat.endswith(f" {light} {CAMERA}") for beat in beats] == [True, True, True]
    # And the camera stands still. Told to push in slowly, it zoomed for the whole run,
    # and the first clip made this way for real had lost both its people by two thirds
    # of the way through (24 December 2026).
    assert CAMERA.startswith("Static shot, held exactly as the picture is framed")
    assert "does not move and does not zoom: everyone stays whole in the frame" in CAMERA
    assert "push" not in CAMERA and "One continuous shot, no cuts, no lettering." in CAMERA
    assert light in start
    # A name means nothing to a picture model, and none was sent to this one.
    everything = json.dumps(stage.video.sent)
    assert "Mira" not in everything and "Voss" not in everything
    # What it was told is kept beside the clip, for a maker who asks what went wrong.
    note = stage.svc.db.scalar("SELECT detail FROM media WHERE kind = 'clip'")
    assert note == "\n".join(["steered, 22 s", start, *beats])
    # It is counted once, booked at the vendor's own seconds and price, and nothing is
    # left running there. The short kind was not made as well.
    assert stage.left(ALICE, "cutscenes") == before - 1
    assert stage.clip_runs() == [(round(22.0 * 0.0017, 6), 22.0, 1)]
    assert stage.spent("video") == round(22.0 * 0.0017, 4)
    assert not stage.video.open_sessions()
    assert not any("image-to-video" in asked for asked in stage.vendor.asked_for())
    row = stage.svc.db.query_one("SELECT * FROM vendor_runs")
    assert row is not None and (row["what"], row["model"], row["closed"]) == ("clip", CLIP_MODEL, 1)


TROUBLES = {
    "the vendor is away": lambda video: setattr(video, "down", True),
    "every place is taken": lambda video: setattr(video, "busy", 3),
    "the account has run dry": lambda video: setattr(video, "funds", False),
    "the vendor's checker stops it": lambda video: setattr(video, "moderates", True),
    "the run never finishes": lambda video: setattr(video, "stalls", True),
    "no recording is kept": lambda video: setattr(video, "records", False),
    "the recording cannot be read": lambda video: setattr(
        video, "recording", (b"not a recording", [b"at all"])
    ),
    "the recording is cut short": lambda video: setattr(
        video, "recording", (in_pieces(PIECES)[0], [in_pieces(PIECES)[1][0][:200]])
    ),
    "the recording's list comes back empty": lambda video: setattr(video, "blank", True),
}
# Where a run was started before the trouble showed, it is booked as having come to nothing.
RAN_ANYWAY = ("checker", "never finishes", "no recording", "cannot be read", "cut short",
              "comes back empty")  # fmt: skip


@pytest.mark.parametrize("trouble", sorted(TROUBLES))
def test_any_trouble_at_the_vendor_and_the_short_kind_is_made_instead(
    stage: Stage, trouble: str
) -> None:
    before = stage.left(ALICE, "cutscenes")
    TROUBLES[trouble](stage.video)

    stage.end_a_story()

    # The player gets their cutscene all the same: one, counted once.
    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:https://v3b.fal.media/")
    assert stage.left(ALICE, "cutscenes") == before - 1
    assert stage.files == [] and stage.outbox() == []
    # Nothing is left running at the vendor, and what did run is in the books.
    assert not stage.video.open_sessions()
    ran = any(words in trouble for words in RAN_ANYWAY)
    assert [row[2] for row in stage.clip_runs()] == ([0] if ran else [])
    if "never finishes" in trouble:
        assert stage.clip_runs()[0][1] >= 120  # every second it was given, and paid for
    failed = stage.svc.db.query("SELECT props FROM events WHERE name = 'media.failed'")
    assert any(json.loads(row["props"]).get("kind") == "steered" for row in failed)
    # An account with no credit makes nothing, so the longer kind is not tried again until
    # the maker says there is credit: no writer is asked, and the vendor is left alone.
    dry = "run dry" in trouble
    assert funds.dry(stage.svc) is dry and stage.steered.fits("telegram") is not dry
    if dry:
        assert str(funds.tell(stage.svc)).startswith(
            "The video vendor refused to make a longer clip"
        )
        assert funds.back(stage.svc) and stage.steered.fits("telegram")


def test_a_clip_made_just_before_the_game_stopped_is_sent_when_it_is_back_and_not_made_twice(
    stage: Stage,
) -> None:
    before = stage.left(ALICE, "cutscenes")
    send = stage.studio._send_steered
    stopped = []

    def stop(job: Any, payer: str) -> None:
        stopped.append(job.id)
        raise SystemExit("the machine went down")

    stage.studio._send_steered = stop  # type: ignore[method-assign]
    stage.end_a_story(jobs=False)
    with pytest.raises(SystemExit):
        stage.bench.run_jobs()
    assert stopped and len(stage.outbox()) == 1 and stage.videos() == []

    stage.studio._send_steered = send  # type: ignore[method-assign]
    stage.svc.clock.advance(900)  # the job it was in the middle of is picked up again
    stage.bench.run_jobs()

    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:upload:")
    assert len(stage.video.sessions) == 1 and len(stage.clip_runs()) == 1
    assert stage.left(ALICE, "cutscenes") == before - 1 and stage.outbox() == []


def test_a_recording_that_is_never_there_is_given_up_on_and_not_asked_for_without_end(
    stage: Stage,
) -> None:
    """An empty list, and no wait named with it: asked for again at once, this never
    ended, and the clip's job with it."""
    stage.reactor.playlist = lambda session_id: ("", 0.0)  # type: ignore[method-assign]
    job = Job(id="job_x", kind=CLIP_JOB, table_id=None, payload={}, priority=7, attempts=1)
    began = stage.svc.clock.now()

    with pytest.raises(SteeredFailed, match="not ready in time"):
        stage.steered._fetch(job, "3f2b9c1e-6a1d-4c7e-9b2a-0d5e8f1a2b3c")

    assert 40 <= stage.svc.clock.now() - began <= 45


def test_a_job_picked_up_again_after_the_game_stopped_mid_run_does_not_run_the_vendor_twice(
    stage: Stage,
) -> None:
    before = stage.left(ALICE, "cutscenes")
    wait = stage.steered._wait

    def stop(job: Any, session_id: str, until: float) -> Any:
        raise SystemExit("the machine went down")

    stage.steered._wait = stop  # type: ignore[method-assign]
    stage.end_a_story(jobs=False)
    with pytest.raises(SystemExit):
        stage.bench.run_jobs()
    (lost,) = stage.video.sessions
    assert stage.videos() == [] and stage.clip_runs() == []
    stage.svc.clock.advance(30)
    assert stage.reactor.session(lost).closed  # the vendor finished it with nobody waiting

    stage.steered._wait = wait  # type: ignore[method-assign]
    stage.svc.clock.advance(900)  # the job it was in the middle of is picked up again
    stage.bench.run_jobs()

    # The player gets their cutscene, the short kind, once. No second run was started.
    assert len(stage.video.sessions) == 1
    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:https://v3b.fal.media/")
    assert stage.left(ALICE, "cutscenes") == before - 1
    # What the vendor ran the first time is found by the watcher of its runs, and booked.
    watcher = Walks(stage.studio, stage.reactor)
    assert watcher.orphans() == 0  # not yet: its maker might still be at work
    stage.svc.clock.advance(1000)
    assert watcher.orphans() == 1
    assert stage.clip_runs() == [(round(30.0 * 0.0017, 6), 30.0, 0)]
    row = stage.svc.db.query_one("SELECT * FROM vendor_runs")
    assert row is not None and (row["closed"], row["seconds"]) == (1, 30.0)


def test_a_clip_that_takes_long_is_not_started_a_second_time_beside_itself(stage: Stage) -> None:
    """A job that says nothing for five minutes is taken for one whose process died, and
    is put back in line. A run that is slow and alive says so as it waits: started again
    beside itself, it ran the vendor twice and sent two clips."""
    stage.video.stalls = True
    stage.steered.config = replace(stage.steered.config, wait_seconds=400)
    jobs = stage.bench.engine.jobs
    wait, sleep = stage.steered._wait, stage.svc.clock.sleep
    taken: list[str] = []
    waiting: list[bool] = []

    def another_worker(seconds: float) -> None:
        sleep(seconds)
        if waiting:  # the other worker looks for something to do
            found = jobs.claim((CLIP_JOB,))
            if found is not None:
                taken.append(found.id)

    def watched(job: Any, session_id: str, until: float) -> Any:
        waiting.append(True)
        try:
            return wait(job, session_id, until)
        finally:
            waiting.clear()

    stage.steered._wait = watched  # type: ignore[method-assign]
    stage.svc.clock.sleep = another_worker  # type: ignore[method-assign]
    stage.end_a_story()

    assert taken == []
    assert len(stage.video.sessions) == 1 and len(stage.videos()) == 1
    assert [row[2] for row in stage.clip_runs()] == [0] and stage.clip_runs()[0][1] >= 400


def test_the_days_limit_on_what_is_made_holds_for_the_longer_kind_too(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A piece is not made once the day has cost enough. The longer cutscene looked only
    at its payer's own line, and would have run the vendor on a day already spent."""
    stage.end_a_story(jobs=False)
    most = stage.studio.config.daily_usd
    monkeypatch.setattr(stage.studio, "spent_today", lambda: most - 0.1)

    stage.bench.run_jobs()

    assert ("POST", "/sessions") not in stage.video.calls
    assert stage.clip_runs() == [] and stage.files == [] and stage.videos() == []


def test_only_a_chat_is_handed_the_file_and_only_with_a_key(stage: Stage) -> None:
    assert stage.steered.fits("telegram")
    assert not stage.steered.fits("app")  # shown a clip by its address: this one has none
    assert not Steered(stage.studio, None).fits("telegram")


def test_the_days_count_beside_the_vendors_takes_in_the_clips_made_there(stage: Stage) -> None:
    stage.end_a_story()
    today = datetime.fromtimestamp(stage.svc.clock.now(), tz=UTC).date()

    found = Walks(stage.studio, stage.reactor).audit(today)

    assert found["models"][CLIP_MODEL] == {
        "vendor_sessions": 1, "vendor_seconds": 22, "sessions": 1, "seconds": 22,
        "strays": 0, "other_sessions": 0, "other_seconds": 0,
    }  # fmt: skip
    assert found["drift"] == []


def test_with_the_budget_spent_no_run_is_started_at_the_vendor(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    def spent(budget: str, about_to_spend: float = 0.0, **kwargs: Any) -> None:
        raise BudgetExceeded(budget, 1.0, 1.0)

    stage.end_a_story(jobs=False)  # the story itself was played while there was room
    monkeypatch.setattr(stage.svc.ledger, "check", spent)

    stage.bench.run_jobs()

    assert ("POST", "/sessions") not in stage.video.calls
    assert stage.clip_runs() == [] and stage.files == [] and stage.videos() == []


def thin(answer: Any) -> Any:
    """A writer's answer in which one thing happens: no arc, the vendor's guide says."""
    return replace(answer, data={**answer.data, "beats": answer.data["beats"][:1]})


WRITERS = {
    # (what the first model answers, what the next one along answers), and what comes of it.
    "the second model's answer will do": ((thin, lambda a: a), "upload:", 1, [0, 1]),
    "neither answer will do": ((thin, thin), "https://v3b.fal.media/", 2, [0, 1]),
    "the writer declines": ((lambda a: replace(a, stop_reason="refusal"),), "https://", 0, [0]),
}


@pytest.mark.parametrize("case", sorted(WRITERS))
def test_a_writer_whose_shot_list_will_not_do_costs_nobody_their_cutscene(
    stage: Stage, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """Fewer than three things happening is no arc, and a clip told so is the clip that
    stands still. The next model along is asked once; then the short kind is made."""
    answers, kind, refusals, skips = WRITERS[case]
    models, asked = stage.bench.engine.models, []
    real = models.call

    def call(role: str, request: Any, **how: Any) -> Any:
        if request.schema_name != "clip_sequence":
            return real(role, request, **how)
        asked.append(how["skip"])
        # (The stand-ins have one model to a role: it answers for the next along too.)
        return answers[len(asked) - 1](real(role, request, **{**how, "skip": 0}))

    monkeypatch.setattr(models, "call", call)

    stage.end_a_story()

    assert asked == skips
    assert len(stage.videos()) == 1 and stage.videos()[0].startswith(f"video:{kind}")
    said = stage.svc.db.query("SELECT name, props FROM events ORDER BY id")
    refused = [json.loads(r["props"]) for r in said if r["name"] == "turn.invalid_output"]
    assert refused == [{"role": "clip", "why": "fewer than three things happen"}] * refusals
    failed = [json.loads(r["props"]).get("why") for r in said if r["name"] == "media.failed"]
    if kind == "upload:":
        assert failed == [] and len(stage.video.sessions) == 1  # made the longer way after all
    else:
        # Nothing ran at the vendor, and the reason is in the game's own notes.
        assert stage.video.sessions == {} and stage.clip_runs() == []
        why = (
            "the writer declined"
            if case == "the writer declines"
            else "fewer than three things happen"
        )
        assert failed == [why]


LOOKS = {"Mira Voss": "a wiry keeper in an oilskin coat", "Aldous Brine": "a heavyset man of sixty"}
SHOTS = {
    "subject": "Mira Voss stands at the foot of the lamp, a lantern in one hand.",
    "place": "The lamp room of a lighthouse, brass and salt-stained glass all round.",
    "light": "Cold storm light through the glass.",
    "mood": "A held breath before the light comes.",
    "again": "Mira Voss stands at the foot of the lamp.",
    "beats": [
        "Now she lifts the lantern to the wick. Its flame leans in the draught.",
        "Then the wick catches. Gold light climbs the brass.",
        "Suddenly the great lens turns. Light sweeps out over the black water.",
    ],
}


def test_a_shot_list_is_checked_part_by_part_and_put_together_as_the_models_maker_lays_out() -> (
    None
):
    shots = shot_list_from(SHOTS, LOOKS)
    # A name becomes a look, in every part.
    assert shots.subject.startswith("a wiry keeper in an oilskin coat stands at the foot")
    assert (
        shots.again == "the wiry keeper stands at the foot of the lamp."
        or "Mira" not in shots.again
    )
    assert "Mira" not in " ".join([shots.subject, shots.again, *shots.beats])
    assert len(shots.beats) == 3
    arrival = "Then Aldous Brine steps in from the stair. Rain blows in behind him."
    named = shot_list_from({**SHOTS, "beats": [*SHOTS["beats"][:2], arrival]}, LOOKS)
    assert (
        named.beats[2]
        == "Then a heavyset man of sixty steps in from the stair. Rain blows in behind him."
    )
    start, *beats = shots.steps("Gouache painting, opaque colour, visible brushwork")
    assert start == (
        f"{shots.subject} {shots.place} {shots.light} {shots.mood} "
        f"Gouache painting, opaque colour, visible brushwork. {CAMERA}"
    )
    assert beats == [f"{shots.again} {beat} {shots.light} {CAMERA}" for beat in shots.beats]
    # A story with no style of its own says nothing of one, and a long one is cut short.
    assert shots.steps()[0] == f"{shots.subject} {shots.place} {shots.light} {shots.mood} {CAMERA}"
    assert shots.steps("Ink. " + "wash " * 80)[0].count("wash") < 45
    assert shots.steps("One style. Two.")[0].count("Two..") == 0

    # At most four things happen: more, and the model loses the thread.
    more = [*SHOTS["beats"], "Then she steps back. Her shadow crosses the floor.",
            "Now the door bangs. Dust falls from the frame."]  # fmt: skip
    assert shot_list_from({**SHOTS, "beats": more}, LOOKS).beats == shots.beats + (more[3],)
    # A beat that will not do is left out: one said twice, one that speaks of the
    # camera, one that is no sentence at all. With three left there is still an arc.
    mixed = [SHOTS["beats"][0], SHOTS["beats"][0], "The camera pans left across the room.", "No.",
             *SHOTS["beats"][1:]]  # fmt: skip
    assert shot_list_from({**SHOTS, "beats": mixed}, LOOKS).beats == shots.beats
    # With fewer, there is none; nor with a part missing, or with no answer.
    for wrong, why in (
        ({**SHOTS, "beats": SHOTS["beats"][:2]}, "fewer than three things happen"),
        ({**SHOTS, "beats": "Now she lifts the lantern."}, "fewer than three things happen"),
        ({**SHOTS, "beats": None}, "fewer than three things happen"),
        ({**SHOTS, "subject": ""}, "the subject is missing"),
        ({**SHOTS, "place": None}, "the place is missing"),
        ({**SHOTS, "light": "Dim."}, "the light is missing"),
        ({**SHOTS, "mood": ""}, "the mood is missing"),
        ({**SHOTS, "again": ""}, "the restatement is missing"),
        (["not", "an", "answer"], "not an answer"),
    ):
        with pytest.raises(SceneInvalid, match=why):
            shot_list_from(wrong, LOOKS)


def test_each_thing_that_happens_begins_at_a_step_of_its_own_with_time_left_to_be_seen() -> None:
    """Spread evenly over the whole run, the last of four things began two steps from the
    end, and in two real clips it was never seen: a new prompt takes two or three steps
    to show (24 December 2026). The first now begins once the start has had a step, and
    the last five steps before the end."""
    assert turns(3, 12) == [1, 4, 7] and turns(4, 12) == [1, 3, 5, 7]
    assert turns(4, 30) == [1, 9, 17, 25] and turns(3, 30) == [1, 13, 25]
    # At the shortest run there is no room to wait: one after another, each at its own step.
    assert turns(3, 6) == [1, 2, 3] and turns(4, 6) == [1, 2, 3, 4]
    for steps in range(6, 31):
        for beats in (3, 4):
            at = turns(beats, steps)
            assert at == sorted(set(at)) and at[0] == 1 and at[-1] < steps


def test_the_writer_is_asked_from_the_picture_and_the_scene_as_read() -> None:
    told = "Rain  comes sideways.\nYou climb. " + "The lamp catches at last! " * 100
    request = shot_list_request(
        "Mira Voss climbs the stair\nwith her lantern", told, {**LOOKS, "A stranger": ""},
        hero="Mira Voss, a wiry keeper in an oilskin coat", rating="R", budget="pilot",
        timeout_s=12.0, meta={"table_id": "tb_1"},
    )  # fmt: skip
    assert request.system[0].text == (PROMPTS_DIR / "clip-sequence.md").read_text()
    assert (request.role, request.schema_name, request.budget) == (
        "planner",
        "clip_sequence",
        "pilot",
    )
    assert request.timeout_s == 12.0 and request.meta == {
        "table_id": "tb_1",
        "context": {"kind": "clip"},
    }
    lines = request.user.splitlines()
    assert lines[0] == "Rating: R"
    assert (
        lines[1]
        == 'The reader\'s hero ("you" in the scene): Mira Voss, a wiry keeper in an oilskin coat'
    )
    assert "THE PICTURE: Mira Voss climbs the stair with her lantern" in lines
    who = lines[lines.index("WHO IS WHO:") + 1 : lines.index("WHO IS WHO:") + 3]
    assert who == [
        "- Mira Voss: a wiry keeper in an oilskin coat",
        "- Aldous Brine: a heavyset man of sixty",
    ]
    assert "- A stranger" not in request.user  # nobody is listed who has no look to give
    scene = lines[lines.index("<<<SCENE") + 1]
    assert scene.startswith("Rain comes sideways. You climb. The lamp") and len(scene) == MAX_TOLD
    assert lines[-1] == "SCENE>>>"
    assert request.schema is not None and request.schema["required"] == [
        "subject", "place", "light", "mood", "again", "beats",
    ]  # fmt: skip
    # With nobody named and no hero said, it still asks.
    bare = shot_list_request("A door.", "It opens.", {}, hero="", rating="PG", budget="pilot",
                             timeout_s=5.0, meta={})  # fmt: skip
    assert "- nobody the story has named" in bare.user and "reader's hero" not in bare.user


def test_the_writer_is_told_how_the_models_maker_says_to_tell_it() -> None:
    """The rules that came from the maker's own guide, and from the owner's three clips
    in which nothing happened: each is in the writer's instructions in so many words."""
    told = (PROMPTS_DIR / "clip-sequence.md").read_text()
    for rule in (
        "A person you do not say moves stands like a statue for twenty seconds",
        "**beats** (three, or four).",
        "Each beat is ONE new thing that can be seen to happen",
        "Then how the place answers:",
        "the last beat is how it ended",
        "This sentence is said again with everything that happens, so it must stay true",
        "It is said again before each thing that happens",
        "Only what THE SCENE tells. Add no twist, arrival, fight or outcome",
        "One thing per beat.",
        "No names. A video model knows nobody",
        'Never "you".',
        "If that sentence shows one person, the clip has one person",
        "Nobody the picture does not show does anything.",
        "No camera words: the game sets the camera.",
        "Nothing the story's rating would not show",
    ):
        assert rule in told, rule


def test_a_run_is_long_enough_for_each_thing_to_begin_at_a_step_of_its_own(tmp_path: Path) -> None:
    from paracosm.media.config import load_media
    from paracosm.paths import CONFIG_DIR

    shipped = (CONFIG_DIR / "media.toml").read_text()
    assert load_media().steered.steps == 12 and "turn_at" not in shipped
    for asked, got in ((2, 6), (99, 30)):
        short = tmp_path / f"media-{asked}.toml"
        short.write_text(shipped.replace("steps = 12 ", f"steps = {asked} "))
        assert load_media(short).steered.steps == got
    assert len(set(turns(4, 6))) == 4  # four things at four different steps, at the shortest


def test_how_a_scene_ends_in_its_own_last_sentences() -> None:
    told = "Rain comes sideways. She climbs. The lamp catches at last! Light sweeps the reef."
    assert closing_words(told) == "The lamp catches at last! Light sweeps the reef."
    assert closing_words("One long sentence only.") == "One long sentence only."
    assert closing_words("") == ""
    assert len(closing_words("A sentence. " + "word " * 200 + "end.", 120)) <= 120
