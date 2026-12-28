"""``paracosm setup`` and ``start.sh``: one command, two questions, a running game."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from helpers import make_bench
from paracosm.admin import settings
from paracosm.admin.cli import load_library
from paracosm.admin.setup import (
    BOT_TOKEN,
    MODEL_KEY,
    Console,
    Layout,
    Setup,
    SetupStopped,
    System,
    default_layout,
    read_env,
    system_python_command,
    write_env,
)
from paracosm.app import build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.net import HttpError, HttpUnreachable
from paracosm.paths import code_version
from paracosm.telegram.client import BotAPI, TelegramError
from paracosm.telegram.fake import FakeTelegram
from paracosm.telegram.standin import StandIn

REPO = Path(__file__).resolve().parents[2]
TOKEN = "7000001:AAEsetup_test_token_that_is_long_enough_0123"
OTHER_TOKEN = "7000002:AAEanother_test_token_that_is_long_enough_45"
PUBLIC_TOKEN = "7000003:AAEthe_public_bots_token_that_is_long_enough_6"
KEY = "sk-or-v1-0123456789abcdef0123456789abcdef"
OTHER_KEY = "sk-or-v1-fedcba9876543210fedcba9876543210"
OWNER = 424_242_001
SYSTEM_PYTHON = "/usr/bin/python3"


class FakeConsole(Console):
    """Someone at a terminal who answers what they are asked, in order."""

    def __init__(self, secrets: Sequence[str] = (), answers: Sequence[str] = ()) -> None:
        self.lines: list[str] = []
        self.asked: list[str] = []
        self.secrets = deque(secrets)
        self.answers = deque(answers)

    def say(self, text: str = "") -> None:
        self.lines.append(text)

    def ask(self, prompt: str) -> str:
        if not self.answers:
            raise AssertionError(f"setup asked something it should not: {prompt}")
        self.asked.append(prompt)
        return self.answers.popleft()

    def secret(self, prompt: str) -> str:
        self.asked.append(prompt)
        if not self.secrets:
            raise SetupStopped("setup asked for a key and nobody was there to give one")
        return self.secrets.popleft()

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


class Cloudflare:
    """Cloudflare's tunnel program, behaving as its own guide says it does: a sign-in
    leaves a certificate, making a tunnel leaves its credentials beside it, and an
    address that already leads somewhere is not repointed unless told to."""

    def __init__(self, home: Path) -> None:
        self.folder = home / ".cloudflared"
        self.installed = True
        self.signs_in = True
        self.taken: set[str] = set()  # addresses that already lead somewhere else
        self.routes: dict[str, str] = {}
        self.tunnels: dict[str, str] = {}  # id -> name

    def login(self) -> int:
        if not self.signs_in:
            return 1
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "cert.pem").write_text("-----BEGIN ARGO TUNNEL TOKEN-----\n")
        return 0

    def run(self, args: list[str]) -> tuple[int, str]:
        if not self.installed:
            return 127, "cloudflared: command not found"
        if args == ["--version"]:
            return 0, "cloudflared version 2026.11.0"
        if not (self.folder / "cert.pem").is_file():
            return 1, "Cannot determine default origin certificate path. No file cert.pem"
        if args[:2] == ["tunnel", "create"]:
            tunnel = f"0f0e0d0c-0b0a-4908-8706-0504030201{len(self.tunnels):02d}"
            self.tunnels[tunnel] = args[2]
            held = {"AccountTag": "acct", "TunnelSecret": "c2VjcmV0", "TunnelID": tunnel}
            (self.folder / f"{tunnel}.json").write_text(json.dumps(held))
            return 0, f"Created tunnel {args[2]} with id {tunnel}"
        if args[:3] == ["tunnel", "route", "dns"]:
            tunnel, host = args[-2:]
            if host in self.taken and "--overwrite-dns" not in args:
                return 1, (
                    f"Failed to add route: code: 1003, reason: Failed to create record {host} "
                    "with err An A, AAAA, or CNAME record with that host already exists."
                )
            self.routes[host] = tunnel
            return 0, f"Added CNAME {host} which will route to this tunnel tunnelID={tunnel}"
        return 1, f"unknown command: {' '.join(args)}"


class FakeSystem(System):
    """A machine that records what it was told to do."""

    def __init__(self, *, admin: bool = False, systemd: bool = False) -> None:
        self.admin = admin
        self.systemd = systemd
        self.cloudflare: Cloudflare | None = None  # Cloudflare's program, on machines with it
        self.apt = True  # whether this system installs packages with apt-get
        self.pacman = False  # whether it installs them with pacman (Arch, Omarchy)
        self.shown: list[list[str]] = []  # commands the person watched and answered
        self.fetched: list[str] = []
        self.commands: list[list[str]] = []
        self.replaced: list[tuple[list[str], dict[str, str]]] = []
        self.users: set[str] = set()
        self.active = False  # whether the service is running
        self.comes_up = True  # whether a started service stays up
        self.answers: dict[str, tuple[int, str]] = {}
        self.ports: dict[int, str] = {}  # who holds a port: "game" or "other"; unlisted: free

    def port_state(self, port: int) -> str:
        return self.ports.get(port, "free")

    def run(self, command: Sequence[str]) -> tuple[int, str]:
        cmd = list(command)
        self.commands.append(cmd)
        line = " ".join(cmd)
        for start, answer in self.answers.items():
            if line.startswith(start):
                return answer
        if cmd[0].endswith("cloudflared"):
            return self.cloudflare.run(cmd[1:]) if self.cloudflare else (127, "not found")
        if cmd[0] == "apt-get":
            if not self.apt:
                return 127, "apt-get: command not found"
            if cmd[1:3] == ["install", "-y"] and self.cloudflare is not None:
                self.cloudflare.installed = True
            return 0, ""
        if cmd[0] == "pacman":
            if not self.pacman:
                return 127, "pacman: command not found"
            if cmd[1] == "-S" and cmd[-1] == "cloudflared" and self.cloudflare is not None:
                self.cloudflare.installed = True
            return 0, ""
        if cmd[:2] == ["id", "-u"]:
            return (0, "999") if cmd[2] in self.users else (1, "no such user")
        if cmd[0] == "useradd":
            self.users.add(cmd[-1])
        if cmd[:2] == ["systemctl", "stop"]:
            self.active = False
        if cmd[:2] in (["systemctl", "restart"], ["systemctl", "start"]) and cmd[-1] == "paracosm":
            self.active = self.comes_up
        if cmd[:2] == ["systemctl", "is-active"]:
            return (0, "active") if self.active else (3, "inactive")
        return 0, ""

    def show(self, command: Sequence[str]) -> int:
        cmd = list(command)
        self.shown.append(cmd)
        if self.cloudflare is not None and cmd[1:] == ["tunnel", "login"]:
            return self.cloudflare.login()
        return 1

    def fetch(self, url: str) -> bytes:
        self.fetched.append(url)
        return b"a package signing key"

    def has_systemd(self) -> bool:
        return self.systemd

    def is_admin(self) -> bool:
        return self.admin

    def replace_process(self, argv: Sequence[str], env: Mapping[str, str]) -> None:
        self.replaced.append((list(argv), dict(env)))

    def ran(self, *start: str) -> bool:
        return any(cmd[: len(start)] == list(start) for cmd in self.commands)

    def order(self, *start: str) -> int:
        for index, cmd in enumerate(self.commands):
            if cmd[: len(start)] == list(start):
                return index
        raise AssertionError(f"never ran: {' '.join(start)}")


class Vendor:
    """OpenRouter's key check: accepts the keys it is told to, and counts the questions."""

    def __init__(self, good: Sequence[str] = (KEY, OTHER_KEY), left: float | None = 9.5) -> None:
        self.good = set(good)
        self.left = left
        self.asked: list[str] = []
        self.down = False

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        key = str(kwargs["headers"]["Authorization"]).removeprefix("Bearer ")
        self.asked.append(key)
        if self.down:
            raise HttpUnreachable("openrouter.ai")
        if key not in self.good:
            raise HttpError(401, "No auth credentials found")
        return 200, {}, {"data": {"limit_remaining": self.left, "usage": 0.5}}


def light_source(tmp_path: Path) -> Path:
    """A copy of the game with everything setup itself reads, and nothing else: copying
    the whole engine for every test would only make them slow."""
    source = tmp_path / "source"
    (source / "engine" / "src" / "paracosm").mkdir(parents=True)
    (source / "engine" / "src" / "paracosm" / "__init__.py").write_text("")
    shutil.copytree(REPO / "deploy", source / "deploy")
    shutil.copy2(REPO / "start.sh", source / "start.sh")
    return source


class Machine:
    """One machine being set up: its folders, its terminal, its Telegram, its model vendor."""

    def __init__(
        self,
        tmp_path: Path,
        *,
        server: bool = False,
        systemd: bool = False,
        source: Path | None = None,
    ) -> None:
        self.tmp = tmp_path
        self.layout = Layout.server(tmp_path / "root") if server else Layout.home(tmp_path / "me")
        self.system = FakeSystem(admin=server, systemd=systemd)
        self.tg = FakeTelegram(username="my_test_bot")
        self.tg.long_poll_cap = 0
        # The bot the players already know, which the game can be moved to.
        self.public = FakeTelegram(username="paracosm_public_bot", bot_id=7_000_003)
        self.public.long_poll_cap = 0
        self.vendor = Vendor()
        self.clock = FakeClock()
        self.source = source or light_source(tmp_path)
        self.console = FakeConsole()
        # The site's own address: how many times it is asked before it answers (None: never).
        self.site_answers_after: int | None = 0
        self.health_asked: list[str] = []
        self.pictures_asked: list[str] = []  # each time setup went for the picture vendor

    def http(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        """The network as setup sees it: the model vendor, and the site's own address."""
        if url.endswith("/v1/health"):
            self.health_asked.append(url)
            wait = self.site_answers_after
            if wait is None or len(self.health_asked) <= wait:
                raise HttpUnreachable(url)
            return 200, {}, {"ok": True}
        return self.vendor(method, url, **kwargs)

    def setup(
        self, secrets: Sequence[str] = (), answers: Sequence[str] = (), **options: Any
    ) -> Setup:
        self.console = FakeConsole(secrets, answers)
        options.setdefault("python", SYSTEM_PYTHON)
        options.setdefault("fake_llm", True)
        options.setdefault("source", self.source)
        # No test ever reaches the real picture vendor: one that means to draw hands in
        # its own stand-in, and any other that tries is found out.
        options.setdefault("pictures", self._no_pictures)
        return Setup(
            self.layout, self.console, self.system,
            telegram=lambda token: self.public if token == PUBLIC_TOKEN else self.tg,
            http=self.http, clock=self.clock, **options,
        )  # fmt: skip

    def _no_pictures(self, key: str) -> Any:
        self.pictures_asked.append(key)
        raise AssertionError("setup went to draw a picture that nobody asked for")

    def run(self, secrets: Sequence[str] = (), **options: Any) -> int:
        return self.setup(secrets, **options).go()

    def press_start(self, user: int = OWNER, name: str = "Ada") -> None:
        self.tg.add_user(user, name)
        self.tg.user_says(user, user, "/start")

    def first_run(self, **options: Any) -> int:
        self.press_start()
        return self.run([TOKEN, KEY], **options)


@pytest.fixture(autouse=True)
def no_keys_in_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Setup puts the keys it was given into its own environment, as the game expects.
    Each test starts without them, and they are taken out again afterwards."""
    for name in (BOT_TOKEN, MODEL_KEY, "ANTHROPIC_API_KEY", "PARACOSM_HOME", "PARACOSM_CONFIG"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


@pytest.fixture
def server(tmp_path: Path) -> Machine:
    return Machine(tmp_path, server=True, systemd=True)


# -- the first run -----------------------------------------------------------------------------


def test_a_first_run_asks_for_two_keys_and_nothing_else(machine: Machine) -> None:
    assert machine.first_run() == 0

    assert machine.console.asked == ["Bot token (hidden): ", "OpenRouter key (hidden): "]
    config = load_config(machine.layout.config)
    assert config.owner_telegram_id == OWNER
    assert config.access_mode == "allowlist"  # nobody else can play
    assert config.env == "staging"
    assert config.home == machine.layout.data
    assert not config.payments_enabled and not config.offers_enabled
    assert read_env(machine.layout.keys) == {BOT_TOKEN: TOKEN, MODEL_KEY: KEY}


def test_a_first_run_leaves_a_game_that_is_ready_to_play(machine: Machine) -> None:
    assert machine.first_run() == 0

    svc = build_services(load_config(machine.layout.config))
    try:
        library = load_library(svc)
        assert len(library.all()) == 8
        assert all(library.spine(world.id) is not None for world in library.all())
    finally:
        svc.close()
    # What the stories' plans cost is said before a key is asked for, and again as they
    # are written: for as many as there are, at what the top writer costs for one.
    said = machine.console.text
    assert "Writing the starter stories costs about $1.30 on that key,\nonce." in said
    assert "Writing 8 starter stories (about $1.30, about a minute)..." in said
    assert machine.tg.commands, "the bot's command menu was not set"
    # With no service to hand over to, setup becomes the game, on the settings it wrote.
    (argv, env), = machine.system.replaced  # fmt: skip
    assert argv[-4:] == ["-m", "paracosm", "--config", str(machine.layout.config), "run"][-4:]
    assert argv[0] == str(machine.layout.app / "python")
    assert env[BOT_TOKEN] == TOKEN and env[MODEL_KEY] == KEY
    assert env["PYTHONPATH"] == str(machine.layout.app / "engine" / "src")
    assert "Go to Telegram" in machine.console.text


def test_a_bot_with_group_privacy_off_is_put_right_by_setup_itself(machine: Machine) -> None:
    """Setup used to stop here and send its reader to BotFather. A bot can set its own
    privacy now, so the game does it and carries on."""
    machine.tg.me["can_read_all_group_messages"] = True  # as the classic edition left a bot
    machine.tg.privacy_mode = False
    machine.tg.me["has_topics_enabled"] = True

    assert machine.first_run() == 0

    said = machine.console.text
    assert "this bot's group privacy is off. The game turns it on itself" in said
    assert "BotFather (Bot" not in said and "will not start until" not in said
    assert machine.tg.me["can_read_all_group_messages"] is False and machine.tg.privacy_mode
    assert machine.tg.me["has_topics_enabled"] is False
    assert "Go to Telegram" in said  # and the game went on to start


def test_the_owner_is_whoever_messages_the_bot_first(machine: Machine) -> None:
    tg = machine.tg
    group = tg.add_group(-100_555, "Some group")
    tg.add_user(31, "Stranger in a group")
    tg.user_says(group, 31, "/start")  # not a private chat: not the owner
    machine.press_start(OWNER, "Ada")
    machine.press_start(77, "Later")

    assert machine.run([TOKEN, KEY]) == 0

    assert load_config(machine.layout.config).owner_telegram_id == OWNER
    assert "Hello, Ada. You are the owner" in machine.console.text


def test_the_start_that_was_pressed_is_answered_not_lost(machine: Machine) -> None:
    assert machine.first_run() == 0
    assert machine.tg.pending_updates() >= 1, "setup took the message for itself"
    assert machine.tg.bot_messages(OWNER) == []

    svc = build_services(load_config(machine.layout.config))
    try:
        bench = make_bench(svc, tg=machine.tg)
        bench.pump()
        welcome = machine.tg.bot_messages(OWNER)
        assert welcome, "the owner pressed Start and heard nothing"
        assert welcome[-1].buttons(), "the welcome has no story to choose"
        # And nobody else is let in.
        machine.press_start(999, "Stranger")
        bench.pump()
        shown = machine.tg.everything_shown(999)
        assert "story is ready" not in shown and "stories are ready" not in shown
    finally:
        svc.close()


def test_nobody_pressing_start_is_said_plainly_and_the_next_run_carries_on(
    machine: Machine,
) -> None:
    assert machine.run([TOKEN, KEY]) == 1
    assert "Nobody pressed Start on @my_test_bot" in machine.console.text
    assert not machine.layout.config.exists()
    assert read_env(machine.layout.keys)[BOT_TOKEN] == TOKEN  # the keys are not asked for twice

    machine.press_start()
    assert machine.run([]) == 0
    assert machine.console.asked == []
    assert load_config(machine.layout.config).owner_telegram_id == OWNER


# -- keys that are wrong -----------------------------------------------------------------------


def test_a_token_in_use_by_another_program_is_said_plainly_and_another_is_asked_for(
    machine: Machine,
) -> None:
    machine.press_start()
    machine.tg.fail_next("getUpdates", "conflict")

    assert machine.run([TOKEN, OTHER_TOKEN, KEY]) == 0

    assert "already being run by another program" in machine.console.text
    assert "/newbot" in machine.console.text
    assert read_env(machine.layout.keys)[BOT_TOKEN] == OTHER_TOKEN


def test_a_bot_connected_to_another_program_by_webhook_is_refused(machine: Machine) -> None:
    machine.tg.webhook_url = "https://elsewhere.example/hook"

    assert machine.run([TOKEN, TOKEN, TOKEN]) == 1

    assert "connected to another program" in machine.console.text
    assert not machine.layout.keys.exists()
    assert machine.tg.count_calls("getUpdates") == 0  # it was not fought over


def test_a_wrong_token_gets_a_plain_answer(machine: Machine) -> None:
    machine.press_start()
    machine.tg.fail_next("getMe", "unauthorized")

    assert machine.run(["hello", TOKEN, OTHER_TOKEN, KEY]) == 0

    assert "That is not a bot token" in machine.console.text
    assert "Telegram does not know that token" in machine.console.text
    assert read_env(machine.layout.keys)[BOT_TOKEN] == OTHER_TOKEN


def test_a_wrong_key_gets_a_plain_answer(machine: Machine) -> None:
    machine.press_start()

    assert machine.run([TOKEN, "short", "sk-or-v1-not-a-key-openrouter-knows", OTHER_KEY]) == 0

    assert "That is not a key" in machine.console.text
    assert "OpenRouter does not accept that key" in machine.console.text
    assert read_env(machine.layout.keys)[MODEL_KEY] == OTHER_KEY
    assert "$9.50 left to spend" in machine.console.text


def test_a_key_with_little_left_is_told_what_the_stories_need(machine: Machine) -> None:
    machine.vendor.left = 1.2
    assert machine.first_run() == 0
    said = machine.console.text
    assert "accepted, with $1.20 left to spend" in said
    assert "That is little. The starter stories need about $1.30 of it." in said
    # With the everyday model they need next to nothing, and nothing is said.
    other = Machine(machine.tmp / "other")
    other.vendor.left = 1.2
    assert other.first_run(cheap=True) == 0
    assert "That is little" not in other.console.text


def test_three_wrong_answers_stop_setup(machine: Machine) -> None:
    assert machine.run(["a", "b", "c"]) == 1
    assert "No usable bot token" in machine.console.text
    assert not machine.layout.keys.exists() and not machine.layout.config.exists()


def test_a_machine_that_cannot_reach_a_service_is_told_which(machine: Machine) -> None:
    machine.vendor.down = True
    assert machine.run([TOKEN, KEY]) == 1
    assert "cannot reach OpenRouter" in machine.console.text

    machine.vendor.down = False
    machine.tg.fail_next("getMe", "unreachable")
    assert machine.run([TOKEN, KEY]) == 1
    assert "cannot reach Telegram" in machine.console.text


def test_keys_already_in_the_environment_are_used_without_asking(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(BOT_TOKEN, TOKEN)
    monkeypatch.setenv(MODEL_KEY, KEY)
    machine.press_start()

    assert machine.run([]) == 0
    assert machine.console.asked == []


# -- keys are kept to the game -----------------------------------------------------------------


def test_the_keys_file_is_readable_only_by_its_owner_and_no_key_is_ever_shown(
    machine: Machine,
) -> None:
    assert machine.first_run() == 0

    mode = stat.S_IMODE(machine.layout.keys.stat().st_mode)
    assert mode == 0o600
    shown = machine.console.text
    for secret in (TOKEN, KEY, TOKEN.split(":")[1], KEY[-12:]):
        assert secret not in shown
        assert secret not in machine.layout.config.read_text()
        assert secret not in machine.layout.command.read_text()
    assert str(OWNER) not in shown


def test_a_key_is_not_shown_when_setup_falls_over(machine: Machine) -> None:
    machine.press_start()

    def broken(**kwargs: Any) -> None:
        raise RuntimeError(f"something went wrong near {TOKEN} and {KEY}")

    setup = machine.setup([TOKEN, KEY])
    setup.settings = broken  # type: ignore[method-assign, assignment]
    assert setup.go() == 1
    assert "Setup stopped while" in machine.console.text
    # What went wrong is said; what it was holding at the time is not.
    assert TOKEN not in machine.console.text and KEY not in machine.console.text


def test_writing_keys_never_leaves_a_half_file(tmp_path: Path) -> None:
    path = tmp_path / "etc" / "env"
    write_env(path, {BOT_TOKEN: TOKEN, MODEL_KEY: KEY, "EMPTY": ""})
    assert read_env(path) == {BOT_TOKEN: TOKEN, MODEL_KEY: KEY}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["env"]


def test_keys_are_rewritten_in_place_where_nothing_can_be_made_beside_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As the game's own user: it owns its keys file, and the folder is the administrator's."""
    path = tmp_path / "env"
    write_env(path, {BOT_TOKEN: TOKEN, MODEL_KEY: KEY, "LONGER": "x" * 200})
    real_open = os.open

    def no_new_files(target: Any, flags: int, mode: int = 0o777, **kwargs: Any) -> int:
        if flags & os.O_CREAT:
            raise PermissionError(13, "Permission denied", str(target))
        return real_open(target, flags, mode, **kwargs)

    monkeypatch.setattr(os, "open", no_new_files)
    write_env(path, {BOT_TOKEN: TOKEN, MODEL_KEY: KEY, "FAL_KEY": "a-new-key"})  # shorter now
    monkeypatch.undo()
    assert read_env(path) == {BOT_TOKEN: TOKEN, MODEL_KEY: KEY, "FAL_KEY": "a-new-key"}
    assert "LONGER" not in path.read_text() and path.read_text().endswith("\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["env"]


# -- running it again --------------------------------------------------------------------------


def test_a_second_run_asks_nothing_and_leaves_your_settings_alone(machine: Machine) -> None:
    assert machine.first_run() == 0
    settings = machine.layout.config
    mine = '# a note of my own\nenv = "staging"\nworkers = 8'
    settings.write_text(settings.read_text().replace('env = "staging"', mine))
    plans = sorted((machine.layout.data / "worlds").rglob("*.json"))
    written = {plan: plan.stat().st_mtime_ns for plan in plans}
    calls_before = machine.tg.count_calls("getUpdates")

    assert machine.run([]) == 0

    assert machine.console.asked == []
    assert "# a note of my own" in settings.read_text()
    assert load_config(settings).workers == 8
    assert {plan: plan.stat().st_mtime_ns for plan in plans} == written  # not written again
    assert "Paracosm setup" not in machine.console.text  # no welcome for someone who knows
    assert "your Start" not in machine.console.text  # nobody pressed Start this time
    assert machine.tg.count_calls("getUpdates") == calls_before  # a running game is not disturbed
    assert len(machine.system.replaced) == 2


def test_an_update_writes_again_the_plans_an_older_version_of_the_game_wrote(
    machine: Machine,
) -> None:
    """A game installed before plans listed a story's people has plans without them. The
    same line pasted again writes those plans afresh, says what it costs, and leaves a
    plan this version wrote alone."""
    assert machine.first_run() == 0
    worlds = machine.layout.data / "worlds"
    for world_id in ("silent-bell", "karrow-ford"):
        meta = worlds / world_id / "plan-meta.json"
        told = json.loads(meta.read_text())
        told.pop("version")
        meta.write_text(json.dumps(told))
    plans = {plan.parent.name: plan.stat().st_mtime_ns for plan in worlds.glob("*/spine.json")}
    assert len(plans) == 8

    assert machine.run([]) == 0

    said = machine.console.text
    assert "Writing the 2 starter stories again (about 30 cents, about a minute)" in said
    assert "A story someone is already playing keeps the plan it began with" in said
    assert "The Silent Bell ✓" in said and "The Bridge at Karrow Ford ✓" in said
    after = {plan.parent.name: plan.stat().st_mtime_ns for plan in worlds.glob("*/spine.json")}
    changed = sorted(name for name in plans if after[name] != plans[name])
    assert changed == ["karrow-ford", "silent-bell"]
    for world_id in changed:
        assert json.loads((worlds / world_id / "plan-meta.json").read_text())["version"] >= 2
    assert machine.console.asked == []  # and it asked nothing

    assert machine.run([], cheap=True) == 0  # nothing is old now: nothing is written
    assert "starter stories" not in machine.console.text


def test_an_update_draws_the_faces_of_the_people_in_the_stories_where_there_is_a_picture_key(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Who is in a story is in its plan, and the plans are this machine's own. So the
    faces of the people a hero meets are drawn here, once, by the same line pasted again:
    nothing more to run, and nothing drawn where the game has no picture key. So is each
    story's map, from the places its plan lists."""
    from paracosm.media.fal import Fal
    from test_media import Vendor as PictureVendor

    monkeypatch.delenv("FAL_KEY", raising=False)
    face = b"\xff\xd8\xff\xe0 a face"
    worlds = machine.layout.data / "worlds"

    def drawn() -> list[Path]:
        return sorted(worlds.glob("*/faces/*.jpg"))

    def charted() -> list[Path]:
        return sorted(worlds.glob("*/map/*.jpg"))

    assert machine.first_run() == 0
    assert "Drawing the faces" not in machine.console.text and drawn() == []
    assert "Drawing the stories' maps" not in machine.console.text and charted() == []
    assert machine.pictures_asked == []  # with no picture key, the vendor is not gone to

    # As `paracosm media on` leaves it: the picture key, beside the other two.
    write_env(machine.layout.keys, {**read_env(machine.layout.keys), "FAL_KEY": "fal-secret"})
    vendor = PictureVendor()

    def pictures(key: str) -> tuple[Any, Any]:
        return Fal(key, http=vendor, clock=machine.clock), lambda url: face

    assert machine.run([], pictures=pictures) == 0
    said = machine.console.text
    assert (
        "Drawing the faces of the people in the stories (16 faces, about 13 cents). "
        "Each is shown once a story has met them..." in said
    )
    assert "  16 drawn." in said and "fal-secret" not in said
    # Then the maps, one to a story, said the same way: a line before and a line after.
    assert (
        "Drawing the stories' maps (8 maps, about 6 cents). Each is lit in the app as its "
        "places are reached..." in said
    )
    assert "  8 drawn." in said and said.index("  16 drawn.") < said.index(
        "Drawing the stories' maps"
    )
    assert len(drawn()) == 16 and len(charted()) == 8 and len(vendor.asked_for()) == 24
    stories = {p.parent.name for p in worlds.glob("*/spine.json")}
    assert {path.parent.parent.name for path in drawn()} == stories
    assert {path.parent.parent.name for path in charted()} == stories
    assert all(path.read_bytes() == face for path in drawn() + charted())
    assert vendor.sent[0]["headers"]["Authorization"] == "Key fal-secret"
    assert machine.console.asked == []  # and it asked nothing

    # They are there now: the next update draws nothing, and says nothing of them.
    assert machine.run([], pictures=pictures) == 0
    assert "Drawing the faces" not in machine.console.text and len(vendor.asked_for()) == 24
    assert "Drawing the stories' maps" not in machine.console.text

    # A picture service that is away does not stop an update: it says so, and the game runs.
    for path in drawn()[:3]:
        path.unlink()
    vendor.down = HttpError(503, "busy")
    assert machine.run([], pictures=pictures) == 0
    assert (
        "  0 drawn, 3 not: the picture service could not be reached. The next update tries "
        "again; `paracosm worlds art --people` does it now." in machine.console.text
    )
    assert "maps" not in machine.console.text  # every map is there: nothing is said of them

    # Nor does anything else that goes wrong on the way to a picture.
    def broken(key: str) -> tuple[Any, Any]:
        raise RuntimeError("no such thing")

    assert machine.run([], pictures=broken) == 0
    assert (
        "The faces could not be drawn just now (RuntimeError). The next update tries again."
        in machine.console.text
    )
    # The maps are all there, so the picture service was not gone to for them, and
    # nothing is said to have failed that was never tried.
    assert "The maps could not be drawn" not in machine.console.text
    charted()[0].unlink()
    assert machine.run([], pictures=broken) == 0
    assert (
        "The maps could not be drawn just now (RuntimeError). The next update tries again."
        in machine.console.text
    )

    # And where the maker has said faces are not drawn here, they are not.
    vendor.down = None
    config = machine.layout.config
    config.write_text(config.read_text() + '\n[faces]\npeople = "plans"\n')
    asked = len(vendor.asked_for())
    assert machine.run([], pictures=pictures) == 0
    assert "Drawing the faces" not in machine.console.text
    # The map that went missing above is drawn again by that same update: one fails or is
    # switched off, and the other is still done.
    assert "Drawing the stories' maps (1 map, about 1 cent)." in machine.console.text
    assert len(charted()) == 8 and len(vendor.asked_for()) == asked + 1

    # And where the maker has said maps are not drawn here, they are not.
    charted()[0].unlink()
    config.write_text(config.read_text() + "\n[maps]\ndrawn = false\n")
    assert machine.run([], pictures=pictures) == 0
    assert "Drawing the stories' maps" not in machine.console.text
    assert len(charted()) == 7 and len(vendor.asked_for()) == asked + 1


def test_a_saved_token_that_stopped_working_is_asked_for_again(machine: Machine) -> None:
    assert machine.first_run() == 0
    machine.tg.fail_next("getMe", "unauthorized")

    assert machine.run([OTHER_TOKEN]) == 0

    assert "Telegram does not know that token" in machine.console.text
    assert read_env(machine.layout.keys)[BOT_TOKEN] == OTHER_TOKEN


# -- as a service ------------------------------------------------------------------------------


def test_on_a_server_the_game_becomes_a_service_with_a_user_of_its_own(server: Machine) -> None:
    assert server.first_run() == 0

    lay, system = server.layout, server.system
    assert lay.units is not None
    assert system.ran("useradd") and "paracosm" in system.users
    for unit in ("paracosm.service", "paracosm-backup.service", "paracosm-backup.timer"):
        assert (lay.units / unit).is_file()
    assert system.order("systemctl", "daemon-reload") < system.order("systemctl", "enable")
    assert system.order("systemctl", "enable") < system.order("systemctl", "restart", "paracosm")
    assert system.replaced == []  # the service runs the game, not this terminal
    # What the service must be able to write, and what holds the keys, is its own.
    for target in (lay.data, lay.backups, lay.keys):
        assert system.ran("chown", "-R", "paracosm:paracosm", str(target))
    assert stat.S_IMODE(lay.keys.stat().st_mode) == 0o600
    assert stat.S_IMODE(lay.data.stat().st_mode) == 0o700
    assert "is running as @my_test_bot" in server.console.text
    assert "You can close this window" in server.console.text
    assert server.tg.pending_updates() >= 1  # the Start is still there for the service


def test_a_service_that_does_not_come_up_says_so_with_its_last_words(server: Machine) -> None:
    server.system.comes_up = False
    server.system.answers["journalctl"] = (0, "paracosm[1]: FAIL  bot: privacy mode is off")

    assert server.first_run() == 1

    assert "has not come up" in server.console.text
    assert "privacy mode is off" in server.console.text


def test_an_update_stops_the_game_changes_the_code_and_starts_it_again(server: Machine) -> None:
    assert server.first_run() == 0
    system = server.system
    marker = server.layout.app / "engine" / "left-over-from-the-old-version"
    marker.write_text("old")
    system.commands.clear()

    assert server.run([]) == 0

    assert server.console.asked == []
    assert system.order("systemctl", "stop", "paracosm") < system.order(
        "systemctl", "restart", "paracosm"
    )
    assert not marker.exists()  # the old code is gone, whole
    assert "up to date and running as @my_test_bot" in server.console.text
    assert (server.layout.app / "engine" / "src" / "paracosm").is_dir()
    assert system.active
    assert not system.ran("useradd")  # the user is already there


OLD_LOG = """# What changed

## 19 December 2026

- `aaaaaaa` An older thing.
"""
NEW_LOG = """# What changed

## 20 December 2026

- `bbbbbbb` A newer thing.

## 19 December 2026

- `aaaaaaa` An older thing.
"""


def test_an_update_says_what_is_new_since_the_version_this_machine_had(server: Machine) -> None:
    (server.source / "CHANGELOG.md").write_text(OLD_LOG)
    assert server.first_run() == 0
    # A first setup has nothing to compare with, and the log is put beside the game.
    assert "An older thing" not in server.console.text
    assert (server.layout.app / "CHANGELOG.md").read_text() == OLD_LOG

    (server.source / "CHANGELOG.md").write_text(NEW_LOG)
    assert server.run([]) == 0

    said = server.console.text
    assert "New since the version this machine had:" in said
    assert "A newer thing. (bbbbbbb)" in said
    assert "An older thing" not in said
    # It is said before the last step, which in a terminal does not come back.
    assert said.index("A newer thing") < said.index("up to date and running")


def test_an_update_to_the_same_version_says_nothing_of_changes(server: Machine) -> None:
    (server.source / "CHANGELOG.md").write_text(NEW_LOG)
    assert server.first_run() == 0

    assert server.run([]) == 0

    assert "A newer thing" not in server.console.text
    assert "New since" not in server.console.text


def test_a_copy_from_before_there_was_a_log_is_placed_by_its_version(server: Machine) -> None:
    (server.source / "VERSION").write_text("aaaaaaa" + "0" * 33 + "\n")
    assert server.first_run() == 0
    assert not (server.layout.app / "CHANGELOG.md").exists()

    (server.source / "VERSION").write_text("bbbbbbb" + "0" * 33 + "\n")
    (server.source / "CHANGELOG.md").write_text(NEW_LOG)
    assert server.run([]) == 0

    said = server.console.text
    assert "New since the version this machine had:" in said
    assert "A newer thing" in said and "An older thing" not in said


def test_a_copy_whose_version_the_log_does_not_name_is_not_told_what_is_new(
    server: Machine,
) -> None:
    assert server.first_run() == 0  # no log and no version: a copy put there by hand

    (server.source / "CHANGELOG.md").write_text(NEW_LOG)
    assert server.run([]) == 0

    said = server.console.text
    assert "New since" not in said
    assert "may not be new" in said and "A newer thing" in said and "An older thing" in said


def test_an_update_that_falls_over_brings_the_game_back(server: Machine) -> None:
    assert server.first_run() == 0
    server.system.commands.clear()
    server.vendor.down = True

    assert server.run([]) == 1

    system = server.system
    assert system.order("systemctl", "stop", "paracosm") < system.order(
        "systemctl", "start", "--no-block", "paracosm"
    )
    assert system.active
    assert "asked to start again" in server.console.text


def test_a_python_in_somebodys_home_folder_is_refused_for_a_service(server: Machine) -> None:
    assert server.run([TOKEN, KEY], python="/home/ada/.pyenv/versions/3.12.1/bin/python3") == 1
    assert "inside one person's own folder" in server.console.text
    assert system_python_command() in server.console.text
    assert server.console.asked == []  # said before anything is asked for


def test_a_python_the_service_cannot_run_is_refused(server: Machine) -> None:
    server.system.answers["runuser"] = (1, "ModuleNotFoundError: No module named 'sqlite3'")
    assert server.run([TOKEN, KEY]) == 1
    assert "No module named 'sqlite3'" in server.console.text
    assert server.console.asked == []


def test_without_an_administrator_the_game_goes_in_your_own_folder(tmp_path: Path) -> None:
    assert default_layout(FakeSystem(admin=False), home=tmp_path / "p").kind == "home"
    assert default_layout(FakeSystem(admin=True)).kind == "server"
    assert default_layout(FakeSystem(admin=True)).app == Path("/opt/paracosm")
    assert default_layout(FakeSystem(admin=False), root=tmp_path).app == tmp_path / "opt/paracosm"


# -- moving the game to the bot players already know ---------------------------------------------


def test_the_game_moves_to_another_bot_and_everything_it_holds_stays(server: Machine) -> None:
    assert server.first_run() == 0
    settings_before = server.layout.config.read_text()
    database = server.layout.data / "main.db"
    assert database.is_file()
    system = server.system
    system.commands.clear()

    assert server.setup([PUBLIC_TOKEN], ["yes"]).takeover() == 0

    assert read_env(server.layout.keys) == {BOT_TOKEN: PUBLIC_TOKEN, MODEL_KEY: KEY}
    assert server.layout.config.read_text() == settings_before  # the owner, the doors: as they were
    assert database.is_file()
    assert server.console.asked == [
        "Bot token (hidden): ", "Move the game to @paracosm_public_bot? Type yes to do it: ",
    ]  # fmt: skip
    # The game is stopped before its token changes, and started again on the new one.
    assert system.order("systemctl", "stop", "paracosm") < system.order(
        "systemctl", "restart", "paracosm"
    )
    assert system.active
    assert server.public.commands, "the new bot was not given the game's command menu"
    said = server.console.text
    assert "running as @paracosm_public_bot" in said
    assert "Players reach the game at @paracosm_public_bot" in said
    assert PUBLIC_TOKEN not in said and TOKEN not in said


def test_saying_anything_but_yes_moves_nothing(server: Machine) -> None:
    assert server.first_run() == 0
    server.system.commands.clear()

    assert server.setup([PUBLIC_TOKEN], ["not yet"]).takeover() == 0

    assert read_env(server.layout.keys)[BOT_TOKEN] == TOKEN
    assert not server.system.ran("systemctl", "stop", "paracosm")
    assert "Nothing was changed." in server.console.text


def test_a_bot_another_program_still_runs_is_not_fought_over(server: Machine) -> None:
    assert server.first_run() == 0
    server.system.commands.clear()
    for _ in range(3):
        server.public.fail_next("getUpdates", "conflict")

    assert server.setup([PUBLIC_TOKEN, PUBLIC_TOKEN, PUBLIC_TOKEN], ["yes"]).takeover() == 1

    said = server.console.text
    assert "already being run by another program" in said
    assert "/revoke" in said and "/newbot" not in said  # the advice fits a move, not a first run
    assert read_env(server.layout.keys)[BOT_TOKEN] == TOKEN
    assert not server.system.ran("systemctl", "stop", "paracosm")


def test_a_move_the_checker_refuses_puts_the_old_bot_back_and_restarts_it(server: Machine) -> None:
    assert server.first_run() == 0
    server.system.commands.clear()
    # Open doors with terms that are still a draft: the checker will not start the game so.
    settings.apply(server.layout.config, "access.mode", "open")

    assert server.setup([PUBLIC_TOKEN], ["yes"]).takeover() == 1

    system = server.system
    assert read_env(server.layout.keys)[BOT_TOKEN] == TOKEN  # the old bot is the game's again
    assert system.order("systemctl", "stop", "paracosm") < system.order(
        "systemctl", "start", "--no-block", "paracosm"
    )
    assert system.active and "asked to start again" in server.console.text
    assert "will not start until this is put right" in server.console.text


def test_a_move_needs_a_game_that_is_already_set_up(machine: Machine) -> None:
    assert machine.setup([PUBLIC_TOKEN], ["yes"]).takeover() == 1
    assert "not set up on this machine yet" in machine.console.text
    assert not machine.layout.keys.exists()


# -- the code that is put in place -------------------------------------------------------------


def test_the_real_code_is_copied_without_data_tests_or_caches(tmp_path: Path) -> None:
    machine = Machine(tmp_path, source=REPO)
    setup = machine.setup()
    setup.install()

    app = machine.layout.app
    assert (app / "engine" / "src" / "paracosm" / "admin" / "setup.py").is_file()
    assert (app / "engine" / "prompts").is_dir() and (app / "engine" / "worlds").is_dir()
    assert (app / "engine" / "widgets" / "roll.html").is_file()  # what a chat draws a roll with
    assert (app / "deploy" / "paracosm.service").is_file()
    assert (app / "start.sh").is_file()
    # The terms and notices are sent to players from here, and the runbook is for the maker.
    assert (app / "docs" / "legal" / "terms.md").is_file()
    assert (app / "docs" / "legal" / "privacy.md").is_file()
    # The app's web build goes with it, whole: the server that serves it never needs Node.
    from paracosm.api.site import Site

    site = Site.load(app / "site")
    assert site is not None and site.find("/story") is not None
    assert site.find("/terms") is not None and site.find("/_sitemap") is None
    assert (app / "deploy" / "paracosm-tunnel.service").is_file()
    assert not (app / "engine" / "data").exists()
    assert not (app / "engine" / "tests").exists()
    assert not list(app.rglob("__pycache__"))
    assert not (app / ".incoming").exists()
    assert os.readlink(app / "python") == SYSTEM_PYTHON


def test_a_fetched_copy_keeps_the_version_it_was_fetched_at(tmp_path: Path) -> None:
    """start.sh writes the version beside a copy it fetches. It goes with the game, so
    that what is on the machine can be told from what is newest."""
    machine = Machine(tmp_path)
    (machine.source / "VERSION").write_text("c" * 40 + "\n")

    machine.setup().install()

    kept = machine.layout.app / "VERSION"
    assert kept.read_text().strip() == "c" * 40
    assert code_version(kept) == "c" * 40


def test_a_working_copy_leaves_no_old_version_to_speak_for_new_code(tmp_path: Path) -> None:
    machine = Machine(tmp_path)
    (machine.source / "VERSION").write_text("c" * 40 + "\n")
    machine.setup().install()
    (machine.source / "VERSION").unlink()  # the next copy comes from a working copy

    machine.setup().install()

    assert not (machine.layout.app / "VERSION").exists()
    assert code_version(machine.layout.app / "VERSION") == ""


def test_what_is_not_a_version_is_not_taken_for_one(tmp_path: Path) -> None:
    for words in ("", "main", "c" * 39, "C" * 40, "c" * 40 + " and more", "../../etc/passwd"):
        (tmp_path / "VERSION").write_text(words)
        assert code_version(tmp_path / "VERSION") == ""


def test_the_way_to_install_python_is_said_in_the_systems_own_words() -> None:
    def on(*managers: str) -> Any:
        return lambda name: f"/usr/bin/{name}" if name in managers else None

    assert system_python_command(on("pacman")) == "sudo pacman -S --needed python"
    assert system_python_command(on("apt-get")) == "sudo apt-get install -y python3"
    assert system_python_command(on("dnf")) == "sudo dnf install -y python3"
    assert "your system's own way" in system_python_command(on())


def test_the_short_command_knows_this_machines_paths(server: Machine) -> None:
    assert server.first_run() == 0

    command = server.layout.command
    words = command.read_text()
    assert "@" not in words.replace("$@", "")  # nothing left to fill in
    assert f'APP="{server.layout.app}"' in words
    assert f'KEYS="{server.layout.keys}"' in words
    assert 'RUN_AS="paracosm"' in words and 'SERVICE="paracosm"' in words
    assert stat.S_IMODE(command.stat().st_mode) == 0o755
    assert subprocess.run(["sh", "-n", str(command)], check=False).returncode == 0
    shown = subprocess.run(["sh", str(command)], capture_output=True, text=True, check=False)
    assert "paracosm report" in shown.stdout and shown.returncode == 0


def test_the_service_files_run_the_python_setup_puts_in_place() -> None:
    for name in ("paracosm.service", "paracosm-backup.service", "paracosm-nightly.service"):
        unit = (REPO / "deploy" / name).read_text()
        assert "/opt/paracosm/python -m paracosm" in unit
        assert "PYTHONPATH=/opt/paracosm/engine/src" in unit
        assert "venv" not in unit.replace("no virtual environment", "")
    assert "EnvironmentFile=/etc/paracosm/env" in (REPO / "deploy" / "paracosm.service").read_text()


# -- other ways to run it ----------------------------------------------------------------------


def test_a_dry_run_says_what_it_would_do_and_changes_nothing(server: Machine) -> None:
    assert server.run([], dry_run=True) == 0

    said = server.console.text
    assert "would put the game in" in said and "nothing was changed" in said
    assert "would install and start the service" in said
    assert (
        "would write the 8 starter stories' hidden plans with the top writer (about $1.30)" in said
    )
    assert server.console.asked == []
    assert server.system.commands == [] and server.system.replaced == []
    assert not (server.tmp / "root").exists()
    assert server.tg.calls == []


def test_cheap_writes_the_starter_stories_with_the_everyday_model(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}
    from paracosm.tools import worldbuild

    real = worldbuild.build_plans

    def watching(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(worldbuild, "build_plans", watching)
    assert machine.first_run(cheap=True) == 0
    assert seen["tier"] == "default" and seen["parallel"] == 8
    assert "Writing the starter stories costs about a cent on that key" in machine.console.text
    assert "Writing 8 starter stories (about a cent, about a minute)..." in machine.console.text


def test_the_payment_test_can_be_switched_on_as_the_game_is_set_up(machine: Machine) -> None:
    assert machine.first_run(test_payments=True) == 0

    svc = build_services(load_config(machine.layout.config))
    try:
        assert svc.sales.testing  # in force from the first start
        assert svc.catalogue.price("plan:worldbuilder") == 1
        assert not svc.switches.get("payments_enabled")  # and the shop itself stays shut
    finally:
        svc.close()
    said = machine.console.text
    assert "every price is 1 Star, and only you can buy" in said
    assert "send /paytest to your bot" in said and "paytest off" in said


def test_a_dry_run_says_when_the_payment_test_would_be_switched_on(server: Machine) -> None:
    assert server.run([], dry_run=True, test_payments=True) == 0
    assert "would switch the payment test on" in server.console.text
    assert not (server.tmp / "root").exists()


def test_the_short_command_restarts_the_game_when_a_switch_needs_it() -> None:
    words = (REPO / "deploy" / "paracosm.sh").read_text()
    begin = words.index("  paytest|media)")
    switch = words[begin : words.index("exit 0", begin)]
    assert "paytest:on|paytest:off|media:on" in switch
    assert 'systemctl restart "$SERVICE"' in switch
    assert "paracosm paytest on" in words and "paracosm media on" in words
    assert 'export PARACOSM_KEYS_FILE="$KEYS"' in words  # where a new key is saved


def test_the_short_command_sets_the_pilots_scenes_as_a_setting() -> None:
    """`paracosm walks pilot 2` is `paracosm set access.pilot_walks 2`: checked by the
    game's own checker, restarted with, and put back if the game will not start with it."""
    words = (REPO / "deploy" / "paracosm.sh").read_text()
    begin = words.index("  walks)")
    walks = words[begin : words.index("exit 0", begin)]
    assert 'if [ "${1:-}" = pilot ] && [ -n "${2:-}" ]; then' in walks
    assert 'exec "$0" set access.pilot_walks "$2"' in walks
    assert walks.index("access.pilot_walks") < walks.index('"$0" _walks "$@"')
    assert "paracosm walks pilot 2 " in words  # and the command's own help says so


def test_the_short_command_hands_purchases_to_the_game_and_restarts_only_for_new_keys(
    tmp_path: Path,
) -> None:
    """The wrapper itself, run for real, with a stand-in where Python would be."""
    if shutil.which("sh") is None:
        pytest.skip("no sh here")
    (tmp_path / "app" / "engine").mkdir(parents=True)
    log = tmp_path / "asked.txt"
    python = tmp_path / "python"
    python.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n')
    python.chmod(0o755)
    keys = tmp_path / "keys.env"
    keys.write_text("")
    wrapper = tmp_path / "paracosm"
    words = (REPO / "deploy" / "paracosm.sh").read_text()
    filled = {"APP": tmp_path / "app", "PYTHON": python, "KEYS": keys,
              "CONFIG": tmp_path / "paracosm.toml", "USER": "", "SERVICE": ""}  # fmt: skip
    for name, value in filled.items():
        words = words.replace(f"@{name}@", str(value))
    wrapper.write_text(words)
    wrapper.chmod(0o755)

    def run(*args: str) -> str:
        done = subprocess.run([str(wrapper), *args], capture_output=True, text=True,
                              timeout=60, check=False)  # fmt: skip
        assert done.returncode == 0, done.stderr
        return done.stdout

    said = run("purchases", "on", "--again")
    assert log.read_text().splitlines() == ["-m paracosm purchases on --again"]
    assert "start it again to use them" in said  # new keys are read when the game starts
    # Asking how things stand, or stopping the selling, restarts nothing.
    assert "start it again" not in run("purchases") + run("purchases", "off")
    assert log.read_text().splitlines()[1:] == [
        "-m paracosm purchases", "-m paracosm purchases off",
    ]  # fmt: skip
    assert "paracosm purchases on" in run("--help")
    # The same goes for the video vendor's key: read at start, so a new one restarts the
    # game, and nothing else about scenes does.
    log.write_text("")
    assert "start it again to use it" in run("walks", "on")
    assert "start it again" not in run("walks") + run("walks", "try") + run("walks", "off")
    assert log.read_text().splitlines() == [
        "-m paracosm walks on", "-m paracosm walks", "-m paracosm walks try",
        "-m paracosm walks off",
    ]  # fmt: skip
    assert "paracosm walks try" in run("--help")


def run_script(*args: str, stdin: str = "", env: Mapping[str, str] | None = None) -> Any:
    clean = {k: v for k, v in os.environ.items() if k not in (BOT_TOKEN, MODEL_KEY)}
    return subprocess.run(
        ["bash", str(REPO / "start.sh"), *args],
        input=stdin, capture_output=True, text=True, timeout=120, check=False,
        env={**clean, **(env or {})},
    )  # fmt: skip


needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash here")


@needs_bash
def test_the_demo_plays_a_story_with_no_keys_and_leaves_nothing_behind(tmp_path: Path) -> None:
    done = run_script("--demo", stdin="1\n1\n1\n/quit\n", env={"TMPDIR": str(tmp_path)})

    assert done.returncode == 0, done.stderr
    assert "Goal:" in done.stdout and ": needed " in done.stdout and ", rolled " in done.stdout
    assert "costs nothing" in done.stdout
    assert list(tmp_path.iterdir()) == []


@needs_bash
def test_the_script_s_dry_run_changes_nothing(tmp_path: Path) -> None:
    done = run_script("--dry-run", "--root", str(tmp_path / "root"))

    assert done.returncode == 0, done.stderr
    assert "[dry-run] nothing was changed" in done.stdout
    assert str(tmp_path / "root" / "opt" / "paracosm") in done.stdout
    assert not (tmp_path / "root").exists()


@needs_bash
def test_the_script_explains_itself_and_refuses_what_it_does_not_know() -> None:
    assert "--demo" in run_script("--help").stdout
    unknown = run_script("--frobnicate")
    assert unknown.returncode == 2 and "do not know the option" in unknown.stdout


@needs_bash
def test_the_script_fetches_the_game_when_it_is_piped_in(tmp_path: Path) -> None:
    """``curl ... | bash``: the script arrives on standard input, with no checkout around
    it, and has to fetch the game itself."""
    archive = tmp_path / "game.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(archive), "--exclude=data", "--exclude=__pycache__",
         "--exclude=.git", "--exclude=.*_cache", "--transform", "s,^\\.,paracosm-branch,",
         "-C", str(REPO), "./engine", "./deploy", "./start.sh"],
        check=True,
    )  # fmt: skip
    work = tmp_path / "tmp"
    work.mkdir()
    done = subprocess.run(
        ["bash", "-s", "--", "--dry-run", "--root", str(tmp_path / "root")],
        input=(REPO / "start.sh").read_text(), capture_output=True, text=True, timeout=120,
        check=False, cwd=tmp_path,
        env={**os.environ, "PARACOSM_ARCHIVE": f"file://{archive}", "TMPDIR": str(work)},
    )  # fmt: skip

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Fetching Paracosm" in done.stdout
    assert "[dry-run] nothing was changed" in done.stdout
    assert list(work.iterdir()) == []  # the fetched copy is cleared away


@needs_bash
def test_a_fetched_copy_is_marked_with_the_version_github_says_it_is(tmp_path: Path) -> None:
    """A download made by GitHub carries its version in its first lines. The script
    writes it beside the game before handing over. The game here is a stand-in that says
    what it was handed."""
    import io
    import tarfile

    version = "d" * 40
    archive = tmp_path / "game.tar.gz"
    teller = (
        "import pathlib\n"
        "print('handed version', (pathlib.Path(__file__).parents[3] / 'VERSION').read_text())\n"
    )
    with tarfile.open(
        archive, "w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": version}
    ) as packed:
        for name, words in (("__init__.py", ""), ("__main__.py", teller)):
            entry = tarfile.TarInfo(f"paracosm-branch/engine/src/paracosm/{name}")
            entry.size = len(words.encode())
            packed.addfile(entry, io.BytesIO(words.encode()))
    work = tmp_path / "tmp"
    work.mkdir()

    done = subprocess.run(
        ["bash", "-s", "--", "--dry-run"],
        input=(REPO / "start.sh").read_text(), capture_output=True, text=True, timeout=120,
        check=False, cwd=tmp_path,
        env={**os.environ, "PARACOSM_ARCHIVE": f"file://{archive}", "TMPDIR": str(work)},
    )  # fmt: skip

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"handed version {version}" in done.stdout
    assert list(work.iterdir()) == []


@needs_bash
def test_a_download_cut_short_is_not_taken_for_the_game(tmp_path: Path) -> None:
    """A download that stops part of the way still unpacks as far as it got, and that can
    be far enough to hold the game's folder. It was then put in place of a game that
    worked. Now it is the whole download or none of it."""
    whole = tmp_path / "whole.tar.gz"
    subprocess.run(
        ["tar", "-czf", str(whole), "--exclude=data", "--exclude=__pycache__",
         "--exclude=.git", "--exclude=.*_cache", "--transform", "s,^\\.,paracosm-branch,",
         "-C", str(REPO), "./engine/src", "./start.sh"],
        check=True,
    )  # fmt: skip
    short = tmp_path / "game.tar.gz"
    short.write_bytes(whole.read_bytes()[: whole.stat().st_size * 3 // 5])
    # Unpacked as far as it goes, it does hold the folder the script looks for.
    partly = tmp_path / "partly"
    partly.mkdir()
    subprocess.run(["tar", "-xzf", str(short), "-C", str(partly), "--strip-components=1"],
                   check=False, capture_output=True)  # fmt: skip
    assert (partly / "engine" / "src" / "paracosm").is_dir()
    work = tmp_path / "tmp"
    work.mkdir()

    done = subprocess.run(
        ["bash", "-s", "--", "--dry-run", "--root", str(tmp_path / "root")],
        input=(REPO / "start.sh").read_text(), capture_output=True, text=True, timeout=120,
        check=False, cwd=tmp_path,
        env={**os.environ, "PARACOSM_ARCHIVE": f"file://{short}", "TMPDIR": str(work)},
    )  # fmt: skip

    assert done.returncode == 1
    assert "The game could not be fetched whole. Nothing on this machine was changed." in (
        done.stdout
    )
    assert "[dry-run]" not in done.stdout  # the game was never handed over to
    assert list(work.iterdir()) == []  # and what was fetched is cleared away

    # A download that never arrives at all is said in the same words.
    gone = subprocess.run(
        ["bash", "-s", "--", "--dry-run"],
        input=(REPO / "start.sh").read_text(), capture_output=True, text=True, timeout=120,
        check=False, cwd=tmp_path,
        env={**os.environ, "PARACOSM_ARCHIVE": f"file://{tmp_path}/nothing.tar.gz",
             "TMPDIR": str(work)},
    )  # fmt: skip
    assert gone.returncode == 1 and "could not be fetched whole" in gone.stdout
    assert list(work.iterdir()) == []


@needs_bash
def test_a_package_manager_that_fails_is_not_said_to_have_installed_python(
    tmp_path: Path,
) -> None:
    """Somebody says yes to installing Python and the package manager fails (no network,
    a lock held, a password refused). The script went on to say the system was too old,
    or that Python "was installed"."""
    import pty

    tools = tmp_path / "bin"
    tools.mkdir()
    failing = "#!/bin/sh\necho 'E: Could not get lock'\nexit 100\n"
    for name in ("pacman", "apt-get", "dnf", "zypper"):
        (tools / name).write_text(failing)
        (tools / name).chmod(0o755)
    (tools / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (tools / "sudo").chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
           "PARACOSM_PYTHON_CANDIDATES": "/nowhere/python3"}  # fmt: skip

    # With a terminal of its own, as it has when a person runs it: it asks, and is told yes.
    pid, terminal = pty.fork()
    if pid == 0:  # pragma: no cover - the child becomes the script
        os.execvpe("bash", ["bash", str(REPO / "start.sh"), "--dry-run"], env)
    os.write(terminal, b"y\n")
    said = b""
    while True:
        try:
            more = os.read(terminal, 4096)
        except OSError:
            break
        if not more:
            break
        said += more
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    os.close(terminal)
    words = said.decode(errors="replace")

    assert code == 1, words
    assert "Install it now with the system package manager" in words
    assert "Could not get lock" in words
    assert "The package manager did not install Python" in words
    assert "too old" not in words and "Python was installed" not in words


@needs_bash
def test_on_arch_a_missing_python_is_asked_for_in_pacmans_words(tmp_path: Path) -> None:
    """Nobody is at the terminal here to say yes, so the script names the command and
    stops. On Arch and Omarchy that command is pacman's, not apt-get's."""
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "pacman").write_text("#!/bin/sh\nexit 0\n")
    (tools / "pacman").chmod(0o755)

    done = run_script(
        "--dry-run",
        env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
             "PARACOSM_PYTHON_CANDIDATES": "/nowhere/python3"},
    )  # fmt: skip

    assert done.returncode == 1
    assert "this machine does not have it" in done.stdout
    assert "Install Python with: sudo pacman -S --needed --noconfirm python" in done.stdout


# -- the stand-in over HTTP --------------------------------------------------------------------


def test_the_real_client_talks_to_the_stand_in_over_http() -> None:
    standin = StandIn(token=TOKEN).start()
    try:
        client = BotAPI(TOKEN, standin.base)
        assert client.call("getMe")["is_bot"] is True
        standin.control("say", {"user": 5, "text": "/start", "name": "Ada"})
        (update,) = client.call("getUpdates", {"offset": 0, "timeout": 0})
        assert update["message"]["text"] == "/start"

        standin.control("fail", {"method": "getUpdates", "mode": "conflict"})
        with pytest.raises(TelegramError) as conflict:
            client.call("getUpdates", {"offset": 0, "timeout": 0})
        assert conflict.value.code == 409

        with pytest.raises(TelegramError) as unknown:
            BotAPI(OTHER_TOKEN, standin.base).call("getMe")
        assert unknown.value.code == 401

        client.call("sendMessage", {"chat_id": 5, "text": "Hello"})
        assert standin.shown(5)["messages"][-1]["text"] == "Hello"
    finally:
        standin.stop()


# -- the site, at an address of the maker's own ----------------------------------------------------

ADDRESS = "play.example.com"


@pytest.fixture
def with_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Machine:
    """A server with the game running on it, the pages to serve, and Cloudflare's program."""
    monkeypatch.setenv("HOME", str(tmp_path / "admin"))
    made = Machine(tmp_path, server=True, systemd=True)
    (made.source / "site").mkdir()
    (made.source / "site" / "index.html").write_text("<!doctype html>the front page")
    assert made.first_run() == 0
    made.system.cloudflare = Cloudflare(tmp_path / "admin")
    made.system.commands.clear()
    return made


def tunnel_files(machine: Machine) -> tuple[Path, Path, Path]:
    etc = machine.layout.config.parent
    assert machine.layout.units is not None
    return etc / "tunnel.yml", etc / "tunnel.json", machine.layout.units / "paracosm-tunnel.service"


def test_one_command_puts_the_site_at_an_address_of_the_makers_own(with_site: Machine) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None

    assert machine.setup().site("https://Play.Example.com/") == 0

    # Cloudflare's sign-in is the one thing the person does, and nothing else is asked.
    assert system.shown == [["cloudflared", "tunnel", "login"]]
    assert machine.console.asked == []
    settings_file, credentials, unit = tunnel_files(machine)
    (tunnel,) = system.cloudflare.tunnels
    assert system.cloudflare.routes == {ADDRESS: tunnel}
    # The tunnel's settings are as Cloudflare's guide writes them, and point at the game.
    assert settings_file.read_text().splitlines()[1:] == [
        f"tunnel: {tunnel}",
        f"credentials-file: {credentials}",
        "url: http://127.0.0.1:8787",
    ]
    assert json.loads(credentials.read_text())["TunnelID"] == tunnel
    assert stat.S_IMODE(credentials.stat().st_mode) == 0o600
    assert system.ran("chown", "paracosm:paracosm", str(credentials))
    words = unit.read_text()
    assert f"ExecStart=cloudflared --no-autoupdate --config {settings_file} tunnel run" in words
    assert "User=paracosm" in words and "@" not in words.split("[Unit]")[1]
    # The game is told its address and opens its way in, on this machine only.
    api = load_config(machine.layout.config).section("api")
    assert api["port"] == 8787 and api["site"] == f"https://{ADDRESS}"
    assert stat.S_IMODE(machine.layout.config.stat().st_mode) == 0o640
    # In order: the tunnel is made, the address pointed at it, and then both are started.
    assert (
        system.order("cloudflared", "tunnel", "create")
        < system.order("cloudflared", "tunnel", "route", "dns")
        < system.order("systemctl", "enable", "paracosm-tunnel")
        < system.order("systemctl", "restart", "paracosm-tunnel")
        < system.order("systemctl", "restart", "paracosm")
    )
    assert machine.health_asked == [f"https://{ADDRESS}/v1/health"]
    said = machine.console.text
    assert f"The site is up: https://{ADDRESS}" in said
    assert f'Set its Mini App (the "main Mini App") to  https://{ADDRESS}' in said
    assert f"Set its privacy policy to  https://{ADDRESS}/privacy" in said


def test_a_port_another_program_holds_is_left_to_it_and_the_game_takes_the_next_free_one(
    with_site: Machine,
) -> None:
    """On the maker's own machine another service held 8787. The game could not start, and
    the port had to be moved by hand in the game's settings and the tunnel's."""
    machine, system = with_site, with_site.system
    system.ports = {8787: "other", 8788: "other"}

    assert machine.setup().site(ADDRESS) == 0

    settings_file, _, _ = tunnel_files(machine)
    assert settings_file.read_text().splitlines()[-1] == "url: http://127.0.0.1:8789"
    assert load_config(machine.layout.config).section("api")["port"] == 8789
    said = machine.console.text
    assert "Port 8787 on this machine is in use by another program, so the game" in said
    assert "will listen on 8789." in said and f"The site is up: https://{ADDRESS}" in said

    # Run again, with the game now listening there: it is its own port, and nothing moves.
    system.ports[8789] = "game"
    assert machine.setup().site(ADDRESS) == 0
    assert load_config(machine.layout.config).section("api")["port"] == 8789
    assert "in use by another program" not in machine.console.text

    # Every port near it taken: it says so, names the one command, and changes nothing.
    system.ports = dict.fromkeys(range(8789, 8789 + 41), "other")
    before = settings_file.read_text()
    assert machine.setup().site(ADDRESS) == 1
    assert "paracosm set api.port <a number between 1024 and 65535>" in machine.console.text
    assert settings_file.read_text() == before
    assert load_config(machine.layout.config).section("api")["port"] == 8789


def test_running_it_again_keeps_the_tunnel_and_asks_for_no_second_sign_in(
    with_site: Machine,
) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None
    assert machine.setup().site(ADDRESS) == 0
    system.commands.clear()
    system.shown.clear()

    assert machine.setup().site(ADDRESS) == 0

    assert system.shown == [] and len(system.cloudflare.tunnels) == 1
    assert not system.ran("cloudflared", "tunnel", "create")
    assert system.ran("systemctl", "restart", "paracosm-tunnel")
    # A second address is pointed at the same tunnel.
    assert machine.setup().site("table.example.com") == 0
    (tunnel,) = system.cloudflare.tunnels
    assert system.cloudflare.routes == {ADDRESS: tunnel, "table.example.com": tunnel}
    assert load_config(machine.layout.config).section("api")["site"] == "https://table.example.com"


def test_cloudflares_program_is_installed_from_its_own_package_list_when_it_is_missing(
    with_site: Machine,
) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None and machine.layout.units is not None
    system.cloudflare.installed = False
    root = machine.layout.units.parents[2]

    assert machine.setup().site(ADDRESS) == 0

    assert system.fetched == ["https://pkg.cloudflare.com/cloudflare-main.gpg"]
    keyring = root / "usr/share/keyrings/cloudflare-main.gpg"
    assert keyring.read_bytes() == b"a package signing key"
    assert (root / "etc/apt/sources.list.d/cloudflared.list").read_text() == (
        "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] "
        "https://pkg.cloudflare.com/cloudflared any main\n"
    )
    assert system.order("apt-get", "update") < system.order("apt-get", "install", "-y")
    assert "Installing Cloudflare's tunnel program" in machine.console.text


def test_on_arch_cloudflares_program_comes_from_the_systems_own_package_list(
    with_site: Machine,
) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None and machine.layout.units is not None
    system.cloudflare.installed = False
    system.apt, system.pacman = False, True
    root = machine.layout.units.parents[2]

    assert machine.setup().site(ADDRESS) == 0

    assert system.ran("pacman", "-S", "--needed", "--noconfirm", "cloudflared")
    assert "with this system's package manager" in machine.console.text
    # Nothing of apt's is written on a system that has no apt.
    assert system.fetched == []
    assert not (root / "etc/apt").exists() and not (root / "usr/share/keyrings").exists()


def test_without_the_program_or_a_way_to_install_it_nothing_is_changed(with_site: Machine) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None
    system.cloudflare.installed = False
    system.apt = False
    before = machine.layout.config.read_text()

    assert machine.setup().site(ADDRESS) == 1

    assert "is not installed, and this system has no apt-get" in machine.console.text
    assert "developers.cloudflare.com" in machine.console.text
    assert machine.layout.config.read_text() == before
    assert not any(path.exists() for path in tunnel_files(machine))
    assert not system.ran("systemctl", "restart", "paracosm")


def test_a_sign_in_that_is_not_finished_changes_nothing(with_site: Machine) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None
    system.cloudflare.signs_in = False
    before = machine.layout.config.read_text()

    assert machine.setup().site(ADDRESS) == 1

    assert "Cloudflare's sign-in did not finish. Nothing was changed." in machine.console.text
    assert machine.layout.config.read_text() == before
    assert system.cloudflare.tunnels == {} and not any(p.exists() for p in tunnel_files(machine))


def test_an_address_that_leads_somewhere_else_is_repointed_only_on_a_yes(
    with_site: Machine,
) -> None:
    machine, system = with_site, with_site.system
    assert system.cloudflare is not None
    system.cloudflare.taken.add(ADDRESS)
    before = machine.layout.config.read_text()

    assert machine.setup(answers=["no"]).site(ADDRESS) == 1

    assert machine.console.asked == [
        f"{ADDRESS} already leads somewhere else. Point it at the game instead? Type yes to do it: "
    ]
    assert f"{ADDRESS} was left as it is" in machine.console.text
    assert system.cloudflare.routes == {} and machine.layout.config.read_text() == before
    assert not system.ran("systemctl", "restart", "paracosm")

    assert machine.setup(answers=["yes"]).site(ADDRESS) == 0
    assert system.ran("cloudflared", "tunnel", "route", "dns", "--overwrite-dns")
    assert list(system.cloudflare.routes) == [ADDRESS]


def test_an_address_that_does_not_answer_yet_is_said_plainly(with_site: Machine) -> None:
    machine = with_site
    machine.site_answers_after = None

    assert machine.setup().site(ADDRESS) == 1

    said = machine.console.text
    assert f"The tunnel is set up, but https://{ADDRESS} does not answer yet" in said
    assert "paracosm logs tunnel" in said and "The site is up" not in said
    assert len(machine.health_asked) == 24  # every five seconds for two minutes
    # It answers on the fourth try: a new address takes a moment to be known.
    machine.site_answers_after, machine.health_asked = 3, []
    assert machine.setup().site(ADDRESS) == 0 and len(machine.health_asked) == 4


@pytest.mark.parametrize(
    "given", ["", "localhost", "play", "play.example.com:8787", "10.0.0.7", "pläy.example.com",
              "play example.com", "-play.example.com"],
)  # fmt: skip
def test_what_is_not_a_name_on_a_domain_is_refused_before_anything_is_done(
    with_site: Machine, given: str
) -> None:
    assert with_site.setup().site(given) == 1
    assert "is not an address I can use" in with_site.console.text
    assert with_site.system.commands == [] and with_site.system.shown == []


def test_the_site_needs_the_game_set_up_as_a_service_with_its_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "admin"))
    fresh = Machine(tmp_path / "fresh", server=True, systemd=True)
    assert fresh.setup().site(ADDRESS) == 1
    assert "The game is not set up on this machine yet" in fresh.console.text

    mine = Machine(tmp_path / "mine")  # in a folder of one's own, run in a terminal
    assert mine.first_run() == 0
    assert mine.setup().site(ADDRESS) == 1
    assert "The site needs the game running as a service" in mine.console.text

    bare = Machine(tmp_path / "bare", server=True, systemd=True)  # no pages in this copy
    assert bare.first_run() == 0
    bare.system.cloudflare = Cloudflare(tmp_path / "admin")
    assert bare.setup().site(ADDRESS) == 1
    assert "has no pages to serve" in bare.console.text
    assert bare.system.shown == []
