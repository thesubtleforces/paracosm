"""The longer cutscene: about twenty seconds that move through two beats.

A cutscene is five seconds of motion made from a still (``media/studio.py``). This is
another way of making one, at the video vendor, for about a fifth of the price and four
times the length: the vendor is handed the still and what it shows, told what happens
next and when, and left to run with nobody watching. Its recording is fetched afterwards,
as a list of pieces, and made into one ordinary file (``media/mp4.py``).

Everything is asked for with ordinary web requests. Nothing of the vendor's is installed
on the server.

It is switched off, and when it is on it is the first thing tried and never the only
one: a vendor that is away, busy or slow, a recording that cannot be read, a clip its own
checker stops, a day that has cost enough, each ends in ``SteeredFailed``, and the studio
makes the short kind instead. What the vendor ran is booked whether or not it came to
anything, and is in the day's count beside the vendor's own.

Only where a platform takes the file itself (a chat). The app is shown a clip by its
address, and this one has none that lasts.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from paracosm.core.jobs import Job
from paracosm.llm.costs import BudgetExceeded
from paracosm.media.funds import dry, ran_dry, refused_for_funds
from paracosm.media.mp4 import NotAClip, defragment
from paracosm.media.reactor import Reactor, Session, VendorError, pieces
from paracosm.media.sequence import turns
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_raw
from paracosm.store.tables import table_folder

if TYPE_CHECKING:
    from paracosm.media.studio import Studio

SWITCH = "steered_clips"
OUTBOX = "outbox"  # in a table's folder: a clip made and not yet sent
PRICE_KEY = "steered.price"
FRESH_SECONDS = 6 * 3600.0
MODERATED = "MODERATED"
TAKES = ("telegram",)  # platforms that are handed the file itself
MIME = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


class SteeredFailed(Exception):
    """No clip came of it. The words are for the log, and the short kind is made instead."""


@dataclass(frozen=True)
class Clip:
    path: Path
    seconds: float
    cost: float


class Steered:
    def __init__(self, studio: Studio, reactor: Reactor | None) -> None:
        self.studio = studio
        self.svc = studio.svc
        self.reactor = reactor
        self.config = studio.config.steered
        self.raw = reactor.raw if reactor is not None else request_raw
        # Called as a clip is waited for: the job that is making it is still at work.
        self.alive: Callable[[Job], None] = lambda job: studio.engine.jobs.touch(job.id)

    def install(self) -> Steered:
        self.studio.steered = self
        return self

    def fits(self, platform: str) -> bool:
        """Whether a clip for this platform would be made this way just now."""
        return bool(
            self.reactor is not None
            and platform in TAKES
            and self.svc.switches.get(SWITCH)
            and not dry(self.svc)  # an account with no credit makes nothing
        )

    # -- where a made clip waits to be sent ------------------------------------------------------

    def waiting(self, job: Job) -> Path:
        """Where this job's clip is kept between being made and being sent. A game that
        stops in between sends the same file when it comes back, and makes no second."""
        name = hashlib.sha256(job.id.encode()).hexdigest()[:32]
        return table_folder(self.svc.config.home, job.table_id or "") / OUTBOX / f"{name}.mp4"

    def sent(self, job: Job) -> None:
        self.waiting(job).unlink(missing_ok=True)

    # -- what it costs ---------------------------------------------------------------------------

    def price(self) -> float:
        """A second of the clip model: the vendor's own list, read a few times a day."""
        now = self.svc.clock.now()
        known = self.svc.db.kv_get(PRICE_KEY)
        if known:
            listed, _, at = known.partition("|")
            try:
                if now - float(at) < FRESH_SECONDS and float(listed) > 0:
                    return float(listed)
            except ValueError:
                pass
        assert self.reactor is not None
        try:
            found = self.reactor.price(self.config.model)
        except VendorError:
            found = None
        if found and found > 0:
            self.svc.db.kv_set(PRICE_KEY, f"{found}|{now:.0f}")
            return found
        return self.config.usd_per_second

    def _book(self, job: Job, session_id: str, seconds: float, ok: bool) -> float:
        payer = str(job.payload.get("player") or "")
        cost = round(seconds * self.price(), 6)
        self.svc.ledger.record(
            budget=self.studio._line(payer), kind="video", cost_usd=cost,
            player_id=payer or None, table_id=job.table_id, role="cutscene",
            model=self.config.model, units=seconds, ok=ok,
            idem=f"media:{job.id}:steered:{session_id}",  # every run is booked, once
        )  # fmt: skip
        with self.svc.db.tx() as conn:
            conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 WHERE session_id = ?",
                (seconds, cost, session_id),
            )
        return cost

    # -- making one ------------------------------------------------------------------------------

    def make(self, job: Job, still: bytes, kind: str, told: Sequence[str]) -> Clip:
        """One clip from a still and what the model is told, in order: how the clip
        starts, then each thing that happens in it. Raises ``SteeredFailed``."""
        reactor, config, clock = self.reactor, self.config, self.svc.clock
        if reactor is None or kind not in MIME or not still:
            raise SteeredFailed("nothing to start from")
        payer = str(job.payload.get("player") or "")
        worst = config.wait_seconds * self.price()
        try:
            self.svc.ledger.check(self.studio._line(payer), worst)
            # And the day's limit on everything made, as for any other piece.
            today, most = self.studio.spent_today(), self.studio.config.daily_usd
            if today + worst > most:
                raise BudgetExceeded("media today", today, most)
        except BudgetExceeded:
            raise SteeredFailed("the budget is spent") from None
        start, *beats = told
        commands: list[dict[str, Any]] = [
            {"command": "set_conditioning", "data": {"prompt": start, "image": {"upload_id": ""}}},
        ]
        # Each thing that happens begins at a step of its own, spread over the run.
        for beat, at in zip(beats, turns(len(beats), config.steps), strict=True):
            commands.append({"command": "schedule_prompt", "data": {"prompt": beat, "chunk": at}})
        commands.append({"command": "start", "data": {}})
        try:
            file_id = reactor.create_file(f"still.{MIME[kind]}", still, kind)
            commands[0]["data"]["image"]["upload_id"] = file_id
            session = reactor.create_session(
                config.model, files=[file_id], commands=commands, steps=config.steps
            )
        except VendorError as failed:
            if refused_for_funds(failed):
                ran_dry(self.svc, "clip")  # the maker is told, and it is not tried again
            raise SteeredFailed(f"not started: {str(failed)[:80]}") from None
        made = clock.now()
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO vendor_runs (session_id, model, what, made_at) "
                "VALUES (?, ?, 'clip', ?)",
                (session.id, config.model, made),
            )
        over: Session | None = None
        try:
            over = self._wait(job, session.id, made + config.wait_seconds)
            if over is None:
                raise SteeredFailed("the vendor took too long")
            if over.ended_reason == MODERATED:
                raise SteeredFailed("the vendor's own checker stopped it")
            data = self._fetch(job, session.id)
        except SteeredFailed:
            self._book(job, session.id, self._ran(over, made), ok=False)
            raise
        except Exception as wrong:  # whatever it was, what ran is booked and nothing is left
            self._book(job, session.id, self._ran(over, made), ok=False)
            raise SteeredFailed(f"it fell over ({type(wrong).__name__})") from wrong
        seconds = self._ran(over, made)
        cost = self._book(job, session.id, seconds, ok=True)
        path = self.waiting(job)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(path)  # there in full, or not there
        return Clip(path, seconds, cost)

    def _ran(self, over: Session | None, made: float) -> float:
        """How long the vendor ran it: its own word, or the clock's where it gave none."""
        seconds = over.seconds if over is not None and over.seconds > 0 else 0.0
        if seconds <= 0:
            seconds = self.svc.clock.now() - made
        return round(max(0.0, min(seconds, self.config.wait_seconds + 60.0)), 1)

    def _wait(self, job: Job, session_id: str, until: float) -> Session | None:
        """Watch a run to its end. One that is not over in time is ended, and None comes
        back: nothing is left running at the vendor either way."""
        reactor, clock = self.reactor, self.svc.clock
        assert reactor is not None
        while clock.now() < until:
            self.alive(job)
            try:
                found = reactor.session(session_id)
            except VendorError:
                found = None
            if found is not None and found.closed:
                return found
            clock.sleep(2.0)
        try:
            reactor.end(session_id, "it took too long")
        except VendorError:
            pass  # a run is given a number of steps when it is made: it ends by itself
        return None

    def _fetch(self, job: Job, session_id: str) -> bytes:
        """The run's recording, as one ordinary file."""
        reactor, clock, config = self.reactor, self.svc.clock, self.config
        assert reactor is not None
        listed, waited = "", 0.0
        while not listed:
            self.alive(job)
            try:
                listed, wait = reactor.playlist(session_id)
            except VendorError as failed:
                raise SteeredFailed(f"no recording: {str(failed)[:60]}") from None
            if listed.strip():
                break
            if waited >= config.record_seconds:
                raise SteeredFailed("the recording was not ready in time")
            # Whatever the answer said, a wait is a wait: an empty list with no wait named
            # would otherwise be asked for again at once, and without end.
            listed, wait = "", max(wait, 2.0)
            clock.sleep(wait)
            waited += wait
        first, rest = pieces(listed)
        if not first.startswith("https://") or not rest or len(rest) > config.most_pieces:
            raise SteeredFailed("the recording is not one to fetch")
        whole = bytearray()
        until = clock.now() + config.fetch_seconds
        for address in (first, *rest):
            self.alive(job)
            left = until - clock.now()
            if left <= 0:
                raise SteeredFailed("the recording took too long to fetch")
            try:
                _, _, part = self.raw(
                    "GET", address, timeout=min(30.0, max(1.0, left)), max_bytes=config.piece_bytes
                )
            except (HttpError, HttpTimeout, HttpUnreachable) as failed:
                raise SteeredFailed(
                    f"a piece could not be fetched ({type(failed).__name__})"
                ) from None
            whole += part
            if len(whole) > config.clip_bytes:
                raise SteeredFailed("the recording is larger than a clip")
        try:
            return defragment(bytes(whole))
        except NotAClip as wrong:
            raise SteeredFailed(f"the recording could not be read: {wrong}") from None
