"""The Telegram front end: updates in, actions out.

It runs on the poller's thread and must return quickly, so it only looks up who is
acting, asks the gate, and queues the work behind the table's other turns.
"""

from __future__ import annotations

from typing import Any

from paracosm.app import Services
from paracosm.core.actions import Action
from paracosm.core.engine import Engine
from paracosm.telegram.client import Bot, TelegramError, TelegramTimeout, TelegramUnreachable
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.poller import Inbox
from paracosm.telegram.router import Routed, route

PLATFORM = "telegram"
REFUSAL_REPEAT_SECONDS = 300.0  # how often a closed-door notice may repeat in one chat


class TelegramFrontend:
    def __init__(
        self,
        services: Services,
        engine: Engine,
        bot: Bot,
        deliverer: TelegramDeliverer,
        me: dict[str, Any] | None = None,
    ) -> None:
        self.svc = services
        self.engine = engine
        self.bot = bot
        self.deliverer = deliverer
        self.inbox = Inbox(services.db, services.clock)
        self.me = me or bot.get_me()
        self._refused_at: dict[int, float] = {}
        engine.register(PLATFORM, deliverer)

    def on_update(self, update: dict[str, Any]) -> None:
        update_id = int(update["update_id"])
        routed = route(update, bot_id=int(self.me["id"]), bot_username=str(self.me["username"]))
        if routed.kind == "drop":
            self.inbox.done(update_id)
        elif routed.kind == "service":
            self._service(routed)
            self.inbox.done(update_id)
        elif routed.kind == "fast":
            self._fast(routed)
            self.inbox.done(update_id)
        else:
            self._action(routed, update_id)

    # -- actions -----------------------------------------------------------------------------

    def _action(self, routed: Routed, update_id: int) -> None:
        assert routed.chat_id is not None and routed.user_id is not None
        ids = self.svc.identities
        player = ids.player_for(PLATFORM, routed.user_id, display_name=routed.user_name)
        kind = "group" if routed.is_group else "private"
        table = ids.table_for(
            PLATFORM, routed.chat_id, kind, host_player_id=None if routed.is_group else player.id
        )
        verdict = self.svc.gate.admit(
            platform=PLATFORM,
            player=player,
            user_external_id=routed.user_id,
            chat_external_id=routed.chat_id,
        )
        if not verdict.allowed:
            self.svc.events.log(
                verdict.event or "access.denied", player_id=player.id, table_id=table.id,
                reason=verdict.reason,
            )  # fmt: skip
            # Someone the doors are closed to is still a person: a message that sounds like
            # a crisis gets the crisis answer, whoever sent it.
            crisis = self.engine.guard.crisis_text(routed.text or "")
            if crisis is not None and not routed.is_group:
                self.svc.events.log("safety.crisis", player_id=player.id, table_id=table.id,
                                    where="gate")  # fmt: skip
                self._say(routed, table.id, crisis, update_id)
                return
            self._refuse(routed, table.id, verdict.reason, update_id)
            return
        origin: dict[str, Any] = {"chat_id": routed.chat_id, "user_id": routed.user_id}
        if routed.data.get("callback_id"):
            origin["callback_id"] = routed.data["callback_id"]
        if routed.data.get("message_id") is not None:
            origin["message_id"] = routed.data["message_id"]
        action = Action(
            id=f"tg:{update_id}",
            platform=PLATFORM,
            player_id=player.id,
            table_id=table.id,
            kind=routed.action_kind or "typed",
            text=routed.text,
            data=dict(routed.data),
            received_at=self.svc.clock.now(),
            origin=origin,
        )
        self.engine.submit(action, on_done=lambda: self.inbox.done(update_id))

    def _say(self, routed: Routed, table_id: str, text: str, update_id: int) -> None:
        """Send one plain message to a chat, behind anything already queued for it."""
        chat_id = int(routed.chat_id or 0)

        def send() -> bool:
            self.deliverer.notice(chat_id, text)
            self.inbox.done(update_id)
            return True

        self.svc.queues.submit(table_id, send)

    def _refuse(self, routed: Routed, table_id: str, reason: str, update_id: int) -> None:
        """Answer a refused player, at most once every few minutes per chat."""
        chat_id = int(routed.chat_id or 0)
        now = self.svc.clock.now()
        callback_id = routed.data.get("callback_id")
        recently = (
            now - self._refused_at.get(chat_id, -REFUSAL_REPEAT_SECONDS) < REFUSAL_REPEAT_SECONDS
        )
        text = self.svc.strings.t(reason)

        def answer() -> bool:
            if callback_id:
                try:
                    self.bot.answer_callback(str(callback_id), text)
                except (TelegramError, TelegramTimeout, TelegramUnreachable):
                    pass
            elif not recently:
                self.deliverer.notice(chat_id, text)
            self.inbox.done(update_id)
            return True

        if not recently and not callback_id:
            self._refused_at[chat_id] = now
        self.svc.queues.submit(table_id, answer)

    # -- service and fast paths --------------------------------------------------------------

    def _service(self, routed: Routed) -> None:
        if routed.reason == "migrate":
            self.svc.identities.migrate_table(PLATFORM, routed.data["old"], routed.data["new"])

    def _fast(self, routed: Routed) -> None:
        """Updates that must be answered at once and never wait behind a turn."""
        if routed.reason == "pre_checkout":
            query = routed.data.get("query") or {}
            try:
                # Payments are built in the money milestone. Until then every checkout is
                # refused, so nothing can be bought by accident.
                self.bot.client.call(
                    "answerPreCheckoutQuery",
                    {
                        "pre_checkout_query_id": query.get("id"),
                        "ok": False,
                        "error_message": self.svc.strings.t("system.maintenance"),
                    },
                    timeout=8.0,
                )
            except (TelegramError, TelegramTimeout, TelegramUnreachable):
                pass
