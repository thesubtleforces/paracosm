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
from paracosm.llm.costs import BudgetExceeded
from paracosm.media.mp4 import boxes
from paracosm.media.prompts import beat_prompt, closing_words
from paracosm.media.reactor import Reactor
from paracosm.media.reactor_standin import KEY
from paracosm.media.reactor_standin import Vendor as Projector
from paracosm.media.steered import SWITCH, Steered, SteeredFailed
from paracosm.media.studio import CLIP_JOB
from paracosm.media.walk import Walks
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


def test_an_endings_clip_is_made_at_the_vendor_in_two_beats_and_sent_as_one_ordinary_file(
    stage: Stage,
) -> None:
    before = stage.left(ALICE, "cutscenes")

    stage.end_a_story()

    # One clip, handed over as a file: an ordinary MP4, its index before its pictures.
    assert len(stage.videos()) == 1 and stage.videos()[0].startswith("video:upload:")
    assert stage.videos()[0].endswith(".mp4")
    (sent,) = stage.files
    assert [one.kind for one in boxes(sent, 0, len(sent))] == [b"ftyp", b"moov", b"mdat"]
    assert stage.outbox() == []  # and once sent, the game keeps no copy
    # The vendor was handed the still, what it shows, what happens next and when, and
    # left to run with nobody watching.
    (run,) = stage.video.sessions.values()
    assert run["model"]["name"] == CLIP_MODEL and run["steps"] == 12
    told = run["starting"]["commands"]
    assert [one["command"] for one in told] == ["set_conditioning", "schedule_prompt", "start"]
    (still,) = run["files"]
    assert told[0]["data"]["image"] == {"upload_id": still}
    assert stage.video.files[still]["data"] == STILL
    assert told[1]["data"]["chunk"] == 4
    for beat in (told[0]["data"]["prompt"], told[1]["data"]["prompt"]):
        assert beat.endswith("One continuous shot. No cuts, no lettering.")
    assert told[0]["data"]["prompt"] != told[1]["data"]["prompt"]
    # A name means nothing to a picture model, and none was sent to this one.
    everything = json.dumps(stage.video.sent)
    assert "Mira" not in everything and "Voss" not in everything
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


def test_a_beat_is_one_shot_with_no_names_and_the_second_is_how_the_scene_ends() -> None:
    looks = {"Mira Voss": "a wiry keeper in an oilskin coat"}
    beat = beat_prompt("Mira Voss climbs the stair with her lantern", looks)
    assert beat.startswith("a wiry keeper in an oilskin coat climbs") or "the wiry keeper" in beat
    assert "Mira" not in beat and beat.endswith("One continuous shot. No cuts, no lettering.")
    told = "Rain comes sideways. She climbs. The lamp catches at last! Light sweeps the reef."
    assert closing_words(told) == "The lamp catches at last! Light sweeps the reef."
    assert closing_words("One long sentence only.") == "One long sentence only."
    assert closing_words("") == ""
    assert len(closing_words("A sentence. " + "word " * 200 + "end.", 120)) <= 120
