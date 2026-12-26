"""A table of several players, in one group chat.

A host opens a story and others take seats. Play goes in rounds: every seated player
declares one move, by a button or in their own words, and the round resolves once: one
set of dice, committed before anyone sees them, one call to the narrator, one scene.

The rules that are code, here and nowhere else:

- A move counts for the seat of whoever made it. Nobody acts for another seat.
- A round closes when everyone present has moved, or when the pace window that opened
  with its first move runs out. Whoever did not move holds back, and nothing happens to
  them while they are away.
- Only the host begins the story, changes its pace or rating, shelves it or deletes the
  table. Deleting reaches this table's folder and no other.
- A table plays at PG-13 at most: a group can hold people who never asked for more.
- Anyone at the table can soften the last beat. Nobody is asked why, and nobody is named.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import (
    Action,
    Choice,
    Deliverer,
    Reply,
    amend,
    parse_callback,
    start_of,
)
from paracosm.core.commons import COMMANDS as COMMONS_COMMANDS
from paracosm.core.commons import MEDIA, SAY, SHARE, WALK
from paracosm.core.counter import RATINGS
from paracosm.core.daily import DAILY
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import Job, owed_a_picture
from paracosm.core.nudges import NUDGE
from paracosm.core.outcome import (
    HELD_ROLL,
    NARRATOR_SECONDS,
    PENDING_PROMPT,
    TURN_3,
    NarrationFailed,
    NarrationRefused,
    TurnOutcome,
)
from paracosm.core.shop import COMMANDS as SHOP_COMMANDS
from paracosm.core.stories import HOLD_TURNS, Brief, campaign_id_for
from paracosm.game.mechanics import (
    Check,
    Resolution,
    apply_round,
    choice_chance,
    resolve_round,
    roll_record,
    tried,
)
from paracosm.game.models import (
    DEFAULT_PACE,
    MAX_SEATS,
    PACES,
    SEAT_LETTERS,
    TABLE_MAX_RATING,
    CampaignState,
    Character,
    Declaration,
    Round,
    cap_rating,
    dump_state,
    from_json,
    load_state,
    to_json,
)
from paracosm.game.narrator import (
    Acted,
    SceneDraft,
    SceneInvalid,
    dice_line,
    looks_of_met,
    note_saying,
    party_request,
    remember_people,
    validate_scene,
)
from paracosm.game.pacing import (
    STAGED,
    Direction,
    advance,
    come_to,
    hand_over_lead,
    quest_text,
    update_recap,
)
from paracosm.game.referee import AboutTheGame
from paracosm.game.spine import Spine
from paracosm.game.text import number_word, shorten
from paracosm.game.verbs import (
    CODE_VERBS,
    fourth_wall_reply,
    inventory_reply,
    is_ooc,
    ooc_reply,
    quests_reply,
    recap_reply,
    rolls_reply,
    scene_reply,
    sheet_reply,
    xyzzy_reply,
)
from paracosm.game.worlds import World
from paracosm.llm.base import LLMError
from paracosm.store.identities import Player, TableRef
from paracosm.store.tables import CampaignRow, TableStore, TurnRow

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

ROUND_JOB = "round_close"
DROP_TABLE_JOB = "drop_table"
BUILD_COMMANDS = ("build", "emulate")
# Buttons answered in place: a word on the button, or the message they sit on edited.
QUIET_KEYS = ("t:seat:", "t:pace", "t:say", "t:x", "rate:")
AUTO_RETRIES = 2  # times a round that failed to narrate is tried again unasked
MAX_LABEL = 80
GENTLE = (
    "Someone at this table asked for a gentler telling. From here to the end of the story "
    "keep cruelty, gore and dread off the page: imply it, cut away, move on."
)


def span(seconds: float) -> str:
    """A stretch of time, in the words a person would use."""
    if seconds < 120:
        return f"{max(1, round(seconds))} seconds"
    if seconds < 7200:
        return f"{round(seconds / 60)} minutes"
    hours = round(seconds / 3600)
    return "a day" if hours >= 23 else f"{hours} hours"


class Party:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc
        # How many seats a host's table has. Plans decide this once they exist.
        self.table_size: Callable[[Player | None], int] = lambda host: MAX_SEATS

    # -- small helpers -----------------------------------------------------------------------

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values)))

    def _toast(self, key: str, /, **values: Any) -> TurnOutcome:
        """A word shown on the button that was tapped, and nothing else."""
        return TurnOutcome(Reply(kind="none", text="", extra={"toast": self._t(key, **values)}))

    def _asking(self, store: TableStore, action: Action, outcome: TurnOutcome) -> TurnOutcome:
        """While a table is being asked for its world, whatever is said about that is a
        question its asker can answer. A group's bot is sent only replies to its own
        messages, so the question comes with a reply box, names who it is for (the box
        opens for the people a message names) and says to reply to it."""
        reply = outcome.reply
        if store.meta_get("awaiting") != "world_prompt" or reply.kind == "none" or reply.choices:
            return outcome
        if reply.text == self._t("build.ask"):
            text = self._t("build.ask_table")
        else:
            text = f"{reply.text} {self._t('table.reply_here')}"
        outcome.reply = amend(
            reply,
            text=text,
            extra={
                **reply.extra,
                "force_reply": True,
                "mention": self._name(action.player_id),
                "placeholder": reply.extra.get("placeholder") or self._t("build.placeholder"),
            },
        )
        return outcome

    def _name(self, player_id: str | None) -> str:
        """A player's own name, for the table to read. Never shown to a model."""
        player = self.svc.identities.get_player(player_id) if player_id else None
        return (player.display_name if player else None) or self._t("table.someone")

    @staticmethod
    def _is_host(table: TableRef, action: Action) -> bool:
        return bool(table.host_player_id) and table.host_player_id == action.player_id

    def _world(
        self, store: TableStore, campaign: CampaignRow, state: CampaignState
    ) -> World | None:
        """The world a story was made from: off the shelf, or the one built for this table."""
        world = self.e.worlds.get(state.world_id)
        if world is not None:
            return world
        stored = store.meta_get(f"brief:{campaign.id}")
        return Brief.load(stored).world if stored else None

    def _open_seats(
        self, state: CampaignState, world: World, table: TableRef
    ) -> list[tuple[int, Character]]:
        """The heroes nobody is playing, while the table still has room."""
        host = self.svc.identities.get_player(table.host_player_id or "")
        room = min(MAX_SEATS, self.table_size(host)) - len(state.players())
        if room <= 0:
            return []
        taken = {seat.name for seat in state.seats}
        return [(i, hero) for i, hero in enumerate(world.cast) if hero.name not in taken]

    # -- what is answered in place -------------------------------------------------------------

    def quiet(self, store: TableStore, action: Action) -> bool:
        """Whether this action is answered without a new message. Decided before anything
        is sent, so there is never a placeholder to take back."""
        if action.kind == "system":
            if action.data.get("name") == SHARE:
                return not self.e.commons.can_share(action)
            if action.data.get("name") == SAY:
                return not self.svc.strings.has(str(action.data.get("say") or ""))
            if action.data.get("name") == NUDGE:
                return not self.e.nudges.worth_saying(store, action)
            if action.data.get("name") in (DAILY, MEDIA):
                return False
            if action.data.get("name") == WALK:
                walks = self.e.walks
                return walks is None or not walks.worth_saying(action)
            return not self._due(store, action)
        if action.kind != "tap":
            return False
        table = self.e.table_of(action)
        if table is None or table.kind != "group":
            return False
        parsed = parse_callback(str(action.data.get("data", "")))
        if parsed is None:
            return False
        key = parsed[2]
        if key.isdigit() or key.startswith(QUIET_KEYS):
            return True
        if key == "t:go":
            # Only the host's tap begins the story; anyone else's gets a quiet word.
            return not self._may_begin(store, table, action)
        return False

    def _may_begin(self, store: TableStore, table: TableRef, action: Action) -> bool:
        found = self.e._open_story(store)
        return (
            found is not None
            and bool(found[1].notes.get("gathering"))
            and self._is_host(table, action)
        )

    # -- everything a player can do at a table -------------------------------------------------

    def play(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        table: TableRef,
    ) -> TurnOutcome:
        if action.kind == "start":
            return self._where(store, table)
        if action.kind == "command":
            return self._command(store, turn, action, table)
        if action.kind == "typed":
            return self._typed(store, turn, action, table)
        if action.kind == "tap":
            parsed = parse_callback(str(action.data.get("data", "")))
            if parsed is None:
                return self._where(store, table)
            return self._tap(store, turn, action, deliverer, delivery, table, parsed[1], parsed[2])
        return self._notice("system.unknown_command")

    def system(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
    ) -> TurnOutcome:
        """The game's own move: a round whose time is up, or whose players have all moved."""
        table = self.e.table_of(action)
        found = self.e._open_story(store)
        if table is None or found is None or not self._due(store, action):
            return TurnOutcome(Reply(kind="none", text=""))
        campaign, state = found
        return self._resolve(
            store, turn, action, deliverer, delivery, table, campaign, state,
            reuse=self._held(store, state),
        )  # fmt: skip

    def _where(self, store: TableStore, table: TableRef, lead: str = "") -> TurnOutcome:
        """Where things stand at this table: the shelf, the seats, or the scene."""
        found = self.e._open_story(store)
        if found is None:
            return self.e._lobby(lead, table=True)
        campaign, state = found
        if state.notes.get("gathering"):
            world = self._world(store, campaign, state)
            if world is not None:
                return TurnOutcome(self._gather(state, world, table, lead))
        return TurnOutcome(self._scene_again(store, state, lead=lead))

    def _command(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef
    ) -> TurnOutcome:
        e = self.e
        name = str(action.data.get("name", "")).lower()
        if name in ("terms", "privacy", "report"):
            return e.counter.command(store, action, name) or self._where(store, table)
        if name in ("feedback", "support"):
            # At a table the words go with the command: nobody else's next line is taken
            # for a note to the maker.
            if action.text.strip():
                return e.counter.command(store, action, name) or self._where(store, table)
            return self._notice("table.say_it_inline", command=name)
        if name in ("paysupport", "deletemydata", *SHOP_COMMANDS):
            return self._notice("table.private_only", command=name)
        if name in COMMONS_COMMANDS:
            # Who makes this and what changed can be asked anywhere; what is a player's
            # own (their page, their votes) is answered in their own chat.
            return e.commons.command(action, name) or self._where(store, table)
        if name == "new":
            return self._new(store, action, table)
        if name == "saves":
            return e.shelf.shelf(store, action)
        if name == DAILY:
            return e.daily.open(store, turn, action)
        if name in BUILD_COMMANDS:
            if e._open_story(store) is not None:
                return self._where(store, table, self._t("table.already_open"))
            idea = action.text.strip()
            return self._asking(
                store, action,
                e._build(store, turn, action, idea) if idea else e._ask_for_idea(store),
            )  # fmt: skip
        if name == "join":
            return self._join_card(store, table)
        if name == "leave":
            return self._leave(store, turn, action, table)
        if name == "pace":
            return self._set_pace(store, action, table, action.text.strip().lower())
        if name == "next":
            return self._next(store, turn, action, table)
        if name in ("table", "seats"):
            return self._seats(store, table)
        if name == "deletetable":
            return self._ask_wipe(action, table)
        if name in CODE_VERBS:
            return self._verb(store, action, table, CODE_VERBS[name])
        if name == "hero":
            # A hero of one's own is made in a chat of one's own. A table seats its own.
            return self._notice("own.private")
        return self._notice("system.unknown_command")

    def _tap(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        table: TableRef,
        seq: int,
        key: str,
    ) -> TurnOutcome:
        e = self.e
        if key.isdigit():
            return self._declare_choice(store, turn, action, key)
        if key.startswith("t:seat:"):
            return self._take_seat(store, action, table, key)
        if key == "t:go":
            return self._begin(store, turn, action, table)
        if key == "t:pace":
            return self._cycle_pace(store, action, table)
        if key == "t:say":
            return self._say(store, action, seq)
        if key == "t:x":
            return self._soften(store, action, seq)
        if key.startswith("rate:"):
            return self._rate(store, action, key.split(":", 1)[1])
        if key.startswith("t:wipe:"):
            return self._wipe(action, table, key)
        if key.startswith("report:"):
            return e.counter.menu(store, action, key) or self._where(store, table)
        if key == "new":
            return self._new(store, action, table)
        if key == "saves" or key.startswith("sv:"):
            return e.shelf.menu(store, turn, action, key) or self._where(store, table)
        if key.startswith("retry:") and key.split(":", 1)[1].isdigit():
            return self._retry(
                store, turn, action, deliverer, delivery, table, int(key.split(":", 1)[1])
            )
        opening = key.startswith("start:") or key in ("build", "surprise", "begin")
        if opening:
            mine = store.campaign(campaign_id_for(turn))
            if e._open_story(store) is not None and mine is None:
                return self._where(store, table, self._t("table.already_open"))
            # These buttons sit under the line that says who may play.
            e._confirm(action)
        if key.startswith("start:"):
            # At a table each player takes a seat: who is played is never the button's.
            return self._open_world(store, turn, action, table, start_of(key)[0])
        if key == "build":
            return self._asking(store, action, e._ask_for_idea(store))
        if key == "surprise":
            return e._surprise(store, turn, action)
        if key == "begin":
            idea = store.meta_get(PENDING_PROMPT)
            return e._build(store, turn, action, idea) if idea else self._where(store, table)
        return self._where(store, table)

    def _typed(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef
    ) -> TurnOutcome:
        e, strings = self.e, self.svc.strings
        if action.data.get("unsupported"):
            return self._notice("system.unsupported")
        text = action.text.strip()
        found = e._open_story(store)
        if found is None:
            if store.meta_get("awaiting") == "world_prompt" and is_ooc(text) is None:
                return self._asking(store, action, e._build(store, turn, action, text))
            return self._where(store, table)
        campaign, state = found
        ooc = is_ooc(text)
        if ooc is not None:
            if not self._is_host(table, action):
                return self._notice("table.host_only")
            reply, changed = ooc_reply(state, ooc, strings, max_rating=TABLE_MAX_RATING)
            if changed:
                e.stories.remember_tastes(action.player_id, state)
                return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
            return TurnOutcome(reply)
        word = text.lower().strip(" .!")
        if word in CODE_VERBS:
            return self._verb(store, action, table, CODE_VERBS[word])
        refusal = self._cannot_move(store, state, action)
        if refusal is not None:
            return self._notice(refusal)
        character = state.seat_of(action.player_id)
        assert character is not None
        if word.isdigit() and len(word) <= 2:
            choice = state.pending_choice(word)
            if choice is None:
                return self._notice("scene.no_such_choice", n=word)
            label, check = choice.label, self._check_of_choice(state, character, word)
        else:
            spine = Spine.from_json(campaign.spine) if campaign.spine else None
            deadline = Deadline(self.svc.clock, self.svc.config.turn_budget_seconds)
            # The table plays on its host's plan, so its calls are booked to the host.
            meta = {
                "player_id": table.host_player_id or action.player_id,
                "table_id": action.table_id,
                "turn_id": turn.id,
            }
            try:
                ruled = e._referee(state, spine, character, text, turn, deadline, meta)
            except NarrationRefused:
                state.tally.refusals += 1
                e._event("turn.refused", action)
                return TurnOutcome(
                    Reply(kind="notice", text=self._t("table.move_refused")),
                    campaign_id=campaign.id, state=dump_state(state),
                )  # fmt: skip
            except NarrationFailed as failed:
                e._event("turn.over_budget", action, where="referee", why=str(failed)[:200])
                return self._notice("table.say_again")
            if ruled is None:
                state.tally.fourth_wall += 1
                reply = fourth_wall_reply(None, strings, state.tally.fourth_wall - 1)
                return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
            if isinstance(ruled, AboutTheGame):
                # A question about the game, asked at a table in plain words: it is
                # answered. A table's settings are its host's to change, with "ooc:".
                answer, _ = ooc_reply(state, text, strings, hero=character.name, may_change=False)
                return TurnOutcome(answer)
            check = ruled
            # What the table is told was declared: the move as a button would put it,
            # the same words the roll will open on.
            label = tried(check.intent) or shorten(text, MAX_LABEL)
        outbox = self._declare(turn, campaign, state, character, label, check)
        said = self._t("table.declared", name=character.name, label=label)
        reply = Reply(kind="notice", text=said + "\n" + self._round_line(state))
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state), outbox=outbox)

    def _verb(self, store: TableStore, action: Action, table: TableRef, verb: str) -> TurnOutcome:
        strings = self.svc.strings
        if verb == "help":
            return self._notice("table.help")
        found = self.e._open_story(store)
        if found is None:
            return self._notice("system.no_story")
        campaign, state = found
        if verb == "look":
            return self._where(store, table)
        if verb == "quests":
            return TurnOutcome(quests_reply(state, strings))
        if verb == "recap":
            return TurnOutcome(recap_reply(state, strings))
        if verb == "rolls":
            return TurnOutcome(rolls_reply(store.roll_log(campaign.id, limit=12), strings))
        if verb == "xyzzy":
            reply = xyzzy_reply(state, strings)
            return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))
        character = state.seat_of(action.player_id)
        if character is None:
            return self._notice("table.no_seat")
        if verb == "sheet":
            return TurnOutcome(sheet_reply(character, strings))
        return TurnOutcome(inventory_reply(character, strings))

    # -- opening a table and taking seats ------------------------------------------------------

    def _open_world(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef, world_id: str
    ) -> TurnOutcome:
        """The host picks a story off the shelf. The table gathers before it begins."""
        e = self.e
        world, spine = e.worlds.get(world_id), e.worlds.spine(world_id)
        if world is None or spine is None:
            return e._lobby(self._t("lobby.world_missing"), table=True)
        if store.campaign(campaign_id_for(turn)) is None:
            if e._resting(action):
                return self._notice("access.free_play_paused")
            refused = e._refusal(action, "host")
            if refused is not None:
                return refused
        campaign_id, state = e.stories.create(
            store, turn, action, world, spine, form="table",
            rating=cap_rating(world.rating, TABLE_MAX_RATING),
        )  # fmt: skip
        store.meta_set("awaiting", None)
        reply = self.opened(state, world, table, action)
        return TurnOutcome(
            reply,
            campaign_id=campaign_id,
            state=dump_state(state),
            journal={"turn": 0, "summary": f"{world.title} begins."},
            outbox=[
                {
                    "kind": "event",
                    "name": "story.started",
                    "props": {"world": world.id, "form": "table"},
                },
                {"kind": "event", "name": "table.hosted", "props": {"world": world.id}},
                *e._use(action, "host"),
            ],  # fmt: skip
        )

    def opened(self, state: CampaignState, world: World, table: TableRef, action: Action) -> Reply:
        """Mark a story just created at a group table as a table's story, with whoever
        opened it as host, and return the card the others take their seats from."""
        state.party = True
        state.round = None
        state.notes["gathering"] = 1
        state.settings.rating = cap_rating(state.settings.rating, TABLE_MAX_RATING)
        if state.settings.pace not in PACES:
            state.settings.pace = DEFAULT_PACE
        self.svc.identities.set_host(table.id, action.player_id)
        return self._gather(state, world, replace(table, host_player_id=action.player_id))

    def _seat_lines(self, state: CampaignState, table: TableRef) -> list[str]:
        lines = []
        for seat in state.players():
            key = "table.seat_host" if seat.player_id == table.host_player_id else "table.seat"
            who = seat.name + (f", {seat.concept}" if seat.concept else "")
            lines.append(self._t(key, hero=who, player=self._name(seat.player_id)))
        return lines

    def _pace_line(self, state: CampaignState) -> str:
        pace = state.settings.pace if state.settings.pace in PACES else DEFAULT_PACE
        return self._t("table.pace_line", pace=self._t(f"table.pace_{pace}"),
                       window=span(PACES[pace]))  # fmt: skip

    def _seat_buttons(self, free: list[tuple[int, Character]]) -> list[Choice]:
        return [
            Choice(
                key=f"t:seat:{index}",
                label=shorten(self._t("table.seat_button", hero=hero.name), 56),
                emoji="🎭",
            )
            for index, hero in free
        ]

    @staticmethod
    def _open_lines(free: list[tuple[int, Character]]) -> list[str]:
        """The heroes nobody plays yet, each with who they are: the buttons under the card
        have room for a name only."""
        return [
            "• " + hero.name + (f", {hero.concept}" if hero.concept else "") for _, hero in free
        ]

    def _gather(self, state: CampaignState, world: World, table: TableRef, lead: str = "") -> Reply:
        """The card a table gathers around before its story begins."""
        free = self._open_seats(state, world, table)
        lines = [lead, ""] if lead else []
        lines.extend(
            [
                f"{world.emoji} {state.title}",
                world.pitch,
                self._t("scene.goal", goal=state.goal),
                "",
                self._t("table.seated"),
                *self._seat_lines(state, table),
            ]
        )
        if free:
            lines.append(self._t("table.open_seats"))
            lines.extend(self._open_lines(free))
            lines.append(self._t("table.join_ask"))
        lines.extend(["", self._pace_line(state), self._t("table.adults")])
        pace = state.settings.pace if state.settings.pace in PACES else DEFAULT_PACE
        choices = [
            *self._seat_buttons(free),
            Choice(key="t:pace", emoji="⏱",
                   label=self._t("table.pace_button", pace=self._t(f"table.pace_{pace}"))),
            Choice(key="t:go", label=self._t("table.begin_button"), emoji="▶️"),
        ]  # fmt: skip
        return Reply(kind="card", text="\n".join(lines), choices=tuple(choices))

    def _join_reply(self, state: CampaignState, world: World, table: TableRef) -> Reply:
        """The seats still open in a story that has already begun."""
        free = self._open_seats(state, world, table)
        lines = [self._t("table.seated"), *self._seat_lines(state, table)]
        if free:
            lines.extend(["", self._t("table.open_seats"), *self._open_lines(free),
                          self._t("table.join_ask"), self._t("table.adults")])  # fmt: skip
        else:
            lines.extend(["", self._t("table.full")])
        return Reply(
            kind="card", text="\n".join(lines), choices=tuple(self._seat_buttons(free)),
            extra={"aside": True},
        )  # fmt: skip

    def _join_card(self, store: TableStore, table: TableRef) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._where(store, table)
        campaign, state = found
        world = self._world(store, campaign, state)
        if world is None:
            return self._notice("table.full")
        if state.notes.get("gathering"):
            return TurnOutcome(self._gather(state, world, table))
        return TurnOutcome(self._join_reply(state, world, table))

    def _take_seat(
        self, store: TableStore, action: Action, table: TableRef, key: str
    ) -> TurnOutcome:
        e = self.e
        found = e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        campaign, state = found
        world = self._world(store, campaign, state)
        index = key.rsplit(":", 1)[1]
        if world is None or not index.isdigit() or int(index) >= len(world.cast):
            return self._toast("system.stale_button")
        hero = world.cast[int(index)]
        gathering = bool(state.notes.get("gathering"))
        mine = state.seat_of(action.player_id)
        holder = next((seat for seat in state.seats if seat.name == hero.name), None)
        if holder is not None and holder is not mine:
            return self._toast("table.seat_taken")
        if holder is not None:
            return self._toast("table.you_are", hero=hero.name)
        if mine is not None and not gathering:
            return self._toast("table.already_seated", hero=mine.name)
        if mine is None and not self._open_seats(state, world, table):
            return self._toast("table.full")
        # Taking a seat is the tap that confirms who may play: the card says so.
        e._confirm(action)
        taken = {seat.seat for seat in state.seats}
        letter = mine.seat if mine else next(c for c in SEAT_LETTERS if c not in taken)
        fresh = Character(
            seat=letter, name=hero.name, concept=hero.concept, player_id=action.player_id,
            stats=dict(hero.stats), hp=hero.hp_max, hp_max=hero.hp_max,
            inventory=list(hero.inventory), look=hero.look,
        )  # fmt: skip
        outbox: list[dict[str, Any]] = []
        if mine is not None:
            state.seats[state.seats.index(mine)] = fresh
        else:
            state.seats.append(fresh)
            if state.round is not None:
                state.round.arrived.append(letter)
            outbox.append({"kind": "event", "name": "table.joined", "props": {}})
        card = (
            self._gather(state, world, table) if gathering
            else self._join_reply(state, world, table)
        )  # fmt: skip
        who = hero.name + (f", {hero.concept}" if hero.concept else "")
        reply = amend(
            card, extra={**card.extra, "toast": self._t("table.you_are", hero=who),
                         "edit_origin": True},
        )  # fmt: skip
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state), outbox=outbox)

    def _begin(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef
    ) -> TurnOutcome:
        """The host begins the story: Scene 1, and the first round opens."""
        found = self.e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        campaign, state = found
        if not state.notes.get("gathering"):
            return self._toast("table.begun")
        if not self._is_host(table, action):
            return self._toast("table.host_begins", player=self._name(table.host_player_id))
        world = self._world(store, campaign, state)
        state.notes.pop("gathering", None)
        state.pending_seq = turn.seq
        state.round = Round(number=1)
        reply = self._scene(
            state,
            state.scene.last_narration,
            extra={
                "title": state.title,
                "picture": world.opening.picture if world else "",
                "goal_line": self._t("scene.goal", goal=state.goal),
                "hero_line": self._party_line(state),
            },
        )
        reply = amend(reply, pin=quest_text(state))
        art = self.e.media(
            action, state, campaign.id, state.pending_seq, "opening",
            world.opening.picture if world else "",
        )  # fmt: skip
        if owed_a_picture(art):
            reply = amend(reply, extra={**reply.extra, "pictured": True})
        return TurnOutcome(
            reply,
            campaign_id=campaign.id,
            state=dump_state(state),
            outbox=[
                {
                    "kind": "event",
                    "name": "story.scene1_shown",
                    "props": {"seats": len(state.players())},
                },
                *art,
            ],  # fmt: skip
        )

    def _party_line(self, state: CampaignState) -> str:
        who = ", ".join(f"{s.name} ({self._name(s.player_id)})" for s in state.players())
        return self._t("table.party_line", who=who)

    def _seats(self, store: TableStore, table: TableRef) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._notice("system.no_story")
        _, state = found
        lines = [self._t("table.seated"), *self._seat_lines(state, table), self._pace_line(state)]
        return TurnOutcome(Reply(kind="notice", text="\n".join(lines)))

    # -- the scene, as the table sees it -------------------------------------------------------

    def _round_line(self, state: CampaignState) -> str:
        """Who has moved, who the table is waiting for, and when the round closes."""
        rnd = state.round
        if rnd is None:
            return ""
        moved = [s.name for d in rnd.declared if (s := state.seat(d.seat)) is not None]
        if not moved:
            return self._t("table.round_open", n=rnd.number)
        waiting = [seat.name for seat in state.waiting()]
        if not waiting:
            return self._t("table.round_closing", n=rnd.number, moved=", ".join(moved))
        left = max(1.0, rnd.closes_at - self.svc.clock.now())
        return self._t(
            "table.round_moved", n=rnd.number, moved=", ".join(moved),
            waiting=", ".join(waiting), left=span(left),
        )  # fmt: skip

    def _scene(
        self,
        state: CampaignState,
        text: str,
        *,
        dice: str = "",
        kind: str = "scene",
        extra: dict[str, Any] | None = None,
        hint: str = "",
    ) -> Reply:
        """A scene for a table: the choices, the two small buttons, and the round line."""
        reply = scene_reply(
            state, self.svc.strings, text, dice=dice, hint=hint, kind=kind, extra=extra
        )
        if kind != "scene":
            return reply
        tools = (
            Choice(key="t:say", label=self._t("table.say_button"), emoji="✍️"),
            Choice(key="t:x", label=self._t("table.x_button"), emoji="✖️"),
        )
        taken = self._taken(state)
        offered = tuple(
            replace(c, label=self._t("table.taken", label=c.label, who=", ".join(taken[c.label])))
            if c.label in taken
            else c
            for c in reply.choices
        )
        return amend(
            reply,
            choices=(*offered, *tools),
            free_text_hint="",
            extra={**reply.extra, "round_line": self._round_line(state)},
        )

    @staticmethod
    def _taken(state: CampaignState) -> dict[str, list[str]]:
        """Which of the scene's choices have been taken this round, and by which heroes
        (their first names: a button is one short line)."""
        taken: dict[str, list[str]] = {}
        for declared in state.round.declared if state.round is not None else ():
            hero = state.seat(declared.seat)
            if hero is not None:
                taken.setdefault(declared.label, []).append(hero.name.split()[0])
        return taken

    def _scene_again(self, store: TableStore, state: CampaignState, lead: str = "") -> Reply:
        """The scene on the table, as it stands now: the same dice, today's round line."""
        issued = store.turn_by_seq(state.pending_seq)
        base = Reply.from_json(issued.reply) if issued is not None and issued.reply else None
        extra: dict[str, Any] = {}
        dice = ""
        if base is not None and base.kind == "scene":
            dice = base.dice_line
            extra = {
                k: v for k, v in base.extra.items() if k not in ("toast", "edit_origin", "light")
            }
        text = state.scene.last_narration or state.scene.summary or self._t("recap.empty")
        return self._scene(state, text, dice=dice, extra=extra, hint=lead)

    # -- declaring a move ----------------------------------------------------------------------

    def _cannot_move(self, store: TableStore, state: CampaignState, action: Action) -> str | None:
        """Why this player cannot declare a move just now, as a catalogue key; or None."""
        if state.notes.get("gathering") or state.round is None:
            return "table.not_begun"
        character = state.seat_of(action.player_id)
        if character is None:
            return "table.no_seat"
        if character.dead:
            return "table.fallen"
        if self._held(store, state) is not None:
            return "table.dice_cast"
        return None

    @staticmethod
    def _check_of_choice(state: CampaignState, character: Character, key: str) -> Check:
        choice = state.pending_choice(key)
        assert choice is not None
        return Check(
            seat=character.seat, intent=choice.label, stat=choice.stat,
            difficulty=choice.difficulty, risk=choice.risk, objective=choice.objective,
            sets_flag=choice.sets_flag, attack=choice.attack, source="choice",
            committed_seq=state.pending_seq,
        )  # fmt: skip

    def _close_now(self, turn: TurnRow, campaign_id: str, rnd: Round) -> dict[str, Any]:
        """Ask for the round to be resolved, right after the turn that asks."""
        data = {"campaign_id": campaign_id, "round": rnd.number, "take": rnd.take}
        key = f"round:{campaign_id}:{rnd.number}:{rnd.take}:n{turn.seq}"
        return {"kind": "system", "name": ROUND_JOB, "key": key, "data": data}

    def _declare(
        self,
        turn: TurnRow,
        campaign: CampaignRow,
        state: CampaignState,
        character: Character,
        label: str,
        check: Check,
    ) -> list[dict[str, Any]]:
        """Record one seat's move for the round, its check committed now. Returns what must
        follow: the clock that closes the round, and the close itself once all have moved."""
        rnd = state.round
        assert rnd is not None
        now = self.svc.clock.now()
        rnd.declared = [d for d in rnd.declared if d.seat != character.seat]
        rnd.declared.append(
            Declaration(seat=character.seat, label=label, check=to_json(check), at=now)
        )
        character.held = 0
        outbox: list[dict[str, Any]] = []
        if rnd.opened_at <= 0:
            # The window opens with the round's first move, so that the others get it whole.
            pace = state.settings.pace if state.settings.pace in PACES else DEFAULT_PACE
            rnd.opened_at, rnd.closes_at = now, now + PACES[pace]
            outbox.append(
                {
                    "kind": "job",
                    "job": ROUND_JOB,
                    "delay": PACES[pace],
                    "payload": {
                        "campaign_id": campaign.id,
                        "round": rnd.number,
                        "take": rnd.take,
                        "opened": rnd.opened_at,
                    },
                }  # fmt: skip
            )
        if not state.waiting():
            outbox.append(self._close_now(turn, campaign.id, rnd))
        return outbox

    def _declare_choice(
        self, store: TableStore, turn: TurnRow, action: Action, key: str
    ) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        campaign, state = found
        refusal = self._cannot_move(store, state, action)
        if refusal is not None:
            return self._toast(refusal)
        character = state.seat_of(action.player_id)
        choice = state.pending_choice(key)
        if character is None or choice is None:
            return self._toast("system.stale_button")
        check = self._check_of_choice(state, character, key)
        outbox = self._declare(turn, campaign, state, character, choice.label, check)
        scene = self._scene_again(store, state)
        # A table's button is shared and every hero's chance differs, so each player is
        # told their own here, in the line only they see.
        odds = choice_chance(state, character, choice) if state.settings.dice_shown else None
        if odds is None:
            toast = self._t("table.locked_in", name=character.name, label=choice.label)
        else:
            toast = self._t(
                "table.locked_in_chance", name=character.name, label=choice.label, chance=odds
            )
        reply = amend(
            scene, extra={**scene.extra, "toast": toast, "edit_origin": True, "light": True}
        )
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state), outbox=outbox)

    def _say(self, store: TableStore, action: Action, seq: int) -> TurnOutcome:
        """Open a reply box for a move in the player's own words. In a group the bot is
        only sent replies to its own messages, so the question has to come from the bot."""
        found = self.e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        _, state = found
        refusal = self._cannot_move(store, state, action)
        if refusal is not None:
            return self._toast(refusal)
        if seq != state.pending_seq:
            return self._toast("system.stale_button")
        character = state.seat_of(action.player_id)
        assert character is not None
        return TurnOutcome(
            Reply(
                kind="none",
                text=self._t("table.say_ask", hero=character.name),
                extra={
                    "ask": True,
                    "mention": self._name(action.player_id),
                    "placeholder": self._t("table.say_placeholder"),
                },
            )
        )

    # -- softening the last beat ---------------------------------------------------------------

    def _soften(self, store: TableStore, action: Action, seq: int) -> TurnOutcome:
        """Take the last beat off the page. Anyone may; nobody is asked why."""
        found = self.e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        campaign, state = found
        if state.notes.get("gathering") or seq != state.pending_seq:
            return self._toast("system.stale_button")
        if state.scene.softened:
            return self._toast("table.x_already")
        state.scene.softened = True
        state.scene.last_narration = self._t(
            "table.softened", situation=state.scene.summary or self._t("recap.empty")
        )
        state.notes["gentle"] = 1
        # Logged without the player: the point of the button is that no one is asked.
        self.svc.events.log("safety.x_card", table_id=action.table_id)
        scene = self._scene_again(store, state)
        reply = amend(
            scene, extra={**scene.extra, "toast": self._t("table.x_done"), "edit_origin": True}
        )
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))

    # -- what only the host may do -------------------------------------------------------------

    def _cycle_pace(self, store: TableStore, action: Action, table: TableRef) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._toast("system.no_story")
        campaign, state = found
        if not self._is_host(table, action):
            return self._toast("table.host_only")
        order = list(PACES)
        current = state.settings.pace if state.settings.pace in PACES else DEFAULT_PACE
        state.settings.pace = order[(order.index(current) + 1) % len(order)]
        toast = self._pace_line(state)
        world = self._world(store, campaign, state)
        if state.notes.get("gathering") and world is not None:
            card = self._gather(state, world, table)
            reply = amend(card, extra={**card.extra, "toast": toast, "edit_origin": True})
        else:
            reply = Reply(kind="none", text="", extra={"toast": toast})
        return TurnOutcome(reply, campaign_id=campaign.id, state=dump_state(state))

    def _set_pace(
        self, store: TableStore, action: Action, table: TableRef, wanted: str
    ) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._notice("system.no_story")
        campaign, state = found
        if wanted not in PACES:
            return TurnOutcome(
                Reply(kind="notice", text=self._pace_line(state) + "\n" + self._t("table.pace_how"))
            )
        if not self._is_host(table, action):
            return self._notice("table.host_only")
        state.settings.pace = wanted
        return TurnOutcome(
            Reply(kind="notice", text=self._pace_line(state) + " " + self._t("table.pace_next")),
            campaign_id=campaign.id,
            state=dump_state(state),
        )

    def _next(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef
    ) -> TurnOutcome:
        """The host closes the round without waiting for whoever has not moved."""
        found = self.e._open_story(store)
        if found is None:
            return self._notice("system.no_story")
        campaign, state = found
        if not self._is_host(table, action):
            return self._notice("table.host_only")
        if state.round is None or not state.round.declared:
            return self._notice("table.nobody_moved")
        outcome = self._notice("table.closing")
        outcome.outbox.append(self._close_now(turn, campaign.id, state.round))
        return outcome

    def _new(self, store: TableStore, action: Action, table: TableRef) -> TurnOutcome:
        """Back to the shelf. A story under way is put aside only by its host, and is kept."""
        if self.e._open_story(store) is not None:
            if not self._is_host(table, action):
                return self._notice("table.host_only")
            self.e.shelf.put_aside(store)
        return self.e._lobby(table=True)

    def _ask_wipe(self, action: Action, table: TableRef) -> TurnOutcome:
        if not table.host_player_id:
            return self._notice("table.nothing_to_delete")
        if not self._is_host(table, action):
            return self._notice("table.host_deletes", player=self._name(table.host_player_id))
        choices = (
            Choice(key="t:wipe:yes", label=self._t("table.wipe_yes"), emoji="🗑"),
            Choice(key="t:wipe:no", label=self._t("table.wipe_no"), emoji="📚"),
        )
        return TurnOutcome(
            Reply(kind="card", text=self._t("table.wipe_ask"), choices=choices,
                  extra={"aside": True})
        )  # fmt: skip

    def _wipe(self, action: Action, table: TableRef, key: str) -> TurnOutcome:
        if not self._is_host(table, action):
            return self._notice("table.host_deletes", player=self._name(table.host_player_id))
        if not key.endswith(":yes"):
            return self._notice("delete.kept")
        outcome = self._notice("table.wipe_done")
        outcome.outbox.append(
            {"kind": "job", "job": DROP_TABLE_JOB, "payload": {"table_id": table.id}}
        )
        return outcome

    # -- leaving, and rating ---------------------------------------------------------------------

    @staticmethod
    def _vacate(state: CampaignState, seat: Character) -> None:
        """Take a character out of the story, with whatever they had declared."""
        state.seats.remove(seat)
        rnd = state.round
        if rnd is None:
            return
        rnd.declared = [d for d in rnd.declared if d.seat != seat.seat]
        rnd.arrived = [s for s in rnd.arrived if s != seat.seat]
        if not rnd.declared:
            rnd.opened_at = rnd.closes_at = 0.0  # the window opens afresh with the next move

    def _leave(
        self, store: TableStore, turn: TurnRow, action: Action, table: TableRef
    ) -> TurnOutcome:
        found = self.e._open_story(store)
        if found is None:
            return self._notice("system.no_story")
        campaign, state = found
        mine = state.seat_of(action.player_id)
        if mine is None:
            return self._notice("table.no_seat")
        self._vacate(state, mine)
        lines = [self._t("table.left", hero=mine.name)]
        outbox: list[dict[str, Any]] = [{"kind": "event", "name": "table.left", "props": {}}]
        remaining = state.players()
        if self._is_host(table, action):
            heir = remaining[0].player_id if remaining else None
            self.svc.identities.set_host(table.id, heir)
            if heir:
                lines.append(self._t("table.new_host", player=self._name(heir)))
        if not remaining:
            store.set_active_campaign(None)  # nobody is left to play it: back on the shelf
            lines.append(self._t("table.empty"))
        elif state.round is not None and state.round.declared and not state.waiting():
            outbox.append(self._close_now(turn, campaign.id, state.round))
        return TurnOutcome(
            Reply(kind="notice", text="\n".join(lines)),
            campaign_id=campaign.id, state=dump_state(state), outbox=outbox,
        )  # fmt: skip

    def _rate(self, store: TableStore, action: Action, value: str) -> TurnOutcome:
        """Each player at a table rates the story for themselves, once."""
        campaign = store.campaign()
        if campaign is None or value not in RATINGS:
            return self._toast("system.stale_button")
        marker = f"rated:{campaign.id}:{action.player_id}"
        if store.meta_get(marker) is None:
            store.meta_set(marker, value)
            context = self.e.counter.story_context(store)
            self.svc.events.log(
                "feedback.rating", player_id=action.player_id, table_id=action.table_id,
                value=int(value), world=context.get("world"), ending=context.get("ending"),
                form=context.get("form"),
            )  # fmt: skip
        return self._toast("table.rated")

    # -- closing a round -------------------------------------------------------------------------

    def _due(self, store: TableStore, action: Action) -> bool:
        """Whether the round this action was sent to close is still open and has moves."""
        data = action.data
        if data.get("name") != ROUND_JOB:
            return False
        found = self.e._open_story(store)
        if found is None:
            return False
        campaign, state = found
        rnd = state.round
        if not state.party or rnd is None or state.notes.get("gathering") or not rnd.declared:
            return False
        if campaign.id != data.get("campaign_id"):
            return False
        if rnd.number != int(data.get("round", -1)) or rnd.take != int(data.get("take", 0)):
            return False
        opened = data.get("opened")
        # A clock set for a window that has since been reopened closes nothing.
        return opened is None or abs(float(opened) - rnd.opened_at) < 0.5

    def _held(self, store: TableStore, state: CampaignState) -> dict[str, Any] | None:
        """Dice already cast for this round whose scene was never written. They stand:
        nobody changes a move after the roll, and the next attempt narrates these."""
        held = store.meta_get(HELD_ROLL)
        rnd = state.round
        if held is None or not held.isdigit() or rnd is None:
            return None
        old = store.turn_by_seq(int(held))
        if old is None or not old.work.get("resolutions"):
            return None
        same = (
            int(old.work.get("round", -1)) == rnd.number
            and int(old.work.get("take", 0)) == rnd.take
        )
        return dict(old.work) if same else None

    def round_job(self, job: Job) -> None:
        """A round's clock has run out, or a failed round is due another try."""
        if job.table_id is None:
            return
        data = dict(job.payload)
        why = f"r{data['attempt']}" if data.get("attempt") else f"t{data.get('opened', 0)}"
        key = f"round:{data.get('campaign_id')}:{data.get('round')}:{data.get('take', 0)}:{why}"
        self.e.system_action(job.table_id, ROUND_JOB, key=key, data=data)

    def retry_later(self, action: Action) -> list[dict[str, Any]]:
        """After a round failed to narrate: the job that tries it again, a few times."""
        if action.kind != "system" or action.data.get("name") != ROUND_JOB:
            return []
        attempt = int(action.data.get("attempt", 0))
        if attempt >= AUTO_RETRIES:
            return []
        payload = {k: action.data[k] for k in ("campaign_id", "round", "take") if k in action.data}
        payload["attempt"] = attempt + 1
        return [
            {"kind": "job", "job": ROUND_JOB, "payload": payload, "delay": 30.0 * (attempt + 1)}
        ]

    def _retry(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        table: TableRef,
        seq: int,
    ) -> TurnOutcome:
        """Someone tapped "try again" under a round that failed to narrate."""
        old = store.turn_by_seq(seq)
        found = self.e._open_story(store)
        if old is None or found is None or not old.work.get("resolutions"):
            return self._where(store, table)
        campaign, state = found
        rnd = state.round
        if (
            rnd is None
            or int(old.work.get("round", -1)) != rnd.number
            or int(old.work.get("take", 0)) != rnd.take
        ):
            return self._where(store, table)  # the story has moved on since
        return self._resolve(
            store, turn, action, deliverer, delivery, table, campaign, state, reuse=dict(old.work)
        )

    def _resolve(
        self,
        store: TableStore,
        turn: TurnRow,
        action: Action,
        deliverer: Deliverer,
        delivery: dict[str, Any],
        table: TableRef,
        campaign: CampaignRow,
        state: CampaignState,
        *,
        reuse: dict[str, Any] | None = None,
    ) -> TurnOutcome:
        """Resolve a round: every die first and written down, then one scene for all."""
        e = self.e
        rnd = state.round
        assert rnd is not None
        spine = Spine.from_json(campaign.spine) if campaign.spine else None
        host_id = table.host_player_id or action.player_id
        host = self.svc.identities.get_player(host_id) if host_id else None
        # The table plays on its host's plan, so the round is booked to the host.
        meta = {"player_id": host_id, "table_id": action.table_id, "turn_id": turn.id}
        capped = e.may(host, "turn")
        if capped is not None:
            # A backstop far above what any table costs: only an error reaches it. The
            # round keeps its moves and is told when the table is next touched.
            e._event("turn.over_budget", action, where="backstop")
            return self._notice("table.resting")
        deadline = Deadline(self.svc.clock, self.svc.config.turn_budget_seconds)

        if state.notes.get("planning") and state.notes.get("held", 0) >= HOLD_TURNS:
            # The full plan never arrived. Carry on with a plain one: the story must end.
            plain = e.stories.use_plain_plan(store, campaign.id, state)
            if plain is not None:
                spine = plain
                e._event("turn.fallback", action, role="planner", why="held too long")

        work = reuse if reuse is not None else turn.work
        if work.get("resolutions"):
            # The dice for this round were already rolled and recorded. They stand.
            resolutions = [from_json(Resolution, raw) for raw in work["resolutions"]]
            if reuse is not None and not turn.work.get("resolutions"):
                store.save_work(turn.id, dict(reuse))
        else:
            moves = [
                (seat, from_json(Check, d.check))
                for d in rnd.declared
                if (seat := state.seat(d.seat)) is not None and not seat.dead
            ]
            resolutions = resolve_round(state, moves, e.dice)
            records = [
                roll_record(res, seat.name, turn.seq, story_turn=state.turn + 1)
                for (seat, _), res in zip(moves, resolutions, strict=True)
            ]
            store.save_work(
                turn.id,
                {
                    "resolutions": [to_json(res) for res in resolutions],
                    "round": rnd.number,
                    "take": rnd.take,
                    "pending_seq": state.pending_seq,
                },
                rolls=[record for record in records if record],
                campaign_id=campaign.id,
            )
        e.checkpoint("rolled")

        acted: list[Acted] = [
            (seat, res) for res in resolutions if (seat := state.seat(res.check.seat)) is not None
        ]
        if not acted:
            # Everyone who had moved has since left. The round simply opens again.
            state.round = Round(number=rnd.number, take=rnd.take + 1, arrived=list(rnd.arrived))
            store.meta_set(HELD_ROLL, None)
            return TurnOutcome(
                Reply(kind="none", text=""), campaign_id=campaign.id, state=dump_state(state)
            )
        shown = state.settings.dice_shown
        lines = [line for seat, res in acted if (line := dice_line(res, shown, who=seat.name))]
        revealed = e.reveal(deliverer, action, delivery, "\n".join(lines))
        clock_before = state.clock.left if state.clock else None
        apply_round(state, acted)

        moved = {seat.seat for seat, _ in acted}
        arrived = [
            seat for letter in rnd.arrived
            if (seat := state.seat(letter)) is not None and letter not in moved
        ]  # fmt: skip
        idle = [s for s in state.players() if s.seat not in moved and s not in arrived]
        for seat in state.players():
            seat.held = 0 if seat.seat in moved else seat.held + 1

        took_time = any(res.check.kind != "question" for _, res in acted)
        # A round is the table's answer when anyone tapped. When everyone who moved typed,
        # it is typed words, and at a finale those get the decision put once more.
        done = [res.check for _, res in acted if res.check.kind != "question"]
        typed = bool(done) and all(check.source == "referee" for check in done)
        beat = Resolution(
            check=Check(
                seat="",
                kind="action" if took_time else "question",
                source="referee" if typed else "choice",
            )
        )
        # What the round settled of the story's tracked choices: a finale goes on to its
        # next decision only when someone at the table answered this one.
        beat.flag_set = next((res.flag_set for _, res in acted if res.flag_set), None)
        # And whether anyone moved the chapter's work on: a chapter's last moment is the
        # table's if one of them took it.
        beat.progressed = next((res.progressed for _, res in acted if res.progressed), None)
        direction = advance(
            state, spine, beat,
            seasoned=host is not None and host.stories_finished > 0,
            more_coming=bool(state.notes.get("planning")), clock_before=clock_before,
        )  # fmt: skip
        if state.notes.get("gentle"):
            direction.directives.append(GENTLE)
        clock_moved = state.clock is not None and state.clock.left != clock_before
        tier = e.tier_for(host, "narrator", direction.mode)
        try:
            draft = self._narrate(
                state, spine, acted, idle, arrived, direction, deadline, meta, action, host,
                retrying=reuse is not None, tier=tier,
            )  # fmt: skip
        except NarrationRefused:
            return self._void(store, campaign, action)
        finally:
            revealed()

        # The place, if the story has just come to it; and found on its map from now on,
        # if it is one of the plan's.
        came_to = come_to(state, spine, draft.location)
        state.scene.summary = draft.situation or state.scene.summary
        state.scene.whereabouts = draft.whereabouts or state.scene.whereabouts
        state.scene.last_narration = draft.narration
        note_saying(state, draft.narration)
        state.scene.softened = False
        if draft.threat is not None:
            state.scene.threat = draft.threat
        owner = state.seat(draft.item_seat) if draft.item_seat else None
        if owner is not None:
            if draft.item_gained:
                owner.inventory.append(draft.item_gained)
                e.commons.kept(store, campaign.id, owner.seat, draft.item_gained)
            if draft.item_used and draft.item_used in owner.inventory:
                owner.inventory.remove(draft.item_used)
        update_recap(state, draft.journal)
        remember_people(state, draft, spine)
        if direction.pushed:
            hand_over_lead(draft.choices)  # the world pushed: its lead simply works
        store.meta_set(HELD_ROLL, None)

        ended = direction.mode == "ending"
        state.pending = [] if ended else draft.choices
        state.pending_seq = turn.seq
        state.round = None if ended else Round(number=rnd.number + 1)
        # A table plays on its host's plan: the round is one turn of the host's.
        outbox: list[dict[str, Any]] = e._use(action, "turn", tier, player_id=host_id)
        if state.turn == TURN_3:
            outbox.append(
                {"kind": "event", "name": "story.turn3_reached",
                 "props": {"seats": len(state.players())}}
            )  # fmt: skip
        extra: dict[str, Any] = {"picture": draft.picture}
        if came_to:
            extra["place"] = came_to  # said over the scene: the story has moved
        if draft.people:
            extra["met"] = [{"name": name, "who": who} for name, who in draft.people]
        if ended:
            state.ended = True
            state.ending_id = direction.ending.id if direction.ending else None
            extra["title"] = direction.ending.title if direction.ending else self._t("ending.title")
            extra.update(e.end_marks(direction.ending))
            extra["stats"] = e._ending_stats(state, store.roll_log(campaign.id))
            outbox.append(
                {
                    "kind": "story_ended",
                    "players": [seat.player_id for seat in state.seats if seat.player_id],
                    "props": {
                        "world": state.world_id,
                        "ending": state.ending_id,
                        "turns": state.turn,
                        "form": state.form,
                        "seats": len(state.players()),
                    },
                    "stamp": e.commons.stamp_for(
                        store, campaign.id, state, spine, direction.ending
                    ),
                }
            )
        elif direction.chapter_closed:
            outbox.append(
                {"kind": "event", "name": "story.chapter_closed",
                 "props": {"chapter": state.chapter}}
            )  # fmt: skip
        if "truncated" in draft.repairs:
            e._event("turn.truncated", action)
        if "echo_ignored" in draft.repairs:
            e._event("turn.invalid_output", action, role="narrator", why="echo, let through")
        moment = "ending" if ended else ("chapter" if direction.chapter_closed else "scene")
        art = e.media(
            action, state, campaign.id, state.pending_seq, moment, draft.picture,
            draft.narration, looks=looks_of_met(state.people, spine),
        )  # fmt: skip
        outbox.extend(art)
        if owed_a_picture(art):
            extra["pictured"] = True  # as at a table of one: the scene says a picture is coming
        outbox.extend(
            e.faces(action, state, campaign.id, spine, [name for name, _ in draft.people])
        )
        outbox.extend(e.maps(action, state, campaign.id, spine))
        reply = self._scene(
            state, draft.narration, dice="\n".join(lines),
            kind="ending" if ended else "scene", extra=extra,
        )  # fmt: skip
        if ended:
            # The same story again is how another of its endings is found. Whoever taps
            # it hosts the next telling, as whoever chooses a story from the shelf does.
            someone = next((seat.player_id for seat in state.seats if seat.player_id), "")
            again = e.replay_choice(someone, state, spine)
            reply = amend(
                reply,
                # The host's word on it. Each player's own count of endings differs, so
                # the story's is said: how many it has.
                hint=(
                    self._t("ending.table_of", total=number_word(len(spine.endings)))
                    if again and spine is not None
                    else self._t("ending.table")
                ),
                choices=(
                    Choice(key="new", label=self._t("ending.again"), emoji="📖"),
                    *again,
                    *e.counter.rating_choices(),
                ),
            )
        if direction.chapter_closed or clock_moved or any(res.progressed for _, res in acted):
            reply = amend(reply, pin=quest_text(state))
        journal = {
            "turn": state.turn,
            "seq": turn.seq,
            "round": rnd.number,
            "who": ", ".join(seat.name for seat, _ in acted),
            "intent": "; ".join(f"{seat.name}: {res.check.intent}" for seat, res in acted),
            "outcome": ", ".join(res.outcome for _, res in acted),
            "summary": draft.journal,
            "repairs": draft.repairs,
        }
        return TurnOutcome(
            reply,
            campaign_id=campaign.id,
            state=dump_state(state),
            journal=journal,
            outbox=outbox,
            status="ended" if ended else None,
        )

    def _narrate(
        self,
        state: CampaignState,
        spine: Spine | None,
        acted: list[Acted],
        idle: list[Character],
        arrived: list[Character],
        direction: Direction,
        deadline: Deadline,
        meta: dict[str, Any],
        action: Action,
        host: Player | None,
        *,
        retrying: bool = False,
        tier: str = "default",
    ) -> SceneDraft:
        e = self.e
        turns_chapter = direction.chapter_closed and direction.mode == "scene"
        put = direction.decisions if direction.mode in STAGED else None
        request = party_request(
            state, spine, acted, direction.directives, held=idle, arrived=arrived,
            mode=direction.mode, turn=turns_chapter, decisions=put, again=direction.again,
            overtaken=direction.overtaken,
            budget=e.line_for(host),
            timeout_s=deadline.allow(NARRATOR_SECONDS, reserve=0.5),
            meta={**meta, "finishing": True},
        )  # fmt: skip
        last = "no answer"
        for skip in (0, 1):
            try:
                result = e.models.call("narrator", request, tier=tier, deadline=deadline, skip=skip)
            except LLMError as exc:
                raise NarrationFailed(f"narrator: {exc}") from exc
            if result.refused:
                raise NarrationRefused()
            try:
                return validate_scene(
                    result.data, state=state, spine=spine, character=acted[0][0],
                    res=acted[0][1], mode=direction.mode, revealed=direction.directives,
                    lenient=skip > 0, party=acted, echo_strict=not retrying,
                    turn=turns_chapter, decisions=put, again=direction.again,
                )  # fmt: skip
            except SceneInvalid as bad:
                last = bad.reason
                e._event("turn.invalid_output", action, role="narrator", why=bad.reason,
                         detail=bad.detail[:120], model=result.model)  # fmt: skip
        raise NarrationFailed(f"narrator: {last}")

    def _void(self, store: TableStore, campaign: CampaignRow, action: Action) -> TurnOutcome:
        """The narrator declined the round. It is thrown out whole: the story stays where
        it was, and the table is asked for its moves again."""
        store.meta_set(HELD_ROLL, None)
        state = load_state(campaign.state)  # as it stood before the dice
        state.tally.refusals += 1
        if state.round is not None:
            state.round = Round(
                number=state.round.number, take=state.round.take + 1,
                arrived=list(state.round.arrived),
            )  # fmt: skip
        self.e._event("turn.refused", action, where="round")
        return TurnOutcome(
            Reply(kind="notice", text=self._t("table.round_refused")),
            campaign_id=campaign.id, state=dump_state(state),
        )  # fmt: skip

    # -- deleting ----------------------------------------------------------------------------------

    def drop_table_job(self, job: Job) -> None:
        """Delete everything one table has played. Only its host can ask for this, and the
        folder removed is the one that belongs to this table's id."""
        svc = self.svc
        table_id = str(job.payload["table_id"])

        def destroy() -> bool:
            TableStore.destroy(svc.config.home, table_id)
            return True

        # Behind anything the table is still doing, and never beside it.
        svc.queues.submit(table_id, destroy).result(timeout=60)
        svc.identities.drop_table(table_id)
        svc.events.log("table.deleted", table_id=table_id)

    def forget(self, player_id: str) -> None:
        """A player is deleting their data: take them out of every shared table's story."""
        svc = self.svc
        for table in svc.identities.group_tables():

            def leave(table: TableRef = table) -> bool:
                if not TableStore.exists(svc.config.home, table.id):
                    return False
                with TableStore(svc.config.home, table.id, svc.clock) as store:
                    campaign = store.campaign()
                    if campaign is None:
                        return False
                    state = load_state(campaign.state)
                    mine = state.seat_of(player_id)
                    if mine is None:
                        return False
                    self._vacate(state, mine)
                    store.save_state(campaign.id, dump_state(state))
                    if table.host_player_id == player_id:
                        remaining = state.players()
                        svc.identities.set_host(
                            table.id, remaining[0].player_id if remaining else None
                        )
                    return True

            svc.queues.submit(table.id, leave).result(timeout=60)
            if table.host_player_id == player_id:
                current = svc.identities.get_table(table.id)
                if current is not None and current.host_player_id == player_id:
                    svc.identities.set_host(table.id, None)
