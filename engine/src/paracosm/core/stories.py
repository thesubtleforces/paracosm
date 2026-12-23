"""Starting stories: from a starter world, from a player's own description, or as a
continuation of a story just finished.

A starter world opens with no model call at all. A build-your-own world makes one quick
call for an opening packet, shows Scene 1, and has the rest of its plan written in the
background. If that plan is slow, the first chapter is held open; if it never comes, a
plain plan is put in its place. In every case the story can reach an ending.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from paracosm import RULES_VERSION
from paracosm.app import Services
from paracosm.core.actions import Action
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import Job, RetryLater
from paracosm.game.models import (
    CampaignState,
    Character,
    Saga,
    dump_state,
    from_json,
    load_state,
    to_json,
)
from paracosm.game.places import open_map
from paracosm.game.planner import (
    PlanInvalid,
    chapter_limits,
    describe_world,
    fallback_spine,
    fit_to_form,
    opening_request,
    plan_request,
    spine_from_plan,
    world_from_opening,
)
from paracosm.game.saga import (
    FactionsInvalid,
    arc_word,
    factions_from,
    factions_request,
    recognise,
)
from paracosm.game.spine import Spine
from paracosm.game.worlds import World, new_campaign_state
from paracosm.ids import CAMPAIGN
from paracosm.llm.base import LLMError
from paracosm.llm.roles import ModelRouter
from paracosm.store.tables import TableStore, TurnRow

MIN_PROMPT_WORDS = 3
HOLD_TURNS = 3  # how long chapter one waits for the full plan before a plain one is used
PLAN_JOB = "plan"
FACTIONS_JOB = "factions"  # who else is at work in a world without end, asked once


class BuildRefused(Exception):
    """The planner declined this idea. The player is asked for another."""


class BuildFailed(Exception):
    """No usable opening inside the time allowed. The player may send the idea again."""


@dataclass
class Brief:
    """What the background planner needs to write the rest of a story."""

    world: World
    form: str
    rating: str
    inspired_by: str = ""
    previously: str = ""
    spend_line: str = "pilot"
    player_id: str = ""
    continues: str = ""  # the campaign this story carries on from, if any
    tier: str = "default"  # which chain of planner models this player's plan gets
    party: bool = False  # a table of several players plays this story together
    saga: Saga | None = None  # the longer story this one is an arc of, as this arc begins

    def dump(self) -> str:
        return json.dumps(to_json(self), ensure_ascii=False)

    @classmethod
    def load(cls, text: str) -> Brief:
        return from_json(cls, json.loads(text))


def campaign_id_for(turn: TurnRow) -> str:
    """A campaign's id comes from the turn that created it, so creating twice makes one."""
    return f"{CAMPAIGN}_{turn.id.split('_', 1)[1]}"


def merge_plan(state: CampaignState, spine: Spine) -> None:
    """Fit a finished plan around a story already in its first chapter."""
    visible = spine.visible_chapters()
    if state.chapters and visible:
        played, planned = state.chapters[0], visible[0]
        for objective in planned.objectives:
            before = next((o for o in played.objectives if o.id == objective.id), None)
            if before is not None:
                objective.done = min(objective.total, before.done)
        planned.turns_used = played.turns_used
        planned.turn_limit = max(planned.turn_limit, played.turns_used + 1)
    state.chapters = visible
    for key, value in spine.initial_flags().items():
        state.flags.setdefault(key, value)
    # Its map begins where the story opened: still there, or wherever it has since gone.
    open_map(state, spine, at_opening=len(state.places) <= 1)
    state.notes.pop("planning", None)
    state.notes.pop("held", None)


# What a player last asked for, kept beside their account so that it holds for the next story.
TASTE_PICTURES, TASTE_VOICE = "taste_pictures", "taste_voice"
PICTURE_LEVELS = ("off", "fewer", "normal", "more")


class StoryMaker:
    def __init__(self, services: Services, models: ModelRouter) -> None:
        self.svc = services
        self.models = models
        turn_cfg = services.config.section("turn")
        self.opening_seconds = float(turn_cfg.get("opening_budget_seconds", 30.0))
        self.plan_seconds = float(turn_cfg.get("plan_budget_seconds", 75.0))

    # -- creating a campaign -------------------------------------------------------------

    def remember_tastes(self, player_id: str, state: CampaignState) -> None:
        """What a player asked for about pictures and voice holds for their next story
        too: someone who said "no pictures" is not shown one when a new story opens."""
        self.svc.flags.set(player_id, TASTE_PICTURES, state.settings.pictures)
        self.svc.flags.set(player_id, TASTE_VOICE, state.settings.voice)

    def carry_keepsake(
        self, store: TableStore, campaign_id: str, player_id: str, state: CampaignState
    ) -> None:
        """The keepsake of the last story a player finished goes into this one with them."""
        kept = self.svc.passport.keepsakes(player_id, 1)
        if not kept or not state.seats or state.party:
            return
        item = kept[0][0]
        hero = state.seats[0]
        if item not in hero.inventory:
            hero.inventory.append(item)
        state.notes["keepsake"] = 1
        # So that this story's own keepsake is not simply the one that came in with it.
        store.meta_set(f"carried:{campaign_id}:{hero.seat}", item)

    def _apply_tastes(self, player_id: str, state: CampaignState) -> None:
        pictures = self.svc.flags.get(player_id, TASTE_PICTURES)
        if pictures in PICTURE_LEVELS:
            state.settings.pictures = pictures
        if self.svc.flags.get(player_id, TASTE_VOICE) in ("on", "off"):
            state.settings.voice = str(self.svc.flags.get(player_id, TASTE_VOICE))

    def create(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        world: World,
        spine: Spine,
        *,
        form: str = "short",
        rating: str | None = None,
        brief: Brief | None = None,
        hero: Character | None = None,
        character_index: int = 0,
        keepsake: bool = True,
        fresh: bool = False,
    ) -> tuple[str, CampaignState]:
        """Create the campaign for this turn, or return it if this turn already made it.

        ``hero`` is someone to play in place of the story's own: whoever finished the story
        this one carries on from, or, with ``fresh``, the player's own hero beginning a
        new one.
        """
        campaign_id = campaign_id_for(turn)
        existing = store.campaign(campaign_id)
        if existing is not None:
            return campaign_id, load_state(existing.state)
        # Work on a copy: the library's plan is shared by every table that plays this world.
        spine = fit_to_form(Spine.from_json(spine.to_json()), form)
        state = new_campaign_state(
            world,
            spine,
            player_id=action.player_id,
            character_index=character_index,
            form=form,
            rating=rating,
            now=self.svc.clock.now(),
        )
        if hero is not None:
            hero.seat, hero.player_id = "a", action.player_id
            state.seats = [hero]
        if keepsake and (hero is None or fresh):
            # A hero who comes over from the last story already has what they carry.
            self.carry_keepsake(store, campaign_id, action.player_id, state)
        self._apply_tastes(action.player_id, state)
        state.pending_seq = turn.seq
        if brief is not None:
            state.notes["planning"] = 1
            state.notes["chapters"] = len(chapter_limits(form))
            if brief.inspired_by:
                state.notes["inspired"] = 1
            store.meta_set(f"brief:{campaign_id}", brief.dump())
        store.create_campaign(
            campaign_id,
            world_id=world.id,
            form=form,
            rating=state.settings.rating,
            rules_version=RULES_VERSION,
            state=dump_state(state),
            spine=spine.to_json(),
        )
        return campaign_id, state

    # -- build your own ---------------------------------------------------------------------

    def open_from_prompt(
        self, prompt: str, *, rating: str, spend_line: str, world_id: str, meta: dict[str, Any],
        tier: str = "default", companions: int = 0, frame: str = "",
    ) -> tuple[World, str]:  # fmt: skip
        """One quick call that turns a description into a playable opening.

        ``companions`` is how many more heroes to ask for, when a table will play it.
        """
        deadline = Deadline(self.svc.clock, self.opening_seconds)
        request = opening_request(
            prompt, rating=rating, budget=spend_line,
            timeout_s=deadline.allow(self.opening_seconds, reserve=1.0), meta=meta,
            companions=companions, frame=frame,
        )  # fmt: skip
        last = "no answer"
        for skip in (0, 1):
            try:
                result = self.models.call(
                    "planner", request, tier=tier, deadline=deadline, skip=skip
                )
            except LLMError as exc:
                raise BuildFailed(str(exc)) from exc
            if result.refused:
                raise BuildRefused()
            try:
                return world_from_opening(
                    result.data, rating=rating, world_id=world_id, companions=companions
                )
            except PlanInvalid as bad:
                last = str(bad)
                self.svc.events.log("turn.invalid_output", role="opening", why=last[:200])
        raise BuildFailed(last)

    # -- the background plan ------------------------------------------------------------------

    def _read_brief(self, table_id: str, campaign_id: str) -> Brief | None:
        def read() -> Brief | None:
            with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
                campaign = store.campaign(campaign_id)
                text = store.meta_get(f"brief:{campaign_id}")
                if campaign is None or text is None:
                    return None
                state = load_state(campaign.state)
                if state.ended or not state.notes.get("planning"):
                    return None
                return Brief.load(text)

        return self.svc.queues.submit(table_id, read).result(timeout=60)

    def plan_job(self, job: Job) -> None:
        """Write the rest of a story's plan. The slow call runs off the table's queue."""
        assert job.table_id is not None
        campaign_id = str(job.payload["campaign_id"])
        brief = self._read_brief(job.table_id, campaign_id)
        if brief is None:
            return  # nothing left to plan: the story ended, or a plan is already in place
        # A plan of six chapters takes the planner longer to write than one of three.
        seconds = self.plan_seconds * max(1.0, len(chapter_limits(brief.form)) / 3.0)
        deadline = Deadline(self.svc.clock, seconds)
        request = plan_request(
            brief.world, form=brief.form, rating=brief.rating, budget=brief.spend_line,
            timeout_s=deadline.allow(seconds), inspired_by=brief.inspired_by,
            previously=brief.previously, party=brief.party,
            meta={"table_id": job.table_id, "player_id": brief.player_id,
                  "turn_id": f"{job.id}:{job.attempts}"},
        )  # fmt: skip
        try:
            result = self.models.call("planner", request, tier=brief.tier, deadline=deadline)
        except LLMError as exc:
            raise RetryLater(5.0 * job.attempts, str(exc)) from exc
        if result.refused:
            raise RetryLater(0.0, "the planner declined")
        try:
            spine = spine_from_plan(result.data, brief.world, brief.form)
        except PlanInvalid as bad:
            raise RetryLater(1.0, str(bad)) from bad
        if brief.saga is not None and brief.saga.cast:
            # An arc of a saga is planned with the people of the arcs before it. Whoever
            # the plan brings back is held to the name and the look they had.
            recognise(spine.people, brief.saga.cast)
        self.apply_plan(job.table_id, campaign_id, spine)

    def factions_job(self, job: Job) -> None:
        """Ask, once, who else is at work in a world without end, and write them into its
        first season. A world that never gets an answer plays on without them."""
        assert job.table_id is not None
        campaign_id = str(job.payload["campaign_id"])
        text = None
        with TableStore(self.svc.config.home, job.table_id, self.svc.clock) as store:
            campaign = store.campaign(campaign_id)
            if campaign is None or not campaign.state:
                return
            state = load_state(campaign.state)
            text = store.meta_get(f"brief:{campaign_id}")
        if state.saga is None or state.saga.factions or text is None:
            return
        brief = Brief.load(text)
        deadline = Deadline(self.svc.clock, self.opening_seconds)
        request = factions_request(
            describe_world(brief.world), rating=brief.rating, budget=brief.spend_line,
            timeout_s=deadline.allow(self.opening_seconds, reserve=1.0),
            meta={"table_id": job.table_id, "player_id": brief.player_id,
                  "turn_id": f"{job.id}:{job.attempts}"},
        )  # fmt: skip
        try:
            result = self.models.call("planner", request, tier="default", deadline=deadline)
        except LLMError as exc:
            raise RetryLater(10.0 * job.attempts, str(exc)) from exc
        if result.refused:
            return
        try:
            factions = factions_from(result.data)
        except FactionsInvalid as bad:
            self.svc.events.log("turn.invalid_output", role="factions", why=str(bad)[:200])
            return
        table_id = job.table_id

        def write() -> bool:
            with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
                campaign = store.campaign(campaign_id)
                if campaign is None or not campaign.state:
                    return False
                state = load_state(campaign.state)
                if state.saga is None or state.saga.factions:
                    return False
                state.saga.factions = factions
                store.save_state(campaign_id, dump_state(state))
                return True

        self.svc.queues.submit(table_id, write).result(timeout=60)

    def plan_now(
        self, world: World, *, form: str, rating: str, spend_line: str, tier: str = "default",
        previously: str = "", meta: dict[str, Any] | None = None,
    ) -> Spine:  # fmt: skip
        """Write a whole plan and wait for it. Raises LLMError, BuildRefused or PlanInvalid."""
        deadline = Deadline(self.svc.clock, self.plan_seconds)
        request = plan_request(
            world, form=form, rating=rating, budget=spend_line,
            timeout_s=deadline.allow(self.plan_seconds), previously=previously, meta=meta or {},
        )  # fmt: skip
        result = self.models.call("planner", request, tier=tier, deadline=deadline)
        if result.refused:
            raise BuildRefused()
        return spine_from_plan(result.data, world, form)

    def plan_failed(self, job: Job, exc: Exception) -> None:
        """Planning never succeeded. A plain plan goes in, so the story can still end."""
        if job.table_id is None or job.kind != PLAN_JOB:
            return
        campaign_id = str(job.payload["campaign_id"])
        brief = self._read_brief(job.table_id, campaign_id)
        if brief is None:
            return
        self.svc.events.log(
            "turn.fallback", table_id=job.table_id, role="planner", why=str(exc)[:200]
        )
        self.apply_plan(job.table_id, campaign_id, fallback_spine(brief.world, brief.form))

    def apply_plan(self, table_id: str, campaign_id: str, spine: Spine) -> bool:
        """Put a finished plan in place, behind any turn the table is already running."""

        def write() -> bool:
            with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
                campaign = store.campaign(campaign_id)
                if campaign is None:
                    return False
                state = load_state(campaign.state)
                if state.ended or not state.notes.get("planning"):
                    return False
                merge_plan(state, spine)
                store.save_spine(campaign_id, spine.to_json())
                store.save_state(campaign_id, dump_state(state))
                return True

        return bool(self.svc.queues.submit(table_id, write).result(timeout=60))

    def use_plain_plan(
        self, store: TableStore, campaign_id: str, state: CampaignState
    ) -> Spine | None:
        """Inside a turn: stop waiting for the planner and continue on a plain plan."""
        text = store.meta_get(f"brief:{campaign_id}")
        if text is None:
            return None
        brief = Brief.load(text)
        spine = fallback_spine(brief.world, brief.form)
        merge_plan(state, spine)
        store.save_spine(campaign_id, spine.to_json())
        return spine

    # -- continuing a finished story ----------------------------------------------------------

    def sequel_prompt(self, state: CampaignState, ending_title: str) -> tuple[str, str]:
        """A description for the next story, and a summary of what came before it."""
        hero = state.seats[0] if state.seats else None
        who = f"{hero.name}, {hero.concept}" if hero else "the same hero"
        previously = "\n".join(
            line
            for line in [
                f'The story "{state.title}" ended: {ending_title}.',
                f"Its goal was: {state.goal}",
                state.recap,
                "Choices made: "
                + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in state.flags.items())
                if state.flags
                else "",
            ]
            if line
        )
        prompt = (
            f'A new story that continues "{state.title}" for the same hero ({who}). '
            f"Tone: {state.tone or 'as before'}. It should grow out of how the last one "
            f"ended ({ending_title}) and raise the stakes."
        )
        return prompt, previously

    def arc_prompt(self, state: CampaignState, saga: Saga, goal: str = "") -> str:
        """A description for the next arc of a saga, for the same hero."""
        hero = state.seats[0] if state.seats else None
        who = f"{hero.name}, {hero.concept}" if hero else "the same hero"
        what = f"{arc_word(saga).lower()} {saga.arc}"
        after = f" What the hero is after now: {goal}." if goal else ""
        return (
            f'The next part ({what}) of "{saga.title}", for the same hero ({who}). '
            f"Tone: {state.tone or 'as before'}. It grows out of how the last part ended."
            f"{after}"
        )

    def carried_hero(self, state: CampaignState) -> Character | None:
        """The hero as they finished the last story: rested, and keeping what they carry."""
        if not state.seats:
            return None
        old = state.seats[0]
        return Character(
            seat="a",
            name=old.name,
            concept=old.concept,
            stats=dict(old.stats),
            hp=old.hp_max,
            hp_max=old.hp_max,
            conditions=[c for c in old.conditions if c == "scarred"],
            inventory=list(old.inventory),
            look=old.look,
        )
