"""Today's chapter: opening it, one go each, and how everyone chose.

The Daily is free for everyone and is played like any other story, only shorter: one
chapter of a few turns, with the same hero for every player. What sets it apart is what
happens around it. A player gets one go a day. When they finish they are shown how
everyone else's go ended, and the ending most players reach is where tomorrow's chapter
opens from.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from paracosm.community.daily import Day, Play
from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.outcome import TurnOutcome
from paracosm.core.stories import campaign_id_for
from paracosm.game.models import dump_state
from paracosm.game.pacing import quest_text
from paracosm.game.verbs import look_reply
from paracosm.store.tables import TableStore, TurnRow

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

DAILY = "daily"  # the command, the button, the start code, the story's length, the switch
FORM = "daily"
MIN_TALLY = 5  # fewer finishers than this and the shares are not shown: they say too little


def day_number(day: str) -> int:
    return int(day.replace("-", ""))


def day_of(number: int) -> str:
    text = f"{int(number):08d}"
    return f"{text[:4]}-{text[4:6]}-{text[6:]}"


class DailyRoom:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    def on(self) -> bool:
        return bool(self.svc.switches.get(DAILY))

    # -- opening today's chapter ---------------------------------------------------------------

    def open(self, store: TableStore, turn: TurnRow, action: Action) -> TurnOutcome:
        svc = self.svc
        table = self.e.table_of(action)
        if table is not None and table.kind == "group":
            return self._notice("daily.private_only")
        today = svc.daily.today() if self.on() else None
        if today is None:
            return self._notice("daily.not_yet")
        mine = store.campaign(campaign_id_for(turn))  # this very turn began it, before a restart
        play = svc.daily.play(today.day, action.player_id)
        if play is not None and mine is None:
            return self._again(store, action, today, play)
        if mine is None and self.e._resting(action):
            return self._notice("access.free_play_paused")
        world, spine = today.entry.world, today.entry.spine
        if mine is None:
            self.e.shelf.put_aside(store)  # whatever was open is kept on the shelf
        campaign_id, state = self.e.stories.create(
            store, turn, action, world, spine, form=FORM, keepsake=False
        )
        state.notes[DAILY] = day_number(today.day)
        lead = self._lead(today)
        if today.canon and today.before is not None:
            # What most players did yesterday is where the narrator starts from too.
            ending = next((e for e in today.before.spine.endings if e.id == today.canon), None)
            if ending is not None and not state.recap:
                state.recap = self._t("daily.recap", title=ending.title, sketch=ending.sketch)
        store.meta_set(f"daily:{today.day}", campaign_id)
        svc.daily.begin(today.day, action.player_id)
        reply = self.e._opening_reply(state, world, action, lead=lead)
        return TurnOutcome(
            reply,
            campaign_id=campaign_id,
            state=dump_state(state),
            journal={"turn": 0, "summary": f"{world.title} begins."},
            outbox=[
                {"kind": "event", "name": "story.started",
                 "props": {"world": DAILY, "form": FORM}},
            ],
        )  # fmt: skip

    def _lead(self, today: Day) -> str:
        entry = today.entry
        head = self._t("daily.head", serial=entry.serial, n=entry.chapter)
        if today.before is None or not today.canon:
            return head
        written = entry.previously.get(today.canon)
        title = today.before.ending_title(today.canon)
        return head + " " + (written or self._t("daily.previously", title=title))

    def _again(self, store: TableStore, action: Action, today: Day, play: Play) -> TurnOutcome:
        """A second visit on the same day: the chapter where it was left, or how it went."""
        if play.finished:
            return self.tally_card(action, today.day, play.ending_id)
        campaign_id = store.meta_get(f"daily:{today.day}") or ""
        saved = self.e.shelf._find(store, campaign_id)
        if saved is None or saved[1].ended:
            return self._notice("daily.one_go")  # they deleted it: one go a day
        self.e.shelf._switch(store, campaign_id)
        reply = look_reply(saved[1], self.svc.strings, self._t("daily.back"))
        return TurnOutcome(Reply(**{**reply.__dict__, "pin": quest_text(saved[1])}))

    # -- when a player finishes it -------------------------------------------------------------

    def ended(self, action: Action, turn_id: str, stamp: dict[str, Any]) -> None:
        """Write down how this player's go ended, and queue the card that says how
        everyone's did. Asking again changes nothing."""
        day = day_of(int(stamp.get(DAILY) or 0))
        self.svc.daily.finish(day, action.player_id, str(stamp.get("ending") or ""))
        self.e.system_action(action.table_id, DAILY, key=f"daily:{turn_id}", data={"day": day})

    def card(self, action: Action) -> TurnOutcome:
        day = str(action.data.get("day") or "")
        play = self.svc.daily.play(day, action.player_id)
        if play is None or not play.finished:
            return TurnOutcome(Reply(kind="none", text=""))
        return self.tally_card(action, day, play.ending_id)

    def tally_card(self, action: Action, day: str, ending_id: str | None) -> TurnOutcome:
        svc = self.svc
        entry = svc.daily.entry_of(day)
        if entry is None:
            return self._notice("daily.not_yet")
        counts = svc.daily.tally(day)
        total = sum(n for _, n in counts)
        lines = [self._t("daily.head", serial=entry.serial, n=entry.chapter)]
        mine = entry.ending_title(ending_id)
        if mine:
            lines.append(self._t("daily.you", title=mine))
        lines.append("")
        if total >= MIN_TALLY:
            lines.append(self._t("daily.everyone", n=total))
            for ending, n in counts:
                share = round(100 * n / total)
                title = entry.ending_title(ending) or self._t("ending.title")
                lines.append(self._t("daily.share", share=share, title=title))
        else:
            lines.append(self._t("daily.early"))
        lines.extend(["", self._t("daily.tomorrow")])
        choices: list[Choice] = []
        link_for = self.e.start_links.get(action.platform)
        send = self.e.share_links.get(action.platform)
        if link_for is not None and send is not None:
            words = self._t("daily.words", serial=entry.serial)
            choices.append(Choice(key="share", label=self._t("share.send"), emoji="📣",
                                  url=send(link_for(DAILY), words)))  # fmt: skip
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=tuple(choices),
                  extra={"aside": True})
        )  # fmt: skip
