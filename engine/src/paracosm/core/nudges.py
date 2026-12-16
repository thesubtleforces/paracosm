"""A reminder that a story is waiting. Asked for, rare, and easy to stop.

The game speaks first only to a player who asked it to, only in their own chat, only
about a story of theirs that is unfinished, and never more than these limits allow:

- not until a story has been left alone for ``after_days``;
- not again for ``again_days`` after that;
- three times at most, and then nothing until the player comes back by themselves;
- never beside a hard moment, to a closed account, or during maintenance.

A reminder is one of the game's own lines, chosen by code. No model writes it, and it
changes nothing in the story: the world waits for its player.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.commons import REMINDER, UNASKED_JOB
from paracosm.core.outcome import TurnOutcome
from paracosm.game.models import CampaignState
from paracosm.game.pacing import status_line
from paracosm.store.tables import CampaignRow, TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

NUDGE = "nudge"  # the game's own move: a reminder
WANTS = "nudges"  # player flag: "1" when they asked to be reminded
LAST = "nudge_last"  # player flag: when the last reminder was sent
COUNT = "nudge_count"  # player flag: reminders sent since the player last acted
SWEPT = "nudges:last_day"
DAY = 86_400.0


class Nudges:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc
        section = self.svc.config.section("nudges")
        self.after_days = float(section.get("after_days", 5))
        self.again_days = float(section.get("again_days", 5))
        self.most = int(section.get("most", 3))
        self.hour_utc = int(section.get("hour_utc", 17))

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    # -- asking and stopping -------------------------------------------------------------------

    def wants(self, player_id: str) -> bool:
        return self.svc.flags.is_on(player_id, WANTS)

    def set(self, player_id: str, on: bool) -> None:
        self.svc.flags.set(player_id, WANTS, "1" if on else "0")
        if not on:
            self.svc.flags.clear(player_id, COUNT)

    # -- who is due one ------------------------------------------------------------------------

    def _number(self, player_id: str, flag: str) -> float:
        try:
            return float(self.svc.flags.get(player_id, flag) or 0)
        except ValueError:
            return 0.0

    def due(self) -> list[tuple[str, str]]:
        """(table, player) for every player who is owed a reminder now."""
        svc = self.svc
        now = svc.clock.now()
        if svc.switches.get("maintenance"):
            return []
        rows = svc.db.query(
            "SELECT t.id AS table_id, t.host_player_id AS player_id, MAX(e.ts) AS last "
            "FROM game_tables t "
            "JOIN player_flags f ON f.player_id = t.host_player_id AND f.flag = ? "
            "AND f.value = '1' "
            "JOIN players p ON p.id = t.host_player_id AND p.status = 'active' "
            "JOIN events e ON e.table_id = t.id AND e.name = 'turn.accepted' "
            "AND e.player_id = t.host_player_id "
            "WHERE t.kind != 'group' GROUP BY t.id, t.host_player_id HAVING MAX(e.ts) < ?",
            (WANTS, now - self.after_days * DAY),
        )
        found = []
        for row in rows:
            player_id, last_seen = str(row["player_id"]), float(row["last"])
            if row["table_id"] is None or self.e.guard.quiet(player_id):
                continue
            last = self._number(player_id, LAST)
            answered = last_seen > last  # they have played since the last reminder
            count = 0 if answered else int(self._number(player_id, COUNT))
            if count >= self.most or now - last < self.again_days * DAY:
                continue
            if not self._has_story(str(row["table_id"])):
                # Nothing of theirs is waiting. Look again in a while, not every day.
                svc.flags.set(player_id, LAST, f"{now:.0f}")
                continue
            found.append((str(row["table_id"]), player_id))
        return found

    def _has_story(self, table_id: str) -> bool:
        """A look at a table's shelf from outside its queue. It only reads."""
        if not TableStore.exists(self.svc.config.home, table_id):
            return False
        with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
            return self.waiting(store) is not None

    def sweep(self) -> int:
        """Once a day, from ``hour_utc`` on: queue a reminder for everyone who is due one."""
        now = datetime.fromtimestamp(self.svc.clock.now(), tz=UTC)
        today = now.strftime("%Y-%m-%d")
        if now.hour < self.hour_utc or self.svc.db.kv_get(SWEPT) == today:
            return 0
        self.svc.db.kv_set(SWEPT, today)
        due = self.due()
        for table_id, _ in due:
            self.e.system_action(table_id, NUDGE, key=f"nudge:{table_id}:{today}")
        return len(due)

    # -- inside the table's own turn -----------------------------------------------------------

    def waiting(self, store: TableStore) -> tuple[CampaignRow, CampaignState] | None:
        """The unfinished story to speak of: the one open, or the one last put aside."""
        for row, state in self.e.shelf.stories(store):
            if not state.ended:
                return row, state
        return None

    def worth_saying(self, store: TableStore, action: Action) -> bool:
        player = self.svc.identities.get_player(action.player_id)
        return (
            player is not None
            and player.status == "active"
            and self.wants(player.id)
            and not self.e.guard.quiet(player.id)
            and self.waiting(store) is not None
        )

    def remind(self, store: TableStore, action: Action) -> TurnOutcome:
        found = self.waiting(store)
        if found is None or not self.worth_saying(store, action):
            return TurnOutcome(Reply(kind="none", text=""))
        row, state = found
        player_id = action.player_id
        last = self._number(player_id, LAST)
        seen = self.svc.db.scalar(
            "SELECT MAX(ts) FROM events WHERE name = 'turn.accepted' AND player_id = ?",
            (player_id,),
        )
        count = 0 if float(seen or 0) > last else int(self._number(player_id, COUNT))
        count += 1
        self.svc.flags.set(player_id, COUNT, str(count))
        self.svc.flags.set(player_id, LAST, f"{self.svc.clock.now():.0f}")
        final = count >= self.most
        key = "nudge.last" if final else ("nudge.first" if count == 1 else "nudge.again")
        lines = [self._t(key, title=state.title)]
        where = status_line(state)
        if where and not final:
            lines.append(where)
        choices = [
            Choice(key=f"sv:r:{row.id}", label=self._t("saves.resume"), emoji="▶️"),
            Choice(key="nudges:off", label=self._t("nudge.stop"), emoji="🔕"),
        ]
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=tuple(choices),
                  extra={"aside": True}),
            # Once the card is at the table: a front end that nobody is looking at may
            # tell the player's phone that there is one.
            outbox=[{"kind": "job", "job": UNASKED_JOB,
                     "payload": {"player_id": player_id, "what": REMINDER}}],
        )  # fmt: skip
