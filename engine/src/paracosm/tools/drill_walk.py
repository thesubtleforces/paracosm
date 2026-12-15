"""Scenes to step into, beside the drill's chats.

A scene is the one thing in the game that somebody else bills by the second, so its
rules are money's rules: a link opens once, nothing is held at the vendor that nobody is
watching, and what the game books is what the vendor ran. This is those rules under
load: many pages at once, a vendor that is sometimes busy and sometimes away, and the
engine killed and started again in the middle.

The pages are the outside world. They are browsers, here a thread of their own, and
they go on asking whatever the engine is doing. Some hold a made-up pass. Some show a
pass a second time. Two show the same pass in the same instant. Some play their scene to
its end, some leave early, some never connect, and some simply go away.

The vendor is the stand-in the tests use (``media/reactor_standin.py``): it keeps its own
count of what ran, and that count is what the game's books are held against at the end.

``--break pass`` has the engine honour a pass that was already used, and the drill has
to notice.
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from paracosm.media.reactor import Reactor
from paracosm.media.reactor_standin import KEY, Vendor
from paracosm.media.studio import Studio
from paracosm.media.walk import DONE, FAILED, READY, RUNNING, WalkRefused, Walks

if TYPE_CHECKING:
    from paracosm.core.engine import Engine
    from paracosm.tools.drill import Drill

SITE = "https://drill.test"
KINDS = ("plays", "plays", "plays", "leaves", "never", "vanishes", "forged", "again", "raced")
LOOK = 2.0  # game seconds between the watcher's looks, and between a page's own steps


@dataclass
class Page:
    """One browser tab that was handed, or made up, a link to a scene."""

    number: int
    kind: str
    secret: str
    token: str = ""
    session: str = ""
    state: str = "new"  # new, opened, entered, live, over, refused
    opens: int = 0  # how many times its pass opened a scene, for anyone
    starts: int = 0
    played: float = 0.0
    seen: float = 0.0
    twin: int | None = None  # the page that shows the same pass in the same instant
    notes: list[str] = field(default_factory=list)


class SceneSide:
    def __init__(self, drill: Drill, count: int) -> None:
        self.d = drill
        self.svc = drill.svc
        self.clock = drill.clock
        self.rng = random.Random(drill.rng.random())
        self.vendor = Vendor(self.clock)  # the outside world: it outlives the engine
        # The stand-in keeps its books in plain lists, and here it is asked from several
        # threads at once: one at a time.
        self._vendor = threading.RLock()

        def one_at_a_time(ask: Any) -> Any:
            def asked(*args: Any, **kwargs: Any) -> Any:
                with self._vendor:
                    return ask(*args, **kwargs)

            return asked

        self.reactor = Reactor(
            KEY, http=one_at_a_time(self.vendor.http), raw=one_at_a_time(self.vendor.raw),
            clock=self.clock,
        )  # fmt: skip
        self.want = max(0, count)
        self.pages: list[Page] = []
        self.walks: Walks | None = None
        self.broken = False
        self.most_held = 0
        self.vendor_faults = 0
        self._honoured: dict[str, str] = {}  # with --break pass: passes already used once
        self._must: list[str] = []  # kinds of page that are to arrive next, come what may
        self._lock = threading.RLock()
        self._stop_watch = threading.Event()
        self._watch: threading.Thread | None = None
        self._stop_pages = threading.Event()
        self._browsers = threading.Thread(target=self._browse, name="pages", daemon=True)
        self.svc.switches.set("walks", True)
        self._browsers.start()

    # -- the process: started, killed and started again with the engine --------------------------

    def start(self, engine: Engine) -> None:
        studio = engine.studio if engine.studio is not None else Studio(engine, None).install()
        engine.studio = studio
        walks = Walks(studio, self.reactor, site=SITE).install()
        walks.shows = frozenset(("keys", "world"))  # the drill's pages are today's
        # The drill is about a scene's life, not about what a day may cost: nothing here
        # is refused for the money.
        walks.config = replace(walks.config, daily_usd=1e9)
        walks._line = lambda walk: "drill"  # type: ignore[method-assign]
        if self.broken:
            self._honour_twice(walks)
        self._stop_watch = threading.Event()
        self._watch = threading.Thread(
            target=walks.run, args=(self._stop_watch, LOOK / self.clock.speed), name="scenes",
            daemon=True,
        )  # fmt: skip
        self._watch.start()
        with self._lock:
            self.walks = walks

    def stop(self) -> None:
        with self._lock:
            self.walks = None
        self._stop_watch.set()
        if self._watch is not None:
            self._watch.join(timeout=30)

    def close(self) -> None:
        self._stop_pages.set()
        self._browsers.join(timeout=30)
        self.stop()

    # -- breaking it on purpose ------------------------------------------------------------------

    def break_passes(self) -> None:
        """Have the engine honour a pass it has already traded: the fault a link that
        can be passed around would be."""
        self.broken = True
        with self._lock:
            # And links that will be shown twice, whatever luck would have handed out.
            self._must = ["again", "raced", "again"]
            if self.walks is not None:
                self._honour_twice(self.walks)

    def _honour_twice(self, walks: Walks) -> None:
        opening = walks.open

        def twice(secret: str) -> dict[str, Any]:
            try:
                found = opening(secret)
            except WalkRefused:
                if secret not in self._honoured:
                    raise
                return {"token": self._honoured[secret], "title": "", "seconds": 90, "scene": {}}
            self._honoured[secret] = str(found["token"])
            return found

        walks.open = twice  # type: ignore[method-assign]

    # -- the maker's side: links are made, the vendor has its moods -------------------------------

    def act(self, wave: int) -> None:
        """Each wave a few more links are made and handed out, and now and then the
        vendor is busy, or away, for a moment."""
        with self._lock:
            walks = self.walks
            made = len([p for p in self.pages if p.kind != "forged"])
            if walks is not None:
                for _ in range(min(max(0, self.want - made), max(2, self.want // 6))):
                    self._arrive(walks)
                while self._must:
                    self._arrive(walks, self._must.pop())
        if self.d.faults and wave % 3 == 0:
            self.vendor_faults += 1
            if self.rng.random() < 0.5:
                self.vendor.busy = self.rng.randint(1, 3)
            else:
                self.vendor.down = True
                threading.Timer(0.15, lambda: setattr(self.vendor, "down", False)).start()

    def _arrive(self, walks: Walks, kind: str = "") -> None:
        kind = kind or self.rng.choice(KINDS)
        number = len(self.pages)
        if kind == "forged":
            made_up = "".join(self.rng.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(32))
            self.pages.append(Page(number, kind, made_up))
            return
        secret = walks.try_it().split("#", 1)[1]
        page = Page(number, kind, secret)
        self.pages.append(page)
        if kind == "raced":
            self.pages.append(Page(number + 1, "raced", secret, twin=number))
            page.twin = number + 1

    # -- the pages: a thread of their own, which outlives the engine ------------------------------

    def _browse(self) -> None:
        while not self._stop_pages.wait(LOOK / self.clock.speed):
            with self._lock:
                walks, pages = (
                    self.walks,
                    [p for p in self.pages if p.state not in ("over", "refused")],
                )
            if walks is None:
                continue  # the game is down: a browser can only ask again
            self.most_held = max(self.most_held, len(self._open_at_vendor()))
            raced = [p for p in pages if p.kind == "raced" and p.state == "new"]
            for page in pages:
                if page in raced and page.twin is not None and page.number > page.twin:
                    continue  # its twin starts the two of them together
                try:
                    if page in raced:
                        self._race(walks, page)
                    else:
                        self._step(walks, page)
                except WalkRefused as refused:
                    self._refused(page, refused)
                except Exception as wrong:  # the engine stopping under a page is not a fault
                    page.notes.append(type(wrong).__name__)

    def _open_at_vendor(self) -> list[str]:
        with self._vendor:
            return self.vendor.open_sessions()

    def _play(self, session: str, seconds: float) -> None:
        """The scene has been playing in this page for that long."""
        with self._vendor:
            if session in self.vendor.sessions:
                self.vendor.play(session, seconds)

    def _race(self, walks: Walks, page: Page) -> None:
        """Two pages show the same pass in the same instant."""
        twin = self.pages[page.twin] if page.twin is not None else page
        gate = threading.Barrier(2)

        def show(one: Page) -> None:
            try:
                gate.wait(timeout=5)
                self._open(walks, one)
            except WalkRefused as refused:
                self._refused(one, refused)
            except Exception as wrong:
                one.notes.append(type(wrong).__name__)

        other = threading.Thread(target=show, args=(twin,))
        other.start()
        show(page)
        other.join(timeout=10)

    def _open(self, walks: Walks, page: Page) -> None:
        found = walks.open(page.secret)
        with self._lock:
            page.token, page.state, page.seen = str(found["token"]), "opened", self.clock.now()
            for one in self.pages:  # whoever holds this pass: it has now opened once more
                if one.secret == page.secret:
                    one.opens += 1

    def _refused(self, page: Page, refused: WalkRefused) -> None:
        page.notes.append(refused.code)
        final = ("over", "signed_out", "no_means", "gone", "resting", "not_today", "not_open")
        if page.state == "new":
            page.state = "refused"
        elif refused.code in final:
            page.state = "over"

    def _step(self, walks: Walks, page: Page) -> None:
        now = self.clock.now()
        if page.state == "new":
            self._open(walks, page)
            if page.kind == "again":
                # The same link, shown again a moment later (by its holder, or by whoever
                # it was passed to).
                try:
                    self._open(walks, Page(-1, "copy", page.secret))
                except WalkRefused:
                    page.notes.append("copy refused")
            return
        if page.state == "opened":
            answer = walks.enter(page.token, ("world",))
            if answer["status"] == "go":
                page.session, page.state, page.seen = str(answer["session"]), "entered", now
                page.starts += 1
            return
        if page.kind == "vanishes" and page.state in ("entered", "live"):
            if now - page.seen > 12:
                page.state = "over"  # the tab was closed: nothing more is ever asked
            return
        if page.state == "entered":
            if page.kind == "never":
                # It never connects. It goes on saying it is there, and asks again when
                # the engine has given up on the scene.
                beat = walks.beat(page.token)
                if beat["status"] == "ready":
                    page.state = "opened"
                elif beat["status"] == "over":
                    page.state = "over"
                return
            self._play(page.session, 5.0)
            beat = walks.beat(page.token, live=True)
            # Only a scene the game still holds counts as played here. One the game gave
            # up on in the meantime (it was slow to be reached, or the engine was down)
            # is asked for again, as a real page would ask.
            if beat["status"] == "live":
                page.state, page.seen, page.played = "live", now, 5.0
            elif beat["status"] == "ready":
                page.state = "opened"
            else:
                page.state = "over"
            return
        if page.state == "live":
            beat = walks.beat(page.token, live=True)
            if beat["status"] != "live":
                page.state = "over"
                return
            ran = now - page.seen
            if ran > 0:
                self._play(page.session, ran)
                page.played += ran
                page.seen = now
            if page.kind == "leaves" and page.played > 25:
                walks.leave(page.token)
                page.state = "over"

    # -- the end: everything runs out, and the books are held against the vendor's ----------------

    def finish(self) -> None:
        """Let every scene that is open run to its end, with the engine up."""
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            with self._lock:
                live = [p for p in self.pages if p.state in ("new", "opened", "entered", "live")]
                # A page that never connects keeps asking until its scene has no tries left.
                live = [p for p in live if not (p.kind == "never" and p.starts >= 3)]
            if not live and not self._open_at_vendor():
                break
            time.sleep(0.05)
        self._stop_pages.set()
        self._browsers.join(timeout=30)
        # Whatever a vanished page left behind is ended by the engine, in its own time.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self._open_at_vendor():
            time.sleep(0.05)

    def verify(self) -> list[str]:
        """Everything that went wrong, in words. Nothing, if nothing did."""
        wrong: list[str] = []
        db, report = self.svc.db, self.d.report
        seen: set[str] = set()
        for page in self.pages:
            if page.secret in seen:
                continue
            seen.add(page.secret)
            if page.kind == "forged" and page.opens:
                wrong.append(f"page {page.number}: a made-up pass opened a scene")
            elif page.opens > 1:
                wrong.append(f"page {page.number}: one pass opened a scene {page.opens} times")
        still = self._open_at_vendor()
        if still:
            wrong.append(f"{len(still)} scenes were left running at the vendor")
        marks = ", ".join("?" for _ in RUNNING)
        held = db.scalar(f"SELECT COUNT(*) FROM walks WHERE status IN ({marks})", RUNNING)
        if held:
            wrong.append(f"{held} scenes are still marked as held at the vendor")
        places = self.walks_places
        if self.most_held > places:
            wrong.append(f"{self.most_held} scenes were held at once, with {places} places")
        ours = {row["session_id"]: row for row in db.query("SELECT * FROM vendor_runs")}
        for session_id, session in self.vendor.sessions.items():
            mine = ours.get(session_id)
            if mine is None:
                wrong.append("the vendor ran a scene the game has no record of")
                continue
            theirs = session["updated_at"] - session["created_at"]
            if not mine["closed"] or abs(float(mine["seconds"] or 0.0) - theirs) > 4.0:
                wrong.append(
                    f"a scene the vendor ran for {theirs:.0f} seconds is booked as "
                    f"{float(mine['seconds'] or 0.0):.0f}"
                )
        if set(ours) - set(self.vendor.sessions):
            wrong.append("the game booked a scene the vendor never ran")
        total = "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE kind = 'walk'"
        booked = float(db.scalar(total) or 0.0)
        run = float(db.scalar("SELECT COALESCE(SUM(cost_usd), 0) FROM vendor_runs") or 0.0)
        if abs(booked - run) > 0.0001 * max(1, len(ours)):
            wrong.append(f"the ledger holds ${booked:.4f} for scenes that cost ${run:.4f}")
        played = [p for p in self.pages if p.kind in ("plays", "leaves") and p.played > 0]
        done = int(db.scalar("SELECT COUNT(*) FROM walks WHERE status = ?", (DONE,)) or 0)
        if done < len([p for p in played if p.state == "over"]) - 1:
            wrong.append(f"{len(played)} scenes were played and only {done} are marked as played")
        often = "SELECT COUNT(*) FROM walks WHERE status IN (?, ?) AND tries > 3"
        never = int(db.scalar(often, (READY, FAILED)) or 0)
        if never:
            wrong.append(f"{never} scenes were started more than three times")
        report.scene_pages = len(self.pages)
        report.scene_runs = len(self.vendor.sessions)
        report.scenes_played = done
        report.scene_refusals = sum(1 for p in self.pages if p.state == "refused")
        report.scene_seconds = round(sum(float(row["seconds"] or 0.0) for row in ours.values()))
        report.vendor_faults = self.vendor_faults
        return wrong

    @property
    def walks_places(self) -> int:
        from paracosm.media.config import load_media
        from paracosm.media.walk import places_held

        return places_held(self.svc.db, load_media().walk)
