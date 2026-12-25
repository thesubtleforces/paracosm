"""The shelf: every story begun in this chat, to come back to, branch, take away or delete.

Putting a story aside never deletes it, and nothing here is decided by a model. A story is
found by the chat it was begun in: the game never looks on another chat's shelf.

How many unfinished stories a player may move between is the plan's ``saves``. The rest
are kept for them, closed, until one of the open ones is finished or deleted.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import WALK_EMOJI, Action, Choice, Reply
from paracosm.core.jobs import Job
from paracosm.core.outcome import HELD_ROLL, TurnOutcome
from paracosm.core.stories import campaign_id_for
from paracosm.game.chronicle import chronicle_text, ending_title, file_name
from paracosm.game.models import CampaignState, dump_state, load_state
from paracosm.game.pacing import latest, quest_text, status_line
from paracosm.game.spine import Spine
from paracosm.game.text import shorten
from paracosm.game.verbs import look_reply
from paracosm.store.identities import Player, TableRef
from paracosm.store.tables import CampaignRow, TableStore, TurnRow

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

COMMANDS = ("saves",)
EXPORT_JOB = "export_story"
DELETED = "deleted"
MAX_LISTED = 8
KEEP_OPEN = 10  # when no price list is in charge
DAY = 86_400.0

Saved = tuple[CampaignRow, CampaignState]


class Shelf:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc
        # How many unfinished stories this player may move between. The price list
        # answers when it is in charge.
        self.keep: Callable[[Player | None], int] = lambda player: KEEP_OPEN
        self.may_branch: Callable[[Player | None], bool] = lambda player: True

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    def _card(self, lines: list[str], choices: list[Choice]) -> TurnOutcome:
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=tuple(choices),
                  extra={"aside": True})
        )  # fmt: skip

    # -- what is on the shelf ------------------------------------------------------------------

    def stories(self, store: TableStore) -> list[Saved]:
        """Every story kept in this chat: the unfinished ones first, and among those the
        one that is open, then the one last played."""
        active = store.active_campaign_id()
        found = [
            (row, load_state(row.state))
            for row in store.campaigns()
            if row.status != DELETED and row.state
        ]
        found.sort(key=lambda saved: (saved[1].ended, saved[0].id != active, -saved[0].updated_at))
        return found

    def _find(self, store: TableStore, campaign_id: str) -> Saved | None:
        return next((s for s in self.stories(store) if s[0].id == campaign_id), None)

    def _within_reach(self, store: TableStore, player: Player | None) -> set[str]:
        """The unfinished stories this player may come back to: the newest few."""
        open_ones = [row.id for row, state in self.stories(store) if not state.ended]
        return set(open_ones[: max(1, self.keep(player))])

    def _when(self, moment: float) -> str:
        days = int((self.svc.clock.now() - moment) // DAY)
        if days < 1:
            return self._t("saves.today")
        return self._t("saves.days_ago", n=days) if days > 1 else self._t("saves.yesterday")

    def _line(self, number: int, saved: Saved, active: str | None, reach: set[str]) -> str:
        row, state = saved
        if state.ended:
            return self._t("saves.line_ended", n=number, title=state.title, turns=state.turn,
                           when=self._when(row.updated_at))  # fmt: skip
        where = status_line(state) or self._t("saves.turn", turn=state.turn)
        line = self._t("saves.line_open", n=number, title=state.title, where=where,
                       when=self._when(row.updated_at))  # fmt: skip
        if row.id == active:
            return line + self._t("saves.playing")
        return line if row.id in reach else line + self._t("saves.closed")

    # -- commands and buttons ------------------------------------------------------------------

    def command(self, store: TableStore, action: Action, name: str) -> TurnOutcome | None:
        return self.shelf(store, action) if name in COMMANDS else None

    def menu(
        self, store: TableStore, turn: TurnRow, action: Action, key: str
    ) -> TurnOutcome | None:
        if key == "saves":
            return self.shelf(store, action)
        if not key.startswith("sv:"):
            return None
        parts = key.split(":", 2)
        verb, campaign_id = parts[1], parts[2] if len(parts) > 2 else ""
        saved = self._find(store, campaign_id)
        if saved is None:
            return self.shelf(store, action, self._t("saves.gone"))
        table = self.e.table_of(action)
        group = table is not None and table.kind == "group"
        if group and verb != "o" and not self._is_host(table, action):
            return self._notice("table.host_only")
        if verb == "o":
            return self.story(store, action, saved)
        if verb == "r":
            return self._resume(store, action, saved, table if group else None)
        if verb == "d":
            return self._ask_delete(saved)
        if verb == "dd":
            return self._delete(store, action, saved)
        if group:
            return self._notice("saves.private_only")
        if verb == "b":
            return self._branch(store, turn, action, saved)
        if verb == "x":
            return self._export(store, action, saved)
        if verb == "i" and self.e.illustrator is not None:
            asked: TurnOutcome = self.e.illustrator.ask(store, action, *saved)
            return asked
        if verb == "w" and self.e.walks is not None:
            stepped: TurnOutcome = self.e.walks.ask(store, action, *saved)
            return stepped
        return self.shelf(store, action)

    def _is_host(self, table: TableRef | None, action: Action) -> bool:
        return table is not None and table.host_player_id == action.player_id

    # -- which story is open -------------------------------------------------------------------

    def put_aside(self, store: TableStore) -> None:
        """Close the open story and keep it. Nothing is deleted."""
        self._switch(store, None)

    def _switch(self, store: TableStore, to_id: str | None) -> None:
        """Point the chat at another story, or at none. Dice that were cast and are still
        waiting for their scene wait with their own story: putting a story aside and
        coming back to it never earns a second roll."""
        current = store.active_campaign_id()
        held = store.meta_get(HELD_ROLL)
        if current and current != to_id and held:
            store.meta_set(f"{HELD_ROLL}:{current}", held)
        store.set_active_campaign(to_id)
        if current != to_id:
            waiting = store.meta_get(f"{HELD_ROLL}:{to_id}") if to_id else None
            store.meta_set(HELD_ROLL, waiting)
            if to_id:
                store.meta_set(f"{HELD_ROLL}:{to_id}", None)
        store.meta_set("awaiting", None)

    # -- the list ------------------------------------------------------------------------------

    def shelf(self, store: TableStore, action: Action, lead: str = "") -> TurnOutcome:
        stories = self.stories(store)
        table = self.e.table_of(action)
        group = table is not None and table.kind == "group"
        if not stories:
            return self._notice("saves.empty")
        player = self.svc.identities.get_player(
            (table.host_player_id if group and table else None) or action.player_id
        )
        active = store.active_campaign_id()
        reach = self._within_reach(store, player)
        shown = stories[:MAX_LISTED]
        lines = [lead, ""] if lead else []
        lines.append(self._t("saves.title_table" if group else "saves.title"))
        numbered = list(enumerate(shown, start=1))
        still_open = [(n, s) for n, s in numbered if not s[1].ended]
        done = [(n, s) for n, s in numbered if s[1].ended]
        if still_open:
            lines.extend(["", self._t("saves.open")])
            lines.extend(self._line(n, s, active, reach) for n, s in still_open)
        if done:
            lines.extend(["", self._t("saves.finished")])
            lines.extend(self._line(n, s, active, reach) for n, s in done)
        if len(stories) > MAX_LISTED:
            lines.extend(["", self._t("saves.more", n=len(stories) - MAX_LISTED)])
        lines.extend(["", self._t("saves.how")])
        choices = [
            Choice(key=f"sv:o:{row.id}", label=f"{n}. {state.title}"[:44],
                   emoji="📕" if state.ended else "📖")
            for n, (row, state) in numbered
        ]  # fmt: skip
        return self._card(lines, choices)

    # -- one story -----------------------------------------------------------------------------

    def story(self, store: TableStore, action: Action, saved: Saved) -> TurnOutcome:
        row, state = saved
        table = self.e.table_of(action)
        group = table is not None and table.kind == "group"
        player = self.svc.identities.get_player(action.player_id)
        active = store.active_campaign_id()
        lines = [f"📖 {state.title}"]
        if state.ended:
            spine = Spine.from_json(row.spine) if row.spine else None
            title = ending_title(state, spine) or self._t("ending.title")
            lines.append(self._t("saves.ended_with", title=title, turns=state.turn))
        else:
            lines.append(status_line(state) or self._t("saves.turn", turn=state.turn))
            lines.append(self._t("quests.goal", goal=state.goal))
        if state.recap.strip():
            lines.extend(["", self._t("saves.previously", recap=shorten(latest(state), 400))])
        choices: list[Choice] = []
        if not state.ended:
            if row.id == active:
                lines.extend(["", self._t("saves.is_playing")])
            elif row.id in self._within_reach(store, player):
                choices.append(Choice(key=f"sv:r:{row.id}", label=self._t("saves.resume"),
                                      emoji="▶️"))  # fmt: skip
            else:
                lines.extend(["", self._t("saves.kept_closed", n=max(1, self.keep(player)))])
            if not group:
                choices.append(Choice(key=f"sv:b:{row.id}", label=self._t("saves.branch"),
                                      emoji="🌿"))  # fmt: skip
        if not group:
            choices.append(Choice(key=f"sv:x:{row.id}", label=self._t("saves.export"), emoji="📜"))
            if state.ended and self.e.illustrator is not None:
                choices.append(Choice(key=f"sv:i:{row.id}", label=self._t("chronicle.button"),
                                      emoji="🖼"))  # fmt: skip
            walks = self.e.walks
            if walks is not None and walks.within_reach(
                action.player_id, action.platform, state, table, row.id
            ):
                choices.append(Choice(key=f"sv:w:{row.id}", label=self._t("walk.button"),
                                      emoji=WALK_EMOJI))  # fmt: skip
        choices.append(Choice(key=f"sv:d:{row.id}", label=self._t("saves.delete"), emoji="🗑"))
        choices.append(Choice(key="saves", label=self._t("saves.back_to_shelf"), emoji="📚"))
        return self._card(lines, choices)

    # -- coming back ---------------------------------------------------------------------------

    def _resume(
        self, store: TableStore, action: Action, saved: Saved, table: TableRef | None
    ) -> TurnOutcome:
        row, state = saved
        if state.ended:
            return self.story(store, action, saved)
        player = self.svc.identities.get_player(action.player_id)
        if row.id not in self._within_reach(store, player) and row.id != (
            store.active_campaign_id()
        ):
            return self._notice("saves.kept_closed", n=max(1, self.keep(player)))
        self._switch(store, row.id)
        store.save_state(row.id, dump_state(state))  # it is now the story last played
        lead = self._t("saves.back", title=state.title)
        if table is not None:
            return self.e.party._where(store, table, lead)
        reply = self.e.stepping(look_reply(state, self.svc.strings, lead), action, state, row.id)
        return TurnOutcome(Reply(**{**reply.__dict__, "pin": quest_text(state)}))

    # -- a second copy, to try another way -----------------------------------------------------

    def _branch(
        self, store: TableStore, turn: TurnRow, action: Action, saved: Saved
    ) -> TurnOutcome:
        row, state = saved
        player = self.svc.identities.get_player(action.player_id)
        if state.ended:
            return self._notice("saves.branch_ended")
        if not self.may_branch(player):
            return self._notice("saves.branch_plan")
        new_id = campaign_id_for(turn)
        if store.campaign(new_id) is None:  # asked once, however often this turn is played
            open_now = [s for s in self.stories(store) if not s[1].ended]
            if len(open_now) >= max(1, self.keep(player)):
                return self._notice("saves.full", n=max(1, self.keep(player)))
            suffix = self._t("saves.branch_suffix")
            if not state.title.endswith(suffix):
                state.title = f"{state.title}{suffix}"
            if store.active_campaign_id() == row.id:
                self.put_aside(store)  # so that dice still waiting are copied with it
            store.copy_campaign(row.id, new_id, dump_state(state))
        self._switch(store, new_id)
        fresh = store.campaign(new_id)
        assert fresh is not None
        state = load_state(fresh.state)
        said = look_reply(state, self.svc.strings, self._t("saves.branched", title=state.title))
        reply = self.e.stepping(said, action, state, new_id)
        return TurnOutcome(Reply(**{**reply.__dict__, "pin": quest_text(state)}))

    # -- taking it away ------------------------------------------------------------------------

    def _export(self, store: TableStore, action: Action, saved: Saved) -> TurnOutcome:
        row, state = saved
        if action.platform not in self.e.documents:
            # Nowhere to hand a file to: say the chronicle here instead.
            return TurnOutcome(Reply(kind="notice", text=self.text(store, row, state),
                                     extra={"aside": True}))  # fmt: skip
        return TurnOutcome(
            Reply(kind="notice", text=self._t("saves.exporting", title=state.title),
                  extra={"aside": True}),
            outbox=[
                {
                    "kind": "job",
                    "job": EXPORT_JOB,
                    "priority": 4,
                    "payload": {
                        "campaign_id": row.id,
                        "platform": action.platform,
                        "chat": str(action.origin.get("chat_id") or ""),
                    },
                }
            ],
        )  # fmt: skip

    def text(self, store: TableStore, row: CampaignRow, state: CampaignState) -> str:
        spine = Spine.from_json(row.spine) if row.spine else None
        return chronicle_text(
            state, spine, store.journal_tail(row.id, limit=100_000), store.roll_log(row.id),
            self.svc.strings, when=row.updated_at,
        )  # fmt: skip

    def export_job(self, job: Job) -> None:
        """Hand the story over as a file, in the chat that asked for it."""
        payload = job.payload
        send = self.e.documents.get(str(payload.get("platform") or ""))
        chat = str(payload.get("chat") or "")
        if send is None or not chat or not job.table_id:
            return
        if not TableStore.exists(self.svc.config.home, job.table_id):
            return  # the table was deleted while the file was waiting to be made
        with TableStore(self.svc.config.home, job.table_id, self.svc.clock) as store:
            saved = self._find(store, str(payload.get("campaign_id") or ""))
            if saved is None:
                return
            row, state = saved
            words = self.text(store, row, state)
        send(chat, file_name(state.title), words.encode("utf-8"),
             self._t("saves.exported", title=state.title))  # fmt: skip

    # -- deleting one --------------------------------------------------------------------------

    def _ask_delete(self, saved: Saved) -> TurnOutcome:
        row, state = saved
        lines = [self._t("saves.delete_ask", title=state.title), self._t("saves.delete_what")]
        choices = [
            Choice(key=f"sv:dd:{row.id}", label=self._t("saves.delete_yes"), emoji="🗑"),
            Choice(key=f"sv:o:{row.id}", label=self._t("saves.delete_no"), emoji="📚"),
        ]
        return self._card(lines, choices)

    def _delete(self, store: TableStore, action: Action, saved: Saved) -> TurnOutcome:
        row, state = saved
        store.delete_campaign(row.id)
        return (
            self.shelf(store, action, self._t("saves.deleted", title=state.title))
            if (self.stories(store))
            else self._notice("saves.deleted_last", title=state.title)
        )
