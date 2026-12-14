"""The counter: everything a player can ask of the game that is not the story.

Telling the maker something, reporting a scene, asking for help, reading the terms,
rating a story, deleting their data. None of it calls a model, and all of it is answered
in words from the text catalogue.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from paracosm.api.sessions import Sessions
from paracosm.app import Services
from paracosm.billing.sales import STORES
from paracosm.community import legal
from paracosm.community.desk import DESK_NOTIFY_JOB
from paracosm.community.jam import Jam
from paracosm.community.loop import away_until, day_name
from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.jobs import Job
from paracosm.core.outcome import TurnOutcome
from paracosm.game.models import load_state
from paracosm.store.tables import TableStore

AWAITING = "awaiting"
NOTE_KINDS = {"feedback": "feedback", "support": "support", "payment": "payment"}
COMMANDS = {"feedback": "feedback", "support": "support", "paysupport": "payment"}
RATINGS = {"3": ("Loved it", "👍"), "2": ("It was fine", "👌"), "1": ("Not for me", "👎")}
RATING_NOTE = "rating_note"
FORGET_JOB = "forget"
LEGAL_JOB = "legal_file"  # send one of the terms and notices, whole, as a file
LEGAL_UNDER = {"terms": ("terms", "content", "refunds"), "privacy": ("privacy",)}
MAX_SCENE_IN_REPORT = 1500

__all__ = ["DESK_NOTIFY_JOB", "FORGET_JOB", "LEGAL_JOB", "Counter"]


class Counter:
    def __init__(self, services: Services) -> None:
        self.svc = services
        # Whether a file can be handed to a player on a platform. The engine says.
        self.sends_files: Callable[[str], bool] = lambda platform: False
        # What else holds something of a player's, and lets go of it when their account
        # is deleted. Whatever is installed on the engine adds itself here.
        self.also_forget: list[Callable[[str], None]] = []

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values)))

    @staticmethod
    def _notify(item_id: str) -> dict[str, Any]:
        """Tell the maker, after this turn has been shown to the player."""
        return {"kind": "job", "job": DESK_NOTIFY_JOB, "payload": {"item_id": item_id}}

    def story_context(self, store: TableStore) -> dict[str, Any]:
        """Where a note came from: the story and the moment, never the words of the scene."""
        campaign = store.campaign()
        if campaign is None:
            return {}
        state = load_state(campaign.state)
        context: dict[str, Any] = {
            "world": state.world_id or "custom", "title": state.title, "form": state.form,
            "rating": state.settings.rating, "turn": state.turn, "chapter": state.chapter + 1,
        }  # fmt: skip
        if state.ended:
            context["ending"] = state.ending_id
        return context

    def money_context(self, player_id: str) -> dict[str, Any]:
        """What the maker needs beside a payment question: the plan, and the charge to
        name if it is to be given back."""
        sales = self.svc.sales
        context: dict[str, Any] = {}
        plan = sales.current(player_id)
        if plan is not None:
            context["plan"] = f"{self.svc.catalogue.name(plan.product)} ({plan.status})"
        paid = sales.payments(player_id)
        if paid:
            last = paid[-1]
            context["last charge"] = f"{last.charge_id}, {last.stars} Stars"
            context["payments"] = len(paid)
        return context

    def waiting_for_a_note(self, store: TableStore) -> bool:
        return (store.meta_get(AWAITING) or "") in (*NOTE_KINDS, RATING_NOTE)

    # -- commands ---------------------------------------------------------------------------

    def command(self, store: TableStore, action: Action, name: str) -> TurnOutcome | None:
        if name in COMMANDS:
            kind, text = COMMANDS[name], action.text.strip()
            if text:
                return self._file(store, action, kind, text)
            store.meta_set(AWAITING, kind)
            return self._notice({"feedback": "feedback.ask", "support": "support.ask",
                                 "payment": "support.ask_payment"}[kind])  # fmt: skip
        if name == "report":
            campaign = store.campaign()
            if campaign is None or not load_state(campaign.state).scene.last_narration:
                return self._notice("report.nothing")
            choices = (
                Choice(key="report:with", label=self._t("report.with_scene"), emoji="📎"),
                Choice(key="report:without", label=self._t("report.without"), emoji="✉️"),
            )
            # Asked beside the story: the scene keeps its buttons while this is answered.
            return TurnOutcome(
                Reply(kind="card", text=self._t("report.ask"), choices=choices,
                      extra={"aside": True})
            )  # fmt: skip
        if name in ("terms", "privacy"):
            link = str(self.svc.config.section("links").get(name, "")).strip()
            text = self._t(f"legal.{name}")
            if link:
                text += "\n\n" + self._t("legal.full_text", link=link)
            # In a player's own chat the whole text is one tap away, as a file. Nothing
            # needs to be published anywhere for a player to read all of it.
            table = self.svc.identities.get_table(action.table_id)
            alone = table is not None and table.kind == "private"
            files = tuple(
                Choice(key=f"legal:{doc}", label=self._t(f"legal.doc_{doc}"), emoji="📄")
                for doc in LEGAL_UNDER[name]
                if alone and self.sends_files(action.platform)
                and legal.markdown(doc, self.svc.config) is not None
            )  # fmt: skip
            if not files:
                return TurnOutcome(Reply(kind="notice", text=text))
            return TurnOutcome(Reply(kind="card", text=text, choices=files, extra={"aside": True}))
        if name == "deletemydata":
            choices = (
                Choice(key="delete:yes", label=self._t("delete.yes"), emoji="🗑"),
                Choice(key="delete:no", label=self._t("delete.no"), emoji="📚"),
            )
            text = self._t("delete.ask")
            held = self.svc.sales.current(action.player_id)
            if held is not None and held.platform in STORES:
                # Only the buyer can end a plan the store renews. Say so before they go.
                text += "\n\n" + self._t("delete.ask_store")
            return TurnOutcome(Reply(kind="card", text=text, choices=choices))
        return None

    # -- a typed line that is a note, not a move ------------------------------------------------

    def typed(self, store: TableStore, action: Action, text: str) -> TurnOutcome | None:
        awaiting = store.meta_get(AWAITING) or ""
        if awaiting in NOTE_KINDS:
            store.meta_set(AWAITING, None)
            return self._file(store, action, NOTE_KINDS[awaiting], text)
        if awaiting == RATING_NOTE:
            store.meta_set(AWAITING, None)
            rated = json.loads(store.meta_get("rating_context") or "{}")
            return self._file(store, action, "feedback", text, extra=rated)
        return None

    def tapped(self, store: TableStore) -> None:
        """A tap means the player has moved on: a note they were asked for is let go."""
        if self.waiting_for_a_note(store):
            store.meta_set(AWAITING, None)

    def _file(
        self, store: TableStore, action: Action, kind: str, text: str,
        extra: dict[str, Any] | None = None,
    ) -> TurnOutcome:  # fmt: skip
        context = {**self.story_context(store), **(extra or {})}
        if kind == "payment":
            context.update(self.money_context(action.player_id))
        item = self.svc.desk.open(
            kind, player_id=action.player_id, table_id=action.table_id, text=text, context=context
        )
        self.svc.events.log(
            "feedback.note", player_id=action.player_id, table_id=action.table_id, kind=kind
        )
        key = {"feedback": "feedback.thanks", "support": "support.received",
               "payment": "support.received_payment"}[kind]  # fmt: skip
        outcome = self._notice(key)
        back = away_until(self.svc)
        if back is not None and kind != "payment":
            # Said plainly, so that silence is not taken for being ignored. A question
            # about money keeps its own deadline whoever is away.
            words = self._t(key) + "\n\n" + self._t("support.away", day=day_name(back))
            outcome = TurnOutcome(Reply(kind="notice", text=words, extra={"aside": True}))
        outcome.outbox.append(self._notify(item.id))
        return outcome

    # -- buttons ------------------------------------------------------------------------------

    def rating_choices(self) -> tuple[Choice, ...]:
        return tuple(Choice(key=f"rate:{v}", label=label, emoji=emoji)
                     for v, (label, emoji) in RATINGS.items())  # fmt: skip

    def menu(self, store: TableStore, action: Action, key: str) -> TurnOutcome | None:
        if key.startswith("rate:") and key.split(":", 1)[1] in RATINGS:
            return self._rate(store, action, key.split(":", 1)[1])
        if key in ("report:with", "report:without"):
            return self._report(store, action, with_scene=key == "report:with")
        if key.startswith("legal:") and key.split(":", 1)[1] in legal.DOCS:
            if not self.sends_files(action.platform):
                return None
            outcome = TurnOutcome(
                Reply(kind="notice", text=self._t("legal.sending"), extra={"aside": True})
            )
            outcome.outbox.append({
                "kind": "job", "job": LEGAL_JOB, "priority": 4,
                "payload": {"doc": key.split(":", 1)[1], "platform": action.platform,
                            "chat": str(action.origin.get("chat_id") or "")},
            })  # fmt: skip
            return outcome
        if key == "delete:no":
            return self._notice("delete.kept")
        if key == "delete:yes":
            # ``open`` tells the app to clear what it keeps on the device.
            outcome = TurnOutcome(
                Reply(kind="notice", text=self._t("delete.done"), extra={"open": "deleted"})
            )
            outcome.outbox.append(
                {"kind": "job", "job": FORGET_JOB, "payload": {"player_id": action.player_id}}
            )
            return outcome
        return None

    def _rate(self, store: TableStore, action: Action, value: str) -> TurnOutcome:
        campaign = store.campaign()
        context = self.story_context(store)
        marker = f"rated:{campaign.id}" if campaign else "rated:none"
        if store.meta_get(marker) is None:
            # One rating a story: a second tap changes nothing in the count.
            store.meta_set(marker, value)
            self.svc.events.log(
                "feedback.rating", player_id=action.player_id, table_id=action.table_id,
                value=int(value), world=context.get("world"), ending=context.get("ending"),
                form=context.get("form"),
            )  # fmt: skip
        store.meta_set("rating_context", json.dumps({"rating": int(value)}))
        store.meta_set(AWAITING, RATING_NOTE)
        choices = (
            Choice(key="continue", label=self._t("ending.continue"), emoji="➡️"),
            Choice(key="new", label=self._t("ending.again"), emoji="📖"),
        )
        return TurnOutcome(Reply(kind="notice", text=self._t("feedback.rated"), choices=choices))

    def _report(self, store: TableStore, action: Action, *, with_scene: bool) -> TurnOutcome:
        campaign = store.campaign()
        if campaign is None:
            return self._notice("report.nothing")
        state = load_state(campaign.state)
        context = self.story_context(store)
        last = store.journal_tail(campaign.id, limit=1)
        if with_scene:
            # Only with the player's say-so does a scene leave their table.
            context["scene"] = state.scene.last_narration[:MAX_SCENE_IN_REPORT]
            context["action"] = str(last[-1].get("intent", "")) if last else ""
        item = self.svc.desk.open(
            "report", player_id=action.player_id, table_id=action.table_id, context=context
        )
        self.svc.events.log(
            "report.turn", player_id=action.player_id, table_id=action.table_id,
            world=context.get("world"), attached=with_scene,
        )  # fmt: skip
        outcome = self._notice("report.thanks")
        outcome.outbox.append(self._notify(item.id))
        return outcome

    # -- deleting a player's data, after their last message has been answered -------------------

    def forget_job(self, job: Job) -> None:
        """Delete a player's stories, what they told the desk, and what ties them to a person."""
        svc = self.svc
        player_id = str(job.payload["player_id"])
        player = svc.identities.get_player(player_id)
        if player is None:
            return
        for table_id in svc.identities.private_tables_of(player_id):

            def destroy(table_id: str = table_id) -> bool:
                TableStore.destroy(svc.config.home, table_id)
                return True

            # Behind anything that table is still doing, and never beside it.
            svc.queues.submit(table_id, destroy).result(timeout=60)
            svc.identities.drop_table(table_id)
        svc.desk.forget_player(player_id)
        svc.board.forget_player(player_id)  # their votes go; the items are the maker's
        Jam(svc.db, svc.clock).forget_player(player_id)
        svc.passport.forget_player(player_id)  # stamps and keepsakes go; cards lose their name
        svc.daily.forget_player(player_id)
        Sessions(svc.db, svc.clock).end_all(player_id)  # and the app is signed out
        svc.sales.forget(player_id)  # a deleted account must not be charged again
        for forget in self.also_forget:
            forget(player_id)  # a scene held at the video vendor is ended, and its rows go
        if player.status in ("restricted", "blocked"):
            # A closed account stays closed: only a scrambled marker of the id is kept.
            reason = svc.flags.get(player_id, "restricted_for") or player.status
            svc.identities.remember_closed(player_id, reason)
        svc.identities.forget_player(player_id)
        svc.events.log("player.deleted", player_id=player_id)
