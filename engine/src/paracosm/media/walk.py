"""Stepping inside: the last place of a finished story, to walk around in for a minute.

A scene is the most expensive thing the game makes, and the only one a vendor bills by
the second whether or not anyone is looking. So every part of its life is the engine's
to decide, and nothing is left to the page that shows it:

- It is *built* from the story's own record, by the top writer and the picture service,
  and nothing is taken for the building.
- It is *opened* by a pass. There is no standing link: a tap by the signed-in buyer
  makes a pass that is good for two minutes and for one opening. The page trades the
  pass for a token of its own, and only the hashes of either are ever written down.
- It is *started* by the engine, at the vendor, with its picture and its description
  already in place and a length after which the vendor ends it by itself. The page is
  handed a token that reaches that one scene and nothing else. The vendor's key stays
  here.
- It is *paid for* only when the vendor's own recording shows it playing. A scene that
  never plays costs its player nothing, and can be opened again.
- It is *ended* by the engine: at its time, when its page goes quiet, when its player
  leaves. The vendor's own limit is behind that, for a day the engine is down.
- It is *booked* at the seconds the vendor reports times the vendor's listed price, and
  each day the vendor's count is set beside the game's.

A scene never changes a story. Nothing seen in one is written anywhere.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from paracosm.clock import Clock
from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.commons import SAY, WALK
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import Job
from paracosm.core.outcome import TurnOutcome
from paracosm.game.models import CampaignState, load_state
from paracosm.ids import WALK as WALK_ID
from paracosm.ids import is_id, new_id
from paracosm.llm.base import LLMError
from paracosm.llm.costs import BudgetExceeded
from paracosm.media.config import WalkConfig
from paracosm.media.fal import KEY_ENV as FAL_KEY_ENV
from paracosm.media.fal import MediaError
from paracosm.media.keepsake import ONEOFFS_ON_INSPIRED
from paracosm.media.reactor import KEY_ENV as REACTOR_KEY_ENV
from paracosm.media.reactor import (
    Reactor,
    Session,
    VendorBusy,
    VendorError,
    VendorRefused,
    pieces,
)
from paracosm.media.studio import Studio, _named
from paracosm.media.walk_scene import (
    Act,
    Scene,
    SceneInvalid,
    scene_from,
    scene_request,
    still_prompt,
)
from paracosm.paths import WORLDS_DIR
from paracosm.store import mediastore
from paracosm.store.db import MainDB
from paracosm.store.identities import TableRef
from paracosm.store.tables import CampaignRow, TableStore

if TYPE_CHECKING:
    from paracosm.app import Services
    from paracosm.core.engine import Engine

WALK_JOB = "walk"  # builds a scene
ALLOWANCE = "walks"  # what a plan gives
CREDIT = "walk"  # what is bought on its own
SWITCH = "walks"
BUILDING, READY, ENTERED, LIVE = "building", "ready", "entered", "live"
DONE, FAILED, EXPIRED = "done", "failed", "expired"
OPEN = (BUILDING, READY, ENTERED, LIVE)  # not yet over
RUNNING = (ENTERED, LIVE)  # a scene is held at the vendor
WRITER_SECONDS = 75.0
PRICE_KEY, PLACES_KEY, AUDIT_KEY = "walk.price", "walk.places", "walk.audit"
FRESH_SECONDS = 6 * 3600.0  # how long the vendor's word on price and places is kept
LINE_FRESH = 12.0  # a page that has not asked for this long has left the line
TRY_SECONDS = 600  # how long the maker's own test pass is good for
MODERATED = "MODERATED"
# What a pass that opens nothing is told: one that was used, one a newer pass replaced,
# and one that was made up are all the same to whoever holds them, and the way on is too.
USED = ("this link has been used, or a newer one has taken its place. In the game, tap "
        "“Step inside” for a fresh one")  # fmt: skip
# The vendor's count may run this far past the game's before an alarm is raised.
DRIFT_SECONDS, DRIFT_SHARE = 60, 0.10
# How often the watcher looks for a run at the vendor that nothing here holds, and how old
# a cutscene's run must be before it is taken for one: its maker may still be at work.
ORPHAN_EVERY, CLIP_ORPHAN_AFTER = 20.0, 1800.0


class WalkRefused(Exception):
    """What a page asked for cannot be done. ``code`` is for the page, the words for a
    person."""

    def __init__(self, code: str, words: str, status: int = 403) -> None:
        super().__init__(words)
        self.code, self.words, self.status = code, words, status


@dataclass(frozen=True)
class Walk:
    id: str
    player_id: str
    table_id: str
    campaign_id: str
    means: str
    status: str
    cap_seconds: int
    tries: int
    pass_expires: float | None
    page_seen: float | None
    page_live: float | None
    waiting_since: float | None
    session_id: str | None
    session_made: float | None
    token: str | None
    live_at: float | None
    ends_at: float | None
    seconds: float
    cost_usd: float
    ended_reason: str | None
    created_at: float


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _walk(row: Any) -> Walk:
    return Walk(
        id=row["id"], player_id=row["player_id"], table_id=row["table_id"],
        campaign_id=row["campaign_id"], means=row["means"], status=row["status"],
        cap_seconds=int(row["cap_seconds"]), tries=int(row["tries"]),
        pass_expires=row["pass_expires"], page_seen=row["page_seen"],
        page_live=row["page_live"], waiting_since=row["waiting_since"],
        session_id=row["session_id"], session_made=row["session_made"], token=row["token"],
        live_at=row["live_at"], ends_at=row["ends_at"], seconds=float(row["seconds"]),
        cost_usd=float(row["cost_usd"]), ended_reason=row["ended_reason"],
        created_at=float(row["created_at"]),
    )  # fmt: skip


# A scene with no story behind it, for the maker's own test: a starter world's opening
# picture, and words written by hand to go with it.
TRY_WORLD = "silent-bell"
TRY_SCENE = Scene(
    subject="the great bronze bell",
    base=(
        "A great bronze bell hung in an open timber bell tower above a snowy mountain "
        "village in clear winter light. The world contains EXACTLY ONE great bronze bell "
        "straight ahead at a fixed position AND EXACTLY ONE snowy village in the valley "
        "below at a fixed position. Soft painted illustration."
    ),
    idle="Meltwater gathers along the bell's rim and falls in slow bright drops.",
    travel="The timbers pass on either side as the way leads on around the bell.",
    acts=(
        Act(
            "Ring the bell",
            "The great bronze bell swings once on its beam and sounds, "
            "shedding its meltwater in a bright spray, and hangs still again.",
        ),
        Act(
            "Let it snow",
            "Snow begins to fall past the timbers and over the village "
            "below, thickening the white on every roof, and thins to a few slow flakes.",
        ),
    ),
    still="A great bronze bell in a timber tower above a snowy village.",
)


class Walks:
    def __init__(self, studio: Studio, reactor: Reactor | None, *, site: str = "") -> None:
        self.studio = studio
        self.e: Engine = studio.engine
        self.svc = studio.svc
        self.reactor = reactor
        self.config = studio.config.walk
        configured = str(self.svc.config.section("api").get("site") or "")
        self.site = (site or configured).rstrip("/")
        self.worlds_dir: Path = WORLDS_DIR
        self._admit = threading.Lock()  # one page at a time is shown to a place
        self._looked = 0.0  # when runs that nothing holds were last looked for

    def install(self) -> Walks:
        self.e.walks = self
        self.e.extra_jobs[WALK_JOB] = self.job
        self.e.counter.also_forget.append(self.forget)
        return self

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    def _log(self, name: str, walk: Walk, **props: Any) -> None:
        self.svc.events.log(name, player_id=walk.player_id or None, table_id=walk.table_id or None,
                            walk=walk.id, **props)  # fmt: skip

    # -- the rows ------------------------------------------------------------------------------

    def get(self, walk_id: str) -> Walk | None:
        if not is_id(walk_id, WALK_ID):
            return None
        row = self.svc.db.query_one("SELECT * FROM walks WHERE id = ?", (walk_id,))
        return _walk(row) if row else None

    def _set(self, walk_id: str, **fields: Any) -> None:
        fields["updated_at"] = self.svc.clock.now()
        names = ", ".join(f"{name} = ?" for name in fields)
        with self.svc.db.tx() as conn:
            conn.execute(f"UPDATE walks SET {names} WHERE id = ?", (*fields.values(), walk_id))

    def _set_if(self, walk: Walk, **fields: Any) -> bool:
        """Write to a scene only if it is still held as the caller saw it: the same run at
        the vendor, or none. A look that took a moment must not write over what another
        did meanwhile."""
        fields["updated_at"] = self.svc.clock.now()
        names = ", ".join(f"{name} = ?" for name in fields)
        with self.svc.db.tx() as conn:
            took = conn.execute(
                f"UPDATE walks SET {names} WHERE id = ? AND session_id IS ?",
                (*fields.values(), walk.id, walk.session_id),
            ).rowcount
        return bool(took == 1)

    def _where(self, clause: str, params: tuple[Any, ...] = ()) -> list[Walk]:
        rows = self.svc.db.query(f"SELECT * FROM walks WHERE {clause}", params)
        return [_walk(row) for row in rows]

    def _open_for(self, table_id: str, campaign_id: str) -> Walk | None:
        """The scene of a story that is not yet over, if it has one."""
        marks = ", ".join("?" for _ in OPEN)
        found = self._where(
            f"table_id = ? AND campaign_id = ? AND status IN ({marks}) "
            "ORDER BY created_at DESC LIMIT 1",
            (table_id, campaign_id, *OPEN),
        )
        return found[0] if found else None

    def _open_of(self, player_id: str) -> list[Walk]:
        marks = ", ".join("?" for _ in OPEN)
        return self._where(
            f"player_id = ? AND status IN ({marks}) AND means != 'maker' ORDER BY created_at",
            (player_id, *OPEN),
        )

    # -- may one be made? ----------------------------------------------------------------------

    def on(self) -> bool:
        """Whether scenes are open at all: the switch, the vendor's key, and an address
        for the page that shows them."""
        return bool(self.reactor is not None and self.site and self.svc.switches.get(SWITCH))

    def can_make(self, platform: str) -> bool:
        studio = self.studio
        return (
            self.on()
            and studio.fal is not None
            and platform in studio.shows
            and studio.config.piece("walk_still") is not None
            and not self.svc.switches.get("media_paused")
        )

    def _sold_on(self, state: CampaignState) -> bool:
        """Nothing is sold one at a time on a story built on someone else's property."""
        return not state.notes.get("inspired") or bool(self.svc.switches.get(ONEOFFS_ON_INSPIRED))

    def _means(self, player_id: str, state: CampaignState | None) -> str:
        """How this player would pay for one more scene: "plan", "credit", or "". A scene
        already asked for and not yet over holds its place: nobody builds five scenes on
        the strength of one."""
        player = self.svc.identities.get_player(player_id)
        held = self._open_of(player_id)
        from_plan = sum(1 for walk in held if walk.means == "plan")
        from_credit = sum(1 for walk in held if walk.means == "credit")
        if player is not None:
            left = self.svc.entitlements.standing(player).left(ALLOWANCE)
            if left - from_plan > 0:
                return "plan"
        sold = state is None or self._sold_on(state)
        if sold and self.svc.allowances.unused(player_id, CREDIT) - from_credit > 0:
            return "credit"
        return ""

    def _still_good(self, walk: Walk) -> bool:
        """Whether the way a scene was to be paid for is still there, now that it is
        about to be started."""
        if walk.means == "maker":
            return True
        player = self.svc.identities.get_player(walk.player_id)
        if player is None or player.status != "active":
            return False
        if walk.means == "plan":
            return self.svc.entitlements.standing(player).left(ALLOWANCE) > 0
        return self.svc.allowances.unused(walk.player_id, CREDIT) > 0

    def _on_sale(self, player_id: str, platform: str, state: CampaignState) -> bool:
        product = self.svc.catalogue.products.get(CREDIT)
        player = self.svc.identities.get_player(player_id)
        return (
            product is not None
            and product.enabled
            and bool(self.e.shop.open(platform, player))
            and self._sold_on(state)
        )

    def within_reach(
        self, player_id: str, platform: str, state: CampaignState, table: TableRef | None,
        campaign_id: str = "",
    ) -> bool:  # fmt: skip
        """Would asking lead anywhere: to a scene being made, to one that is waiting, or
        to one that can be bought? A button that leads nowhere is not shown."""
        if not state.ended or state.form == "daily" or not self.can_make(platform):
            return False
        if table is None or table.kind == "group":
            return False
        if campaign_id and self._open_for(table.id, campaign_id) is not None:
            return True
        return bool(self._means(player_id, state)) or self._on_sale(player_id, platform, state)

    # -- asking for one ------------------------------------------------------------------------

    def ask(
        self, store: TableStore, action: Action, row: CampaignRow, state: CampaignState
    ) -> TurnOutcome:
        if not state.ended:
            return self._notice("walk.not_finished")
        table = self.e.table_of(action)
        if table is None or table.kind == "group":
            return self._notice("walk.private_only")
        if not self.can_make(action.platform):
            return self._notice("walk.not_open")
        held = self._open_for(table.id, row.id)
        if held is not None:
            return self._standing(held, state.title)
        means = self._means(action.player_id, state)
        if not means:
            waiting = self._open_of(action.player_id)
            if waiting:
                return self._notice("walk.waiting", title=self._title_of(waiting[0]))
            return self._offer(action, state)
        if self.misses_today(action.player_id) >= self.config.misses_a_day:
            return self._notice("walk.not_today")  # nothing is built that would not start
        walk_id = new_id(WALK_ID)
        now = self.svc.clock.now()
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
                "cap_seconds, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (walk_id, action.player_id, table.id, row.id, means, BUILDING,
                 self.config.seconds, now, now),
            )  # fmt: skip
        self.svc.events.log("walk.asked", player_id=action.player_id, table_id=table.id,
                            walk=walk_id, means=means)  # fmt: skip
        return TurnOutcome(
            Reply(kind="notice", text=self._t("walk.started", title=state.title),
                  extra={"aside": True}),
            outbox=[{"kind": "job", "job": WALK_JOB, "priority": 6,
                     "payload": {"walk": walk_id, "campaign": row.id,
                                 "player": action.player_id}}],
        )  # fmt: skip

    def _title_of(self, walk: Walk) -> str:
        state = self._state(walk)
        return state.title if state is not None else ""

    def _standing(self, walk: Walk, title: str) -> TurnOutcome:
        """Where a scene that is not yet over stands, said to its player."""
        if walk.status == BUILDING:
            return self._notice("walk.on_its_way", title=title)
        if walk.status in RUNNING:
            return self._notice("walk.open_now", title=title)
        return self._ready_card(walk, title)

    def _ready_card(self, walk: Walk, title: str) -> TurnOutcome:
        go = Choice(key=f"wk:go:{walk.id}", label=self._t("walk.button"), emoji="🚪")
        text = self._t("walk.ready", title=title, seconds=walk.cap_seconds)
        return TurnOutcome(Reply(kind="card", text=text, choices=(go,), extra={"aside": True}))

    def _offer(self, action: Action, state: CampaignState) -> TurnOutcome:
        product = self.svc.catalogue.products.get(CREDIT)
        if product is None or not self._on_sale(action.player_id, action.platform, state):
            key = "walk.not_on_inspired" if not self._sold_on(state) else "walk.not_open"
            return self._notice(key)
        self.svc.events.log("offer.shown", player_id=action.player_id,
                            table_id=action.table_id, where="walk")  # fmt: skip
        text = self._t("walk.offer", title=state.title, stars=product.stars,
                       seconds=self.config.seconds)  # fmt: skip
        if action.platform in self.e.shop.stores:
            # In the app a thing is bought on the Plans screen, with the store's own price.
            return TurnOutcome(Reply(kind="card", text=text.rsplit(". ", 1)[0] + ".",
                                     extra={"aside": True, "open": "plans"}))  # fmt: skip
        label = self._t("plans.buy", name=product.name, stars=product.stars)
        buy = Choice(key=f"buy:{CREDIT}", emoji="⭐", label=label)
        return TurnOutcome(Reply(kind="card", text=text, choices=(buy,), extra={"aside": True}))

    def worth_saying(self, action: Action) -> bool:
        """Whether the scene the game is about to announce is still there to open."""
        walk = self.get(str(action.data.get("walk") or ""))
        return walk is not None and walk.status == READY

    def said(self, action: Action) -> TurnOutcome:
        """The game's own word at a table that a scene is ready."""
        walk = self.get(str(action.data.get("walk") or ""))
        if walk is None or walk.status != READY:
            return TurnOutcome(Reply(kind="none", text=""))
        return self._ready_card(walk, self._title_of(walk))

    def menu(self, action: Action, key: str) -> TurnOutcome | None:
        if not key.startswith("wk:go:"):
            return None
        walk = self.get(key.split(":", 2)[2])
        if walk is None or walk.player_id != action.player_id or walk.table_id != action.table_id:
            return self._notice("walk.gone")
        title = self._title_of(walk)
        if walk.status != READY:
            if walk.status in (BUILDING, *RUNNING):
                return self._standing(walk, title)
            return self._notice("walk.used" if walk.status == DONE else "walk.gone", title=title)
        if not self.on():
            return self._notice("walk.not_open")
        url = self.pass_for(walk)
        if not url:
            # It began, or went, between the look and the making of the pass.
            now = self.get(walk.id)
            if now is not None and now.status in (BUILDING, *RUNNING):
                return self._standing(now, title)
            return self._notice("walk.gone")
        opens = Choice(key="open", label=self._t("walk.open"), emoji="🚪", url=url)
        text = self._t("walk.pass", minutes=max(1, self.config.pass_seconds // 60))
        return TurnOutcome(Reply(kind="card", text=text, choices=(opens,), extra={"aside": True}))

    # -- building it ---------------------------------------------------------------------------

    def _queue(self, table_id: str, work: Any) -> Any:
        """Do something to a table's own files behind whatever the table is doing."""
        return self.svc.queues.submit(table_id, work).result(timeout=90)

    def _state(self, walk: Walk) -> CampaignState | None:
        home = self.svc.config.home
        if not walk.campaign_id or not TableStore.exists(home, walk.table_id):
            return None
        with TableStore(home, walk.table_id, self.svc.clock) as store:  # a look: it only reads
            row = store.campaign(walk.campaign_id)
        if row is None or not row.state:
            return None
        return load_state(row.state)

    def job(self, job: Job) -> None:
        walk = self.get(str(job.payload.get("walk") or ""))
        if walk is None or walk.status != BUILDING:
            return
        home = self.svc.config.home
        if not TableStore.exists(home, walk.table_id):
            self._set(walk.id, status=EXPIRED, ended_reason="its table is gone")
            return
        with TableStore(home, walk.table_id, self.svc.clock) as store:
            row = store.campaign(walk.campaign_id)
            if row is None or not row.state:
                self._set(walk.id, status=EXPIRED, ended_reason="its story is gone")
                return
            state = load_state(row.state)
            journal = store.journal_tail(row.id, limit=100_000)
            kept = store.meta_get(f"walk:{row.id}")
        scene, still = self._kept(walk, kept)
        try:
            if scene is None:
                scene = self._write(job, walk, state, journal)
            if still is None:
                still = self._draw(job, walk, state, scene)
        except (LLMError, SceneInvalid, MediaError, BudgetExceeded) as failed:
            self._set(walk.id, status=FAILED, ended_reason=type(failed).__name__)
            self._log("walk.failed", walk, why=type(failed).__name__, step="build")
            self.e.system_action(
                walk.table_id, SAY, key=f"say:{job.id}", data={"say": "walk.failed"}
            )
            return
        words = json.dumps({"scene": scene.to_json(), "still": still}, ensure_ascii=False)
        campaign = walk.campaign_id

        def keep() -> bool:
            if not TableStore.exists(home, walk.table_id):
                return False
            with TableStore(home, walk.table_id, self.svc.clock) as table:
                found = table.campaign(campaign)
                if found is None or found.status == "deleted":
                    return False
                table.meta_set(f"walk:{campaign}", words)
            return True

        if not self._queue(walk.table_id, keep):
            self._set(walk.id, status=EXPIRED, ended_reason="its story is gone")
            return
        self._set(walk.id, status=READY)
        self._log("walk.ready", walk)
        self.e.system_action(walk.table_id, WALK, key=f"walk:{walk.id}:ready",
                             data={"walk": walk.id, "story": campaign})  # fmt: skip

    def _kept(self, walk: Walk, kept: str | None) -> tuple[Scene | None, str | None]:
        """A scene written for this story before, and its still, if both are still here:
        a second scene of the same story is the same place."""
        if not kept:
            return None, None
        try:
            raw = json.loads(kept)
            scene = Scene.from_json(raw["scene"])
        except (ValueError, KeyError, TypeError):
            return None, None
        name = str(raw.get("still") or "")
        home = self.svc.config.home
        there = mediastore.find(home, walk.table_id, walk.campaign_id, name) is not None
        return scene, name if there else None

    def _write(
        self, job: Job, walk: Walk, state: CampaignState, journal: list[dict[str, Any]]
    ) -> Scene:
        """Have the top writer turn the story's own record into a scene's parts."""
        player = self.svc.identities.get_player(walk.player_id)
        deadline = Deadline(self.svc.clock, WRITER_SECONDS)
        request = scene_request(
            state, journal, budget=self.e.line_for(player),
            timeout_s=deadline.allow(WRITER_SECONDS, reserve=1.0),
            meta={"player_id": walk.player_id, "table_id": walk.table_id, "turn_id": job.id},
        )  # fmt: skip
        last: Exception = SceneInvalid("no answer")
        for skip in (0, 1):
            result = self.e.models.call("planner", request, tier="top", deadline=deadline,
                                        skip=skip)  # fmt: skip
            if result.refused:
                raise SceneInvalid("the writer declined")
            try:
                return scene_from(result.data, state)
            except SceneInvalid as bad:
                last = bad
                self.svc.events.log("turn.invalid_output", role="walk", why=str(bad)[:200])
        raise last

    def _draw(self, job: Job, walk: Walk, state: CampaignState, scene: Scene) -> str:
        """Draw the wide still the scene opens on, and keep it beside its story. Returns
        the name it is kept under."""
        studio = self.studio
        part = _named(Job(id=f"walk:{walk.id}", kind=WALK_JOB, table_id=walk.table_id,
                          payload={"campaign": walk.campaign_id, "player": walk.player_id},
                          priority=job.priority, attempts=job.attempts), "still")  # fmt: skip
        done = studio._row(part.id)
        url = str(done["url"]) if done is not None and done["url"] else ""
        if not url:
            piece = studio.config.piece("walk_still")
            assert piece is not None
            asked = studio._image_payload(piece, still_prompt(state, scene))
            made = studio._make(part, "walk_still", asked)
            url = made.url
            studio._write(part, "walk", "made", url=url, cost=made.cost)
        name = studio._copy(part, url)
        if not name:
            raise MediaError("the still could not be kept")
        return name

    # -- the pass ------------------------------------------------------------------------------

    def pass_for(self, walk: Walk, lasts: int = 0) -> str:
        """A way in, for whoever is handed it, once, soon. Making a new one ends the last,
        and signs out any page that held the scene before it began. A scene that has
        begun is its page's: no pass is made for it, and "" comes back."""
        secret = secrets.token_urlsafe(24)
        now = self.svc.clock.now()
        with self.svc.db.tx() as conn:
            made = conn.execute(
                "UPDATE walks SET pass_hash = ?, page_hash = NULL, waiting_since = NULL, "
                "pass_expires = ?, updated_at = ? WHERE id = ? AND status = ?",
                (_hash(secret), now + (lasts or self.config.pass_seconds), now, walk.id, READY),
            ).rowcount
        return f"{self.site}/walk#{secret}" if made == 1 else ""

    def _by_page(self, token: str) -> Walk:
        found = self._where("page_hash = ?", (_hash(token),)) if token else []
        if not found:
            raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
        return found[0]

    def _material(self, walk: Walk) -> tuple[Scene, bytes, str, str]:
        """A scene's words, its still, the still's kind, and the title to show."""
        home = self.svc.config.home
        if walk.means == "maker" and not walk.campaign_id:
            art = self.worlds_dir / TRY_WORLD / "opening.jpg"
            if not art.is_file():
                raise WalkRefused("gone", "the test scene's picture is not here", 404)
            return TRY_SCENE, art.read_bytes(), "image/jpeg", "A test scene"
        if TableStore.exists(home, walk.table_id):
            with TableStore(home, walk.table_id, self.svc.clock) as store:  # only reads
                kept = store.meta_get(f"walk:{walk.campaign_id}")
                row = store.campaign(walk.campaign_id)
            scene, name = self._kept(walk, kept)
            found = mediastore.read(home, walk.table_id, walk.campaign_id, name) if name else None
            if scene is not None and found is not None and row is not None and row.state:
                return scene, found[0], found[1], load_state(row.state).title
        self._set(walk.id, status=EXPIRED, ended_reason="its story is gone")
        raise WalkRefused("gone", "that scene is no longer here", 404)

    def open(self, secret: str) -> dict[str, Any]:
        """Trade a pass for a page's own token, once. What comes back is what the page
        needs to show the scene: its words, and how long it runs."""
        if not self.on():
            raise WalkRefused("not_open", "scenes are not open just now", 404)
        now = self.svc.clock.now()
        found = self._where("pass_hash = ?", (_hash(secret),)) if secret else []
        walk = found[0] if found else None
        if walk is None or walk.status != READY:
            self.svc.events.log("walk.refused", why="pass")
            raise WalkRefused("pass_used", USED)
        if walk.pass_expires is None or walk.pass_expires < now:
            self._set(walk.id, pass_hash=None, pass_expires=None)
            self._log("walk.refused", walk, why="stale")
            raise WalkRefused("pass_stale", "this link has run out: ask for the scene again")
        scene, _, _, title = self._material(walk)
        token = secrets.token_urlsafe(32)
        with self.svc.db.tx() as conn:
            # Only one of two pages that show the same pass in the same instant gets in.
            took = conn.execute(
                "UPDATE walks SET pass_hash = NULL, pass_expires = NULL, page_hash = ?, "
                "page_seen = ?, page_live = NULL, updated_at = ? WHERE id = ? AND pass_hash = ? "
                "AND status = ?",
                (_hash(token), now, now, walk.id, _hash(secret), READY),
            ).rowcount
        if took != 1:
            self._log("walk.refused", walk, why="raced")
            raise WalkRefused("pass_used", USED)
        self._log("walk.opened", walk)
        return {"token": token, "title": title, "seconds": walk.cap_seconds,
                "model": self.config.model, "scene": scene.for_page()}  # fmt: skip

    # -- a place, and the scene started at the vendor ------------------------------------------

    def places(self) -> int:
        return places_held(self.svc.db, self.config)

    def price(self) -> float:
        return price_booked(self.svc.db, self.config)

    def refresh(self, force: bool = False) -> None:
        """Read the vendor's own word on price and places, a few times a day."""
        reactor = self.reactor
        if reactor is None:
            return
        now = self.svc.clock.now()
        asks = ((PRICE_KEY, lambda: reactor.price(self.config.model)),
                (PLACES_KEY, reactor.places))  # fmt: skip
        for key, read in asks:
            known = self.svc.db.kv_get(key)
            try:
                read_at = float(known.split("|")[1]) if known else 0.0
            except (ValueError, IndexError):
                read_at = 0.0
            if not force and now - read_at < FRESH_SECONDS:
                continue
            try:
                value = read()
            except VendorError:
                continue
            if value:
                self.svc.db.kv_set(key, f"{value}|{now:.0f}")

    def spent_today(self) -> float:
        since = self.svc.clock.now() - 86_400.0
        value = self.svc.db.scalar(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE kind = 'walk' AND ts >= ?",
            (since,),
        )
        return float(value or 0.0)

    def _line(self, walk: Walk) -> str:
        if walk.means == "maker":
            return "media_tests" if self.svc.config.env != "prod" else self.e.spend_line
        return self.e.line_for(self.svc.identities.get_player(walk.player_id))

    def misses_today(self, player_id: str) -> int:
        """How many scenes this player started in the last day that never played. Each is
        a place held at the vendor, paid for by the game and not by the player: on a
        connection that cannot carry the picture they would come to nothing without end."""
        since = self.svc.clock.now() - 86_400.0
        return int(self.svc.db.scalar(
            "SELECT COUNT(*) FROM usage_ledger WHERE kind = 'walk' AND ok = 0 AND player_id = ? "
            "AND ts >= ?", (player_id, since)) or 0)  # fmt: skip

    def enter(self, token: str) -> dict[str, Any]:
        """A page asks for its scene to begin. It is told to go, with a token that
        reaches that one scene, or to wait, with how many are ahead of it."""
        walk = self._by_page(token)
        if not self.on():
            raise WalkRefused("not_open", "scenes are not open just now", 404)
        running = walk.status in RUNNING and walk.session_id and walk.token
        if running and self._set_if(walk, page_seen=self.svc.clock.now()):
            return self._go(walk)  # the same page asking twice (a reload): the same scene
        page = _hash(token)
        with self._admit:
            # Read again, now that no other page is being let in. A page that asks twice
            # at once (a second tap, a reload while the first ask is still at the vendor)
            # finds here the scene its first ask began, and starts no other: a second
            # would run at the vendor with nothing to end it and nothing to book it.
            walk = self._by_page(token)
            now = self.svc.clock.now()
            if walk.status in RUNNING and walk.session_id and walk.token:
                self._set_if(walk, page_seen=now)
                return self._go(walk)
            if walk.status != READY:
                raise WalkRefused("over", "this scene is over", 410)
            if not self._still_good(walk):
                raise WalkRefused("no_means", "there is nothing left to open this scene with")
            missed = 0 if walk.means == "maker" else self.misses_today(walk.player_id)
            if missed >= self.config.misses_a_day:
                self._log("walk.refused", walk, why="misses")
                raise WalkRefused("not_today", self._t("walk.not_today"), 429)
            since = walk.waiting_since or now
            with self.svc.db.tx() as conn:
                here = conn.execute(
                    "UPDATE walks SET page_seen = ?, waiting_since = ?, updated_at = ? "
                    "WHERE id = ? AND status = ? AND page_hash = ?",
                    (now, since, now, walk.id, READY, page),
                ).rowcount
            if here != 1:
                raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
            marks = ", ".join("?" for _ in RUNNING)
            held = int(self.svc.db.scalar(
                f"SELECT COUNT(*) FROM walks WHERE status IN ({marks})", RUNNING) or 0)  # fmt: skip
            ahead = int(self.svc.db.scalar(
                "SELECT COUNT(*) FROM walks WHERE status = ? AND id != ? AND waiting_since IS NOT "
                "NULL AND waiting_since <= ? AND page_seen >= ?",
                (READY, walk.id, since, now - LINE_FRESH)) or 0)  # fmt: skip
            free = self.places() - held
            if free <= ahead:
                return {"status": "wait", "ahead": ahead, "again_in": 4}
            return self._start(walk, page)

    def _start(self, walk: Walk, page: str) -> dict[str, Any]:
        """Start the scene at the vendor, with its picture and its words in place.
        ``page`` is the hash of the token of the page it is started for."""
        assert self.reactor is not None
        config, now = self.config, self.svc.clock.now()
        scene, still, kind, _ = self._material(walk)
        line = self._line(walk)
        worst = config.longest * self.price()
        try:
            self.svc.ledger.check(line, worst)
            if self.spent_today() + worst > config.daily_usd:
                raise BudgetExceeded("scenes today", self.spent_today(), config.daily_usd)
        except BudgetExceeded:
            self._log("walk.refused", walk, why="budget")
            raise WalkRefused("resting", self._t("walk.resting"), 503) from None
        try:
            file_id = self.reactor.create_file("still.jpg", still, kind)
            token = self.reactor.mint_token(
                config.model, lasts=config.longest + 300, session_seconds=config.longest
            )
            session = self.reactor.create_session(
                config.model, token=token, files=[file_id], state={"prompt": scene.prompt()},
                commands=[{"command": "set_image", "data": {"image": {"upload_id": file_id}}}],
            )  # fmt: skip
        except VendorBusy as busy:
            return {"status": "wait", "ahead": 0, "again_in": int(busy.retry_after or 6)}
        except VendorError as failed:
            self._log("walk.failed", walk, why=str(failed)[:80], step="start")
            raise WalkRefused(
                "vendor_away", "the scene could not be started just now. Nothing was taken", 503
            ) from None
        with self.svc.db.tx() as conn:
            # The run is written down and the scene is given it in one step, so that a run
            # written down is never without a scene for longer than it takes to end it.
            conn.execute(
                "INSERT OR IGNORE INTO vendor_runs (session_id, model, what, walk_id, made_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (session.id, config.model, "test" if walk.means == "maker" else "walk", walk.id,
                 now),
            )  # fmt: skip
            taken = conn.execute(
                "UPDATE walks SET status = ?, tries = ?, session_id = ?, session_made = ?, "
                "token = ?, waiting_since = NULL, live_at = NULL, page_live = NULL, "
                "page_seen = ?, ends_at = ?, updated_at = ? "
                "WHERE id = ? AND status = ? AND page_hash = ?",
                (ENTERED, walk.tries + 1, session.id, now, token.jwt, now,
                 now + config.attach_seconds + walk.cap_seconds, now, walk.id, READY, page),
            ).rowcount  # fmt: skip
        if taken != 1:
            # While it was being started the scene was taken from this page: a newer link
            # was made, or its account went. What was started is ended now, and booked to
            # the game.
            self._log("walk.refused", walk, why="taken")
            self.orphans(only=session.id)
            raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
        self._log("walk.entered", walk, attempt=walk.tries + 1)
        fresh = self.get(walk.id)
        assert fresh is not None
        return self._go(fresh)

    def _go(self, walk: Walk) -> dict[str, Any]:
        now = self.svc.clock.now()
        return {"status": "go", "jwt": walk.token, "session": walk.session_id,
                "model": self.config.model, "seconds": walk.cap_seconds,
                "left": max(0, int((walk.ends_at or now) - now))}  # fmt: skip

    def beat(self, token: str, live: bool = False) -> dict[str, Any]:
        """The page says it is still there, and whether its picture is moving. It is told
        how long the scene has left, or that it is over."""
        walk = self._by_page(token)
        now = self.svc.clock.now()
        if walk.status not in RUNNING:
            return {"status": "over" if walk.status != READY else "ready", "left": 0}
        fields: dict[str, Any] = {"page_seen": now}
        ends = walk.ends_at or now
        if live and walk.page_live is None:
            # The scene's time is counted from when its player saw it move, and never from
            # later than the engine itself would have allowed.
            ends = min(ends, now + walk.cap_seconds)
            fields.update(page_live=now, ends_at=ends)
        if not self._set_if(walk, **fields):
            # It was closed, or begun again, while this was being answered: say how it
            # stands now, and write nothing over it.
            walk = self._by_page(token)
            if walk.status not in RUNNING:
                return {"status": "over" if walk.status != READY else "ready", "left": 0}
            ends = walk.ends_at or now
        return {"status": "live", "left": max(0, int(ends - now))}

    def leave(self, token: str) -> dict[str, Any]:
        """The player has left: the scene is ended now."""
        walk = self._by_page(token)
        if walk.status in RUNNING:
            self._end(walk, "its player left")
            self._watch(walk)
        return {"ok": True}

    # -- watching, ending, booking ---------------------------------------------------------------

    def _end(self, walk: Walk, why: str) -> None:
        if self.reactor is None or not walk.session_id:
            return
        try:
            self.reactor.end(walk.session_id, why)
        except VendorError:
            pass  # asked again at the next look; the vendor's own limit is behind this

    def _playing(self, walk: Walk) -> bool:
        """Whether the vendor's own recording shows the scene playing. Where the vendor
        keeps no recording, the page's word is what there is."""
        assert self.reactor is not None and walk.session_id
        try:
            listed, _ = self.reactor.playlist(walk.session_id)
        except VendorRefused:
            return walk.page_live is not None
        except VendorError:
            return False
        return bool(listed and pieces(listed)[1])

    def _watch(self, walk: Walk) -> None:
        """One look at one scene held at the vendor."""
        fresh = self.get(walk.id)
        if fresh is None or fresh.status not in RUNNING or not fresh.session_id:
            return
        walk = fresh
        assert self.reactor is not None
        config, now = self.config, self.svc.clock.now()
        made = walk.session_made or now
        try:
            session = self.reactor.session(walk.session_id or "")
        except VendorRefused:
            # The vendor no longer knows it: it is over, and its length is ours to say.
            self._close(walk, None)
            return
        except VendorError:
            if now > made + config.longest + 120:
                self._close(walk, None)  # the vendor's own limit has ended it by now
            return
        if session.closed:
            self._close(walk, session)
            return
        if walk.live_at is None and self._playing(walk):
            # Marked as playing and paid for in one step, and only if it is still the run
            # this look began with. Asking the vendor took a moment: the page may have left
            # in it and the scene been closed as one that never played, and a mark made
            # now would leave it "playing" with nothing at the vendor, and paid for.
            with self.svc.db.tx() as conn:
                began = conn.execute(
                    "UPDATE walks SET status = ?, live_at = ?, updated_at = ?, "
                    "ends_at = MIN(COALESCE(ends_at, ?), COALESCE(page_live, ?) + cap_seconds) "
                    "WHERE id = ? AND session_id = ? AND live_at IS NULL",
                    (LIVE, now, now, now, now, walk.id, walk.session_id),
                ).rowcount
                if began == 1:
                    self._spend(walk)
            if began != 1:
                return  # another look has moved it on: the next one sees where it stands
            self._log("walk.started", walk, waited=round(now - made, 1))
            walk = self.get(walk.id) or walk
            if walk.status not in RUNNING:
                return
        why = ""
        if walk.live_at is None and now >= made + config.attach_seconds:
            why = "it never began"
        elif now >= (walk.ends_at or now):
            why = "its time was up"
        elif now - (walk.page_seen or made) > config.quiet_seconds:
            why = "its page went away"
        if why:
            self._end(walk, why)
            try:
                over = self.reactor.session(walk.session_id or "")
            except VendorError:
                return  # asked again at the next look
            if over.closed:
                self._close(walk, over)

    def _spend(self, walk: Walk) -> None:
        """The scene is playing: now it is paid for, once."""
        name = f"walk:{walk.id}"
        if walk.means == "credit":
            self.svc.allowances.spend_credit(walk.player_id, CREDIT, used_for=name)
        elif walk.means == "plan":
            self.e.record_use(walk.player_id, ALLOWANCE, 1, name)

    def _give_back(self, walk: Walk) -> None:
        """Undo the paying: the scene was stopped by the vendor's own checker."""
        name = f"walk:{walk.id}"
        with self.svc.db.tx() as conn:
            conn.execute("DELETE FROM allowance_use WHERE idem = ?", (name,))
            conn.execute(
                "UPDATE credits SET used_at = NULL, used_for = NULL WHERE used_for = ? "
                "AND revoked_at IS NULL",
                (name,),
            )

    def _close(self, walk: Walk, session: Session | None) -> None:
        """A scene is over at the vendor: book it, and say where that leaves its player.

        A page that leaves and the watcher's own look can both find the same scene over
        in the same moment, and each read it before the other wrote. So it is read again
        here, and read, booked and closed in one step: whichever is first closes it, by
        what is true of it now and not by what its caller saw, and the other finds it
        closed and says no more. The page keeps its token: all it can still be told is
        that the scene is over.
        """
        config, now = self.config, self.svc.clock.now()
        held = walk.session_id
        if not held:
            return
        with self.svc.db.tx() as conn:
            row = conn.execute("SELECT * FROM walks WHERE id = ?", (walk.id,)).fetchone()
            if row is None or row["session_id"] != held:
                return
            walk = _walk(row)
            made = walk.session_made or now
            seconds = session.seconds if session is not None and session.seconds > 0 else now - made
            seconds = round(max(0.0, min(seconds, config.longest + 300.0)), 1)
            cost = round(seconds * self.price(), 6)
            played = walk.live_at is not None
            reason = (session.ended_reason if session is not None else "") or "unknown"
            self.svc.ledger.record(
                budget=self._line(walk), kind="walk", cost_usd=cost,
                player_id=walk.player_id or None, table_id=walk.table_id or None, role="walk",
                model=config.model, units=seconds, ok=played,
                idem=f"walk:{walk.id}:{walk.tries}",
            )  # fmt: skip
            conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 WHERE session_id = ?",
                (seconds, cost, held),
            )
            fields: dict[str, Any] = {
                "seconds": walk.seconds + seconds, "cost_usd": walk.cost_usd + cost,
                "session_id": None, "token": None, "ended_reason": reason, "waiting_since": None,
                "updated_at": now,
            }  # fmt: skip
            say = ""
            if played and reason == MODERATED:
                fields["status"], say = FAILED, "walk.stopped"
            elif played:
                fields["status"], say = DONE, "walk.done"
            elif walk.tries < config.tries:
                fields["status"], say = READY, "walk.never_began"
            else:
                fields["status"], say = FAILED, "walk.out_of_tries"
            names = ", ".join(f"{name} = ?" for name in fields)
            conn.execute(f"UPDATE walks SET {names} WHERE id = ?", (*fields.values(), walk.id))
            if played and reason == MODERATED:
                self._give_back(walk)
        self._log("walk.ended" if played else "walk.failed", walk, seconds=seconds,
                  reason=reason, cost=cost)  # fmt: skip
        if walk.means != "maker" and walk.table_id:
            self.e.system_action(walk.table_id, SAY, key=f"walk:{walk.id}:{walk.tries}:over",
                                 data={"say": say})  # fmt: skip

    # -- what the vendor runs that nothing here holds --------------------------------------------

    def _price_of(self, model: str) -> float:
        if model == self.config.model:
            return self.price()
        steered = self.studio.steered
        if steered is not None and model == steered.config.model:
            return float(steered.price())
        other = self.studio.config.steered
        return other.usd_per_second if model == other.model else self.config.usd_per_second

    def orphans(self, only: str = "") -> int:
        """End, and book, any run at the vendor that nothing here holds: one written down
        as made, not yet closed, and with no scene that names it. Returns how many were
        closed.

        There should be none. This is what stands behind the rest: a run that slips its
        scene (the scene taken away while it was being started, an account deleted in
        that moment, a game that stopped between booking and closing) would otherwise
        play on at the vendor to the vendor's own limit with nothing to end it, and would
        never reach the books, where the day's count beside the vendor's would find it.

        A cutscene's run has no scene to name it, so it is taken for one only when it is
        too old for its maker to be still at work.
        """
        if self.reactor is None:
            return 0
        now = self.svc.clock.now()
        if only:
            rows = self.svc.db.query(
                "SELECT * FROM vendor_runs WHERE session_id = ? AND closed = 0", (only,)
            )
        else:
            rows = self.svc.db.query(
                "SELECT r.* FROM vendor_runs r WHERE r.closed = 0 "
                "AND (r.what != 'clip' OR r.made_at < ?) "
                "AND NOT EXISTS (SELECT 1 FROM walks w WHERE w.session_id = r.session_id) "
                "ORDER BY r.made_at",
                (now - CLIP_ORPHAN_AFTER,),
            )
        closed = 0
        for row in rows:
            closed += 1 if self._let_go(dict(row)) else 0
        return closed

    def _let_go(self, run: dict[str, Any]) -> bool:
        """End one run that nothing holds, and book what it ran. False when the vendor
        could not be asked, or has not ended it yet: it is looked at again."""
        assert self.reactor is not None
        config, now = self.config, self.svc.clock.now()
        session_id, model, made = str(run["session_id"]), str(run["model"]), float(run["made_at"])
        clip = run["what"] == "clip"
        longest = float(self.studio.config.steered.wait_seconds + 60 if clip else config.longest)
        over: Session | None = None
        try:
            self.reactor.end(session_id, "nothing holds it")
            over = self.reactor.session(session_id)
        except VendorRefused:
            over = None  # the vendor no longer knows it: it is over
        except VendorError:
            if now <= made + longest + 120:
                return False
            over = None  # the vendor's own limit has ended it by now
        if over is not None and not over.closed:
            return False
        if over is not None and over.seconds > 0:
            # The vendor's own word on how long it ran is what it will bill, however long.
            seconds = round(min(over.seconds, 86_400.0), 1)
        else:
            # No word from the vendor: no longer than it lets such a run go on.
            seconds = round(max(0.0, min(now - made, longest)), 1)
        cost = round(seconds * self._price_of(model), 6)
        test = run["what"] == "test" and self.svc.config.env != "prod"
        with self.svc.db.tx() as conn:
            took = conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 "
                "WHERE session_id = ? AND closed = 0",
                (seconds, cost, session_id),
            ).rowcount
            if took != 1:
                return False
            # Booked to the game and to no player: it is nobody's start that came to nothing.
            self.svc.ledger.record(
                budget="media_tests" if test else self.e.spend_line,
                kind="video" if clip else "walk", cost_usd=cost,
                role="cutscene" if clip else "walk", model=model, units=seconds, ok=False,
                note="a run nothing held", idem=f"orphan:{session_id}",
            )  # fmt: skip
        self.svc.events.log("walk.orphan", session=session_id, what=str(run["what"]),
                            seconds=seconds, cost=cost)  # fmt: skip
        return True

    def tick(self) -> int:
        """One look at every scene held at the vendor. Returns how many were looked at."""
        if self.reactor is None:
            return 0
        marks = ", ".join("?" for _ in RUNNING)
        held = self._where(f"status IN ({marks}) ORDER BY session_made", RUNNING)
        for walk in held:
            try:
                self._watch(walk)
            except Exception as failed:  # one scene's trouble is not the others'
                self._log("walk.failed", walk, why=type(failed).__name__, step="watch")
        now = self.svc.clock.now()
        if not 0 <= now - self._looked < ORPHAN_EVERY:
            self._looked = now
            try:
                self.orphans()
            except Exception as failed:  # looked for again in a moment
                self.svc.events.log("walk.failed", why=type(failed).__name__, step="orphans")
        return len(held)

    def run(self, stop: threading.Event, pause: float = 2.0) -> None:
        """The watcher: its own thread, so that nothing else the game is doing can make
        a scene run on past its time."""
        while not stop.is_set():
            try:
                self.tick()
            except Exception:  # the watcher outlives any one look
                pass
            stop.wait(pause)

    def sweep(self) -> int:
        """Let go of what was never opened: a scene made ready and left for days, and a
        scene still "building" long after its job gave up."""
        now = self.svc.clock.now()
        old = self._where("status = ? AND updated_at < ?",
                          (READY, now - self.config.keep_days * 86_400.0))  # fmt: skip
        old += self._where("status = ? AND updated_at < ?", (BUILDING, now - 3600.0))
        for walk in old:
            self._set(walk.id, status=EXPIRED, pass_hash=None, page_hash=None,
                      ended_reason="never opened")  # fmt: skip
        return len(old)

    # -- the day's count, beside the vendor's ----------------------------------------------------

    def audit(self, day: date | None = None) -> dict[str, Any]:
        """Set the vendor's own count for a day beside the game's, model by model. The
        day is yesterday (UTC) unless one is named. Returns what was found; ``drift``
        names the models where the vendor counted clearly more than the game did."""
        if self.reactor is None:
            return {"day": "", "models": {}, "drift": []}
        now = datetime.fromtimestamp(self.svc.clock.now(), tz=UTC)
        day = day or (now.date() - timedelta(days=1))
        start = datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()
        rows = self.svc.db.query(
            "SELECT model, COUNT(*) AS sessions, COALESCE(SUM(seconds), 0) AS seconds "
            "FROM vendor_runs WHERE made_at >= ? AND made_at < ? GROUP BY model",
            (start, start + 86_400.0),
        )
        ours = {row["model"]: (int(row["sessions"]), float(row["seconds"])) for row in rows}
        models = sorted({self.config.model, *ours})
        found: dict[str, Any] = {}
        drift = []
        for model in models:
            theirs = self.reactor.day_totals(day, model)
            mine = ours.get(model, (0, 0.0))
            found[model] = {"vendor_sessions": theirs.sessions, "vendor_seconds": theirs.seconds,
                            "sessions": mine[0], "seconds": round(mine[1])}  # fmt: skip
            over = theirs.seconds - mine[1]
            if theirs.sessions > mine[0] or over > max(DRIFT_SECONDS, DRIFT_SHARE * mine[1]):
                drift.append(model)
        self.svc.db.kv_set(AUDIT_KEY, json.dumps({"day": day.isoformat(), "models": found,
                                                  "drift": drift}))  # fmt: skip
        if drift:
            self.svc.events.log("alarm.raised", alarm="walk_drift", day=day.isoformat(),
                                models=", ".join(drift))  # fmt: skip
            self.svc.switches.set(SWITCH, False, by="audit",
                                  reason="the vendor's count ran past the game's")  # fmt: skip
        return {"day": day.isoformat(), "models": found, "drift": drift}

    # -- the maker's own test, and an account that goes ------------------------------------------

    def try_it(self) -> str:
        """A scene with no story behind it, for the maker to open on their own phone:
        returns its link, good for ten minutes."""
        return try_link(self.svc.db, self.svc.clock, self.config, self.site)

    def forget(self, player_id: str) -> None:
        """An account is going: any scene of theirs is ended, and its rows go."""
        marks = ", ".join("?" for _ in RUNNING)
        for walk in self._where(f"player_id = ? AND status IN ({marks})", (player_id, *RUNNING)):
            self._end(walk, "its account was deleted")
            self._close(walk, None)
        with self.svc.db.tx() as conn:
            conn.execute("DELETE FROM walks WHERE player_id = ?", (player_id,))

    def standing(self) -> dict[str, Any]:
        """Where scenes stand, for the maker."""
        found = standing(self.svc.db, self.svc.clock, self.config)
        return {**found, "switch": bool(self.svc.switches.get(SWITCH)),
                "key": self.reactor is not None, "site": self.site}  # fmt: skip


# -- what needs no running game: the maker's commands use these as they are ----------------------


def places_held(db: MainDB, config: WalkConfig) -> int:
    """How many scenes may be held at once: what the settings say, and never more than
    the vendor's own limit for the account less one."""
    limit = config.places
    known = db.kv_get(PLACES_KEY)
    if known and known.split("|")[0].isdigit() and int(known.split("|")[0]) > 0:
        limit = min(limit, max(1, int(known.split("|")[0]) - 1))
    return limit


def price_booked(db: MainDB, config: WalkConfig) -> float:
    """What a second of a scene costs: the vendor's own list when it has been read, the
    settings' figure until then."""
    known = db.kv_get(PRICE_KEY)
    try:
        listed = float(known.split("|")[0]) if known else 0.0
    except ValueError:
        listed = 0.0
    return listed if listed > 0 else config.usd_per_second


def try_link(db: MainDB, clock: Clock, config: WalkConfig, site: str) -> str:
    """Make a scene with no story behind it, ready to open, and the link that opens it
    once in the next ten minutes. The running game does the rest when the link is opened."""
    walk_id, secret, now = new_id(WALK_ID), secrets.token_urlsafe(24), clock.now()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
            "cap_seconds, pass_hash, pass_expires, created_at, updated_at) "
            "VALUES (?, '', '', '', 'maker', ?, ?, ?, ?, ?, ?)",
            (walk_id, READY, config.seconds, _hash(secret), now + TRY_SECONDS, now, now),
        )
    return f"{site.rstrip('/')}/walk#{secret}"


def standing(db: MainDB, clock: Clock, config: WalkConfig) -> dict[str, Any]:
    """Where scenes stand, from what is written down."""
    now = clock.now()
    marks = ", ".join("?" for _ in RUNNING)
    day = db.query_one(
        "SELECT COUNT(*) AS runs, COALESCE(SUM(seconds), 0) AS seconds, "
        "COALESCE(SUM(cost_usd), 0) AS usd FROM vendor_runs WHERE made_at >= ?",
        (now - 86_400.0,),
    )
    audit = db.kv_get(AUDIT_KEY)
    held = db.scalar(f"SELECT COUNT(*) FROM walks WHERE status IN ({marks})", RUNNING)
    lost = db.scalar(
        "SELECT COUNT(*) FROM usage_ledger WHERE idem LIKE 'orphan:%' AND ts >= ?",
        (now - 86_400.0,),
    )
    return {
        "held": int(held or 0),
        "lost_today": int(lost or 0),
        "places": places_held(db, config),
        "ready": int(db.scalar("SELECT COUNT(*) FROM walks WHERE status = ?", (READY,)) or 0),
        "price": price_booked(db, config),
        "runs_today": int(day["runs"]) if day else 0,
        "seconds_today": round(float(day["seconds"])) if day else 0,
        "usd_today": round(float(day["usd"]), 2) if day else 0.0,
        "audit": json.loads(audit) if audit else None,
    }


def offered(svc: Services, env: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """Who is offered a scene when a story of theirs ends, and what still stands in the way
    of anyone being offered one. Both in plain words, for the maker.

    The button is shown only where it leads somewhere (``Walks.within_reach``), so "scenes
    are open" and "someone is offered one" are different things: the first is the switch,
    the key and the site's address; the second also needs a still to open on, and a player
    whose plan has scenes or to whom one can be sold.
    """
    config, catalogue = svc.config, svc.catalogue
    who: list[str] = []
    pilot = svc.entitlements.pilot_plan()
    if pilot is not None:
        each = max(pilot.allowance(ALLOWANCE), svc.entitlements.pilot_extras().get(ALLOWANCE, 0))
        if each > 0:
            who.append(f"everyone you have let in while the doors are closed: {each} a month each")
    selling = bool(svc.sales.open_for_business())
    for plan in catalogue.on_sale() if selling else []:
        if plan.allowance(ALLOWANCE) > 0:
            who.append(f"players on {plan.name}: {plan.allowance(ALLOWANCE)} a month each")
    product = catalogue.products.get(CREDIT)
    if selling and product is not None and product.enabled:
        who.append(f"anyone else, for {product.stars} Stars a scene")

    missing: list[str] = []
    if not svc.switches.get(SWITCH):
        missing.append("scenes are closed: `paracosm walks on` opens them")
    if not env.get(REACTOR_KEY_ENV):
        missing.append("the game has no key for the video vendor: `paracosm walks on` asks for it")
    if not str(config.section("api").get("site") or "").strip():
        missing.append(
            "the site has no address, and a scene opens in a page of it: `paracosm site <address>`"
        )
    if not env.get(FAL_KEY_ENV):
        missing.append(
            "a scene opens on a still the picture service draws, and the game has no key for "
            "it: `paracosm media on` asks for one"
        )
    elif svc.switches.get("media_paused"):
        missing.append("pictures are paused, and a scene opens on one: `paracosm media on`")
    return who, missing


__all__ = [
    "ALLOWANCE", "CREDIT", "SWITCH", "WALK", "WALK_JOB", "Walk", "WalkRefused", "Walks",
    "offered", "places_held", "price_booked", "standing", "try_link",
]  # fmt: skip
