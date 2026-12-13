"""The illustrated chronicle: a finished story retold in three chapters, each with a picture.

It is the one thing here that is made to be kept, so it is made carefully: the top writer
retells the story from its own record, each chapter is drawn by the best picture model,
and a chapter is sent only once. It is paid for with a plan's allowance or with a credit
bought on its own, and neither is taken until the first chapter has arrived.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.commons import CHRONICLE, SAY
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import Job
from paracosm.core.outcome import TurnOutcome
from paracosm.game.chronicle import (
    Chapter,
    RetellingInvalid,
    chapters_from,
    ending_title,
    retelling_request,
)
from paracosm.game.models import CampaignState, load_state
from paracosm.game.spine import Spine
from paracosm.llm.base import LLMError
from paracosm.llm.costs import BudgetExceeded
from paracosm.media.fal import MediaError, MediaRefused
from paracosm.media.prompts import picture_prompt
from paracosm.media.studio import Show, Studio, _named
from paracosm.store.tables import CampaignRow, TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

CHRONICLE_JOB = "chronicle"
ALLOWANCE = "chronicles"  # what a plan gives
CREDIT = "chronicle"  # what is bought on its own
WRITER_SECONDS = 90.0
ASKED, MADE = "asked", "made"
ONEOFFS_ON_INSPIRED = "oneoffs_on_inspired"


class Illustrator:
    def __init__(self, studio: Studio) -> None:
        self.studio = studio
        self.e: Engine = studio.engine
        self.svc = studio.svc

    def install(self) -> Illustrator:
        self.e.illustrator = self
        self.e.extra_jobs[CHRONICLE_JOB] = self.job
        return self

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    # -- may one be made? ----------------------------------------------------------------------

    def _piece(self) -> str:
        """The picture a chapter gets: the best there is, or failing that the everyday one."""
        config = self.studio.config
        return "key_art" if config.piece("key_art") is not None else "picture"

    def can_make(self, platform: str) -> bool:
        studio = self.studio
        return (
            studio.fal is not None
            and platform in studio.shows
            and studio.config.piece(self._piece()) is not None
            and not self.svc.switches.get("media_paused")
        )

    def status(self, store: TableStore, campaign_id: str) -> str:
        return store.meta_get(f"chronicle:{campaign_id}") or ""

    def _means(self, player_id: str, state: CampaignState) -> str:
        """How this player would pay for one: "plan", "credit", or "" for neither."""
        player = self.svc.identities.get_player(player_id)
        if player is not None and self.svc.entitlements.standing(player).left(ALLOWANCE) > 0:
            return "plan"
        if self.svc.allowances.unused(player_id, CREDIT) > 0 and self._sold_on(state):
            return "credit"
        return ""

    def _sold_on(self, state: CampaignState) -> bool:
        """Nothing is sold one at a time on a story built on someone else's property."""
        return not state.notes.get("inspired") or bool(self.svc.switches.get(ONEOFFS_ON_INSPIRED))

    # -- asking for one ------------------------------------------------------------------------

    def ask(
        self, store: TableStore, action: Action, row: CampaignRow, state: CampaignState
    ) -> TurnOutcome:
        if not state.ended:
            return self._notice("chronicle.not_finished")
        made = self.status(store, row.id)
        if made == MADE:
            return self._notice("chronicle.already", title=state.title)
        if made == ASKED:
            return self._notice("chronicle.on_its_way", title=state.title)
        if not self.can_make(action.platform):
            return self._notice("chronicle.pictures_off")
        means = self._means(action.player_id, state)
        if not means:
            return self._offer(action, state)
        store.meta_set(f"chronicle:{row.id}", ASKED)
        return TurnOutcome(
            Reply(kind="notice", text=self._t("chronicle.started", title=state.title),
                  extra={"aside": True}),
            outbox=[
                {
                    "kind": "job",
                    "job": CHRONICLE_JOB,
                    "priority": 6,
                    "payload": {"campaign": row.id, "player": action.player_id, "means": means},
                }
            ],
        )  # fmt: skip

    def _on_sale(self, player_id: str, platform: str, state: CampaignState) -> bool:
        """Could this player buy one for this story, here and now?"""
        product = self.svc.catalogue.products.get(CREDIT)
        player = self.svc.identities.get_player(player_id)
        return (
            product is not None
            and product.enabled
            and bool(self.e.shop.open(platform, player))
            and self._sold_on(state)
        )

    def within_reach(self, player_id: str, platform: str, state: CampaignState) -> bool:
        """Would asking for one lead anywhere: to one being made, or to one that can be
        bought? A button that leads nowhere is not shown at an ending."""
        if not state.ended or not self.can_make(platform):
            return False
        return bool(self._means(player_id, state)) or self._on_sale(player_id, platform, state)

    def _offer(self, action: Action, state: CampaignState) -> TurnOutcome:
        product = self.svc.catalogue.products.get(CREDIT)
        on_sale = self._on_sale(action.player_id, action.platform, state)
        if product is None or not on_sale:
            key = "chronicle.not_on_inspired" if not self._sold_on(state) else "chronicle.not_open"
            return self._notice(key)
        self.svc.events.log("offer.shown", player_id=action.player_id,
                            table_id=action.table_id, where="chronicle")  # fmt: skip
        text = self._t("chronicle.offer", title=state.title, stars=product.stars)
        label = self._t("plans.buy", name=product.name, stars=product.stars)
        buy = Choice(key=f"buy:{CREDIT}", emoji="⭐", label=label)
        return TurnOutcome(Reply(kind="card", text=text, choices=(buy,), extra={"aside": True}))

    # -- making it -----------------------------------------------------------------------------

    def job(self, job: Job) -> None:
        payload = job.payload
        campaign_id, player_id = str(payload.get("campaign") or ""), str(payload.get("player"))
        table = self.svc.identities.get_table(job.table_id or "")
        if table is None or not TableStore.exists(self.svc.config.home, table.id):
            return
        show = self.studio.shows.get(table.platform)
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            row = store.campaign(campaign_id)
            if row is None or not row.state or show is None:
                return  # the story was deleted while its chronicle was waiting
            state = load_state(row.state)
            spine = Spine.from_json(row.spine) if row.spine else None
            try:
                chapters = self._chapters(store, job, row, state, spine, player_id)
                self._send_all(job, show, table.id, table.external_id, state, spine, chapters,
                               player_id, str(payload.get("means") or ""))  # fmt: skip
            except (LLMError, RetellingInvalid, MediaError, BudgetExceeded) as failed:
                self._gave_up(store, job, table.id, campaign_id, failed)
                return
            self._queue(table.id, lambda: store.meta_set(f"chronicle:{campaign_id}", MADE))
            self.e.said_unasked(player_id, table.id, CHRONICLE, f"chronicle:{campaign_id}")

    def _queue(self, table_id: str, work: Any) -> Any:
        """Do something to a table's own files behind whatever the table is doing."""
        return self.svc.queues.submit(table_id, work).result(timeout=90)

    def _chapters(
        self,
        store: TableStore,
        job: Job,
        row: CampaignRow,
        state: CampaignState,
        spine: Spine | None,
        player_id: str,
    ) -> list[Chapter]:
        """The retelling. It is written once and kept beside the story, so that a job
        run again after a failure illustrates the same words."""
        kept = store.meta_get(f"chronicle_text:{row.id}")
        if kept:
            return [Chapter(**chapter) for chapter in json.loads(kept)]
        player = self.svc.identities.get_player(player_id)
        deadline = Deadline(self.svc.clock, WRITER_SECONDS)
        request = retelling_request(
            state, spine, store.journal_tail(row.id, limit=100_000),
            budget=self.e.line_for(player),
            timeout_s=deadline.allow(WRITER_SECONDS, reserve=1.0),
            meta={"player_id": player_id, "table_id": job.table_id, "turn_id": job.id},
        )  # fmt: skip
        last: Exception = RetellingInvalid("no answer")
        for skip in (0, 1):
            result = self.e.models.call("planner", request, tier="top", deadline=deadline,
                                        skip=skip)  # fmt: skip
            if result.refused:
                raise RetellingInvalid("the writer declined")
            try:
                chapters = chapters_from(result.data)
            except RetellingInvalid as bad:
                last = bad
                self.svc.events.log("turn.invalid_output", role="chronicle", why=str(bad)[:200])
                continue
            words = json.dumps([chapter.__dict__ for chapter in chapters], ensure_ascii=False)
            self._keep_words(store, job.table_id or "", row.id, words)
            return chapters
        raise last

    def _keep_words(self, store: TableStore, table_id: str, campaign_id: str, words: str) -> None:
        self._queue(table_id, lambda: store.meta_set(f"chronicle_text:{campaign_id}", words))

    def _send_all(
        self,
        job: Job,
        show: Show,
        table_id: str,
        chat: str,
        state: CampaignState,
        spine: Spine | None,
        chapters: list[Chapter],
        player_id: str,
        means: str,
    ) -> None:
        studio = self.studio
        looks = {seat.name: seat.look for seat in state.seats if seat.look}
        present = tuple(seat.name for seat in state.seats[:1] if seat.look)
        piece = studio.config.piece(self._piece())
        assert piece is not None
        total = len(chapters)
        story = str(job.payload.get("campaign") or "")
        for number, chapter in enumerate(chapters, start=1):
            part = _named(self._whole(job), f"c{number}")
            done = studio._row(part.id)
            if done is not None and done["status"] in ("sent", "skipped"):
                continue
            url = str(done["url"]) if done is not None and done["url"] else ""
            if not url:
                prompt = picture_prompt(state.style, chapter.picture, looks,
                                        rating=state.settings.rating, present=present)  # fmt: skip
                made = studio._make(part, self._piece(), studio._image_payload(piece, prompt))
                url = made.url
                studio._write(part, "chronicle", "made", url=url, cost=made.cost)
            head = self._t("chronicle.chapter", n=number, of=total, title=chapter.title)
            caption = f"{head}\n\n{chapter.text}"
            if number == 1:
                caption = f"{state.title.upper()}\n\n{caption}"
            if number == total:
                ending = ending_title(state, spine) or self._t("ending.title")
                caption += "\n\n" + self._t("chronicle.close", title=ending, turns=state.turn)
            # A chronicle is made to be kept: where the platform does not keep what it is
            # sent, its pictures are copied beside the story before they are shown.
            shown = studio.kept(part, url)
            handle = self._queue(
                table_id, lambda u=shown, c=caption: show(chat, "photo", u, c, story)
            )
            if handle is None:
                studio._write(part, "chronicle", "failed", detail="could not be sent")
                raise MediaRefused("a chapter could not be sent")
            studio._write(part, "chronicle", "sent", handle=handle)
            self.svc.events.log("media.shown", player_id=player_id, table_id=table_id,
                                idem=f"shown:{part.id}", kind="chronicle")  # fmt: skip
            if number == 1:
                self._take(job, player_id, means)

    def _whole(self, job: Job) -> Job:
        """The chronicle of one story, however many times it has to be asked for: its
        chapters and its payment are named after the story, not after the asking."""
        return Job(
            id=f"chronicle:{job.payload.get('campaign')}", kind=job.kind, table_id=job.table_id,
            payload=job.payload, priority=job.priority, attempts=job.attempts,
        )  # fmt: skip

    def _take(self, job: Job, player_id: str, means: str) -> None:
        """The first chapter has arrived: now it is paid for, once."""
        name = self._whole(job).id
        if means == "credit":
            self.svc.allowances.spend_credit(player_id, CREDIT, used_for=name)
        else:
            self.e.record_use(player_id, ALLOWANCE, 1, name)

    def _gave_up(
        self, store: TableStore, job: Job, table_id: str, campaign_id: str, failed: Exception
    ) -> None:
        """It could not be made. Say so, and leave it to be asked for again. If the first
        chapter never arrived, nothing was taken for it."""
        self.svc.events.log("media.failed", table_id=table_id, kind="chronicle",
                            why=type(failed).__name__)  # fmt: skip
        started = self.studio._row(_named(self._whole(job), "c1").id)
        partly = started is not None and started["status"] == "sent"
        self._queue(table_id, lambda: store.meta_set(f"chronicle:{campaign_id}", None))
        key = "chronicle.failed_partly" if partly else "chronicle.failed"
        self.e.system_action(table_id, SAY, key=f"say:{job.id}:{job.attempts}", data={"say": key})
