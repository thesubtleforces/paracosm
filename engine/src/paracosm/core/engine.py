"""The turn engine.

One action in, one reply out, in a fixed order:

    route -> gate -> load -> commit the check -> roll -> narrate -> validate -> save -> deliver

Each step is written down before the next begins, so a crash at any point resumes the same
turn. It never rolls different dice for a turn already started, never leaves the player
without an answer, and never answers twice.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import Future
from dataclasses import replace
from typing import Any

from paracosm import RULES_VERSION
from paracosm.app import Services
from paracosm.billing.entitlements import Refusal
from paracosm.billing.sales import BILL_TELL_JOB
from paracosm.community import legal
from paracosm.community.desk import DESK_DELIVER_JOB
from paracosm.core.actions import (
    ACT_KEY,
    WALK_EMOJI,
    Action,
    Choice,
    Deliverer,
    Reply,
    amend,
    parse_callback,
    start_key,
    start_of,
)
from paracosm.core.commons import ANSWER, MEDIA, SAY, SHARE, UNASKED_JOB, WALK, Commons
from paracosm.core.counter import DESK_NOTIFY_JOB, FORGET_JOB, LEGAL_JOB, Counter
from paracosm.core.daily import DAILY, DailyRoom
from paracosm.core.deadline import Deadline
from paracosm.core.guard import Guard
from paracosm.core.heroes import AWAITING as AWAITING_HERO
from paracosm.core.heroes import BEGIN as BEGIN_HERO
from paracosm.core.heroes import OWN, PENDING_AS, PREYS_AT, Heroes
from paracosm.core.jobs import Job, Jobs, owed_a_picture
from paracosm.core.nudges import NUDGE, Nudges
from paracosm.core.outcome import (
    HELD_ROLL,
    NARRATOR_SECONDS,
    PENDING_PROMPT,
    REFEREE_SECONDS,
    TURN_3,
    DeliveryPending,
    NarrationFailed,
    NarrationRefused,
    TurnOutcome,
)
from paracosm.core.party import DROP_TABLE_JOB, ROUND_JOB, Party
from paracosm.core.shelf import EXPORT_JOB, Shelf
from paracosm.core.shop import Shop
from paracosm.core.stories import (
    FACTIONS_JOB,
    HOLD_TURNS,
    MIN_PROMPT_WORDS,
    PLAN_JOB,
    Brief,
    BuildFailed,
    BuildRefused,
    StoryMaker,
    campaign_id_for,
)
from paracosm.game.mechanics import (
    Check,
    Dice,
    Resolution,
    apply,
    resolve,
    roll_numbers,
    roll_record,
)
from paracosm.game.models import (
    SUCCESSES,
    TABLE_MAX_RATING,
    CampaignState,
    Character,
    Saga,
    cap_rating,
    dump_state,
    from_json,
    load_state,
    to_json,
)
from paracosm.game.narrator import (
    SceneDraft,
    SceneInvalid,
    dice_line,
    looks_of_met,
    narrator_request,
    note_saying,
    remember_people,
    validate_scene,
)
from paracosm.game.pacing import (
    STAGED,
    Direction,
    advance,
    come_to,
    count_shown,
    hand_over_lead,
    quest_text,
    steered,
    update_recap,
)
from paracosm.game.planner import MAX_PROMPT, partial_spine
from paracosm.game.referee import (
    AboutTheGame,
    RefereeInvalid,
    check_from_ruling,
    referee_request,
)
from paracosm.game.saga import INFINITE, SAGAS, first_frame, goes_on, is_last, next_arc, place
from paracosm.game.saga import begin as begin_saga
from paracosm.game.saga import frame as saga_frame
from paracosm.game.spine import Ending, Spine
from paracosm.game.text import number_word, paragraphed
from paracosm.game.verbs import (
    CODE_VERBS,
    best_at,
    fourth_wall_reply,
    help_reply,
    inventory_reply,
    is_ooc,
    look_reply,
    ooc_reply,
    quests_reply,
    recap_reply,
    rolls_reply,
    scene_reply,
    sheet_reply,
    xyzzy_reply,
)
from paracosm.game.worlds import OWN_EMOJI, World, WorldLibrary
from paracosm.ids import TURN, new_id
from paracosm.llm.base import LLMError, LLMRequest
from paracosm.llm.costs import BudgetExceeded
from paracosm.llm.roles import ModelRouter
from paracosm.safety.classifier import classify
from paracosm.store.identities import Player, TableRef
from paracosm.store.tables import CampaignRow, TableStore, TurnRow, tables_root

COMMAND_VERBS = {
    "look", "sheet", "stats", "inventory", "inv", "quests", "quest", "journal", "recap",
    "story", "rolls", "help",
}  # fmt: skip
BUILD_COMMANDS = {"build", "emulate"}  # /emulate is kept from the classic edition
# Commands that carry words for the maker: answered however late they are handled.
KEPT_WHEN_LATE = ("feedback", "support", "paysupport")
NEXT_ARC = "season_goal"  # what a table is waiting for after a season of a world without end
PENDING_GOAL = "pending_goal"  # what the hero is after next, kept across the confirming tap
# The taps that say "I am 18 or over": each begins what the card above it was about.
SURPRISES = "surprises"  # table note: which of the game's own ideas this table has had
BEGIN = "begin"  # the world they described
BEGIN_SEQUEL = "begin:sequel"  # the story they were carrying on
BEGIN_ARC = "begin:arc"  # the saga's next part
BEGINS = (BEGIN, BEGIN_HERO, BEGIN_SEQUEL, BEGIN_ARC)
CARRIES_AN_IDEA = (BEGIN, "as:own", "as:world")  # and every "len:" button
# The lengths a player may choose between, and the mark on each one's button.
LENGTHS = {"short": "🕯", "full": "📖", "feature": "🎬", "epic": "⚔️", "infinite": "♾"}


__all__ = ["DeliveryPending", "Engine", "NarrationFailed", "NarrationRefused"]


TAKEDOWN_JOB = "takedown_tell"  # tell a table that a work a story drew on has been objected to


class Engine:
    def __init__(
        self,
        services: Services,
        models: ModelRouter,
        worlds: WorldLibrary,
        dice: Dice | None = None,
    ) -> None:
        self.svc = services
        self.models = models
        self.worlds = worlds
        self.dice = dice or Dice()
        self.stories = StoryMaker(services, models)
        self.guard = Guard(services)
        self.counter = Counter(services)
        self.party = Party(self)
        self.shop = Shop(self)
        self.commons = Commons(self)
        self.shelf = Shelf(self)
        # A hero of the player's own, made from a sentence. It goes with their account.
        self.heroes = Heroes(self)
        self.counter.also_forget.append(self.heroes.forget)
        self.nudges = Nudges(self)
        self.daily = DailyRoom(self)
        self.jobs = Jobs(services.db, services.clock)
        self.deliverers: dict[str, Deliverer] = {}
        # The budget line free play is booked to: the pilot's while the doors are closed,
        # the standing free-play line once they are open.
        closed = services.config.access_mode == "allowlist"
        self.spend_line = str(
            services.config.section("spend").get("line", "pilot" if closed else "free_play")
        )
        # The questions below are answered by the plans (``Entitlements.install``). Until
        # they are installed, everyone plays short stories with nothing counted.
        self.may_continue: Callable[[Player | None], bool] = lambda player: True
        # The lengths a player may choose between when they build a world. With one,
        # nothing is asked.
        self.forms_for: Callable[[Player | None], tuple[str, ...]] = lambda player: (
            self.story_form(player),
        )
        self.story_form: Callable[[Player | None], str] = lambda player: "short"
        # Which budget line a player's play is booked to.
        self.line_for: Callable[[Player | None], str] = lambda player: self.spend_line
        # Why a player may not begin a "story", "build" a world, "host" a table or take a
        # "turn" just now, or None when they may.
        self.may: Callable[[Player | None, str], Refusal | None] = lambda player, what: None
        # What something a player did counts against, and where the count is kept.
        self.uses: Callable[[Player | None, str, str], list[tuple[str, int]]] = (
            lambda player, what, tier: []
        )
        self.record_use: Callable[[str, str, int, str], None] = lambda pid, what, n, idem: None
        # A line to add under the scene that uses up (or nearly) what a plan allows.
        self.heads_up: Callable[[Player | None, str], tuple[str, dict[str, Any]] | None] = (
            lambda player, tier: None
        )
        # The takedown list: the property a world idea names that its owner has asked not
        # to be used here, or None. Asked before any model sees the idea, and again of what
        # the planner says the idea is inspired by.
        self.check_world_prompt: Callable[[str], str | None] = services.blocklist.match
        # Whether a player is on a paid plan. Plans decide this once they exist.
        self.is_paying: Callable[[Player | None], bool] = lambda player: False
        # Which chain of models a player gets for a role ("referee", "narrator", "planner")
        # at a beat ("scene", "ending", "opening", "plan"): "default", "premium" or "top".
        # Plans decide this once they exist; until then everyone plays on the everyday chain.
        self.tier_for: Callable[[Player | None, str, str], str] = lambda player, role, beat: (
            "default"
        )
        # What to make for a scene that has just been written (a picture, a clip, a
        # voice), as jobs for the turn's outbox. The studio decides, once one is installed
        # (``media/studio.py``); until then nothing is made. Called with the action, the
        # story's state, its campaign id, the scene's marker (``pending_seq``), the beat
        # ("opening", "scene", "chapter", "ending"), the picture line and the narration.
        self.media: Callable[..., list[dict[str, Any]]] = lambda *args, **kwargs: []
        # What to make when a scene introduces someone (their face), as jobs for the
        # turn's outbox: the studio's too. Called with the action, the state, the campaign
        # id, the story's own plan and the names just met.
        self.faces: Callable[..., list[dict[str, Any]]] = lambda *args, **kwargs: []
        # And for the face of a hero a player has just made, where their plan draws faces.
        self.own_faces: Callable[..., list[dict[str, Any]]] = lambda *args, **kwargs: []
        # What to make for a story that has places and no map of them yet: the studio's
        # as well. Called with the action, the state, the campaign id and the story's plan.
        self.maps: Callable[..., list[dict[str, Any]]] = lambda *args, **kwargs: []
        # Background work added by whatever is installed on this engine.
        self.extra_jobs: dict[str, Callable[[Job], None]] = {}
        # The studio itself, once installed: a front end tells it how to show a piece.
        self.studio: Any = None
        # What makes an illustrated chronicle, once there is a studio to make it with.
        self.illustrator: Any = None
        # Scenes a player steps into at a story's end, when this game has them
        # (media/walk.py).
        self.walks: Any = None
        # Purchases made in the iPhone app, when this game has them (billing/appstore.py).
        self.appstore: Any = None
        # Notifications on a player's phone, when this game has them (notify/push.py).
        self.push: Any = None
        # How each platform spells a link that opens the game with a start code. Without
        # one (a terminal) there is nothing to pass on, and no share card is made.
        self.start_links: dict[str, Callable[[str], str]] = {}
        # How each platform hands a link and a few words to its own "send to a friend".
        self.share_links: dict[str, Callable[[str, str], str]] = {}
        # How each platform hands over a file: (chat, file name, its bytes, a caption).
        self.documents: dict[str, Callable[[str, str, bytes, str], bool]] = {}
        self.counter.sends_files = lambda platform: platform in self.documents
        # Test hook: called with a step name at each point a crash could happen.
        self.checkpoint: Callable[[str], None] = lambda step: None
        self._acting = threading.local()

    def register(self, platform: str, deliverer: Deliverer) -> None:
        self.deliverers[platform] = deliverer

    def job_handlers(self) -> dict[str, Callable[[Job], None]]:
        """The background work this engine knows how to do. A front end adds its own
        (telling the maker about a new item on the desk needs a way to reach them)."""
        return {
            PLAN_JOB: self.stories.plan_job,
            FACTIONS_JOB: self.stories.factions_job,
            FORGET_JOB: self._forget_job,
            BILL_TELL_JOB: self.bill_tell_job,
            LEGAL_JOB: self._legal_job,
            TAKEDOWN_JOB: self._takedown_job,
            DESK_NOTIFY_JOB: lambda job: None,
            DESK_DELIVER_JOB: self._answers_job,
            UNASKED_JOB: lambda job: None,
            ROUND_JOB: self.party.round_job,
            DROP_TABLE_JOB: self.party.drop_table_job,
            EXPORT_JOB: self.shelf.export_job,
            **self.extra_jobs,
        }

    def _legal_job(self, job: Job) -> None:
        """Hand over the terms or one of the notices, whole, as a file in the chat."""
        payload = job.payload
        send = self.documents.get(str(payload.get("platform") or ""))
        chat, doc = str(payload.get("chat") or ""), str(payload.get("doc") or "")
        words = legal.markdown(doc, self.svc.config)
        if send is None or not chat or words is None:
            return
        caption = self.svc.strings.t(
            "legal.caption", title=legal.title(words), version=self.svc.config.terms_version
        )
        send(chat, legal.file_name(doc), legal.plain(words).encode("utf-8"), caption)

    def taken_down(self, store: TableStore, campaign_id: str) -> str | None:
        """The property this story was built on, if its owner has since asked that it not
        be used here. A story remembers what it was inspired by in its own table only."""
        stored = store.meta_get(f"brief:{campaign_id}")
        if not stored:
            return None
        try:
            inspired = str(json.loads(stored).get("inspired_by") or "")
        except ValueError:
            return None
        return self.check_world_prompt(inspired) if inspired else None

    def _takedown_job(self, job: Job) -> None:
        """Tell a table, once, that a story of theirs was built on a work whose owner has
        objected: it can be finished, and it will not be carried on."""
        if not job.table_id or not TableStore.exists(self.svc.config.home, job.table_id):
            return
        with TableStore(self.svc.config.home, job.table_id, self.svc.clock) as store:
            touched = any(self.taken_down(store, row.id) for row in store.campaigns())
        if touched:
            name = hashlib.sha256(str(job.payload.get("name") or "").encode()).hexdigest()[:12]
            self.system_action(job.table_id, SAY, key=f"takedown:{name}:{job.table_id}",
                               data={"say": "takedown.told"})  # fmt: skip

    def _forget_job(self, job: Job) -> None:
        """Delete a player's data: their seats at shared tables first, then everything
        that is theirs alone."""
        player_id = str(job.payload["player_id"])
        wanted = str(job.payload.get("only_if") or "")
        if wanted:
            # Queued when the account was stopped for a reason, to delete it later. If the
            # maker has lifted it since, or the reason has changed, nothing is deleted.
            player = self.svc.identities.get_player(player_id)
            why = self.svc.flags.get(player_id, "restricted_for")
            if player is None or player.status != "restricted" or why != wanted:
                return
        if self.appstore is not None:
            # What the purchase provider holds under their name there goes too. Asked for
            # now, while the game still knows that name.
            self.appstore.forget(self.appstore.store_users(player_id))
        self.party.forget(player_id)
        self.counter.forget_job(job)

    def bill_tell_job(self, job: Job) -> None:
        """Say something to a player about their money where there is no chat to say it
        in: at their own table in the app, as one of the game's own lines. (A player
        with a Telegram chat is told there, by Telegram's own code.)"""
        player_id, line = str(job.payload.get("player_id", "")), str(job.payload.get("key", ""))
        if not player_id or not self.svc.strings.has(line):
            return
        values = {
            str(name): value for name, value in dict(job.payload.get("values") or {}).items()
            if isinstance(value, str | int | float)
        }  # fmt: skip
        for table_id in self.svc.identities.private_tables_of(player_id):
            table = self.svc.identities.get_table(table_id)
            if table is not None and table.platform in self.deliverers:
                self.system_action(table_id, SAY, key=f"tell:{job.id}",
                                   data={"say": line, "values": values})  # fmt: skip
                return

    def _answers_job(self, job: Job) -> None:
        self.deliver_answers()

    def deliver_answers(self, skip: Collection[str] = ()) -> int:
        """Show every answer the maker has written to the player it is for, where that
        player's table has no chat to send it to: at the table itself, as one of the
        game's own lines with the maker's words in it. ``skip`` names the platforms whose
        own front end sends its answers (Telegram sends to a player's chat).

        An answer counts as shown once its line has been delivered, and not before. Asked
        for again before then, the same line is waited for and nothing is said twice."""
        queued = 0
        for reply in self.svc.desk.undelivered():
            table = self.svc.identities.get_table(reply.item.table_id or "")
            if table is None or table.platform in skip or table.kind == "group":
                continue  # an answer is for the player who asked, never for a whole table
            shown = self.system_action(
                table.id, SAY, key=f"desk:{reply.id}",
                data={"say": "support.from_maker", "values": {"text": reply.text}},
            )  # fmt: skip
            if shown is None:
                continue  # nothing here can show that table anything just now
            asker = reply.item.player_id or table.host_player_id or ""

            def done(result: Future[bool], reply_id: int = reply.id, table_id: str = table.id,
                     player_id: str = asker) -> None:  # fmt: skip
                if result.cancelled() or result.exception() is not None or not result.result():
                    return  # not shown yet: it stays waiting, and is asked for again
                if self.svc.desk.waiting(reply_id):
                    self.svc.desk.mark_delivered(reply_id)
                    self.said_unasked(player_id, table_id, ANSWER, f"desk:{reply_id}")

            shown.add_done_callback(done)
            queued += 1
        return queued

    def said_unasked(self, player_id: str, table_id: str, what: str, occasion: str) -> None:
        """Write down that the game has just spoken at a table where nobody was waiting
        for it. ``occasion`` names the moment, so that saying so twice counts once."""
        if not player_id or not table_id:
            return
        self.jobs.add(UNASKED_JOB, table_id=table_id, job_id=f"{UNASKED_JOB}:{occasion}",
                      payload={"player_id": player_id, "what": what})  # fmt: skip

    def table_of(self, action: Action) -> TableRef | None:
        return self.svc.identities.get_table(action.table_id)

    # -- entry points --------------------------------------------------------------------

    def system_action(
        self, table_id: str, name: str, *, key: str, data: dict[str, Any] | None = None
    ) -> Future[bool] | None:
        """Have the game itself act at a table (a round's time is up), through the same
        queue and the same turn steps as anything a player does. ``key`` names the
        occasion: asking twice for the same one acts once."""
        table = self.svc.identities.get_table(table_id)
        if table is None or table.platform not in self.deliverers:
            return None
        action = Action(
            id=f"sys:{key}",
            platform=table.platform,
            player_id=table.host_player_id or "",
            table_id=table.id,
            kind="system",
            data={"name": name, **(data or {})},
            received_at=self.svc.clock.now(),
            origin=dict(self.deliverers[table.platform].origin(table.external_id)),
        )
        return self.submit(action)

    def submit(self, action: Action, on_done: Callable[[], None] | None = None) -> Future[bool]:
        """Queue an action behind everything already queued for its table."""

        def job() -> bool:
            finished = False
            try:
                finished = self.handle(action)
            except Exception as exc:  # the queue must survive any one action
                self.svc.events.log(
                    "turn.failed",
                    player_id=action.player_id,
                    table_id=action.table_id,
                    error=type(exc).__name__,
                    detail=str(exc)[:300],
                )
            if finished and on_done is not None:
                on_done()
            return finished

        return self.svc.queues.submit(action.table_id, job)

    def acting_table(self) -> str | None:
        """The table this thread is handling an action for. For the drill's fault injection."""
        return getattr(self._acting, "table_id", None)

    def handle(self, action: Action) -> bool:
        """Run one action to its reply. Returns False if delivery has to be retried later."""
        self._acting.table_id = action.table_id
        self._acting.player_id = action.player_id
        self._acting.arriving = action.kind == "start"  # come to the shelf, or still at it
        deliverer = self.deliverers[action.platform]
        with TableStore(self.svc.config.home, action.table_id, self.svc.clock) as store:
            turn = store.turn_by_action(action.id)
            if turn is None:
                if action.kind == "tap" and self._tap_is_stale(store, action):
                    deliverer.stale(action)
                    self._event("turn.stale_button", action)
                    return True
                turn, _ = store.accept_turn(
                    new_id(TURN),
                    action_id=action.id,
                    player_id=action.player_id,
                    action=action.to_json(),
                    campaign_id=self._story_of(store, action),
                )
                if action.kind == "system":
                    # The game's own move is nobody's visit: it is counted against the
                    # table and not against a player.
                    self.svc.events.log(
                        "turn.accepted", table_id=action.table_id, idem=f"acc:{turn.id}"
                    )
                else:
                    self._event("turn.accepted", action, idem=f"acc:{turn.id}")
            else:
                self._event("turn.duplicate", action, phase=turn.phase)
            self.checkpoint("accepted")
            try:
                self._advance(store, turn, action, deliverer)
            except DeliveryPending:
                return False
            except Exception:
                # The turn broke after its dice were cast. They stand: whatever is done
                # next at this table is told with them, and nobody gets a second roll.
                fresh = store.turn(turn.id)
                if fresh is not None and fresh.phase == "rolled":
                    store.meta_set(HELD_ROLL, str(fresh.seq))
                raise
            return True

    def _story_of(self, store: TableStore, action: Action) -> str | None:
        """The story a turn belongs to: the one being played, unless the game itself is
        showing something made for another (the chapters of an older story's chronicle).
        A turn goes when its story is deleted, so this is what decides what goes."""
        named = str(action.data.get("story") or "") if action.kind == "system" else ""
        if named and store.campaign(named) is not None:
            return named
        return store.active_campaign_id()

    def recover(self) -> int:
        """Pick up every turn that was started but not finished. Run at start-up."""
        root = tables_root(self.svc.config.home)
        if not root.is_dir():
            return 0
        resumed = 0
        for folder in sorted(root.iterdir()):
            if not (folder / "table.db").exists():
                continue
            with TableStore(self.svc.config.home, folder.name, self.svc.clock) as store:
                pending = store.open_turns()
            for turn in pending:
                action = Action.from_json(turn.action)
                if action.platform in self.deliverers:
                    self.submit(action)
                    resumed += 1
                    self._event("ops.recovered_turn", action, phase=turn.phase)
        return resumed

    # -- the turn ------------------------------------------------------------------------

    def _advance(
        self, store: TableStore, turn: TurnRow, action: Action, deliverer: Deliverer
    ) -> None:
        if turn.phase == "delivered":
            return
        delivery = dict(turn.delivery)
        if turn.phase in ("accepted", "rolled"):
            late = self._overtaken(store, turn, action)
            by_place = bool(getattr(deliverer, "reads_by_place", False))
            if by_place and not late and turn.phase == "accepted" and store.overtaken(turn.seq):
                # Something the game itself has to say, or words for the maker, coming
                # back after the table has moved on. It is not dropped for being late,
                # so it is said now: after everything already said. Left in the place
                # it was given when it was first tried, it would never reach an app
                # that has read past that place. (A chat is sent a message whenever it
                # is said, and its turns keep their places.)
                turn = store.move_to_end(turn.id)
            if late or self.party.quiet(store, action):
                # Answered in place (a word on the button, an edited message), or not at
                # all: decided before anything is sent, so nothing is sent to take back.
                delivery["quiet"] = True
            delivery = deliverer.begin(action, delivery)
            store.set_delivery(turn.id, delivery)
            self.checkpoint("begun")
            try:
                if late:
                    # This move failed once and the table has moved on since. It was made
                    # on a scene that is gone: it is not played on the one that is here now.
                    self._event("turn.stale_button", action, why="overtaken")
                    stale = {"toast": self._t("system.stale_button")}
                    outcome = TurnOutcome(Reply(kind="none", text="", extra=stale))
                else:
                    outcome = self._play(store, turn, action, deliverer, delivery)
            except BudgetExceeded as stop:
                self._event("budget.exhausted", action, budget=stop.budget)
                outcome = TurnOutcome(Reply(kind="notice", text=self._t("system.budget_pause")))
            except NarrationFailed as failed:
                self._event("turn.over_budget", action, why=str(failed)[:200])
                # Whatever dice this turn cast now stand until they are narrated: the
                # player's next move, by any button or any words, finishes this one.
                store.meta_set(HELD_ROLL, str(turn.seq))
                outcome = self._try_again(turn)
                # Nobody may be watching a table when its round closes: try again unasked.
                outcome.outbox.extend(self.party.retry_later(action))
            self.checkpoint("played")
            store.commit_turn(
                turn.id,
                reply=outcome.reply.to_json(),
                outbox=outcome.outbox,
                campaign_id=outcome.campaign_id,
                state=outcome.state,
                journal=outcome.journal,
                campaign_status=outcome.status,
            )
            self._event("turn.committed", action, idem=f"com:{turn.id}")
            self.checkpoint("committed")
            refreshed = store.turn(turn.id)
            assert refreshed is not None
            turn = refreshed
        assert turn.reply is not None
        reply = Reply.from_json(turn.reply)
        try:
            delivery = deliverer.finish(action, turn.seq, delivery, reply)
        except Exception as exc:
            self._event("turn.failed", action, step="deliver", error=type(exc).__name__)
            raise DeliveryPending(str(exc)) from exc
        store.set_delivery(turn.id, delivery)
        self.checkpoint("shown")
        if not turn.outbox_done:
            self._apply_outbox(turn, action)
            store.mark_outbox_done(turn.id)
        store.mark_delivered(turn.id)
        shown_at = delivery.get("shown_at")
        timing = (
            {"ms": int((float(shown_at) - action.received_at) * 1000)}
            if shown_at and action.received_at
            else {}
        )
        if action.kind == "system":
            timing = {}  # the game's own moves answer nobody: they are not reply times
        self._event("turn.delivered", action, idem=f"del:{turn.id}", **timing)
        if reply.kind == "scene" and any(
            item.get("kind") == "event" and item.get("name") == "story.started"
            for item in turn.outbox
        ):
            # How long a new story's first scene took to appear, from the tap that asked.
            self._event("story.scene1_shown", action, idem=f"s1:{turn.id}", **timing)
        self.checkpoint("delivered")

    def _play(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
    ) -> TurnOutcome:
        # The hard lines come first: a message that is one of them is answered in fixed
        # words and never reaches a model.
        open_story = self._open_story(store)
        finding = self.guard.screen(
            action,
            in_story=open_story is not None,
            as_self=self.counter.waiting_for_a_note(store),
            of_a_hero=self.heroes.describing(store, action),
            hero_preys=open_story is not None and any(seat.preys for seat in open_story[1].seats),
        )
        if finding is not None:
            return TurnOutcome(self.guard.answer(action, finding))
        if action.kind == "system":
            if action.data.get("name") == SHARE:
                return self.commons.share_card(action)
            if action.data.get("name") == MEDIA:
                # A picture, a clip or a voice note, as an item in a table's feed.
                shown = {"media": str(action.data.get("media") or ""),
                         "url": str(action.data.get("url") or ""), "aside": True,
                         # The scene it is a picture of, by that scene's place in the order.
                         "of": int(action.data.get("of") or 0)}  # fmt: skip
                return TurnOutcome(
                    Reply(kind="media", text=str(action.data.get("caption") or ""), extra=shown)
                )
            if action.data.get("name") == WALK:
                # A scene to step into is ready: said with the button that opens it.
                if self.walks is None:
                    return TurnOutcome(Reply(kind="none", text=""))
                said: TurnOutcome = self.walks.said(action)
                return said
            if action.data.get("name") == NUDGE:
                return self.nudges.remind(store, action)
            if action.data.get("name") == DAILY:
                return self.daily.card(action)
            if action.data.get("name") == SAY:
                # One of the game's own lines, by name: never words from anywhere else.
                line = str(action.data.get("say") or "")
                given = action.data.get("values")
                values = given if isinstance(given, dict) else {}
                text = self._t(line, **values) if self.svc.strings.has(line) else ""
                return TurnOutcome(Reply(kind="notice" if text else "none", text=text,
                                         extra={"aside": True}))  # fmt: skip
            return self.party.system(store, turn, action, deliverer, delivery)
        table = self.table_of(action)
        if table is not None and table.kind == "group":
            return self.party.play(store, turn, action, deliverer, delivery, table)
        if action.kind == "tap":
            self.counter.tapped(store)
        self.heroes.moved_on(store, action)
        if action.kind == "start":
            # What came with /start is a world's id, the code on a friend's share card, or
            # only a word that says where someone came from (an invitation, a channel).
            payload = str(action.data.get("payload") or "")
            if payload == DAILY and self.daily.on():
                # A link straight to today's chapter.
                if not self._confirmed(action):
                    return self._confirm_card(DAILY, self._t("daily.name"))
                return self.daily.open(store, turn, action)
            world_id, lead = self.commons.opened_with(action, payload)
            world = self.worlds.get(world_id) if world_id else None
            if world is not None and not self._confirmed(action):
                # A link straight into a world still takes the one tap that confirms age.
                return self._confirm_card(f"start:{world.id}", world.title, lead, world.hook)
            return self._start(store, turn, action, world.id if world else None, lead)
        if action.kind == "command":
            return self._command(store, turn, action)
        if action.kind == "tap":
            parsed = parse_callback(str(action.data.get("data", "")))
            if parsed is None:
                return self._where_things_stand(store)
            key = parsed[2]
            if key.isdigit():
                return self._story_turn(store, turn, action, deliverer, delivery, choice_key=key)
            return self._menu(store, turn, action, deliverer, delivery, key)
        if action.kind == "typed":
            return self._typed(store, turn, action, deliverer, delivery)
        return TurnOutcome(Reply(kind="notice", text=self._t("system.unknown_command")))

    # -- the shelf ---------------------------------------------------------------------------
    # (``shelf_line`` and ``world_card``, at the foot of this file, word it.)

    def _lobby(self, lead: str = "", *, table: bool = False) -> TurnOutcome:
        """The shelf of stories. ``table`` words it for a group, where whoever picks hosts.

        It opens on the Game Master, and nothing stands above it: at length to someone
        new, who is told in its first breath that it is an AI and how the game is played,
        and in a line to someone who has been before. A story's own two lines are not
        here: eight stories' worth would bury the question. They are shown where one story
        is spoken of (a card a friend passed on, the story's card in the app).
        """
        worlds = self.worlds.playable()
        where = "table" if table else "lobby"
        lines = [lead] if lead else [self.welcome(where)]
        # One line before the stories says what they are and asks for one to be chosen:
        # a new player shown a blurb and then six openings did not know what they were
        # looking at.
        lines.extend(["", shelf_line(self.svc.strings, len(worlds), where, self.branching())])
        for world in worlds:
            lines.extend(["", world_card(self.svc.strings, world)])
        lines.extend(["", self._t("lobby.adults")])
        choices = [Choice(key=f"start:{w.id}", label=w.title, emoji=w.emoji) for w in worlds]
        choices.append(Choice(key="build", label=self._t("build.button"), emoji=OWN_EMOJI))
        choices.append(Choice(key="surprise", label=self._t("build.surprise"), emoji="🎲"))
        return TurnOutcome(Reply(kind="card", text="\n".join(lines), choices=tuple(choices)))

    # -- the words at the head of the shelf ------------------------------------------------------

    def _been_before(self, player_id: str | None = None) -> bool:
        """Whether whoever is acting has begun a story here before: the tap that begins a
        first story is the one that confirms their age."""
        player_id = player_id or getattr(self._acting, "player_id", None)
        player = self.svc.identities.get_player(player_id) if player_id else None
        return player is not None and player.age_confirmed

    def welcome(
        self, where: str = "lobby", player_id: str | None = None, arriving: bool | None = None
    ) -> str:
        """The Game Master's greeting. To someone new: who it is, that it is an AI, and
        how the game is played. To someone who has played before, a line: one for coming
        back to the shelf, another for turning to it without having left."""
        if not self._been_before(player_id):
            return self._t(f"{where}.welcome")
        if arriving is None:
            arriving = bool(getattr(self._acting, "arriving", True))
        return self._t(f"{where}.welcome_back" if arriving else f"{where}.another")

    def branching(self) -> bool:
        """Whether every story on the shelf has more than one ending. The shelf says so
        only when it is true of all of them."""
        spines = [self.worlds.spine(world.id) for world in self.worlds.playable()]
        return bool(spines) and all(s is not None and len(s.endings) > 1 for s in spines)

    def story_open(self, store: TableStore) -> bool:
        """Whether a story is in progress here: what is typed is then a move in it."""
        return self._open_story(store) is not None

    def _open_story(self, store: TableStore) -> tuple[CampaignRow, CampaignState] | None:
        campaign = store.campaign()
        if campaign is None:
            return None
        state = load_state(campaign.state)
        return None if state.ended else (campaign, state)

    def stepping(
        self, reply: Reply, action: Action, state: CampaignState, campaign_id: str
    ) -> Reply:
        """A story's last decision, to step into and do with their own hands: offered
        under the choices it puts, which stay as they are, wherever those are shown and
        the way in leads anywhere. (It was offered on the turn that put the decision and
        nowhere else, so a story come back to at its decision had no way into the moment
        its own words pointed at. An independent reader's second pass, 25 December 2026.)"""
        if self.walks is None or not self.walks.at_hand(
            action.player_id, action.platform, state, self.table_of(action), campaign_id
        ):
            return reply
        return _with(reply, choices=(
            *reply.choices,
            Choice(key=ACT_KEY, label=self._t("walk.button"), emoji=WALK_EMOJI),
        ))  # fmt: skip

    def _where_things_stand(self, store: TableStore, lead: str = "") -> TurnOutcome:
        open_story = self._open_story(store)
        if open_story is None:
            return self._lobby()
        _, state = open_story
        return TurnOutcome(look_reply(state, self.svc.strings, lead))

    def _first_story(self, action: Action) -> bool:
        player = self.svc.identities.get_player(action.player_id)
        return player is None or player.stories_finished == 0

    def _opening_reply(
        self, state: CampaignState, world: World, action: Action, *, lead: str = ""
    ) -> Reply:
        """Scene 1: the pre-written opening, with the goal in view and choices committed."""
        strings = self.svc.strings
        hint = lead
        if not hint and self._first_story(action) and not state.notes.get("hints"):
            hint = strings.t("hint.tap")
            state.notes["hints"] = 1
        if not hint and state.notes.get("keepsake") and state.turn == 0:
            kept = self.svc.passport.keepsakes(action.player_id, 1)
            if kept:
                hint = strings.t("passport.brought", item=kept[0][0], title=kept[0][1])
        # A story built for its player says first what a story from the shelf has said
        # on its card: who they are, where, and what has brought them here. "Surprise
        # me" is built from an idea the player never sees, and its first scene opened
        # in the middle of its own events, with nobody told what had gone before.
        built = self.worlds.get(world.id) is None
        reply = scene_reply(
            state,
            strings,
            # A story's opening is written once, as one block: set as every scene is.
            paragraphed(world.opening.narration),
            hint=hint,
            extra={
                "title": world.title,
                "premise": (world.premise or world.pitch) if built else "",
                "picture": world.opening.picture,
                "goal_line": strings.t("scene.goal", goal=state.goal),
                "hero_line": self._hero_line(state),
                # Where the story opens, said over its first scene as every later move
                # to a new place is said over its own.
                "place": " ".join(state.scene.location.split())[:80],
            },
        )
        choices = list(reply.choices)
        library_world = self.worlds.get(world.id)
        if library_world is not None and len(library_world.cast) > 1 and state.turn == 0:
            choices.append(Choice(key="cast", label=strings.t("cast.button"), emoji="🎭"))
        return _with(reply, choices=tuple(choices), pin=quest_text(state))

    # -- who may play -------------------------------------------------------------------------

    def _resting(self, action: Action) -> bool:
        """Whether new free stories are paused for this player. A story already begun is
        never stopped by this: only the next one waits."""
        player = self.svc.identities.get_player(action.player_id)
        if self.is_paying(player):
            return False
        if self.svc.switches.get("free_play_paused"):
            return True
        # The alarm that sets the switch looks every few minutes. The line itself is
        # asked here, so that the pause begins with the very next story.
        line = self.line_for(player)
        if self.svc.ledger.window_days(line) is None:
            return False  # a one-time line does not come back: its own limit says stop
        share = self.svc.ledger.line(line).fraction
        return share is not None and share >= 1.0

    def _refusal(self, action: Action, *what: str) -> TurnOutcome | None:
        """The words for a player who has reached a limit, or None when they have not."""
        player = self.svc.identities.get_player(action.player_id)
        for kind in what:
            refusal = self.may(player, kind)
            if refusal is not None:
                return self.shop.refuse(action, refusal)
        return None

    def _use(self, action: Action, what: str, tier: str = "default",
             player_id: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
        """Outbox items that count something against a player's allowances, once the
        turn that did it has been shown."""
        who = player_id or action.player_id
        counted = self.uses(self.svc.identities.get_player(who), what, tier)
        return [{"kind": "use", "player": who, "what": name, "n": n} for name, n in counted]

    def _confirmed(self, action: Action) -> bool:
        """Whether this player has confirmed their age under the terms now in force."""
        player = self.svc.identities.get_player(action.player_id)
        return (
            player is not None
            and player.age_confirmed
            and player.terms_version == self.svc.config.terms_version
        )

    def _confirm(self, action: Action) -> None:
        if self._confirmed(action):
            return
        version = self.svc.config.terms_version
        self.svc.identities.confirm_age(action.player_id, version)
        self._event("player.age_confirmed", action, terms=version)

    def _confirm_card(
        self, key: str, title: str = "", lead: str = "", hook: str = ""
    ) -> TurnOutcome:
        """One button that both confirms age and begins the story. ``lead`` says which
        story, where it begins one (a card a friend passed on), and ``hook`` is that
        story's own two lines: they stand under its name, after the Game Master has said
        who is speaking."""
        label = self._t("lobby.begin_world", title=title) if title else self._t("lobby.begin")
        ready = self._t("lobby.ready_world", title=title) if title else self._t("lobby.ready")
        lines = [self.welcome(), "", lead or ready]
        if hook:
            lines.append(self._t("lobby.hook", hook=hook))
        lines.extend(["", self._t("lobby.adults")])
        return TurnOutcome(
            Reply(
                kind="card",
                text="\n".join(lines),
                choices=(Choice(key=key, label=label, emoji="▶️"),),
            )
        )

    def _hero_line(self, state: CampaignState) -> str:
        """Scene 1 says who the player is."""
        hero = state.seats[0] if state.seats else None
        if hero is None:
            return ""
        # And what comes easily to them, in plain words: a roll will name it before long.
        stat, what = best_at(self.svc.strings, hero.stats)
        if hero.concept:
            return self._t("scene.hero", name=hero.name, concept=hero.concept, stat=stat, what=what)
        return self._t("scene.hero_plain", name=hero.name, stat=stat, what=what)

    # -- starting a story ------------------------------------------------------------------------

    def _start(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        world_id: str | None,
        lead: str = "",
        who: int | None = None,
    ) -> TurnOutcome:
        """Begin a story from the shelf. ``who`` is which of its ready heroes was chosen.
        With nobody chosen it begins as the first of them, in one tap; unless this is a
        chat and its player has finished a story before, who is asked first."""
        open_story = self._open_story(store)
        # A story this very turn began before a restart is not "already in progress":
        # the turn is finishing what it started, and shows its opening scene.
        mine = store.campaign(campaign_id_for(turn))
        if open_story is not None and mine is None:
            _, state = open_story
            lead = self._t("lobby.in_progress", title=state.title)
            return TurnOutcome(look_reply(state, self.svc.strings, lead))
        if world_id is None:
            return self._lobby(f"{lead}\n\n{self.welcome()}" if lead else "")
        world = self.worlds.get(world_id)
        spine = self.worlds.spine(world_id)
        if world is None or spine is None:
            return self._lobby(self._t("lobby.world_missing"))
        if mine is None and self._resting(action):
            return TurnOutcome(Reply(kind="notice", text=self._t("access.free_play_paused")))
        if mine is None:
            refused = self._refusal(action, "story")
            if refused is not None:
                return refused
        player = self.svc.identities.get_player(action.player_id)
        own = self.heroes.own(action.player_id)
        if who is None and mine is None and self.asks_who(action, world, player, own):
            return self._who_card(world, own)
        form = self.story_form(player)
        campaign_id, state = self.stories.create(
            store, turn, action, world, spine, form=form,
            # Nobody chosen, and somebody the story does not have: the first of them.
            character_index=who if who is not None and 0 <= who < len(world.cast) else 0,
            # Their own hero, where they chose them and have one. They carry what any
            # hero carries into a new story.
            hero=own if who == OWN else None, fresh=True,
            # Someone who preys on people is played at R: the button that chose them said so.
            rating=PREYS_AT if who == OWN and own is not None and own.preys else None,
        )  # fmt: skip
        store.meta_set("awaiting", None)
        reply = self._opening_reply(state, world, action)
        art = self.media(
            action, state, campaign_id, state.pending_seq, "opening", world.opening.picture
        )
        if owed_a_picture(art):
            reply = _with(reply, extra={**reply.extra, "pictured": True})
        return TurnOutcome(
            reply,
            campaign_id=campaign_id,
            state=dump_state(state),
            journal={"turn": 0, "summary": f"{world.title} begins."},
            outbox=[
                {
                    "kind": "event",
                    "name": "story.started",
                    "props": {"world": world.id, "form": state.form},
                },
                *self._use(action, "story"),
                *art,
                # Begun as a hero of their own who has no face yet: asked for now.
                *self.heroes.face_for(action, state),
            ],  # fmt: skip
        )

    def asks_who(
        self, action: Action, world: World, player: Player | None, own: Character | None = None
    ) -> bool:
        """Whether a story asks who will be played before it begins. In a chat a first
        story begins in one tap, so that nothing stands between a stranger and their
        first scene; once its player has finished a story, the next one asks, and so
        does any story once they have a hero of their own to choose. The app asks on a
        screen of its own, every time, and so is never asked here."""
        if action.platform == "app" or player is None:
            return False
        return own is not None or (len(world.cast) > 1 and player.stories_finished >= 1)

    def _who_card(self, world: World, own: Character | None = None) -> TurnOutcome:
        """Who will you be? The story's ready heroes, each a button that begins it, and
        the player's own where they have one."""
        lines = [
            self._t("hero.title"),
            self._t("hero.story", title=world.title),
            "",
            self._t("hero.line", count=number_word(len(world.cast)).capitalize()),
            "",
        ]
        choices = []
        for n, hero in enumerate(world.cast):
            stat, what = best_at(self.svc.strings, hero.stats)
            lines.append(self._t("hero.each", name=hero.name, concept=hero.concept,
                                 stat=stat, what=what))  # fmt: skip
            choices.append(Choice(key=start_key(world.id, n), label=hero.name, emoji="🎭"))
        if own is not None:
            lines.append(self._own_line(own))
            choices.append(
                Choice(key=start_key(world.id, OWN), label=self._own_label(own), emoji="🎭")
            )
        else:
            lines.extend(["", self._t("hero.describe")])
        return TurnOutcome(Reply(kind="card", text="\n".join(lines), choices=tuple(choices)))

    def _ask_for_idea(self, store: TableStore) -> TurnOutcome:
        if self._open_story(store) is not None:
            return self._where_things_stand(store)
        store.meta_set("awaiting", "world_prompt")
        reply = Reply(
            kind="notice",
            text=self._t("build.ask"),
            extra={"force_reply": True, "placeholder": self._t("build.placeholder")},
        )
        return TurnOutcome(reply)

    def _build(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        prompt: str,
        *,
        form: str | None = None,
        hero: Character | None = None,
        previously: str = "",
        continues: str = "",
        saga: Saga | None = None,
        frame: str = "",
    ) -> TurnOutcome:
        """Start a story from a player's own description. ``saga`` is the longer story
        this one is the next arc of, and ``frame`` what the planner is told about that."""
        campaign_id = campaign_id_for(turn)
        existing = store.campaign(campaign_id)
        stored = store.meta_get(f"brief:{campaign_id}")
        table = self.table_of(action)
        group = table is not None and table.kind == "group"
        if existing is not None and stored is not None:
            # This turn already built its world before a restart. Use it: the opening is
            # not paid for twice, and the turn still shows Scene 1 and queues the plan.
            brief = Brief.load(stored)
            state, world = load_state(existing.state), brief.world
            state.saga = state.saga or brief.saga
        else:
            if self._open_story(store) is not None:
                return self._where_things_stand(store)
            chosen = form is not None
            if form is None:
                player = self.svc.identities.get_player(action.player_id)
                form = "table" if group else self.story_form(player)
            if len(prompt.split()) < MIN_PROMPT_WORDS:
                store.meta_set("awaiting", "world_prompt")
                return TurnOutcome(Reply(kind="notice", text=self._t("build.too_short")))
            if self.check_world_prompt(prompt) is not None:
                return self._blocked(store, action)
            if self._resting(action):
                return TurnOutcome(Reply(kind="notice", text=self._t("access.free_play_paused")))
            refused = None if continues else self._refusal(
                action, *(("host", "build") if group else ("build",))
            )  # fmt: skip
            if refused is not None:
                store.meta_set("awaiting", None)
                return refused
            if not self._confirmed(action):
                # They described a world without passing the shelf. Keep the idea, and ask
                # for the one tap that confirms who may play.
                store.meta_set(PENDING_PROMPT, prompt[:MAX_PROMPT])
                store.meta_set("awaiting", None)
                return self._confirm_card(BEGIN)
            player = self.svc.identities.get_player(action.player_id)
            # Whoever has a hero of their own is asked who they will be in this world:
            # them, or someone the world makes. A story that carries one on is not asked.
            own = None if group or hero is not None else self.heroes.own(action.player_id)
            who = self.heroes.answered(store, prompt[:MAX_PROMPT]) if own is not None else ""
            if own is not None and not who:
                store.meta_set(PENDING_PROMPT, prompt[:MAX_PROMPT])
                store.meta_set("awaiting", None)
                return self._as_card(own)
            lengths = () if group or chosen else self.lengths_for(player)
            if len(lengths) > 1:
                # Their plan has more than one length of story: ask which, once.
                store.meta_set(PENDING_PROMPT, prompt[:MAX_PROMPT])
                store.meta_set("awaiting", None)
                return self._length_card(lengths)
            rating = player.rating_pref if player else "PG-13"
            if group:
                rating = cap_rating(rating, TABLE_MAX_RATING)
            if form in SAGAS and saga is None and not group:
                frame = first_frame(form)
            as_own = own is not None and who == "own"
            if own is not None and as_own and own.preys:
                rating = PREYS_AT  # the button that chose them said so
            if own is not None and as_own:
                # The world is built around them: the opening writer is told who they are.
                frame = "\n".join(part for part in (frame, self.heroes.given(own)) if part)
            meta = {"player_id": action.player_id, "table_id": action.table_id, "turn_id": turn.id}
            line = self.line_for(player)
            try:
                world, inspired_by = self.stories.open_from_prompt(
                    prompt, rating=rating, spend_line=line,
                    world_id=f"custom-{turn.id.split('_', 1)[1][:8]}", meta=meta,
                    tier=self.tier_for(player, "planner", "opening"),
                    companions=self.party.table_size(player) - 1 if group else 0,
                    frame=frame,
                )  # fmt: skip
            except BuildRefused:
                self._event("turn.refused", action, where="world_prompt")
                self._idea_spent(store)
                store.meta_set("awaiting", "world_prompt")
                return TurnOutcome(Reply(kind="notice", text=self._t("build.refused")))
            except BuildFailed as failed:
                self._event("turn.over_budget", action, where="opening", why=str(failed)[:200])
                self._idea_spent(store)
                store.meta_set("awaiting", "world_prompt")
                return TurnOutcome(Reply(kind="notice", text=self._t("build.failed")))
            if inspired_by and self.check_world_prompt(inspired_by) is not None:
                # Described without naming it, and the planner recognised it all the same.
                return self._blocked(store, action)
            if own is not None and as_own:
                # Whatever the opening writer made of them, the hero is the player's own,
                # exactly: the one seated in the story, and the one its plan is written for.
                world.cast = [own, *world.cast[1:]]
            if form in SAGAS and saga is None and not group:
                # The first arc: the saga takes its name and its aim from it.
                saga = begin_saga(form, world.title, world.stakes or world.goal)
            if saga is not None:
                # The frame already says how the earlier arcs ended.
                previously = "\n".join(part for part in (frame, previously) if part)
            brief = Brief(
                world=world, form=form, rating=rating, inspired_by=inspired_by,
                previously=previously, spend_line=line, player_id=action.player_id,
                continues=continues, tier=self.tier_for(player, "planner", "plan"), party=group,
                saga=saga,
            )  # fmt: skip
            campaign_id, state = self.stories.create(
                store, turn, action, world, partial_spine(world, form),
                form=form, rating=rating, brief=brief, hero=hero,
            )  # fmt: skip
            state.saga = saga
        # The idea is spent now, and not before: a tap that carried it here finds it again
        # if the game stops while the opening is being written, and builds once it is back.
        self._idea_spent(store)
        store.meta_set("awaiting", None)
        if table is not None and group:
            # At a table the story waits for its players to take their seats.
            reply = self.party.opened(state, world, table, action)
        else:
            reply = self._opening_reply(state, world, action)
        outbox: list[dict[str, Any]] = [
            {
                "kind": "event",
                "name": "story.started",
                "props": {
                    "world": "custom",
                    "inspired": bool(brief.inspired_by),
                    "form": brief.form,
                },
            },
            {"kind": "job", "job": PLAN_JOB, "payload": {"campaign_id": campaign_id}},
        ]
        if group:
            outbox.append({"kind": "event", "name": "table.hosted", "props": {"world": "custom"}})
        if state.saga is not None and state.saga.kind == INFINITE and not state.saga.factions:
            # Who else is at work in this world: asked once, behind the first scene.
            outbox.append(
                {"kind": "job", "job": FACTIONS_JOB, "payload": {"campaign_id": campaign_id},
                 "priority": 6}
            )  # fmt: skip
        if brief.continues:
            outbox.append(
                {"kind": "event", "name": "story.continued", "props": {"from": brief.continues}}
            )
        else:
            # Carrying a story on is what a plan is for: it is not counted as a new world.
            outbox.extend(self._use(action, "host_build" if group else "build"))
        if not group:
            # At a table the opening picture waits for the players to take their seats.
            art = self.media(
                action, state, campaign_id, state.pending_seq, "opening", world.opening.picture
            )
            outbox.extend(art)
            if owed_a_picture(art):
                reply = _with(reply, extra={**reply.extra, "pictured": True})
            outbox.extend(self.heroes.face_for(action, state))
        return TurnOutcome(
            reply,
            campaign_id=campaign_id,
            state=dump_state(state),
            journal={"turn": 0, "summary": f"{world.title} begins."},
            outbox=outbox,
        )

    @staticmethod
    def _idea_spent(store: TableStore) -> None:
        """Forget the idea a card was holding, who it was to be played as, and what the
        hero was to be after: its story is made, or will not be."""
        for kept in (PENDING_PROMPT, PENDING_AS, PENDING_GOAL):
            store.meta_set(kept, None)

    def _blocked(self, store: TableStore, action: Action) -> TurnOutcome:
        """The idea names a property on the takedown list. Nothing is built from it."""
        self._event("turn.refused", action, where="takedown")
        self._idea_spent(store)
        store.meta_set("awaiting", "world_prompt")
        return TurnOutcome(Reply(kind="notice", text=self._t("build.blocked")))

    def _surprise(self, store: TableStore, turn: TurnRow, action: Action) -> TurnOutcome:
        """A story from an idea of the game's own. Of the ideas there are, one this table
        has not had: drawn afresh each time, the same surprise came round again one time
        in eight. Once they have had them all, they begin again."""
        strings = self.svc.strings
        count = strings.count("build.seeds")
        try:
            kept = json.loads(store.meta_get(SURPRISES) or "[]")
        except ValueError:
            kept = []
        had = kept if isinstance(kept, list) else []
        fresh = [n for n in range(count) if n not in had]
        if not fresh:
            had, fresh = [], list(range(count))
        pick = fresh[self.dice.d(len(fresh)) - 1]
        store.meta_set(SURPRISES, json.dumps([*had, pick]))
        return self._build(store, turn, action, strings.variant("build.seeds", pick))

    def _continue(self, store: TableStore, turn: TurnRow, action: Action) -> TurnOutcome:
        """Carry a finished story on: same hero, a new plan grown from how it ended."""
        if store.campaign(campaign_id_for(turn)) is not None:
            return self._build(store, turn, action, "")  # this turn already began the sequel
        campaign = store.campaign()
        if campaign is None:
            return self._lobby()
        state = load_state(campaign.state)
        if not state.ended:
            return TurnOutcome(look_reply(state, self.svc.strings))
        if self.taken_down(store, campaign.id) is not None:
            return TurnOutcome(Reply(kind="notice", text=self._t("takedown.no_more")))
        player = self.svc.identities.get_player(action.player_id)
        if not self.may_continue(player):
            if self.shop.offering(player, action.platform):
                # The moment the fence is for: a finished story, and a wish for more of it.
                return self.shop.offer(
                    action, where="continue", lead=self._t("plans.continue_lead")
                )
            return TurnOutcome(Reply(kind="notice", text=self._t("ending.continue_locked")))
        spine = Spine.from_json(campaign.spine) if campaign.spine else None
        ending = next(
            (e.title for e in (spine.endings if spine else []) if e.id == state.ending_id),
            self._t("ending.title"),
        )
        if not self._confirmed(action):
            # The terms have changed since they last agreed. One tap, and the story is
            # carried on from here: the same hero, and no new world.
            return self._confirm_card(
                BEGIN_SEQUEL, lead=self._t("lobby.goes_on", title=state.title)
            )
        prompt, previously = self.stories.sequel_prompt(state, ending)
        return self._build(
            store, turn, action, prompt, form="full", hero=self.stories.carried_hero(state),
            previously=previously, continues=campaign.id,
        )  # fmt: skip

    def _as_card(self, own: Character) -> TurnOutcome:
        """Who will you be in the world you described? Your own hero, or someone it makes."""
        lines = [
            self._t("own.as_title"),
            "",
            self._own_line(own),
            self._t("own.as_world"),
        ]
        choices = (
            Choice(key="as:own", label=self._own_label(own), emoji="🎭"),
            Choice(key="as:world", label=self._t("own.as_world_label"), emoji=OWN_EMOJI),
        )
        return TurnOutcome(Reply(kind="card", text="\n".join(lines), choices=choices))

    def lengths_for(self, player: Player | None) -> tuple[str, ...]:
        """The lengths of story a player is offered when they build a world: their plan's,
        less the long kinds for as long as those are held back (the ``long_stories``
        switch). A saga already begun is another matter: it goes on by its plan alone."""
        lengths = self.forms_for(player)
        if self.svc.switches.get("long_stories"):
            return lengths
        return tuple(form for form in lengths if form not in SAGAS)

    def _length_card(self, lengths: tuple[str, ...]) -> TurnOutcome:
        lines = [self._t("length.ask")]
        choices = []
        for form in lengths:
            if form not in LENGTHS:
                continue
            lines.append(self._t(f"length.{form}"))
            choices.append(Choice(key=f"len:{form}", label=self._t(f"length.label.{form}"),
                                  emoji=LENGTHS[form]))  # fmt: skip
        return TurnOutcome(Reply(kind="card", text="\n".join(lines), choices=tuple(choices)))

    def _next_arc(
        self, store: TableStore, turn: TurnRow, action: Action, goal: str = ""
    ) -> TurnOutcome:
        """The next arc of a saga: the same hero, a new plan grown from how the last arc
        ended and from what the world did meanwhile."""
        if store.campaign(campaign_id_for(turn)) is not None:
            return self._build(store, turn, action, "")  # this turn already began it
        campaign = store.campaign()
        if campaign is None:
            return self._lobby()
        state = load_state(campaign.state)
        if not state.ended:
            return TurnOutcome(look_reply(state, self.svc.strings))
        if not goes_on(state):
            return self._continue(store, turn, action)
        if self.taken_down(store, campaign.id) is not None:
            return TurnOutcome(Reply(kind="notice", text=self._t("takedown.no_more")))
        player = self.svc.identities.get_player(action.player_id)
        if not self.may_continue(player) or state.form not in self.forms_for(player):
            # The plan that began this saga has gone. The saga waits where it stands: it is
            # on the shelf, and the next arc opens when a plan does.
            if self.shop.offering(player, action.platform):
                return self.shop.offer(action, where="continue", lead=self._t("saga.waits"))
            return TurnOutcome(Reply(kind="notice", text=self._t("saga.waits")))
        if goal and (classify(goal, "world_prompt") is not None or self.check_world_prompt(goal)):
            return TurnOutcome(Reply(kind="notice", text=self._t("build.refused")))
        if not self._confirmed(action):
            # As above. What they said they were after is kept for the tap.
            store.meta_set(PENDING_GOAL, goal or None)
            return self._confirm_card(BEGIN_ARC, lead=self._t("lobby.goes_on", title=state.title))
        spine = Spine.from_json(campaign.spine) if campaign.spine else None
        ending = next((e for e in (spine.endings if spine else []) if e.id == state.ending_id),
                      None)  # fmt: skip
        saga, news = next_arc(state, ending, goal, people=spine.people if spine else ())
        return self._build(
            store, turn, action, self.stories.arc_prompt(state, saga, goal[:200]),
            form=state.form, hero=self.stories.carried_hero(state), continues=campaign.id,
            saga=saga, frame=saga_frame(saga, goal, tuple(news)),
        )  # fmt: skip

    def _cast_card(self, store: TableStore) -> TurnOutcome:
        open_story = self._open_story(store)
        if open_story is None:
            return self._lobby()
        _, state = open_story
        world = self.worlds.get(state.world_id)
        if world is None or state.turn > 0:
            name = state.seats[0].name if state.seats else ""
            return TurnOutcome(Reply(kind="notice", text=self._t("cast.too_late", name=name)))
        lines = [self._t("cast.title")]
        choices = []
        for index, hero in enumerate(world.cast):
            stat, what = best_at(self.svc.strings, hero.stats)
            lines.append(
                self._t(
                    "cast.line",
                    n=index + 1,
                    name=hero.name,
                    concept=hero.concept,
                    stat=stat,
                    what=what,
                )  # fmt: skip
            )
            choices.append(Choice(key=f"cast:{index}", label=hero.name, emoji="🎭"))
        own = self.heroes.own(state.seats[0].player_id if state.seats else None)
        if own is not None:
            lines.append(self._own_line(own))
            choices.append(Choice(key=f"cast:{OWN}", label=self._own_label(own), emoji="🎭"))
        return TurnOutcome(Reply(kind="card", text="\n".join(lines), choices=tuple(choices)))

    def _own_line(self, own: Character) -> str:
        """A player's own hero, beside a story's people. Someone who preys on people is
        offered as what they are: a story begun as them is begun at R, and says so."""
        stat, what = best_at(self.svc.strings, own.stats)
        key = "hero.own_r" if own.preys else "hero.own"
        return self._t(key, name=own.name, concept=own.concept, stat=stat, what=what)

    def _own_label(self, own: Character) -> str:
        return self._t("hero.r_label", name=own.name) if own.preys else own.name

    def _recast(self, store: TableStore, action: Action, index: int) -> TurnOutcome:
        open_story = self._open_story(store)
        if open_story is None:
            return self._lobby()
        campaign, state = open_story
        world = self.worlds.get(state.world_id)
        own = self.heroes.own(action.player_id) if index == OWN else None
        if world is None or state.turn > 0 or (own is None and not 0 <= index < len(world.cast)):
            name = state.seats[0].name if state.seats else ""
            return TurnOutcome(Reply(kind="notice", text=self._t("cast.too_late", name=name)))
        template = own or world.cast[index]
        state.seats = [
            Character(
                seat="a", name=template.name, concept=template.concept,
                player_id=action.player_id, stats=dict(template.stats), hp=template.hp_max,
                hp_max=template.hp_max, inventory=list(template.inventory), look=template.look,
                preys=template.preys,
            )
        ]  # fmt: skip
        if template.preys:
            state.settings.rating = PREYS_AT  # the button that chose them said so
        self.stories.carry_keepsake(store, campaign.id, action.player_id, state)
        reply = self._opening_reply(state, world, action)
        return TurnOutcome(
            reply, campaign_id=campaign.id, state=dump_state(state),
            # Changed to a hero of their own who has no face yet: asked for now.
            outbox=self.heroes.face_for(action, state),
        )  # fmt: skip

    # -- commands and menus ---------------------------------------------------------------------

    def _command(self, store: TableStore, turn: TurnRow, action: Action) -> TurnOutcome:
        name = str(action.data.get("name", "")).lower()
        asked = (
            self.counter.command(store, action, name)
            or self.shop.command(action, name)
            or self.commons.command(action, name)
            or self.shelf.command(store, action, name)
            or self.heroes.command(store, action, name)
        )
        if asked is not None:
            return asked
        if name == DAILY:
            return self.daily.open(store, turn, action)
        if name == "new":
            if self._open_story(store) is not None:
                self.shelf.put_aside(store)  # back on the shelf; nothing is deleted
            return self._lobby()
        if name in BUILD_COMMANDS:
            idea = action.text.strip()
            if idea:
                return self._build(store, turn, action, idea)
            return self._ask_for_idea(store)
        if name in COMMAND_VERBS:
            return self._verb(store, action, CODE_VERBS.get(name, name))
        return TurnOutcome(Reply(kind="notice", text=self._t("system.unknown_command")))

    def _verb(self, store: TableStore, action: Action, verb: str) -> TurnOutcome:
        strings = self.svc.strings
        if verb == "help":
            return TurnOutcome(help_reply(strings))
        open_story = self._open_story(store)
        if open_story is None:
            return TurnOutcome(Reply(kind="notice", text=self._t("system.no_story")))
        campaign, state = open_story
        character = state.seat_of(action.player_id)
        if character is None:
            return TurnOutcome(Reply(kind="notice", text=self._t("system.no_seat")))
        if verb == "look":
            return TurnOutcome(
                self.stepping(look_reply(state, strings), action, state, campaign.id)
            )
        if verb == "sheet":
            return TurnOutcome(sheet_reply(character, strings))
        if verb == "inventory":
            return TurnOutcome(inventory_reply(character, strings))
        if verb == "quests":
            return TurnOutcome(quests_reply(state, strings))
        if verb == "recap":
            return TurnOutcome(recap_reply(state, strings))
        if verb == "rolls":
            return TurnOutcome(rolls_reply(store.roll_log(campaign.id, limit=12), strings))
        if verb == "xyzzy":
            reply = xyzzy_reply(state, strings)
            return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
        return TurnOutcome(help_reply(strings))

    def _menu(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        key: str,
    ) -> TurnOutcome:
        asked = (
            self.counter.menu(store, action, key)
            or self.shop.menu(turn, action, key)
            or self.commons.menu(action, key)
            or self.shelf.menu(store, turn, action, key)
            or self.heroes.menu(store, action, key)
            or (self.walks.menu(action, key) if self.walks is not None else None)
        )
        if asked is not None:
            return asked
        if key == ACT_KEY and self.walks is not None:
            # "Step inside", under a story's last decision. The scene's writer is handed
            # how those the story has met look, and nothing else of the plan behind it.
            open_story = self._open_story(store)
            if open_story is None:
                return self._where_things_stand(store)
            campaign, state = open_story
            spine = Spine.from_json(campaign.spine) if campaign.spine else None
            staged: TurnOutcome = self.walks.stage(
                action, campaign, state, looks_of_met(state.people, spine)
            )
            return staged
        if key.startswith("start:") or key in ("build", "surprise", DAILY, *BEGINS):
            # These buttons sit under the line that says who may play: tapping one is the
            # player's confirmation that they are 18 or over and accept the terms.
            self._confirm(action)
        if key == BEGIN_HERO:
            return self.heroes.begin(store, action)
        if key == BEGIN_SEQUEL:
            return self._continue(store, turn, action)
        if key == BEGIN_ARC:
            return self._next_arc(store, turn, action, goal=store.meta_get(PENDING_GOAL) or "")
        carries_an_idea = key in CARRIES_AN_IDEA or key.startswith("len:")
        if carries_an_idea and store.campaign(campaign_id_for(turn)) is not None:
            # This tap already built its world before a restart: the idea it carried is
            # spent, and the turn still shows its first scene and queues its plan.
            return self._build(store, turn, action, "")
        if key == DAILY:
            return self.daily.open(store, turn, action)
        if key.startswith("start:"):
            world_id, who = start_of(key)
            return self._start(store, turn, action, world_id=world_id, who=who)
        if key == "new":
            return self._lobby()
        if key == "build":
            return self._ask_for_idea(store)
        if key == "surprise":
            return self._surprise(store, turn, action)
        if key == BEGIN:
            idea = store.meta_get(PENDING_PROMPT)
            if not idea:
                return self._lobby()
            return self._build(store, turn, action, idea)
        if key == "continue":
            return self._continue(store, turn, action)
        if key == "arc":
            return self._next_arc(store, turn, action)
        if key.startswith("len:") and key.split(":", 1)[1] in LENGTHS:
            idea = store.meta_get(PENDING_PROMPT)
            if not idea:
                return self._where_things_stand(store)
            self._confirm(action)
            form = key.split(":", 1)[1]
            player = self.svc.identities.get_player(action.player_id)
            # A length they are not offered is a button kept from before their plan ran out
            # or the long kinds were held back, or one made up: they are asked again.
            offered = form in self.lengths_for(player)
            return self._build(store, turn, action, idea, form=form if offered else None)
        if key in ("as:own", "as:world"):
            idea = store.meta_get(PENDING_PROMPT)
            if not idea:
                return self._where_things_stand(store)
            self._confirm(action)
            self.heroes.answer(store, idea, key.split(":", 1)[1])
            return self._build(store, turn, action, idea)
        if key == "cast":
            return self._cast_card(store)
        if key.startswith("cast:") and key.split(":", 1)[1].isdigit():
            return self._recast(store, action, int(key.split(":", 1)[1]))
        if key.startswith("retry:") and key.split(":", 1)[1].isdigit():
            return self._retry(store, turn, action, deliverer, delivery, int(key.split(":", 1)[1]))
        return self._where_things_stand(store)

    def _typed(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
    ) -> TurnOutcome:
        if action.data.get("unsupported"):
            return TurnOutcome(Reply(kind="notice", text=self._t("system.unsupported")))
        text = action.text.strip()
        note = self.counter.typed(store, action, text)
        if note is not None:
            return note  # words for the maker, not a move in the story
        open_story = self._open_story(store)
        if open_story is None:
            if store.meta_get("awaiting") == "world_prompt" and is_ooc(text) is None:
                return self._build(store, turn, action, text)
            if store.meta_get("awaiting") == AWAITING_HERO and is_ooc(text) is None:
                return self.heroes.typed(store, action, text)
            if store.meta_get("awaiting") == NEXT_ARC and is_ooc(text) is None:
                # What the hero is after in the next season, in the player's own words.
                return self._next_arc(store, turn, action, goal=text)
            return self._lobby()
        campaign, state = open_story
        ooc = is_ooc(text)
        if ooc is not None:
            return self._to_the_game(action, campaign, state, ooc)
        word = text.lower().strip(" .!")
        if word in CODE_VERBS:
            return self._verb(store, action, CODE_VERBS[word])
        if word.isdigit() and state.pending_choice(word) is not None:
            return self._story_turn(store, turn, action, deliverer, delivery, choice_key=word)
        if word.isdigit() and len(word) <= 2:
            # A number that is not on the menu is a slip of the thumb, not an action.
            lead = self._t("scene.no_such_choice", n=word)
            return TurnOutcome(look_reply(state, self.svc.strings, lead))
        return self._story_turn(store, turn, action, deliverer, delivery, text=text)

    def _retry(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        seq: int,
    ) -> TurnOutcome:
        """Run a turn that failed to narrate again, with the dice it already rolled."""
        old = store.turn_by_seq(seq)
        open_story = self._open_story(store)
        if old is None or open_story is None or not old.work.get("resolution"):
            return self._where_things_stand(store)
        _, state = open_story
        if int(old.work.get("pending_seq", -1)) != state.pending_seq:
            return self._where_things_stand(store)  # the story has moved on since
        return self._story_turn(store, turn, action, deliverer, delivery, reuse=old.work)

    # -- a story turn ----------------------------------------------------------------------

    def _story_turn(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        *,
        choice_key: str | None = None,
        text: str | None = None,
        reuse: dict[str, Any] | None = None,
    ) -> TurnOutcome:
        open_story = self._open_story(store)
        if open_story is None:
            return self._lobby()
        campaign, state = open_story
        spine = Spine.from_json(campaign.spine) if campaign.spine else None
        character = state.seat_of(action.player_id)
        if character is None or character.dead:
            return TurnOutcome(Reply(kind="notice", text=self._t("system.no_seat")))
        strings = self.svc.strings
        capped = self._refusal(action, "turn")
        if capped is not None:
            return capped  # a backstop, far above any plan's allowances
        deadline = Deadline(self.svc.clock, self.svc.config.turn_budget_seconds)
        meta = {"player_id": action.player_id, "table_id": action.table_id, "turn_id": turn.id}

        if state.notes.get("planning") and state.notes.get("held", 0) >= HOLD_TURNS:
            # The full plan never arrived. Carry on with a plain one: the story must end.
            plain = self.stories.use_plain_plan(store, campaign.id, state)
            if plain is not None:
                spine = plain
                self._event("turn.fallback", action, role="planner", why="held too long")

        if reuse is None and not turn.work.get("resolution"):
            reuse = self._held_roll(store, state)
        work = reuse if reuse is not None else turn.work
        if work.get("resolution"):
            # The dice for this turn were already rolled and recorded. They stand.
            res = from_json(Resolution, work["resolution"])
            if reuse is not None and not turn.work.get("resolution"):
                # Carry them onto this turn too, so a second "try again" finds them.
                store.save_work(turn.id, dict(reuse))
        else:
            if choice_key is not None:
                choice = state.pending_choice(choice_key)
                if choice is None:
                    return TurnOutcome(look_reply(state, strings))
                check = Check(
                    seat=character.seat, intent=choice.label, stat=choice.stat,
                    difficulty=choice.difficulty, risk=choice.risk, objective=choice.objective,
                    sets_flag=choice.sets_flag, attack=choice.attack, source="choice",
                    committed_seq=state.pending_seq,
                )  # fmt: skip
            else:
                try:
                    ruled = self._referee(state, spine, character, text or "", turn, deadline, meta)
                except NarrationRefused:
                    store.meta_set(HELD_ROLL, None)
                    return self._refused(campaign, action)
                if ruled is None:
                    state.tally.fourth_wall += 1
                    reply = fourth_wall_reply(state, strings, state.tally.fourth_wall - 1)
                    return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
                if isinstance(ruled, AboutTheGame):
                    # Asked in plain words, with no "ooc:" before them: answered the same.
                    return self._to_the_game(action, campaign, state, text or "")
                check = ruled
            res = resolve(state, character, check, self.dice)
            record = roll_record(res, character.name, turn.seq, story_turn=state.turn + 1)
            store.save_work(
                turn.id,
                {"resolution": to_json(res), "pending_seq": state.pending_seq},
                rolls=[record] if record else None,
                campaign_id=campaign.id,
            )
        self.checkpoint("rolled")

        line = dice_line(res, state.settings.dice_shown)
        revealed = self.reveal(deliverer, action, delivery, line, roll_numbers(res))
        clock_before = state.clock.left if state.clock else None
        apply(state, character, res)
        first_story = self._first_story(action)
        direction = advance(
            state, spine, res, seasoned=not first_story,
            more_coming=bool(state.notes.get("planning")), clock_before=clock_before,
        )  # fmt: skip
        clock_moved = state.clock is not None and state.clock.left != clock_before
        player = self.svc.identities.get_player(action.player_id)
        tier = self.tier_for(player, "narrator", direction.mode)  # "scene" or "ending"
        try:
            draft = self._narrate(
                state, spine, character, res, direction, deadline, meta, action, tier
            )
        except NarrationRefused:
            store.meta_set(HELD_ROLL, None)  # a refused move is over; it is not replayed
            return self._refused(campaign, action)
        finally:
            revealed()

        # The place, if the story has just come to it; and found on its map from now on,
        # if it is one of the plan's.
        came_to = come_to(state, spine, draft.location)
        state.scene.summary = draft.situation or state.scene.summary
        state.scene.whereabouts = draft.whereabouts or state.scene.whereabouts
        state.scene.last_narration = draft.narration
        note_saying(state, draft.narration)
        if draft.threat is not None:
            state.scene.threat = draft.threat
        if draft.item_gained:
            character.inventory.append(draft.item_gained)
            self.commons.kept(store, campaign.id, character.seat, draft.item_gained)
        if draft.item_used and draft.item_used in character.inventory:
            character.inventory.remove(draft.item_used)
        update_recap(state, draft.journal)
        remember_people(state, draft, spine)
        # A counted thing the scene showed the hero's own action to have done, where no
        # step was counted for it beforehand: the line under the scene follows the scene.
        shown = draft.earned if count_shown(state, res, direction, draft.earned) else None
        if direction.pushed:
            hand_over_lead(draft.choices)  # the world pushed: its lead simply works
        store.meta_set(HELD_ROLL, None)
        ended = direction.mode == "ending"
        state.pending = [] if ended else draft.choices
        state.pending_seq = turn.seq
        outbox: list[dict[str, Any]] = self._use(action, "turn", tier)
        if state.turn == TURN_3:
            # The point by which a player should be able to say what they are after.
            outbox.append({"kind": "event", "name": "story.turn3_reached", "props": {}})
        extra: dict[str, Any] = {"picture": draft.picture}
        if came_to:
            extra["place"] = came_to  # said over the scene: the story has moved
        if draft.people:
            # Who this scene introduced, for a screen that shows "You have met".
            extra["met"] = [{"name": name, "who": who} for name, who in draft.people]
        if line:
            extra["roll"] = roll_numbers(res)  # the same roll, for a screen that draws it
        if ended:
            state.ended = True
            state.ending_id = direction.ending.id if direction.ending else None
            extra["title"] = direction.ending.title if direction.ending else self._t("ending.title")
            extra.update(self.end_marks(direction.ending))
            if state.saga is not None:
                key = "saga.ends" if is_last(state.saga) else "saga.arc_ends"
                extra["title"] = self._t(key, place=place(state.saga), title=extra["title"])
                # An arc that closes is not the end of its story: the mark under it says
                # which arc ended, and how, and "THE END" is left for the last.
                extra["mark"] = extra["title"]
                extra.pop("yours", None)
            extra["stats"] = self._ending_stats(state, store.roll_log(campaign.id))
            outbox.append(
                {
                    "kind": "story_ended",
                    "props": {
                        "world": state.world_id,
                        "ending": state.ending_id,
                        "turns": state.turn,
                        "form": state.form,
                    },
                    "stamp": self.commons.stamp_for(
                        store, campaign.id, state, spine, direction.ending
                    ),
                }
            )
        elif direction.chapter_closed:
            outbox.append(
                {
                    "kind": "event",
                    "name": "story.chapter_closed",
                    "props": {"chapter": state.chapter},
                }
            )
        if "truncated" in draft.repairs:
            self._event("turn.truncated", action)
        beat = "ending" if ended else ("chapter" if direction.chapter_closed else "scene")
        art = self.media(
            action, state, campaign.id, state.pending_seq, beat, draft.picture,
            draft.narration, looks=looks_of_met(state.people, spine),
        )  # fmt: skip
        outbox.extend(art)
        if owed_a_picture(art):
            # A picture of this scene is being made: said with the scene, so that a screen
            # can keep its place over the words until it comes.
            extra["pictured"] = True
        outbox.extend(
            self.faces(action, state, campaign.id, spine, [name for name, _ in draft.people])
        )
        outbox.extend(self.maps(action, state, campaign.id, spine))
        hint = "" if ended else self._hint(state, spine, res, bool(line), first_story)
        warned = self.heads_up(player, tier)
        if warned is not None:
            # A plan's turns are running out: said once, under the scene that does it.
            hint = self._t(warned[0], **warned[1])
        reply = scene_reply(
            state, strings, draft.narration, dice=line, hint=hint,
            kind="ending" if ended else "scene", extra=extra,
        )  # fmt: skip
        if direction.mode == "finale":
            reply = self.stepping(reply, action, state, campaign.id)
        if ended:
            onward = (
                (Choice(key="continue", label=self._t("ending.continue"), emoji="➡️"),)
                if self.shop.can_continue(player, action.platform) and state.form != "daily"
                else ()  # a button that leads nowhere is not shown
            )
            if goes_on(state):
                saga = state.saga
                assert saga is not None
                following = replace(saga, arc=saga.arc + 1)
                onward = (Choice(key="arc", label=self._t("saga.next", place=place(following)),
                                 emoji="➡️"),)  # fmt: skip
                if saga.kind == INFINITE:
                    # The player may say what they are after next, or let the world decide.
                    store.meta_set("awaiting", NEXT_ARC)
                    reply = _with(reply, hint=self._t("saga.say_goal"))
            if not reply.hint and state.form != "daily":
                # The host's word on it, and how many of this story's endings are found:
                # in words for a chat, and as numbers for a screen that draws them.
                reply = _with(reply, hint=self.ending_aside(action.player_id, state, spine))
                counted = self.endings_found(action.player_id, state, spine)
                if counted is not None:
                    found, total = counted
                    reply = _with(reply, extra={**reply.extra, "endings": {
                        "found": found, "of": total,
                        "words": self._t("ending.count", found=found, total=total),
                    }})  # fmt: skip
            keep: tuple[Choice, ...] = ()
            if (
                self.illustrator is not None
                and state.form != "daily"
                and self.illustrator.within_reach(action.player_id, action.platform, state)
            ):
                # The story they have just finished, to keep: offered here, where it is
                # wanted most, as well as on its card in the saves.
                keep = (Choice(key=f"sv:i:{campaign.id}", label=self._t("chronicle.button"),
                               emoji="🖼"),)  # fmt: skip
            if self.walks is not None and self.walks.within_reach(
                action.player_id, action.platform, state, self.table_of(action), campaign.id
            ):
                # And its last place, to step into: offered where the story has just ended.
                keep = (*keep, Choice(key=f"sv:w:{campaign.id}", label=self._t("walk.button"),
                                      emoji=WALK_EMOJI))  # fmt: skip
            reply = _with(
                reply,
                choices=(
                    *onward,
                    Choice(key="new", label=self._t("ending.again"), emoji="📖"),
                    *self.replay_choice(action.player_id, state, spine),
                    *keep,
                    *self.counter.rating_choices(),
                ),
            )
        if direction.chapter_closed or clock_moved or res.progressed or shown:
            reply = _with(reply, pin=quest_text(state))
        journal = {
            "turn": state.turn,
            "seq": turn.seq,
            "who": character.name,
            "intent": res.check.intent,
            "outcome": res.outcome,
            "summary": draft.journal,
            "repairs": draft.repairs,
            "steer": steered(direction),
            **({"shown": shown} if shown else {}),
        }
        return TurnOutcome(
            reply,
            campaign_id=campaign.id,
            state=dump_state(state),
            journal=journal,
            outbox=outbox,
            status="ended" if ended else None,
        )

    def reveal(
        self, deliverer: Deliverer, action: Action, delivery: dict[str, Any], line: str,
        roll: Mapping[str, Any] | None = None,
    ) -> Callable[[], None]:  # fmt: skip
        """Show the dice while the scene is being written, without holding the writing up.
        ``roll`` is the same roll as numbers, for a platform that draws it.

        Returns a function to call before anything else is shown for this turn: it waits
        until the reveal is out of the way, so that it can never land on top of the scene.
        """
        if not line:
            return lambda: None

        def show() -> None:
            try:
                deliverer.progress(action, delivery, line, roll)
            except Exception:  # a flourish: the scene carries the dice line either way
                pass

        thread = threading.Thread(target=show, name="reveal", daemon=True)
        thread.start()
        return thread.join

    def _held_work(self, store: TableStore, old: TurnRow) -> dict[str, Any] | None:
        """The dice an earlier turn cast, if they are still waiting for their scene."""
        open_story = self._open_story(store)
        if open_story is None:
            return None
        _, state = open_story
        work = old.work
        if work.get("resolutions"):  # a round at a table
            rnd = state.round
            same = (
                rnd is not None
                and int(work.get("round", -1)) == rnd.number
                and int(work.get("take", 0)) == rnd.take
            )
            return dict(work) if same else None
        if work.get("resolution") and int(work.get("pending_seq", -1)) == state.pending_seq:
            return dict(work)
        return None

    def _held_roll(self, store: TableStore, state: CampaignState) -> dict[str, Any] | None:
        """Dice cast against the scene on show whose scene was never written.

        A turn that rolled and then could not be narrated must not be escaped by tapping
        something else: its dice are used for whatever the player does next.
        """
        held = store.meta_get(HELD_ROLL)
        if held is None or not held.isdigit():
            return None
        old = store.turn_by_seq(int(held))
        stands = (
            old is not None
            and bool(old.work.get("resolution"))
            and int(old.work.get("pending_seq", -1)) == state.pending_seq
        )
        if not stands:
            store.meta_set(HELD_ROLL, None)  # nothing was rolled, or the story has moved on
            return None
        assert old is not None
        return dict(old.work)

    def _hint(
        self,
        state: CampaignState,
        spine: Spine | None,
        res: Resolution,
        dice_shown: bool,
        first_story: bool,
    ) -> str:
        """Teach by playing, in a player's first story only: one line, one idea at a time.

        Scene 1 says a tap acts. The next scene invites a typed action and suggests one.
        The first scene after that with a visible roll says the die was real. And the
        first time something typed is done with no roll at all, that is said to be meant:
        a tester who typed three moves and saw no dice asked whether the game had
        forgotten them.
        """
        if not first_story:
            return ""
        stage = state.notes.get("hints", 0)
        strings = self.svc.strings
        typed = res.check.source == "referee" and res.check.kind == "action"
        unrolled = typed and res.roll is None and not res.check.impossible
        if unrolled and not state.notes.get("no_roll"):
            state.notes["no_roll"] = 1
            if stage == 1:
                state.notes["hints"] = 2  # they have typed: nobody need suggest it now
            return strings.t("hint.no_roll")
        if stage == 1:
            state.notes["hints"] = 2
            objective = next(iter(state.open_objectives()), None)
            plan = spine.objective(objective.id) if spine and objective else None
            way = plan.way_on(objective.done, state.tried) if plan and objective else ""
            suggestion = (way or "look around").strip().lower()
            return strings.t("hint.type", suggestion=suggestion)
        if stage == 2 and res.roll is not None and dice_shown:
            state.notes["hints"] = 3
            return strings.t("hint.dice")
        return ""

    def _to_the_game(
        self, action: Action, campaign: CampaignRow, state: CampaignState, said: str
    ) -> TurnOutcome:
        """A line to the game itself, in a story of one's own: a setting changed, or a
        question about how it is played answered. It is no move, and spends no turn."""
        hero = state.seats[0] if state.seats else None
        reply, changed = ooc_reply(
            state, said, self.svc.strings, hero=hero.name if hero else "",
            # A story played by someone who preys on people is played at R and no lower.
            kept_at=PREYS_AT if hero is not None and hero.preys else "",
        )  # fmt: skip
        if changed:
            self.stories.remember_tastes(action.player_id, state)
            return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
        return TurnOutcome(reply)

    def _referee(
        self,
        state: CampaignState,
        spine: Spine | None,
        character: Character,
        text: str,
        turn: TurnRow,
        deadline: Deadline,
        meta: dict[str, Any],
    ) -> Check | AboutTheGame | None:
        """Commit the check for a typed action. Returns None for "nothing to do with the
        game", and ``ABOUT_THE_GAME`` for a question about the game itself."""
        player = self.svc.identities.get_player(str(meta.get("player_id") or ""))
        tier = self.tier_for(player, "referee", "scene")
        request = referee_request(
            state, spine, character, text,
            budget=self.line_for(player), timeout_s=deadline.allow(REFEREE_SECONDS),
            meta={**meta, "finishing": True},  # a story already begun is carried on
        )  # fmt: skip
        last: Exception | None = None
        for skip in (0, 1):
            try:
                result = self.models.call(
                    "referee", request, tier=tier, deadline=deadline, skip=skip
                )
            except LLMError as exc:
                raise NarrationFailed(f"referee: {exc}") from exc
            if result.refused:
                raise NarrationRefused()
            try:
                ruled = check_from_ruling(result.data, state, character, turn.seq)
            except RefereeInvalid as bad:
                last = bad
                self.svc.events.log("turn.invalid_output", role="referee", why=str(bad)[:200])
                continue
            if skip == 0 and isinstance(ruled, Check) and (ruled.sets_flag or ruled.refuses):
                return self._read_twice(ruled, request, tier, deadline, state, character, turn)
            return ruled
        raise NarrationFailed(f"referee: {last}")

    def _read_twice(
        self,
        ruled: Check,
        request: LLMRequest,
        tier: str,
        deadline: Deadline,
        state: CampaignState,
        character: Character,
        turn: TurnRow,
    ) -> Check:
        """A typed move that takes or turns down a choice the story tracks decides its
        ending, and one referee can read it backwards. A player handed a thing over whole,
        the referee marked it as breaking it, and the story closed on the wrong ending (a
        real story, 24 December 2026; put to the same referee eighteen more times, the
        line was never read backwards again). So the next model in the referee's chain reads it
        too. Where it reads the same side, or there is nobody else to ask, the reading
        stands. Where it reads the other side, nothing is decided for the player: the move
        is played for what it does, and the decision is still theirs to make. Where it
        sees no answer at all (it did, one time in five, on that same line), the first
        referee is asked once more, and its first reading stands only if it gives it
        again."""
        read = (ruled.sets_flag, ruled.refuses)

        def reading(skip: int, take: int) -> tuple[str | None, str | None] | None:
            """How another reading sides, or None where there is no usable one."""
            try:
                again = self.models.call(
                    "referee", request, tier=tier, deadline=deadline, skip=skip, take=take
                )
                other = check_from_ruling(again.data, state, character, turn.seq)
            except (LLMError, RefereeInvalid):
                return None
            return (other.sets_flag, other.refuses) if isinstance(other, Check) else (None, None)

        second = reading(1, 1)
        if second is None or second == read:
            return ruled
        if second == (None, None) and reading(0, 2) in (None, read):
            return ruled
        self.svc.events.log("turn.decision_unclear", player_id=turn.player_id, role="referee")
        return replace(ruled, sets_flag=None, refuses=None)

    def _narrate(
        self,
        state: CampaignState,
        spine: Spine | None,
        character: Character,
        res: Resolution,
        direction: Direction,
        deadline: Deadline,
        meta: dict[str, Any],
        action: Action,
        tier: str = "default",
    ) -> SceneDraft:
        player = self.svc.identities.get_player(action.player_id)
        turns_chapter = direction.chapter_closed and direction.mode == "scene"
        put = direction.decisions if direction.mode in STAGED else None
        # The move in the player's own words, where they typed one and it was refereed as
        # a move in the story (a number typed for a choice is that choice).
        said = action.text if res.check.source == "referee" else ""
        request = narrator_request(
            state, spine, character, res, direction.directives, mode=direction.mode,
            turn=turns_chapter, decisions=put, said=said, again=direction.again,
            overtaken=direction.overtaken,
            budget=self.line_for(player),
            timeout_s=deadline.allow(NARRATOR_SECONDS, reserve=0.5),
            meta={**meta, "finishing": True},
        )  # fmt: skip
        last = "no answer"
        for skip in (0, 1):
            try:
                result = self.models.call(
                    "narrator", request, tier=tier, deadline=deadline, skip=skip
                )
            except LLMError as exc:
                raise NarrationFailed(f"narrator: {exc}") from exc
            if result.refused:
                raise NarrationRefused()
            try:
                return validate_scene(
                    result.data, state=state, spine=spine, character=character, res=res,
                    mode=direction.mode, revealed=direction.directives, lenient=skip > 0,
                    turn=turns_chapter, decisions=put, again=direction.again,
                )  # fmt: skip
            except SceneInvalid as bad:
                last = bad.reason
                self._event("turn.invalid_output", action, role="narrator", why=bad.reason,
                            detail=bad.detail[:120], model=result.model)  # fmt: skip
        raise NarrationFailed(f"narrator: {last}")

    def _refused(self, campaign: CampaignRow, action: Action) -> TurnOutcome:
        """A refusal ends the turn. The story stays exactly where it was."""
        state = load_state(campaign.state)
        state.tally.refusals += 1
        self._event("turn.refused", action)
        strings = self.svc.strings
        reply = scene_reply(state, strings, strings.t("system.refused"))
        reply = _with(reply, kind="notice")
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))

    def _try_again(self, turn: TurnRow) -> TurnOutcome:
        button = Choice(
            key=f"retry:{turn.seq}", label=self._t("system.try_again_button"), emoji="🔁"
        )
        return TurnOutcome(
            Reply(kind="notice", text=self._t("system.try_again"), choices=(button,))
        )

    def endings_found(
        self, player_id: str, state: CampaignState, spine: Spine | None
    ) -> tuple[int, int] | None:
        """How many of a story's endings this player has found, this one counted, and how
        many it has. None for a story that is not on the shelf, or has one ending: there
        is nothing to count toward.

        Only the endings this story's own plan has are counted. A plan is written again
        now and then, and an ending found under an earlier one stays in the passport: it
        was found. It is not one of the endings there are to find in the story as it is
        told today, so it is not counted toward them."""
        total = len(spine.endings) if spine is not None else 0
        starter = self.worlds.get(state.world_id) is not None
        if spine is None or not starter or total < 2 or not state.ending_id:
            return None
        has = {ending.id for ending in spine.endings}
        before = self.svc.passport.found(player_id, state.world_id)
        return min(total, len((before & has) | {state.ending_id})), total

    def end_marks(self, ending: Ending | None) -> dict[str, str]:
        """What a chat is shown under a story's last scene, so that nobody has to work out
        from the telling that it was the last: the end said outright, and which ending
        this was. A screen that draws an ending says both in its own way."""
        marks = {"mark": self._t("ending.title")}
        if ending is not None and ending.title:
            marks["yours"] = self._t("ending.yours", title=ending.title)
        return marks

    def replay_choice(
        self, player_id: str, state: CampaignState, spine: Spine | None
    ) -> tuple[Choice, ...]:
        """The same story from its start, offered where it has just ended: that is how
        another of its endings is found. Only for a story from the shelf with more than
        one: a story of a player's own, and the Daily, are on no shelf to be taken from."""
        if self.endings_found(player_id, state, spine) is None:
            return ()
        return (Choice(key=start_key(state.world_id), label=self._t("ending.replay"), emoji="🔁"),)

    def ending_aside(self, player_id: str, state: CampaignState, spine: Spine | None) -> str:
        """The line under an ending. For a story from the shelf it says how many of its
        endings this player has now found: the others are what there is to come back for."""
        counted = self.endings_found(player_id, state, spine)
        if counted is None:
            return self._t("ending.aside")
        found, total = counted
        if found >= total:
            return self._t("ending.found_all", total=_count(total))
        if found == 1:
            return self._t("ending.found_first", total=_count(total))
        return self._t("ending.found_more", found=_count(found), total=_count(total))

    def _ending_stats(self, state: CampaignState, rolls: Sequence[Mapping[str, Any]]) -> str:
        """A story's numbers, under its ending: how long it ran and how the dice went.

        Counted from the roll log, which holds every roll of the story however old the
        version that began it. It used to give the best and worst totals ("best roll 21"),
        which told a player nothing about how they had fared.
        """
        if not rolls:
            return self._t("ending.stats_no_rolls", turns=state.turn)
        won = sum(1 for roll in rolls if roll.get("outcome") in SUCCESSES)
        return self._t("ending.stats", turns=state.turn, won=won, rolls=len(rolls))

    # -- after the reply is shown ------------------------------------------------------------

    def _apply_outbox(self, turn: TurnRow, action: Action) -> None:
        """Do what a turn left to be done once its reply was shown: events, counts,
        background jobs. One transaction, so a turn's afterthoughts are written together."""
        with self.svc.db.tx():
            self._outbox_items(turn, action)

    def _outbox_items(self, turn: TurnRow, action: Action) -> None:
        for index, item in enumerate(turn.outbox):
            idem = f"{turn.id}:{index}"
            props = dict(item.get("props") or {})
            kind = item.get("kind")
            if kind == "event":
                self.svc.events.log(
                    str(item["name"]), player_id=action.player_id, table_id=action.table_id,
                    idem=idem, **props,
                )  # fmt: skip
            elif kind == "job":
                self.jobs.add(
                    str(item["job"]),
                    table_id=action.table_id,
                    payload=dict(item.get("payload") or {}),
                    # A job with a name of its own is queued once, whichever turns ask
                    # for it: a turn told again, or a second tap while it is being done.
                    job_id=str(item.get("id") or f"{item['job']}:{idem}"),
                    priority=int(item.get("priority", 5)),
                    delay=float(item.get("delay", 0.0)),
                )
            elif kind == "use":
                self.record_use(
                    str(item.get("player") or action.player_id),
                    str(item["what"]),
                    int(item.get("n", 1)),
                    idem,
                )
            elif kind == "system":
                # The game's own next move at this table, queued behind this turn.
                self.system_action(
                    action.table_id, str(item["name"]), key=str(item["key"]),
                    data=dict(item.get("data") or {}),
                )  # fmt: skip
            elif kind == "story_ended":
                fresh = self.svc.events.log(
                    "story.ended", player_id=action.player_id, table_id=action.table_id,
                    idem=idem, **props,
                )  # fmt: skip
                # At a table everyone seated finished the story, not only its host.
                finished = [str(p) for p in item.get("players") or [action.player_id] if p]
                if fresh:
                    with self.svc.db.tx() as conn:
                        conn.executemany(
                            "UPDATE players SET stories_finished = stories_finished + 1 "
                            "WHERE id = ?",
                            [(player_id,) for player_id in finished],
                        )
                self.commons.story_ended(
                    action, turn.id, finished, dict(item.get("stamp") or {}), fresh=fresh
                )

    # -- helpers ---------------------------------------------------------------------------

    def _overtaken(self, store: TableStore, turn: TurnRow, action: Action) -> bool:
        """Whether this turn is coming back after later turns were played at its table.

        Words for the maker are never dropped for being late. The game's own moves have
        their own check (a round can only be closed once).
        """
        if action.kind == "system":
            return False
        if action.kind == "command" and action.data.get("name") in KEPT_WHEN_LATE:
            return False
        return store.overtaken(turn.seq)

    def _tap_is_stale(self, store: TableStore, action: Action) -> bool:
        parsed = parse_callback(str(action.data.get("data", "")))
        if parsed is None:
            return True
        version, seq, key = parsed
        if key.startswith("retry:") and key.split(":", 1)[1].isdigit():
            # "Try again" under a turn that has since been told, or overtaken.
            old = store.turn_by_seq(int(key.split(":", 1)[1]))
            return old is None or self._held_work(store, old) is None
        if not key.isdigit():
            return False  # menu buttons are handled idempotently, not by age
        open_story = self._open_story(store)
        if open_story is None or version != RULES_VERSION:
            return True
        _, state = open_story
        return state.pending_seq != seq or state.pending_choice(key) is None

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _event(self, name: str, action: Action, idem: str | None = None, **props: Any) -> None:
        self.svc.events.log(
            name, player_id=action.player_id, table_id=action.table_id, idem=idem, **props
        )


_with = amend


COUNT_WORDS = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
               "Ten", "Eleven", "Twelve")  # fmt: skip


def _count(n: int) -> str:
    """A small number as a word in the middle of a sentence."""
    return number_word(n)


def shelf_line(strings: Any, count: int, where: str = "lobby", branching: bool = True) -> str:
    """The line before the stories on the shelf: what they are, and that one is chosen.
    With none ready, the way on is a world of the player's own. ``branching`` says each
    story has more than one ending: where one has not, the line does not claim it."""
    if count <= 0:
        return str(strings.t(f"{where}.pick"))
    plain = "" if branching else "_plain"
    if count == 1:
        return str(strings.t(f"{where}.shelf_one{plain}"))
    word = COUNT_WORDS[count] if count < len(COUNT_WORDS) else str(count)
    return str(strings.t(f"{where}.shelf{plain}", count=word))


def world_card(strings: Any, world: World) -> str:
    """A story as the shelf shows it: its title and kind, then who the player is, what
    they must do and what is at stake."""
    if world.genre:
        return str(strings.t("lobby.card", emoji=world.emoji, title=world.title,
                             genre=world.genre, pitch=world.pitch))  # fmt: skip
    return str(strings.t("lobby.card_plain", emoji=world.emoji, title=world.title,
                         pitch=world.pitch))  # fmt: skip
