"""Shared scaffolding for engine tests: an engine on scripted models and a fake Telegram."""

from __future__ import annotations

import html
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from paracosm.app import Services
from paracosm.core.engine import Engine
from paracosm.core.jobs import JobRunner
from paracosm.game.demo import demo_library
from paracosm.game.mechanics import Dice
from paracosm.game.models import CampaignState, load_state
from paracosm.game.worlds import WorldLibrary
from paracosm.llm.base import LLM
from paracosm.llm.fakes import scripted_models
from paracosm.llm.roles import ModelRouter
from paracosm.store.tables import TableStore
from paracosm.telegram.client import Bot
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.fake import FakeMessage, FakeTelegram
from paracosm.telegram.frontend import TelegramFrontend
from paracosm.telegram.poller import Poller
from paracosm.telegram.sender import PacedSender

ROLES = ("referee", "narrator", "planner")


class FixedDice(Dice):
    """Dice that return a prepared sequence, then fall back to a seeded generator."""

    def __init__(self, values: Sequence[int] = (), seed: int = 1) -> None:
        super().__init__(random.Random(seed))
        self.values = list(values)
        self.rolled: list[tuple[int, int]] = []

    def d(self, sides: int) -> int:
        value = self.values.pop(0) if self.values else super().d(sides)
        value = max(1, min(sides, value))
        self.rolled.append((sides, value))
        return value


def make_router(
    services: Services,
    models: Mapping[str, LLM] | None = None,
    chain: Sequence[str] | None = None,
) -> ModelRouter:
    if models is None:
        fake = scripted_models()
        models = {fake.name: fake}
    names = list(chain or models)
    routes = {role: {"default": names} for role in ROLES}
    return ModelRouter(models, routes, services.ledger, services.events)


def make_engine(
    services: Services,
    *,
    models: Mapping[str, LLM] | None = None,
    chain: Sequence[str] | None = None,
    dice: Dice | None = None,
    worlds: WorldLibrary | None = None,
) -> Engine:
    return Engine(
        services,
        make_router(services, models, chain),
        worlds or demo_library(),
        dice or FixedDice(seed=3),
    )


@dataclass
class Bench:
    """A fake Telegram wired to a real engine, driven one update at a time."""

    services: Services
    tg: FakeTelegram
    engine: Engine
    frontend: TelegramFrontend
    poller: Poller

    def pump(self, jobs: bool = True) -> None:
        """Deliver every waiting update and let every table finish its work."""
        while True:
            fresh = self.poller.poll_once(timeout=0)
            assert self.services.queues.join(timeout=20), "a table never finished its turn"
            if fresh == 0 and self.tg.pending_updates() == 0:
                break
        if jobs:
            self.run_jobs()

    def run_jobs(self) -> int:
        """Run background work that is due (for example writing the rest of a plan)."""
        ran = self.jobs.run_due()
        assert self.services.queues.join(timeout=20)
        return ran

    @property
    def jobs(self) -> JobRunner:
        return JobRunner(
            self.engine.jobs,
            {**self.engine.job_handlers(), **self.frontend.job_handlers()},
            on_failure=self.engine.stories.plan_failed,
        )

    def say(self, chat_id: int, user_id: int, text: str, **kw: Any) -> None:
        self.tg.user_says(chat_id, user_id, text, **kw)
        self.pump()

    def tap(self, chat_id: int, user_id: int, index: int = 0) -> None:
        self.tg.tap_button(chat_id, user_id, index)
        self.pump()

    def scenes(self, chat_id: int) -> list[FakeMessage]:
        """Bot messages that are scenes (they carry the story in a quote block)."""
        return [m for m in self.tg.bot_messages(chat_id) if "<blockquote>" in m.text]

    def last(self, chat_id: int) -> FakeMessage:
        message = self.tg.last_bot_message(chat_id)
        assert message is not None, "the bot never answered"
        return message

    def state(self, chat_id: int) -> CampaignState:
        table = self.services.identities.find_table("telegram", chat_id)
        assert table is not None
        with TableStore(self.services.config.home, table.id, self.services.clock) as store:
            campaign = store.campaign()
            assert campaign is not None, "no story is open at this table"
            return load_state(campaign.state)

    def state_or_none(self, chat_id: int) -> CampaignState | None:
        """The open story at a table, or None when there is none or it has ended."""
        table = self.services.identities.find_table("telegram", chat_id)
        if table is None:
            return None
        with TableStore(self.services.config.home, table.id, self.services.clock) as store:
            campaign = store.campaign()
            if campaign is None:
                return None
            state = load_state(campaign.state)
            return None if state.ended else state

    def store(self, chat_id: int) -> TableStore:
        table = self.services.identities.find_table("telegram", chat_id)
        assert table is not None
        return TableStore(self.services.config.home, table.id, self.services.clock)

    def restart(self, **engine_args: Any) -> Bench:
        """A new process over the same data: new engine, new front end, same Telegram."""
        return make_bench(self.services, tg=self.tg, **engine_args)

    def link(self, chat_id: int) -> str:
        """The address of the link button on the newest message that has one."""
        for message in reversed(self.tg.bot_messages(chat_id)):
            for found in message.buttons():
                if "url" in found:
                    return str(found["url"])
        raise AssertionError("no link button in this chat")

    def answer_who(self, chat_id: int, user_id: int, hero: int = 0) -> bool:
        """Someone who has finished a story is asked who they will be before the next one
        begins. If that is what was just asked, answer with the hero at that place.
        Returns whether it was."""
        asked = self.tg.last_bot_message(chat_id)
        if asked is None or not asked.text.startswith("🎭 Who will you be?"):
            return False
        self.tap(chat_id, user_id, hero)
        return True

    def tap_label(self, chat_id: int, user_id: int, label: str) -> None:
        """Tap the newest button whose words contain ``label``, or that of the newest
        choice whose words do."""
        for message in reversed(self.tg.bot_messages(chat_id)):
            found = button_for(message, label)
            if found is not None:
                self.tg.user_taps(chat_id, user_id, message.message_id, found["callback_data"])
                self.pump()
                return
        raise AssertionError(f"no button says {label!r}")


# A scene's choices are written out in its message, and their buttons carry a number and a
# sign: "<b>2 🔎</b> Search the keeper's quarters · 75%", over a button that reads "2 🔎".
_WRITTEN = re.compile(r"<b>(\d+)((?: [^<]*)?)</b> ([^<\n]*)")


def choices(message: FakeMessage) -> list[str]:
    """The choices a scene writes out, each as it reads: "2 🔎 Search the quarters · 75%"."""
    return [html.unescape("".join((key, sign, " ", said))) for key, sign, said in
            _WRITTEN.findall(message.text)]  # fmt: skip


def button_for(message: FakeMessage, label: str) -> dict[str, Any] | None:
    """The button whose own words contain ``label``, or the one under the choice that
    does: found as a reader finds it, by the number the two share."""
    live = [found for found in message.buttons() if "callback_data" in found]
    for found in live:
        if label in found["text"]:
            return found
    for said in choices(message):
        if label in said:
            number = said.split(" ", 1)[0]
            return next((b for b in live if b["text"].split(" ", 1)[0] == number), None)
    return None


def as_read(text: str) -> str:
    """A chat message's words as its reader reads them: a date is Telegram's own tag in
    what the bot sends, and a day in words on the reader's screen."""
    return re.sub(r"</?tg-time[^>]*>", "", text)


def make_bench(
    services: Services,
    *,
    tg: FakeTelegram | None = None,
    allow: Sequence[int] = (),
    confirmed: Sequence[int] = (),
    plans: bool = False,
    **engine_args: Any,
) -> Bench:
    """``confirmed`` are users who have already begun a story once, and so have confirmed
    their age: tests about anything else start from there. ``plans`` puts the price list
    in charge of who may do what, as the running bot does."""
    tg = tg or FakeTelegram(services.clock)
    for external_id in confirmed:
        player = services.identities.player_for("telegram", external_id)
        services.identities.confirm_age(player.id, services.config.terms_version)
    engine = make_engine(services, **engine_args)
    if plans:
        services.entitlements.install(engine)
    sender = PacedSender(tg, services.clock)
    deliverer = TelegramDeliverer(sender, services.strings, services.events)
    frontend = TelegramFrontend(services, engine, Bot(tg), deliverer)
    poller = Poller(
        Bot(tg), services.db, frontend.on_update, clock=services.clock, wanted=frontend.wanted
    )
    for external_id in allow:
        services.identities.allow("telegram", external_id)
    return Bench(services, tg, engine, frontend, poller)
