"""The drill: many chats at once, with things going wrong, and every reply checked.

In July one chat's campaign bled into another, scenes went out blank or twice, and a wipe
took another table's game. The drill plays many private chats and group tables at the
same time through the real engine and a fake Telegram, injects timeouts, model outages
and crashes in the middle of turns, restarts, and then checks every table and every chat:

- nothing one table wrote was ever shown in another chat, or stored in another table;
- every scene that was written was shown, exactly once, in the order it was written;
- nothing was left blank, and no turn was left unfinished;
- no turn's dice were rolled twice.

With ``--apps`` the chats are joined by installs of the app playing through the API,
with plans bought and refunded, notices from the store, and second phones joining an
account (``drill_app.py``). They are checked the same way, against the chats and against
each other.

It must also be able to fail. ``--break delivery`` sends some replies to the wrong chat,
as July's bug did, and the drill has to notice. ``--break storage`` points two tables at
one folder, and the engine itself has to refuse. ``--break feed`` has the API answer one
phone from another phone's table.

Time is sped up, so pacing, timers and time budgets all behave as they would, only
faster. Nothing is spent: the models are scripted, unless ``--real`` is given.
"""

from __future__ import annotations

import html
import random
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from paracosm.app import Services, build_services
from paracosm.config import load_config
from paracosm.core.engine import Engine
from paracosm.core.jobs import JobRunner
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.mechanics import Dice
from paracosm.game.models import Character
from paracosm.game.worlds import WorldLibrary
from paracosm.llm.base import LLM, FakeLLM, LLMError, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_planner, fake_referee
from paracosm.llm.registry import build_router
from paracosm.llm.roles import ModelRouter
from paracosm.store import tables as tables_module
from paracosm.store.tables import TableStore
from paracosm.telegram.client import Bot
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.fake import FakeMessage, FakeTelegram
from paracosm.telegram.frontend import TelegramFrontend
from paracosm.telegram.poller import Poller
from paracosm.telegram.sender import PacedSender
from paracosm.tools.drill_app import SETTINGS, AppSide
from paracosm.tools.drill_walk import SceneSide

PLATFORM = "telegram"
BREAKAGES = ("delivery", "storage", "feed", "pass")
SNIPPET = 64  # how much of a scene's opening words identifies it
CRASH_STEPS = ("accepted", "begun", "rolled", "played", "committed", "shown")
TELEGRAM_FAULTS = (
    ("sendMessage", "timeout_before"),
    ("sendMessage", "unreachable"),
    ("editMessageText", "timeout_after"),
    ("editMessageText", "timeout_before"),
    ("editMessageText", "flood:2"),
    ("answerCallbackQuery", "timeout_before"),
)
_CANARY_RE = re.compile(r"canary(\d+)x")
_CANARY_BYTES_RE = re.compile(rb"canary(\d+)x")
_SCENE_RE = re.compile(rf"<blockquote>(.{{1,{SNIPPET}}})", re.S)


def _plain_names(text: str) -> str:
    """A message as sent, without the bold a scene sets a new person's name in."""
    return text.replace("<b>", "").replace("</b>", "")


class ScaledClock:
    """Real time, run fast. Sleeping takes a fraction of the time asked for, and the
    clock moves on by all of it, so that waits, timers and budgets keep their proportions."""

    def __init__(self, speed: float = 50.0) -> None:
        self.speed = max(1.0, speed)
        self._t0 = time.monotonic()
        self._start = time.time()

    def monotonic(self) -> float:
        return (time.monotonic() - self._t0) * self.speed

    def now(self) -> float:
        return self._start + self.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds / self.speed)


class Crash(BaseException):
    """The process dies here. Not an Exception, so nothing in the engine catches it."""


@dataclass
class Chat:
    """One simulated chat: a private chat with one player, or a group with three."""

    chat_id: int
    players: list[int]
    group: bool = False
    host: int | None = None
    seated: set[int] = field(default_factory=set)
    paced: bool = False
    acted: int = 0  # story moves made here


@dataclass
class DrillReport:
    chats: int = 0
    groups: int = 0
    waves: int = 0
    turns: int = 0
    scenes: int = 0
    counted: int = 0  # scenes counted against a plan's allowance
    crashes: int = 0
    restarts: int = 0
    telegram_faults: int = 0
    model_faults: int = 0
    fallbacks: int = 0
    try_agains: int = 0
    stories_ended: int = 0
    chosen: int = 0  # times someone asked who they would be this time said who
    seconds: float = 0.0
    latency_p50: float = 0.0
    latency_p95: float = 0.0
    spent_usd: float = 0.0
    phones: int = 0  # installs of the app, playing through the API
    joined: int = 0  # of them, second phones that found their account
    purchases: int = 0
    refunds: int = 0
    notices: int = 0  # notices from the store that were listened to
    forged: int = 0  # and ones nobody signed, which were not
    scene_pages: int = 0  # pages that were handed, or made up, a link to a scene
    scene_runs: int = 0  # scenes started at the vendor
    scenes_played: int = 0
    scene_refusals: int = 0  # passes that opened nothing: made up, used, or raced and lost
    scene_seconds: int = 0  # what the vendor ran, by its own count
    vendor_faults: int = 0  # times the vendor was busy, or away
    models: dict[str, int] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations

    def render(self) -> str:
        lines = [
            f"{self.chats} chats ({self.groups} of them group tables), {self.waves} waves, "
            f"{self.turns} turns, {self.scenes} scenes written ({self.counted} counted against "
            f"a plan), {self.stories_ended} stories ended and {self.chosen} more begun by "
            f"someone asked who they would be, in {self.seconds:.0f} seconds",
            f"injected: {self.crashes} crashes mid-turn ({self.restarts} restarts), "
            f"{self.telegram_faults} Telegram faults, {self.model_faults} model outages "
            f"({self.fallbacks} fell back to the second model, {self.try_agains} asked the "
            "player to try again)",
            f"from a move to its reply, in game time: half within {self.latency_p50:.1f} "
            f"seconds, 95% within {self.latency_p95:.1f}",
        ]
        if self.phones:
            lines.insert(
                1,
                f"beside them, {self.phones} phones through the app ({self.joined} a second "
                f"phone on one account): {self.purchases} plans bought, {self.refunds} "
                f"refunded, {self.notices} notices from the store heard and {self.forged} "
                "forged ones refused",
            )
        if self.scene_pages:
            lines.insert(
                2 if self.phones else 1,
                f"and {self.scene_pages} pages with a link to a scene: {self.scene_runs} scenes "
                f"started at a stand-in for the video vendor ({self.scene_seconds} seconds by "
                f"its count), {self.scenes_played} played, {self.scene_refusals} links refused "
                f"(made up, used before, or raced), the vendor busy or away "
                f"{self.vendor_faults} times",
            )
        if self.spent_usd:
            used = ", ".join(f"{name} {calls}" for name, calls in sorted(self.models.items()))
            lines.append(f"real model calls: {used}; cost ${self.spent_usd:.4f}")
        if self.ok:
            lines.append(
                "PASSED: nothing crossed between tables, every scene was shown once and in "
                "order, nothing was left blank or unfinished, and no dice were rolled twice."
            )
            if self.phones:
                lines.append(
                    "        On the phones too, and the game's books say what the store's say."
                )
            if self.scene_pages:
                lines.append(
                    "        No link to a scene opened twice, none was left running, and the "
                    "game's seconds are the vendor's."
                )
        else:
            lines.append(f"FAILED: {len(self.violations)} problems")
            lines.extend(f"  - {v}" for v in self.violations[:25])
            if len(self.violations) > 25:
                lines.append(f"  ... and {len(self.violations) - 25} more")
        return "\n".join(lines)


def drill_library() -> WorldLibrary:
    """The demonstration story, with heroes enough for a table."""
    library = WorldLibrary()
    for world_id, title in (
        ("drowned-light", "The Drowned Light"),
        ("second-light", "The Far Light"),
    ):
        world = demo_world(world_id, title)
        world.cast.extend(
            [
                Character(
                    seat="a",
                    name="Ilse Brandt",
                    concept="a lamp-trimmer's daughter",
                    stats={"might": -1, "agility": 1, "wits": 1, "presence": 0, "spirit": 2},
                    hp=9,
                    hp_max=9,
                    inventory=["wick shears"],
                ),
                Character(
                    seat="a",
                    name="Dova Kesh",
                    concept="a travelling tinker",
                    stats={"might": 0, "agility": 2, "wits": 1, "presence": 1, "spirit": -1},
                    hp=10,
                    hp_max=10,
                    inventory=["roll of picks"],
                ),
            ]  # fmt: skip
        )
        library.add(world, demo_spine())
    return library


def snippet_of(text: str) -> str:
    """The start of a scene, as it appears in a message: enough to tell scenes apart."""
    return html.escape(text, quote=False)[:SNIPPET]


class Drill:
    def __init__(
        self,
        *,
        chats: int = 20,
        turns: int = 30,
        faults: bool = False,
        seed: int = 1,
        speed: float = 50.0,
        workers: int = 8,
        breakage: str = "",
        real: bool = False,
        line: str = "nightly",
        home: Path | None = None,
        say: Callable[[str], None] = print,
        apps: int = 0,
        scenes: int = 0,
    ) -> None:
        if breakage and breakage not in BREAKAGES:
            raise ValueError(f"unknown way to break isolation: {breakage}")
        if breakage == "feed" and apps < 2:
            raise ValueError("crossing two phones' feeds needs at least two phones (--apps)")
        if breakage == "pass" and scenes < 8:
            raise ValueError("honouring a pass twice needs scenes to step into (--scenes 8)")
        self.n_chats, self.turns, self.faults = max(1, chats), max(1, turns), faults
        self.rng = random.Random(seed)
        self.breakage, self.real, self.line, self.say = breakage, real, line, say
        self.clock = ScaledClock(1.0 if real else speed)
        self.home = Path(home) if home is not None else Path(tempfile.mkdtemp(prefix="drill-"))
        self.owns_home = home is None
        settings = None
        if apps > 0:
            # The app's own settings: no pages beside the API, and Sign in with Apple on.
            self.home.mkdir(parents=True, exist_ok=True)
            settings = self.home / "drill.toml"
            settings.write_text(SETTINGS, encoding="utf-8")
        config = replace(load_config(settings, home=self.home), workers=max(1, workers))
        self.svc: Services = build_services(config, self.clock)
        self.tg = FakeTelegram(self.clock)
        self.report = DrillReport()
        self.apps: AppSide | None = AppSide(self, apps) if apps > 0 else None
        self.report.phones = max(0, apps)
        self.scenes: SceneSide | None = SceneSide(self, scenes) if scenes > 0 else None
        self._planned = 0
        self.chats: list[Chat] = []
        self._lock = threading.Lock()
        self._crash_plan: dict[str, str] = {}
        self._model_rng = random.Random(seed + 1)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._restore_folder: Callable[..., Path] | None = None
        self._make_chats()
        self._start_engine()

    # -- setting up ---------------------------------------------------------------------------

    def _make_chats(self) -> None:
        groups = self.n_chats // 5  # one chat in five is a group table of three
        user = 10_000
        for index in range(self.n_chats):
            if index < groups:
                chat_id = -(50_000 + index)
                players = [user + 1, user + 2, user + 3]
                user += 3
                self.tg.add_group(chat_id, f"Table {index}")
                chat = Chat(chat_id, players, group=True)
            else:
                user += 1
                chat = Chat(user, [user])
            for player in chat.players:
                self.tg.add_user(player, f"P{player}")
                # The drill is about isolation, not about who may play: everyone is let in.
                made = self.svc.identities.player_for(PLATFORM, player)
                self.svc.identities.confirm_age(made.id, self.svc.config.terms_version)
            self.svc.identities.allow(PLATFORM, chat.chat_id)
            self.chats.append(chat)
        self.report.chats, self.report.groups = len(self.chats), groups

    def _models(self) -> ModelRouter:
        if self.real:
            return build_router(self.svc.ledger, self.svc.events)

        def narrator(request: LLMRequest) -> dict[str, Any]:
            with self._lock:
                wait = self._model_rng.uniform(0.8, 2.5)
                fail = self.faults and self._model_rng.random() < 0.06
            self.clock.sleep(wait)  # a model takes its time, and holds a worker while it does
            if fail:
                with self._lock:
                    self.report.model_faults += 1
                raise LLMError("server", "injected outage")
            out = fake_narrator(request)
            # Every scene starts with words no other scene has, so each can be told apart.
            mark = str(request.meta.get("turn_id", "")).split("_")[-1][:12]
            out["narration"] = f"Waymark {mark}. " + out["narration"]
            return out

        def backup(request: LLMRequest) -> dict[str, Any]:
            with self._lock:
                fail = self.faults and self._model_rng.random() < 0.15
            if fail:
                raise LLMError("timeout", "injected outage")
            out = fake_narrator(request)
            mark = str(request.meta.get("turn_id", "")).split("_")[-1][:12]
            out["narration"] = f"Waymark {mark}b. " + out["narration"]
            return out

        handlers = {"referee": fake_referee, "planner": fake_planner}
        models: dict[str, LLM] = {
            "fake": FakeLLM({**handlers, "narrator": narrator}, name="fake"),
            "backup": FakeLLM({**handlers, "narrator": backup}, name="backup"),
        }
        routes = {
            role: {"default": ["fake", "backup"]} for role in ("referee", "narrator", "planner")
        }
        return ModelRouter(models, routes, self.svc.ledger, self.svc.events)

    def _start_engine(self) -> None:
        """A process: an engine, a front end, a poll loop and background jobs."""
        self.engine = Engine(self.svc, self._models(), drill_library(), Dice(random.Random(7)))
        # The price list is in charge, as in the running bot: every scene is counted
        # against somebody's plan, and the count has to survive the same crashes.
        self.svc.entitlements.install(self.engine)
        if self.real:
            self.engine.spend_line = self.line
        self.engine.checkpoint = self._checkpoint
        self.sender = PacedSender(self.tg, self.clock)
        self.deliverer = TelegramDeliverer(self.sender, self.svc.strings, self.svc.events)
        self.frontend = TelegramFrontend(self.svc, self.engine, Bot(self.tg), self.deliverer)
        if self.apps is not None:
            self.apps.start(self.engine)  # the app's way in, on the same engine
        if self.scenes is not None:
            self.scenes.start(self.engine)  # scenes to step into, at a stand-in vendor
        self.poller = Poller(
            Bot(self.tg), self.svc.db, self.frontend.on_update, clock=self.clock,
            long_poll_seconds=1, wanted=self.frontend.wanted,
        )  # fmt: skip
        self.runner = JobRunner(
            self.engine.jobs,
            {**self.engine.job_handlers(), **self.frontend.job_handlers()},
            on_failure=self.engine.stories.plan_failed,
        )
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self.poller.run, args=(self._stop,), name="poll", daemon=True
        )
        self._thread.start()
        self.runner.start(workers=2, idle_seconds=0.02)

    def _stop_engine(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=30)
        if self.apps is not None:
            self.apps.stop()
        if self.scenes is not None:
            self.scenes.stop()
        self.runner.stop()
        self.svc.queues.join(timeout=60)

    def _restart(self) -> None:
        """Kill the process and start another over the same data."""
        self._stop_engine()
        with self._lock:
            self._crash_plan.clear()
        self._start_engine()
        self.engine.recover()
        self.poller.replay_pending()
        self.report.restarts += 1

    def _checkpoint(self, step: str) -> None:
        table = self.engine.acting_table()
        if self.apps is not None and table is not None and step == "begun":
            # A move has its place in the story and no scene yet. The app looks at just
            # such moments: it asks what is new a moment after every move.
            self.apps.look_mid_move(table)
        with self._lock:
            if table is None or self._crash_plan.get(table) != step:
                return
            del self._crash_plan[table]
        raise Crash(step)

    # -- breaking isolation on purpose ---------------------------------------------------------

    def _break(self) -> None:
        """Introduce the kind of fault July had, to show that the drill would catch it."""
        if self.breakage == "feed":
            assert self.apps is not None
            self.apps.break_feeds()
            return
        if self.breakage == "pass":
            assert self.scenes is not None
            self.scenes.break_passes()
            return
        solo = [c for c in self.chats if not c.group]
        if len(solo) < 2:
            raise ValueError("breaking isolation needs at least two private chats")
        a, b = solo[0], solo[1]
        table_a = self.svc.identities.find_table(PLATFORM, a.chat_id)
        table_b = self.svc.identities.find_table(PLATFORM, b.chat_id)
        if table_a is None or table_b is None:
            return
        if self.breakage == "delivery":
            finish = self.deliverer.finish

            def crossed(action: Any, seq: int, delivery: dict[str, Any], reply: Any) -> Any:
                if action.table_id == table_a.id and reply.kind == "scene":
                    # One table's scene, sent to another table's chat.
                    wrong = {k: v for k, v in delivery.items() if k != "message_id"}
                    return finish(action, seq, {**wrong, "chat_id": b.chat_id}, reply)
                return finish(action, seq, delivery, reply)

            self.deliverer.finish = crossed  # type: ignore[method-assign]
        elif self.breakage == "storage":
            real_folder = tables_module.table_folder
            self._restore_folder = real_folder

            def shared(home: Path, table_id: str) -> Path:
                # Two tables, one folder.
                return real_folder(home, table_a.id if table_id == table_b.id else table_id)

            tables_module.table_folder = shared

    def _unbreak(self) -> None:
        if self._restore_folder is not None:
            tables_module.table_folder = self._restore_folder
            self._restore_folder = None

    # -- what the simulated players do -----------------------------------------------------------

    def _newest(self, chat: Chat) -> list[FakeMessage]:
        return list(reversed(self.tg.bot_messages(chat.chat_id)))

    @staticmethod
    def _buttons(message: FakeMessage) -> list[dict[str, Any]]:
        return [b for b in message.buttons() if "callback_data" in b]

    def _tap(self, chat: Chat, user: int, message: FakeMessage, button: dict[str, Any]) -> str:
        update = self.tg.user_taps(chat.chat_id, user, message.message_id, button["callback_data"])
        return str(update["callback_query"]["id"])

    def _canary(self, user: int) -> str:
        return f"canary{user}x"

    def _act(self, chat: Chat) -> None:
        """One wave's worth of what the people in a chat do, judged from what they see."""
        rng = self.rng
        newest = self._newest(chat)
        if not newest:
            self.tg.user_says(chat.chat_id, chat.players[0], "/start")
            return
        with_buttons = next((m for m in newest if self._buttons(m)), None)
        if with_buttons is None:
            self.tg.user_says(chat.chat_id, chat.players[0], "/start")
            return
        buttons = self._buttons(with_buttons)
        texts = [b["text"] for b in buttons]
        retry = next((b for b in buttons if "Try again" in b["text"]), None)
        if retry is not None:
            self._tap(chat, rng.choice(chat.players), with_buttons, retry)
            return
        again = next((b for b in buttons if "Tell another story" in b["text"]), None)
        if again is not None:
            self._tap(chat, chat.host or chat.players[0], with_buttons, again)
            chat.seated.clear()
            chat.paced = False
            return
        if any("Begin the story" in t for t in texts):
            self._gather(chat, with_buttons, buttons)
            return
        digits = [b for b in buttons if b["text"][:1].isdigit()]
        if digits:
            self._move(chat, with_buttons, digits)
            return
        worlds = [b for b in buttons if "Light" in b["text"]]
        if worlds:
            chat.host = rng.choice(chat.players) if chat.group else chat.players[0]
            chat.seated = {chat.host}
            self._tap(chat, chat.host, with_buttons, rng.choice(worlds))
            return
        heroes = [b for b in buttons if b["text"].startswith("🎭")]
        if heroes and not chat.group:
            # Someone who has finished a story is asked who they will be this time.
            self._tap(chat, chat.players[0], with_buttons, rng.choice(heroes))
            self.report.chosen += 1
            return
        self.tg.user_says(chat.chat_id, chat.players[0], "/start")

    def _gather(self, chat: Chat, card: FakeMessage, buttons: list[dict[str, Any]]) -> None:
        """A group table before its story begins: seats, the pace, and the host's go."""
        host = chat.host or chat.players[0]
        waiting = [p for p in chat.players if p not in chat.seated]
        seats = [b for b in buttons if b["text"].startswith("🎭")]
        if waiting and seats:
            self._tap(chat, waiting[0], card, seats[0])
            chat.seated.add(waiting[0])
        elif not chat.paced:
            self.tg.user_says(chat.chat_id, host, "/pace live")
            chat.paced = True
        else:
            begin = next(b for b in buttons if "Begin the story" in b["text"])
            self._tap(chat, host, card, begin)

    def _move(self, chat: Chat, scene: FakeMessage, digits: list[dict[str, Any]]) -> None:
        rng = self.rng
        for user in chat.players:
            roll = rng.random()
            if chat.group and roll < 0.12 and not self.real:
                continue  # this player lets the round go by, and the round's clock closes it
            chat.acted += 1
            if roll < 0.35:
                words = f"I search for the {self._canary(user)} mark"
                reply_to = scene.message_id if chat.group else None
                self.tg.user_says(chat.chat_id, user, words, reply_to=reply_to)
            elif roll < 0.42 and not chat.group:
                self.tg.user_says(chat.chat_id, user, "/recap")
            elif roll < 0.50 and not chat.group:
                # A double tap: two taps of one button, before the first is answered.
                button = rng.choice(digits)
                self._tap(chat, user, scene, button)
                self._tap(chat, user, scene, button)
            else:
                self._tap(chat, user, scene, rng.choice(digits))

    # -- running --------------------------------------------------------------------------------

    def _due_jobs(self) -> int:
        return int(
            self.svc.db.scalar(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'running') AND run_at <= ?",
                (self.clock.now(),),
            )
            or 0
        )

    def _settle(self, timeout: float = 240.0) -> bool:
        """Wait until every update has been taken in and every table has gone quiet."""
        deadline = time.monotonic() + timeout
        quiet = 0
        while time.monotonic() < deadline:
            busy = self.tg.pending_updates() or self.svc.queues.busy() or self._due_jobs()
            busy = busy or (self.apps is not None and self.apps.busy())
            quiet = 0 if busy else quiet + 1
            if quiet >= 4:
                return True
            time.sleep(0.01)
        return False

    def _inject(self) -> None:
        """Before a wave: a few Telegram calls that will fail, and a few turns that will die."""
        rng = self.rng
        for _ in range(max(1, len(self.chats) // 6)):
            method, mode = rng.choice(TELEGRAM_FAULTS)
            self.tg.fail_next(method, mode)
            self.report.telegram_faults += 1
        for chat in rng.sample(self.chats, max(1, len(self.chats) // 8)):
            table = self.svc.identities.find_table(PLATFORM, chat.chat_id)
            if table is not None:
                with self._lock:
                    self._crash_plan[table.id] = rng.choice(CRASH_STEPS)
        if self.apps is not None:
            # And a few moves made on phones die half-way too.
            tables = sorted(self.apps.tables())
            for table_id in rng.sample(tables, min(len(tables), max(1, len(tables) // 6))):
                with self._lock:
                    self._crash_plan[table_id] = rng.choice(CRASH_STEPS)
        with self._lock:
            self._planned = len(self._crash_plan)

    def run(self) -> DrillReport:
        started = time.monotonic()
        report = self.report
        try:
            wave = 0
            # Enough waves for every chat to open a story and then make its moves.
            while wave < self.turns + 6 and (
                wave < 6
                or min(c.acted for c in self.chats) < self.turns * len(self.chats[0].players)
            ):
                wave += 1
                if self.breakage and wave == 5:
                    self._break()
                crashing = self.faults and wave > 3 and wave % 4 == 0
                if crashing:
                    self._inject()
                for chat in self.chats:
                    self._act(chat)
                if self.apps is not None:
                    self.apps.act(wave)
                if self.scenes is not None:
                    self.scenes.act(wave)
                if not self._settle():
                    report.violations.append(f"wave {wave}: the tables never went quiet")
                    break
                if crashing:
                    with self._lock:
                        report.crashes += self._planned - len(self._crash_plan)
                    self._restart()
                    if not self._settle():
                        report.violations.append(f"wave {wave}: no quiet after the restart")
                        break
                if any(c.group for c in self.chats) and not self.real:
                    # Let any round that is waiting on someone run out its (live) window.
                    self.clock.sleep(95)
                    self._settle()
                if wave % 10 == 0:
                    self.say(f"  wave {wave}: {time.monotonic() - started:.0f} seconds in")
            report.waves = wave
            if self.faults and not report.violations:
                self._restart()  # one last time, so that nothing is left half-done
                self._settle()
                self.clock.sleep(400)  # and long enough for any round to be tried again
                self._settle()
            if self.apps is not None and not report.violations:
                self.apps.finish()  # the store's last notices, and every phone's feed read
            if self.scenes is not None and not report.violations:
                self.scenes.finish()  # every scene that is open runs to its end
            self._stop_engine()
            self._unbreak()
            self.say(f"  played in {time.monotonic() - started:.0f} seconds; checking every reply")
            self._verify()
        finally:
            self._stop.set()
            self._unbreak()
            report.seconds = time.monotonic() - started
        return report

    # -- checking ---------------------------------------------------------------------------------

    def _check_table(
        self,
        name: str,
        table_id: str,
        own: set[str],
        seats: int,
        seen: set[str],
        told: set[str],
        latencies: list[float],
        moved: bool = False,
    ) -> list[tuple[int, str]] | None:
        """What one table's own store says of itself: nothing typed elsewhere, nothing
        unfinished, nothing out of sequence, no dice rolled twice. ``own`` is the words
        only its own players type. Returns its scenes as (turn, opening words), or None
        if the table cannot be opened at all."""
        report, home = self.report, self.svc.config.home
        folder = tables_module.table_folder(home, table_id)
        stored = b"".join(p.read_bytes() for p in sorted(folder.iterdir()) if p.is_file())
        held = {f"canary{m.decode()}x" for m in _CANARY_BYTES_RE.findall(stored)}
        if held - own:
            report.violations.append(f"table of {name} holds words typed at another table")
        try:
            store = TableStore(home, table_id, self.clock)
        except RuntimeError as exc:
            report.violations.append(f"{name}: its table cannot be opened ({exc})")
            return None
        scenes: list[tuple[int, str]] = []
        with store:
            open_turns = store.open_turns()
            if open_turns:
                report.violations.append(f"{name}: {len(open_turns)} turns were left unfinished")
            rows = store.db.query("SELECT * FROM turns ORDER BY seq")
            seqs = [int(r["seq"]) for r in rows]
            # A chat's turns are numbered with nothing left out. At a phone's table,
            # something the game said late is moved to the end, which leaves its old
            # place empty: there, no number is used twice and none is out of order.
            whole = seqs == list(range(1, len(seqs) + 1))
            if not (whole or (moved and seqs == sorted(set(seqs)) and seqs[:1] == [1])):
                report.violations.append(f"{name}: turns are out of sequence")
            report.turns += len(rows)
            for row in rows:
                turn = store.turn(row["id"])
                assert turn is not None
                # From the moment the move arrived, queueing included, to the moment
                # its reply could be read.
                shown_at = turn.delivery.get("shown_at")
                arrived = float(turn.action.get("received_at") or 0.0)
                if shown_at and arrived:
                    latencies.append(float(shown_at) - arrived)
                reply = turn.reply or {}
                marked = "Waymark" in str(reply.get("text", "")) or self.real
                if reply.get("kind") in ("scene", "ending") and marked and turn.work:
                    snippet = snippet_of(str(reply["text"]))
                    if snippet in seen:
                        report.violations.append("two turns wrote the same scene")
                    seen.add(snippet)
                    told.add(turn.id)
                    scenes.append((turn.seq, snippet))
                    report.scenes += 1
                    report.stories_ended += reply.get("kind") == "ending"
            for campaign in store.campaigns():
                rolled = [r["turn"] for r in store.roll_log(campaign.id)]
                if any(rolled.count(seq) > max(1, seats) for seq in set(rolled)):
                    report.violations.append(f"{name}: a turn's dice were rolled twice")
        return scenes

    def _verify(self) -> None:
        report, svc = self.report, self.svc
        home = svc.config.home
        owner_of: dict[str, int] = {}  # a scene's opening words -> the chat it belongs to
        seen: set[str] = set()  # every scene's opening words, at every table
        told: set[str] = set()  # the turns that told a scene
        order: dict[int, list[tuple[int, str]]] = {}
        latencies: list[float] = []
        canaries = {chat.chat_id: {self._canary(p) for p in chat.players} for chat in self.chats}

        for chat in self.chats:
            table = svc.identities.find_table(PLATFORM, chat.chat_id)
            if table is None or not TableStore.exists(home, table.id):
                report.violations.append(f"chat {chat.chat_id} has no table at all")
                continue
            scenes = self._check_table(
                f"chat {chat.chat_id}", table.id, canaries[chat.chat_id], len(chat.players),
                seen, told, latencies,
            )  # fmt: skip
            for seq, snippet in scenes or []:
                owner_of[snippet] = chat.chat_id
                order.setdefault(chat.chat_id, []).append((seq, snippet))

        # The phones' tables, by the same measure.
        written: dict[str, list[tuple[int, str]]] = {}
        phone_owner: dict[str, str] = {}
        for table_id, phones in (self.apps.tables() if self.apps is not None else {}).items():
            if not TableStore.exists(home, table_id):
                continue  # signed in, and never played
            own = {phone.canary for phone in phones}
            name = f"phone {phones[0].number}"
            written[table_id] = (
                self._check_table(name, table_id, own, 1, seen, told, latencies, moved=True) or []
            )
            for _, snippet in written[table_id]:
                phone_owner[snippet] = table_id

        # Where every scene was actually shown: one pass over every message in every chat.
        shown_in: dict[str, list[tuple[int, int]]] = {}
        for chat in self.chats:
            messages = self.tg.bot_messages(chat.chat_id)
            everything = self.tg.everything_shown(chat.chat_id).lower()
            seen = {f"canary{n}x" for n in _CANARY_RE.findall(everything)}
            if seen - canaries[chat.chat_id]:
                report.violations.append(
                    f"chat {chat.chat_id} was shown words typed in another chat"
                )
            blank = [m for m in messages if not m.text.strip()]
            if blank:
                report.violations.append(f"chat {chat.chat_id}: {len(blank)} blank messages")
            for position, message in enumerate(messages):
                # A scene is shown with the name of whoever it introduces in bold: the
                # same words, set heavier. It is known by its words.
                for snippet in _SCENE_RE.findall(_plain_names(message.text)):
                    shown_in.setdefault(snippet, []).append((chat.chat_id, position))
        for snippet, owner in owner_of.items():
            places = shown_in.get(snippet, [])
            strays = sorted({chat_id for chat_id, _ in places if chat_id != owner})
            for chat_id in strays:
                report.violations.append(
                    f"a scene from chat {owner}'s table was shown in chat {chat_id}"
                )
            at_home = [position for chat_id, position in places if chat_id == owner]
            if not at_home:
                report.violations.append(f"chat {owner}: a scene was written and never shown")
            elif len(at_home) > 1:
                report.violations.append(f"chat {owner}: a scene was shown {len(at_home)} times")
        for snippet in phone_owner:
            for chat_id in sorted({chat_id for chat_id, _ in shown_in.get(snippet, [])}):
                report.violations.append(
                    f"a scene from a phone's table was shown in chat {chat_id}"
                )
        if self.apps is not None:
            self.apps.verify(written, phone_owner, owner_of, snippet_of)
        if self.scenes is not None:
            report.violations.extend(self.scenes.verify())
        for chat_id, scenes in order.items():
            positions = [
                min(p for c, p in shown_in[snippet] if c == chat_id)
                for _, snippet in sorted(scenes)
                if any(c == chat_id for c, _ in shown_in.get(snippet, []))
            ]
            if positions != sorted(positions):
                report.violations.append(f"chat {chat_id}: scenes were shown out of order")

        # Every scene is one turn of somebody's plan: counted once, and none missed.
        rows = svc.db.query("SELECT idem, n FROM allowance_use WHERE what = 'turns'")
        counted = [str(r["idem"]).rsplit(":", 1)[0] for r in rows]
        if any(int(r["n"]) != 1 for r in rows) or len(counted) != len(set(counted)):
            report.violations.append("a scene was counted against a plan more than once")
        if told - set(counted):
            report.violations.append(
                f"{len(told - set(counted))} scenes were told and never counted against a plan"
            )
        if set(counted) - told:
            report.violations.append(
                f"{len(set(counted) - told)} turns were counted against a plan with no scene told"
            )
        report.counted = len(counted)

        unanswered = int(svc.db.scalar("SELECT COUNT(*) FROM inbox WHERE done_at IS NULL") or 0)
        if unanswered:
            report.violations.append(f"{unanswered} messages to the bot were never answered")
        expected = ("TelegramError", "TelegramTimeout", "TelegramUnreachable")
        errors = sorted(
            {
                str(e["props"].get("error"))
                for e in svc.events.recent("turn.failed", limit=500)
                if e["props"].get("error") not in expected
            }
        )
        if errors:
            report.violations.append(f"turns failed inside the engine: {', '.join(errors)}")

        # Not vacuous: the players' own words did reach their own tables.
        if not self.real and not any(_CANARY_RE.search(self.tg.everything_shown(c.chat_id).lower())
                                     for c in self.chats):  # fmt: skip
            report.violations.append("no player's own words were ever shown back to them")
        # What the models cost. A scene's seconds are a stand-in vendor's, and cost nothing.
        report.spent_usd = float(
            svc.db.scalar(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE kind != 'walk'"
            )
            or 0.0
        )
        for row in svc.db.query(
            "SELECT model, COUNT(*) AS calls FROM usage_ledger WHERE kind = 'llm' GROUP BY model"
        ):
            report.models[str(row["model"])] = int(row["calls"])
        report.fallbacks = svc.events.count("turn.fallback")
        report.try_agains = svc.events.count("turn.over_budget")
        if latencies:
            latencies.sort()
            report.latency_p50 = latencies[len(latencies) // 2]
            report.latency_p95 = latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]

    def close(self, keep: bool = False) -> None:
        self._stop.set()
        if self.apps is not None:
            self.apps.close()
        if self.scenes is not None:
            self.scenes.close()
        self.svc.close()
        if self.owns_home and not keep:
            shutil.rmtree(self.home, ignore_errors=True)


def run_drill(**options: Any) -> DrillReport:
    keep = bool(options.pop("keep", False))
    drill = Drill(**options)
    try:
        return drill.run()
    finally:
        drill.close(keep=keep)
