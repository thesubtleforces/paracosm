"""``paracosm setup``: from "I have a bot token" to "the game is running", in one go.

``start.sh`` at the top of the repository finds Python, fetches the code and hands over to
this module, which does everything else: puts the game in place, asks for two keys and
checks them, learns who the owner is from their first message to the bot, writes the
settings, writes the starter stories' hidden plans, runs the doctor, and starts the game
as a service.

Three rules shape it:

- **It asks for two things and nothing else.** A bot token and a model key. Everything
  that can be found out is found out: the owner is whoever messages the bot first.
- **It can always be run again.** Each step looks at what is already there. A second run
  asks nothing, and is how the game is updated.
- **A key is never shown.** It is read without echo, checked against its own service,
  written to a file only the game can read, and appears in no message and no error.

Everything it does to the outside world goes through a seam (the console, the system,
Telegram, the model vendor), so the whole of it is tested without a network or a server.
"""

from __future__ import annotations

import getpass
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from paracosm.admin import changes
from paracosm.clock import Clock, SystemClock
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, port_state, request_json
from paracosm.paths import code_version
from paracosm.telegram.client import (
    Bot,
    BotAPI,
    TelegramClient,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
)

SERVICE_USER = "paracosm"
SERVICE = "paracosm"
BACKUP_TIMER = "paracosm-backup.timer"
UNIT_FILES = ("paracosm.service", "paracosm-backup.service", "paracosm-backup.timer")
BOT_TOKEN, MODEL_KEY = "PARACOSM_BOT_TOKEN", "OPENROUTER_API_KEY"
PICTURE_KEY = "FAL_KEY"  # there once `paracosm media on` has been given one
TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
KEY_RE = re.compile(r"^[A-Za-z0-9_.:\-]{16,}$")
ENV_LINE_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
OWNER_WAIT_SECONDS = 600.0
START_WAIT_SECONDS = 40.0
# How long to listen for another program running the same bot. Telegram ends the older of
# two listeners, and a program that was cut off comes straight back and cuts this one off.
PROBE_SECONDS = 4
TRIES = 3
LOW_CREDIT_USD = 2.0
# What the top writer costs for one starter story's plan: 96 cents for six, measured on
# 21 December 2026. What the setup says a number of plans will cost is reckoned from it.
PLAN_USD = 0.16
# What is copied onto the machine: the game, its service files, this script, the
# documents (the terms and notices are sent to players from there; the runbook is for
# you), and the list of what changed, which an update reads to say what is new.
APP_PARTS = ("engine", "deploy", "docs", "site", "start.sh", "CHANGELOG.md")
# Which version the copy is: start.sh writes it into a copy it fetches. A working copy has
# none, and then none is kept, so that an old one is never left to speak for new code.
VERSION_FILE = "VERSION"
SITE_WAIT_SECONDS = 120.0
PORT_TRIES = 40  # how many ports past the usual one are tried when it is taken
NOT_COPIED = (
    "data", "tests", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "*.pyc",
)  # fmt: skip
# A service has a user of its own and is shut out of everyone's home folder, so the Python
# it runs on cannot live in one.
OFF_LIMITS = ("/home", "/root", "/run/user")
NEEDED_MODULES = "sqlite3, ssl, tomllib, json, hashlib, getpass"
WRAPPER_TEMPLATE = "paracosm.sh"


class SetupStopped(Exception):
    """Setup cannot go on. The message says why, in words for whoever is at the terminal."""


@dataclass(frozen=True)
class Layout:
    """Where everything goes on this machine."""

    kind: str  # server | home
    app: Path  # the code
    data: Path  # stories, the ledger, everything that must be kept
    backups: Path
    config: Path
    keys: Path
    command: Path  # the short `paracosm` command
    units: Path | None = None  # where systemd's unit files go
    user: str | None = None  # the service's own user

    @classmethod
    def server(cls, root: Path = Path("/")) -> Layout:
        """The game as a service with a user of its own: what a server should have.
        ``root`` is ``/`` on a real machine, and a scratch folder when this is tested."""
        return cls(
            "server", root / "opt/paracosm", root / "srv/paracosm", root / "srv/paracosm-backups",
            root / "etc/paracosm/paracosm.toml", root / "etc/paracosm/env",
            root / "usr/local/bin/paracosm", root / "etc/systemd/system", SERVICE_USER,
        )  # fmt: skip

    @classmethod
    def home(cls, base: Path) -> Layout:
        """Everything under one folder of the person's own, run in the terminal: for a
        machine with no administrator rights or no systemd."""
        return cls(
            "home", base / "app", base / "data", base / "backups", base / "paracosm.toml",
            base / "keys.env", base / "paracosm",
        )  # fmt: skip


class Console:
    """The person at the terminal. Questions are read from the terminal itself, so they
    work when the script that started this was piped in from the network."""

    def __init__(self, out: TextIO | None = None) -> None:
        self.out = out or sys.stdout

    def say(self, text: str = "") -> None:
        print(text, file=self.out, flush=True)

    def ask(self, prompt: str) -> str:
        if sys.stdin.isatty():
            return input(prompt)
        try:
            with open("/dev/tty", encoding="utf-8") as tty:
                print(prompt, end="", file=self.out, flush=True)
                return tty.readline().rstrip("\n")
        except OSError:
            raise SetupStopped(
                "Setup has two things to ask you, and there is no terminal here to ask them "
                "in. Run it in a terminal window."
            ) from None

    def secret(self, prompt: str) -> str:
        try:
            return getpass.getpass(prompt)
        except (EOFError, OSError):
            raise SetupStopped(
                "Setup has two things to ask you, and there is no terminal here to ask them "
                "in. Run it in a terminal window."
            ) from None


class System:
    """What setup does to the machine outside its own folders."""

    def run(self, command: Sequence[str]) -> tuple[int, str]:
        """Run a command. Returns its exit code and everything it printed."""
        try:
            done = subprocess.run(list(command), capture_output=True, text=True, check=False)
        except OSError as exc:
            return 127, str(exc)
        return done.returncode, (done.stdout + done.stderr).strip()

    def show(self, command: Sequence[str]) -> int:
        """Run a command the person watches and answers: it has the terminal itself."""
        try:
            return subprocess.run(list(command), check=False).returncode
        except OSError:
            return 127

    def fetch(self, url: str) -> bytes:
        """A small file from the network, whole."""
        with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
            data: bytes = response.read(4 * 1024 * 1024)
            return data

    def port_state(self, port: int) -> str:
        """Who holds a port of this machine: "free", "game" or "other"."""
        return port_state(port)

    def has_systemd(self) -> bool:
        return Path("/run/systemd/system").is_dir()

    def is_admin(self) -> bool:
        return hasattr(os, "geteuid") and os.geteuid() == 0

    def replace_process(self, argv: Sequence[str], env: Mapping[str, str]) -> None:
        """Become another program: the game itself, in the terminal."""
        os.execvpe(argv[0], list(argv), dict(env))


def read_env(path: Path) -> dict[str, str]:
    """Read a file of KEY=VALUE lines. Anything else in it is ignored."""
    found: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return found
    for line in lines:
        match = ENV_LINE_RE.match(line.strip())
        if match and match.group(2):
            found[match.group(1)] = match.group(2).strip().strip("'\"")
    return found


def write_env(path: Path, values: Mapping[str, str]) -> None:
    """Write keys to a file that only its owner can read, whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    body = "# Keys for Paracosm. Written by setup; never commit or share this file.\n" + "".join(
        f"{name}={value}\n" for name, value in sorted(values.items()) if value
    )
    try:
        handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    except PermissionError:
        # The game's own user may write its keys file but not make a file beside it (the
        # folder is the administrator's). The file is rewritten where it is: the new
        # words go in with one write, and only then is anything left over cut off, so it
        # is never empty in between.
        raw = body.encode("utf-8")
        handle = os.open(path, os.O_WRONLY)
        try:
            os.write(handle, raw)
            os.ftruncate(handle, len(raw))
            os.fsync(handle)
        finally:
            os.close(handle)
        return
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.chmod(partial, 0o600)
    partial.replace(path)


def plans_cost(count: int, cheap: bool = False) -> str:
    """What writing that many starter stories' plans costs, in words to say before it is
    spent: "about 30 cents", "about $1.30". With the everyday model it is about a cent."""
    if cheap:
        return "about a cent"
    cents = count * PLAN_USD * 100
    if cents < 95:
        return f"about {round(cents / 5) * 5} cents"
    return "about $" + f"{round(cents / 10) / 10:.2f}".removesuffix(".00")


def starters() -> int:
    """How many starter stories this copy of the game ships with."""
    from paracosm.paths import WORLDS_DIR

    return len(list(WORLDS_DIR.glob("*/world.toml")))


def money(value: float) -> str:
    return f"${value:,.2f}"


def system_python_command(which: Callable[[str], str | None] = shutil.which) -> str:
    """How this system installs its own Python, in its package manager's words."""
    for manager, command in (
        ("pacman", "sudo pacman -S --needed python"),
        ("apt-get", "sudo apt-get install -y python3"),
        ("dnf", "sudo dnf install -y python3"),
        ("zypper", "sudo zypper install -y python3"),
    ):
        if which(manager):
            return command
    return "sudo apt-get install -y python3   (or your system's own way of installing python3)"


def _pictures(key: str) -> tuple[Any, Callable[[str], bytes]]:
    """What draws a picture, given the key, and what fetches one that was drawn. Found
    when wanted: most setups draw nothing."""
    from paracosm.media.fal import Fal
    from paracosm.tools.starterart import fetch

    return Fal(key), fetch


class Setup:
    def __init__(
        self,
        layout: Layout,
        console: Console | None = None,
        system: System | None = None,
        *,
        source: Path | None = None,
        python: str = sys.executable,
        cheap: bool = False,
        dry_run: bool = False,
        foreground: bool = False,
        fake_llm: bool = False,
        test_payments: bool = False,
        telegram_api: str = "",
        telegram: Callable[[str], TelegramClient] | None = None,
        http: Callable[..., tuple[int, dict[str, str], Any]] = request_json,
        clock: Clock | None = None,
        pictures: Callable[[str], tuple[Any, Callable[[str], bytes]]] | None = None,
    ) -> None:
        self.layout = layout
        self.console = console or Console()
        self.system = system or System()
        self.source = Path(source).resolve() if source else None
        self.python = python
        self.cheap = cheap
        self.dry_run = dry_run
        self.foreground = foreground
        self.fake_llm = fake_llm
        self.test_payments = test_payments
        # Where Telegram is. Only ever set to try the whole of this against a stand-in.
        self.telegram_api = telegram_api.rstrip("/")
        self.telegram = telegram or (
            lambda token: BotAPI(token, self.telegram_api) if self.telegram_api else BotAPI(token)
        )
        self.http = http
        self.clock = clock or SystemClock()
        # What draws a picture, given the key, and what fetches it. Only ever set to stand
        # in for the vendor.
        self.pictures = pictures or _pictures
        self.me: dict[str, Any] = {}
        self.stopped_to_update = False
        # After an update: the last change the replaced copy knew of, and whether a copy
        # was replaced at all.
        self.knew = ""
        self.replaced = False
        self.first_time = True

    # -- small helpers -------------------------------------------------------------------------

    def say(self, text: str = "") -> None:
        self.console.say(text)

    @property
    def as_service(self) -> bool:
        """Whether the game ends up as a service that outlives this terminal."""
        return self.layout.kind == "server" and not self.foreground and self.system.has_systemd()

    def _engine_env(self, keys: Mapping[str, str]) -> dict[str, str]:
        """The environment the game runs in: its keys, and where its own files are."""
        engine = self.layout.app / "engine"
        return {
            **os.environ,
            **keys,
            "PYTHONPATH": str(engine / "src"),
            "PARACOSM_ROOT": str(engine),
            "PARACOSM_CONFIG": str(self.layout.config),
        }

    def _step(self, doing: str, action: Callable[[], Any]) -> Any:
        try:
            return action()
        except (SetupStopped, KeyboardInterrupt):
            raise
        except Exception as exc:  # said plainly, with what to send back
            raise SetupStopped(
                f"\nSetup stopped while {doing}.\n"
                f"  {type(exc).__name__}: {str(exc)[:300]}\n"
                "Nothing is half-done that running the same command again will not finish.\n"
                "If it stops here again, paste these four lines back to Claude."
            ) from exc

    # -- the whole of it -----------------------------------------------------------------------

    def go(self) -> int:
        """Run every step. Returns the exit code for the command line."""
        try:
            if self.dry_run:
                return self._describe()
            self.first_time = not (self.layout.config.exists() and self.layout.keys.exists())
            if self.first_time:
                self._welcome()
            self._step("putting the game in place", self.install)
            keys = self._step("checking the keys", self.keys)
            owner = self._step("finding out who you are", lambda: self.owner(keys))
            self._step("writing the settings", lambda: self.settings(owner))
            self._step("writing the starter stories", self.stories)
            self.faces(keys)
            self._step("checking everything", lambda: self.checkup(keys))
            if self.test_payments:
                self._step("switching the payment test on", self.payment_test)
            self.whats_new()  # said before the game starts: in a terminal, starting it is last
            return int(self._step("starting the game", lambda: self.launch(keys)) or 0)
        except SetupStopped as stop:
            self.say(str(stop))
            self._bring_back()
            return 1
        except KeyboardInterrupt:
            self.say("\nStopped. Nothing is lost: run the same command again to carry on.")
            self._bring_back()
            return 130

    def takeover(self) -> int:
        """Move the game to another bot: the one your players already know.

        Nothing of the game moves. Telegram knows a person, and a group, by the same
        number whichever bot they talk to, so every story, plan and Founder number is
        where it was. Only the token changes."""
        lay = self.layout
        try:
            saved = read_env(lay.keys)
            if not (saved.get(BOT_TOKEN) and lay.config.exists()):
                raise SetupStopped(
                    "The game is not set up on this machine yet. Run the same command "
                    "without --takeover first."
                )
            self.first_time = False
            self.say(
                "Moving the game to another bot. Its stories, players and plans stay as\n"
                "they are: only the bot that speaks for the game changes.\n\n"
                "Paste the token of the bot to move to. If another program runs that bot\n"
                "today, send /revoke to @BotFather first and choose the bot: the new token\n"
                "it gives you is the one to paste, and the old program's stops working.\n"
            )
            token = self._bot_token("", known=False, moving=True)
            name = self.me.get("username") or "?"
            if token == saved[BOT_TOKEN]:
                self.say(f"The game already runs as @{name}. Nothing was changed.")
                return 0
            answer = self.console.ask(f"Move the game to @{name}? Type yes to do it: ")
            if answer.strip().lower() not in ("yes", "y"):
                self.say("Nothing was changed.")
                return 0
            self._pause_for_update()
            keys = {**saved, BOT_TOKEN: token}
            write_env(lay.keys, keys)
            os.environ[BOT_TOKEN] = token
            try:
                self._step("checking everything", lambda: self.checkup(keys))
            except SetupStopped:
                # The game goes back to the bot it had, and starts again as it was.
                write_env(lay.keys, saved)
                os.environ[BOT_TOKEN] = saved[BOT_TOKEN]
                raise
            code = int(self._step("starting the game", lambda: self.launch(keys)) or 0)
            self.say(
                f"\nThe bot the game ran as before is no longer used. You can delete it in\n"
                f"@BotFather, or keep it for the next test. Players reach the game at @{name}."
            )
            return code
        except SetupStopped as stop:
            self.say(str(stop))
            self._bring_back()
            return 1
        except KeyboardInterrupt:
            self.say("\nStopped. Nothing was changed.")
            self._bring_back()
            return 130

    def site(self, given: str) -> int:
        """Put the site, and the app's way in, at an address of the maker's own.

        One Cloudflare tunnel carries the address to the game, which goes on listening on
        this machine only. Cloudflare's sign-in is the one thing asked of the person."""
        from paracosm.admin import settings as game_settings
        from paracosm.admin.tunnel import (
            DEFAULT_PORT,
            UNIT_FILE,
            Tunnel,
            TunnelStopped,
            clean_host,
        )  # fmt: skip

        lay = self.layout
        try:
            try:
                host = clean_host(given)
            except TunnelStopped as wrong:
                raise SetupStopped(str(wrong)) from None
            if not (read_env(lay.keys).get(BOT_TOKEN) and lay.config.exists()):
                raise SetupStopped(
                    "The game is not set up on this machine yet. Run the same command "
                    "without --site first."
                )
            if not (self.as_service and self.system.is_admin() and lay.units is not None):
                raise SetupStopped(
                    "The site needs the game running as a service on a server, and an "
                    "administrator to set it up. This game runs in a terminal window."
                )
            if not (lay.app / "site" / "index.html").is_file():
                raise SetupStopped(
                    "This copy of the game has no pages to serve. Update it first "
                    "(`paracosm update`), then run this again."
                )
            self.first_time = False
            with open(lay.config, "rb") as fh:
                wanted = int((tomllib.load(fh).get("api") or {}).get("port") or DEFAULT_PORT)
            port = self._port_for_the_game(wanted)
            self.say(
                f"Putting the game's site at https://{host}\n"
                "The game keeps listening on this machine only. One Cloudflare tunnel\n"
                "carries that address to it, so the server still has no open port."
            )
            if port != wanted:
                self.say(
                    f"Port {wanted} on this machine is in use by another program, so the game "
                    f"will listen on {port}.\nThe tunnel is pointed at that one."
                )
            tunnel = Tunnel(
                run=lambda command: self.system.run(command), show=self.system.show,
                say=self.say, ask=self.console.ask, fetch=self.system.fetch,
                home=Path.home(), etc=lay.config.parent, units=lay.units,
                root=lay.units.parents[2], user=lay.user or SERVICE_USER,
            )  # fmt: skip
            try:
                self._step(
                    "setting up the tunnel",
                    lambda: tunnel.up(host, port, lay.app / "deploy" / UNIT_FILE),
                )
            except TunnelStopped as wrong:
                raise SetupStopped(f"\n{wrong}") from None
            # The game is told its own address, and to open its way in.
            before = lay.config.read_text(encoding="utf-8")
            try:
                game_settings.apply(lay.config, "api.port", str(port))
                game_settings.apply(lay.config, "api.site", f"https://{host}")
            except game_settings.Refused as refused:
                lay.config.write_text(before, encoding="utf-8")
                raise SetupStopped(f"The game's settings could not be changed: {refused}") from None
            self._hand_over()
            code, said = self.system.run(["systemctl", "restart", SERVICE])
            if code != 0:
                raise SetupStopped(f"The game could not be restarted: {said[-300:]}")
            answers = self._site_answers(host)
            self.say(
                f"\nThe site is up: https://{host}"
                if answers
                else f"\nThe tunnel is set up, but https://{host} does not answer yet. A new "
                "address can take a few minutes to be known everywhere.\n"
                f"Try it in a browser shortly. If it still does not answer: paracosm logs tunnel"
            )
            self.say(
                "\nTwo things only you can do, in Telegram, with @BotFather, for your bot:\n"
                f'  1. Set its Mini App (the "main Mini App") to  https://{host}\n'
                "     That puts the map and the character sheet one tap from any scene, and\n"
                "     lets a group's scene link to its table.\n"
                f"  2. Set its privacy policy to  https://{host}/privacy\n"
                "\nAn invitation now opens either door:  paracosm invite new"
            )
            return 0 if answers else 1
        except SetupStopped as stop:
            self.say(str(stop))
            return 1
        except KeyboardInterrupt:
            self.say("\nStopped.")
            return 130

    def _port_for_the_game(self, wanted: int) -> int:
        """The port the game will listen on: the one its settings name, unless another
        program holds it. Then the next one nobody holds.

        On the maker's own machine another service held the usual port. The game could
        not start at all, and the port had to be moved by hand in two files."""
        if self.system.port_state(wanted) != "other":
            return wanted  # free, or it is the game itself listening there already
        for port in range(wanted + 1, wanted + 1 + PORT_TRIES):
            if self.system.port_state(port) == "free":
                return port
        raise SetupStopped(
            f"Port {wanted} on this machine is in use by another program, and so are the "
            f"{PORT_TRIES} after it. Choose a free one and run this again:\n"
            "  paracosm set api.port <a number between 1024 and 65535>"
        )

    def _site_answers(self, host: str) -> bool:
        """Whether the game answers at its new address, from here, within two minutes."""
        waited = 0.0
        while waited < SITE_WAIT_SECONDS:
            try:
                status, _, body = self.http("GET", f"https://{host}/v1/health", timeout=10.0)
                if status == 200 and isinstance(body, dict) and body.get("ok"):
                    return True
            except (HttpError, HttpTimeout, HttpUnreachable):
                pass
            self.clock.sleep(5.0)
            waited += 5.0
        return False

    def _bring_back(self) -> None:
        """An update stopped the game and then did not finish: start it again as it is."""
        if not self.stopped_to_update:
            return
        self.stopped_to_update = False
        code, _ = self.system.run(["systemctl", "start", "--no-block", SERVICE])
        self.say(
            "The game was stopped for this update. It has been asked to start again as it is."
            if code == 0
            else "The game was stopped for this update and is still stopped: `paracosm start`."
        )

    def _welcome(self) -> None:
        plans = plans_cost(starters(), self.cheap)
        where = (
            "It then keeps running as a service, so you can close this window."
            if self.as_service
            else "It then runs in this window until you press Ctrl+C."
        )
        self.say(
            "Paracosm setup\n\n"
            "This puts the game on this machine and starts it as a private test bot that only\n"
            "you can play. It asks you for two things and nothing else:\n\n"
            "  1. a bot token. In Telegram, message @BotFather, send /newbot, and give the\n"
            "     bot a name and a username. Use a new bot, not one that is in use.\n"
            "  2. your OpenRouter key.\n\n"
            "Both are hidden as you paste them, checked at once, and kept in a file that only\n"
            f"the game can read. Writing the starter stories costs {plans} on that key,\n"
            "once. After that, playing costs roughly ten cents a story, and the game stops\n"
            f"spending at a limit you can see with `paracosm budget`.\n\n{where}\n"
        )

    def _describe(self) -> int:
        lay = self.layout
        service = (
            f"install and start the service ({', '.join(UNIT_FILES)})"
            if self.as_service
            else "start the game in this terminal"
        )
        steps = [
            f"put the game in {lay.app}" + (f", as the user '{lay.user}'" if lay.user else ""),
            f"keep stories in {lay.data} and backups in {lay.backups}",
            f"ask for a bot token and an OpenRouter key, check them, and save them in {lay.keys}",
            "wait for your first message to the bot, to learn who the owner is",
            f"write the settings to {lay.config}",
            *(
                ["switch the payment test on: every price 1 Star, only you can buy"]
                if self.test_payments
                else []
            ),
            f"write the {starters()} starter stories' hidden plans"
            + (
                " with the everyday model"
                if self.cheap
                else f" with the top writer ({plans_cost(starters())})"
            ),
            "run the doctor and set the bot's command menu",
            service,
            f"leave the short command at {lay.command}",
        ]
        for step in steps:
            self.say(f"[dry-run] would {step}")
        self.say("[dry-run] nothing was changed")
        return 0

    # -- 1. the game in place ------------------------------------------------------------------

    def install(self) -> None:
        lay = self.layout
        if lay.user and self.system.is_admin():
            code, _ = self.system.run(["id", "-u", lay.user])
            if code != 0:
                made, said = self.system.run(
                    ["useradd", "--system", "--user-group", "--home-dir", str(lay.app),
                     "--shell", "/usr/sbin/nologin", lay.user]
                )  # fmt: skip
                if made != 0:
                    raise SetupStopped(f"Could not create the user '{lay.user}': {said[:200]}")
        for folder, mode in ((lay.data, 0o700), (lay.backups, 0o700), (lay.config.parent, 0o755),
                             (lay.app, 0o755), (lay.command.parent, 0o755)):  # fmt: skip
            folder.mkdir(parents=True, exist_ok=True)
            if folder in (lay.data, lay.backups):
                os.chmod(folder, mode)
        if self.source is not None and self.source != lay.app.resolve():
            # Which change the copy that is here knew of last, before it is replaced: its
            # own log says, and a copy from before there was a log has its version.
            self.knew = (
                changes.newest(lay.app / changes.LOG_NAME)
                or code_version(lay.app / VERSION_FILE)[:7]
            )
            self.replaced = (lay.app / "engine" / "src" / "paracosm").is_dir()
            self._pause_for_update()
            self._copy_app()
        if not (lay.app / "engine" / "src" / "paracosm").is_dir():
            raise SetupStopped(f"The game's own files are not in {lay.app}. Run start.sh again.")
        link = lay.app / "python"
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(self.python)
        self._check_python()
        # Compiled once, here: the service cannot write beside its own code.
        self.system.run([str(link), "-m", "compileall", "-q", str(lay.app / "engine" / "src")])

    def whats_new(self) -> None:
        """After an update, what changed since the version this machine had, from the log
        that came with the new code. A first setup has nothing to compare with."""
        if not self.replaced:
            return
        lines = changes.new_to(self.layout.app / changes.LOG_NAME, self.knew)
        if lines:
            self.say("\n".join(["", *lines, ""]))

    def _pause_for_update(self) -> None:
        """New code under a running game would mix two versions for a moment. A game that
        is already running is stopped first; the last step starts it again."""
        if not (self.as_service and (self.layout.app / "engine").is_dir()):
            return
        code, state = self.system.run(["systemctl", "is-active", SERVICE])
        if code == 0 and state.strip() == "active":
            self.say("Updating: the game stops for a moment and comes straight back.")
            self.system.run(["systemctl", "stop", SERVICE])
            self.stopped_to_update = True

    def _check_python(self) -> None:
        """A service can only run on a Python its own user can reach and that is whole."""
        lay = self.layout
        if lay.kind != "server":
            return
        real = os.path.realpath(self.python)
        if any(real == place or real.startswith(place + "/") for place in OFF_LIMITS):
            raise SetupStopped(
                f"The Python found here ({real}) is inside one person's own folder, and a\n"
                "service cannot use it. Install the system's own, then run the same command\n"
                f"again:\n  {system_python_command()}"
            )
        if not (lay.user and self.system.is_admin()):
            return
        code, said = self.system.run(
            ["runuser", "-u", lay.user, "--", str(lay.app / "python"), "-c",
             f"import {NEEDED_MODULES}"]
        )  # fmt: skip
        if code != 0:
            raise SetupStopped(
                f"The Python at {real} cannot run the game as the service's user:\n"
                f"  {said[-300:]}\n"
                "Install the system's whole Python, then run the same command again:\n"
                f"  {system_python_command()}"
            )

    def _copy_app(self) -> None:
        """Bring in a new copy of the code. The old one stays until the new one is whole."""
        assert self.source is not None
        lay = self.layout
        incoming = lay.app / ".incoming"
        shutil.rmtree(incoming, ignore_errors=True)
        incoming.mkdir(parents=True)
        for part in APP_PARTS:
            src = self.source / part
            if src.is_dir():
                shutil.copytree(src, incoming / part, ignore=shutil.ignore_patterns(*NOT_COPIED))
            elif src.is_file():
                shutil.copy2(src, incoming / part)
        if not (incoming / "engine" / "src" / "paracosm").is_dir():
            shutil.rmtree(incoming, ignore_errors=True)
            raise SetupStopped(f"{self.source} does not hold the game. Run start.sh again.")
        for part in APP_PARTS:
            new, live, old = incoming / part, lay.app / part, lay.app / f".old-{part}"
            if not new.exists():
                continue
            shutil.rmtree(old, ignore_errors=True)
            if live.is_dir():
                live.rename(old)
            elif live.exists():
                live.unlink()
            new.rename(live)
            shutil.rmtree(old, ignore_errors=True)
        shutil.rmtree(incoming, ignore_errors=True)
        said, kept = self.source / VERSION_FILE, lay.app / VERSION_FILE
        kept.unlink(missing_ok=True)
        if said.is_file():
            shutil.copy2(said, kept)
            os.chmod(kept, 0o644)

    # -- 2. the two keys -----------------------------------------------------------------------

    def keys(self) -> dict[str, str]:
        saved = read_env(self.layout.keys)
        known = bool(saved.get(BOT_TOKEN)) and self.layout.config.exists()
        token = self._bot_token(saved.get(BOT_TOKEN) or os.environ.get(BOT_TOKEN, ""), known)
        key = self._model_key(saved.get(MODEL_KEY) or os.environ.get(MODEL_KEY, ""))
        keys = {**saved, BOT_TOKEN: token, MODEL_KEY: key}
        write_env(self.layout.keys, keys)
        os.environ.update({BOT_TOKEN: token, MODEL_KEY: key})
        return keys

    def _bot_token(self, have: str, known: bool, *, moving: bool = False) -> str:
        """A bot token Telegram accepts, for a bot nothing else is running.

        ``known`` says this token is the one the game here already runs on: then the game
        itself may be the program that is using it, and that is not looked into.
        ``moving`` says the game is being moved to a bot that had another program: the
        advice is then to stop that program, not to make a new bot.
        """
        saved = have
        elsewhere = (
            "  Stop that program first. Or send /revoke to @BotFather and choose the bot:\n"
            "  the new token it gives you works here and the old program's stops working."
            if moving
            else "  Make a new bot with @BotFather (/newbot)\n  and paste its token instead."
        )
        for _ in range(TRIES):
            token = have or self.console.secret("Bot token (hidden): ").strip()
            have = ""
            if not TOKEN_RE.match(token):
                self.say("  That is not a bot token. It looks like 1234567890:AAE... Try again.")
                continue
            client = self.telegram(token)
            try:
                me = dict(client.call("getMe"))
                if not (known and token == saved):
                    if str(dict(client.call("getWebhookInfo")).get("url") or ""):
                        self.say(
                            "  That bot is connected to another program (it has a webhook set).\n"
                            + elsewhere
                        )
                        continue
                    client.call(
                        "getUpdates", {"offset": 0, "limit": 1, "timeout": PROBE_SECONDS},
                        timeout=PROBE_SECONDS + 10.0,
                    )  # fmt: skip
            except TelegramError as exc:
                if exc.code == 409:
                    self.say(
                        "  That bot is already being run by another program, and only one\n"
                        "  program can run a bot.\n" + elsewhere
                    )
                elif exc.code in (401, 404):
                    self.say("  Telegram does not know that token. Copy it again from @BotFather.")
                else:
                    raise SetupStopped(f"Telegram answered: {exc.description[:160]}") from None
                continue
            except (TelegramTimeout, TelegramUnreachable):
                raise SetupStopped(
                    "This machine cannot reach Telegram (api.telegram.org). Check its "
                    "connection, then run the same command again."
                ) from None
            self.me = me
            self.say(f"  @{me.get('username', '?')} ✓")
            if me.get("can_read_all_group_messages"):
                self.say(
                    "  Note: this bot's group privacy is off. The game turns it on itself, at\n"
                    "  its check further down, before the bot can be added to a group."
                )
            return token
        raise SetupStopped("No usable bot token. Run the same command again when you have one.")

    def _model_key(self, have: str) -> str:
        for _ in range(TRIES):
            key = have or self.console.secret("OpenRouter key (hidden): ").strip()
            have = ""
            if not KEY_RE.match(key):
                self.say("  That is not a key. It looks like sk-or-v1-... Try again.")
                continue
            try:
                _, _, body = self.http(
                    "GET", OPENROUTER_KEY_URL, headers={"Authorization": f"Bearer {key}"},
                    timeout=20.0,
                )  # fmt: skip
            except HttpError as exc:
                if exc.status in (401, 403):
                    self.say("  OpenRouter does not accept that key. Copy it again and retry.")
                    continue
                raise SetupStopped(f"OpenRouter answered with an error ({exc.status}).") from None
            except (HttpTimeout, HttpUnreachable):
                raise SetupStopped(
                    "This machine cannot reach OpenRouter (openrouter.ai). Check its "
                    "connection, then run the same command again."
                ) from None
            data = body.get("data", body) if isinstance(body, dict) else {}
            left = data.get("limit_remaining") if isinstance(data, dict) else None
            if isinstance(left, int | float):
                self.say(f"  accepted, with {money(float(left))} left to spend ✓")
                if float(left) < LOW_CREDIT_USD and not self.cheap:
                    need = plans_cost(starters())
                    self.say(f"  That is little. The starter stories need {need} of it.")
            else:
                self.say("  accepted ✓ (this key has no spending limit set)")
            return key
        raise SetupStopped("No usable OpenRouter key. Run the same command again when you do.")

    # -- 3. who the owner is -------------------------------------------------------------------

    def configured_owner(self) -> int | None:
        from paracosm.config import load_config

        if not self.layout.config.exists():
            return None
        return load_config(self.layout.config).owner_telegram_id

    def owner(self, keys: Mapping[str, str]) -> int:
        """Whoever messages the bot first, in a private chat. Their message is left where
        it is, so the game answers it when it starts."""
        known = self.configured_owner()
        if known is not None:
            return known
        bot = Bot(self.telegram(keys[BOT_TOKEN]))
        name = self.me.get("username", "your bot")
        self.say(f"\nNow open Telegram, find @{name} and press Start. Waiting for you...")
        deadline = self.clock.monotonic() + OWNER_WAIT_SECONDS
        while self.clock.monotonic() < deadline:
            try:
                updates = bot.get_updates(offset=0, timeout=20)
            except (TelegramTimeout, TelegramUnreachable):
                self.clock.sleep(2.0)
                continue
            except TelegramError as exc:
                if exc.code == 409:
                    raise SetupStopped(
                        "Another program started running this bot. Only one can. Stop the "
                        "other one, or make a new bot, then run the same command again."
                    ) from None
                raise
            for update in updates:
                message = update.get("message") or {}
                sender, chat = message.get("from") or {}, message.get("chat") or {}
                if chat.get("type") == "private" and sender.get("id") and not sender.get("is_bot"):
                    first = str(sender.get("first_name") or "").strip()
                    self.say(
                        f"  Hello{', ' + first if first else ''}. You are the owner: nobody "
                        "else can play until you invite them."
                    )
                    return int(sender["id"])
            # Whatever else is waiting is left for the game. Asking again at once would
            # only be handed the same things.
            self.clock.sleep(1.0)
        raise SetupStopped(
            f"Nobody pressed Start on @{name} in ten minutes. Run the same command again "
            "when you are ready: it carries on from here."
        )

    # -- 4. the settings -----------------------------------------------------------------------

    def settings(self, owner: int) -> None:
        """Written once. After that the file is the owner's, and is not touched."""
        lay = self.layout
        if lay.config.exists():
            return
        stamp = datetime.fromtimestamp(self.clock.now(), tz=UTC).strftime("%d %b %Y")
        lay.config.parent.mkdir(parents=True, exist_ok=True)
        lay.config.write_text(
            f"# Paracosm's settings on this machine. Written by setup on {stamp}.\n"
            "# It is yours to edit: setup does not write to it again.\n"
            "# Every setting, with what it does: engine/config/paracosm.example.toml\n\n"
            'env = "staging"\n'
            f'home = "{lay.data}"\n\n'
            "[access]\n"
            'mode = "allowlist"          # only you, and whoever you let in with /invite\n'
            f"owner_telegram_id = {int(owner)}\n\n"
            "[backup]\n"
            f'dir = "{lay.backups}"\n'
            + (f'\n[telegram]\napi_base = "{self.telegram_api}"\n' if self.telegram_api else ""),
            encoding="utf-8",
        )

    # -- 5. the starter stories ----------------------------------------------------------------

    def _services(self) -> Any:
        from paracosm.app import build_services
        from paracosm.config import load_config

        return build_services(load_config(self.layout.config))

    def stories(self) -> None:
        from paracosm.admin.cli import load_library
        from paracosm.game.worlds import plan_stale
        from paracosm.llm.registry import build_router
        from paracosm.tools.worldbuild import build_plans

        svc = self._services()
        try:
            library = load_library(svc)
            spines_dir = svc.config.home / "worlds"
            missing = [w for w in library.all() if library.spine(w.id) is None]
            # Plans written for an older version of the game still play. They are written
            # again all the same: what an update fixes in how a story is planned reaches a
            # player only through a new plan.
            stale = [
                w for w in library.all()
                if library.spine(w.id) is not None and plan_stale(spines_dir, w.id)
            ]  # fmt: skip
            if not missing and not stale:
                return
            cost = plans_cost(len(missing) + len(stale), self.cheap)
            if missing:
                count = len(missing) + len(stale)
                self.say(f"\nWriting {count} starter stories ({cost}, about a minute)...")
            else:
                self.say(
                    f"\nThis version of the game plans its stories better. Writing the "
                    f"{len(stale)} starter stories again ({cost}, about a minute). A story "
                    "someone is already playing keeps the plan it began with..."
                )
            titles = {w.id: w.title for w in library.all()}
            router = build_router(svc.ledger, svc.events, fake=self.fake_llm)
            results = build_plans(
                router, library, spines_dir, svc.clock,
                tier="default" if self.cheap else "top", scripted=self.fake_llm,
                parallel=len(missing) + len(stale), say=lambda line: None, stale=True,
            )  # fmt: skip
            for built in results:
                if built.status == "planned":
                    self.say(f"  {titles.get(built.world_id, built.world_id)} ✓")
                elif built.status == "failed":
                    kept = any(w.id == built.world_id for w in stale)
                    self.say(
                        f"  {titles.get(built.world_id, built.world_id)}: not written "
                        f"({built.detail[:90]})"
                        + (". It keeps the plan it had, and plays." if kept else "")
                    )
            if not [w for w in library.all() if library.spine(w.id) is not None]:
                raise SetupStopped(
                    "None of the starter stories could be written, so there is nothing to "
                    "play yet. The lines above say why. Run the same command again to retry."
                )
        finally:
            svc.close()

    def faces(self, keys: Mapping[str, str]) -> None:
        """The faces of the people in the starter stories, and the stories' maps. Who
        the people are and where the places lie is in the plans just written, which are
        this machine's own, so both are drawn here: once, where the game has a picture
        key. Nothing here can stop the setup: what is not drawn today is drawn at the
        next update, and one that fails does not stop the other."""
        from paracosm.admin.cli import load_library
        from paracosm.tools.starterart import draw_maps, draw_people, maps_wanted, people_wanted

        key = keys.get(PICTURE_KEY) or os.environ.get(PICTURE_KEY, "")
        if not key:
            return  # no pictures on this machine: `paracosm media on` draws them when there are
        try:
            svc = self._services()
        except Exception:
            return
        try:
            library, spines_dir = None, svc.config.home / "worlds"
            for what, draw, wanted in (
                ("faces", draw_people, people_wanted), ("maps", draw_maps, maps_wanted),
            ):  # fmt: skip
                try:
                    library = library or load_library(svc)
                    if not wanted(library, spines_dir):
                        continue  # all there: the picture service is not gone to
                    fal, download = self.pictures(key)
                    draw(svc, library, fal, spines_dir, say=self.say, download=download)
                except Exception as exc:  # whatever it was, the game is no worse for it
                    self.say(f"  The {what} could not be drawn just now ({type(exc).__name__}). "
                             "The next update tries again.")  # fmt: skip
        finally:
            svc.close()

    # -- 6. the doctor -------------------------------------------------------------------------

    def checkup(self, keys: Mapping[str, str]) -> None:
        from paracosm.admin import doctor as doctoring
        from paracosm.admin.cli import load_library
        from paracosm.llm.registry import load_router_config

        client = self.telegram(keys[BOT_TOKEN])
        svc = self._services()
        try:
            doctor = doctoring.Doctor(
                svc, load_library(svc),
                bot_call=lambda method, params: client.call(method, params, timeout=10.0),
                routes=load_router_config(),
            )  # fmt: skip
            checks = doctor.run(fix=True)
        finally:
            svc.close()
        failed = [c for c in checks if c.status == doctoring.FAIL]
        notes = sum(1 for c in checks if c.status == doctoring.WARN)
        if failed:
            lines = "\n".join(f"  {c.name}: {c.detail}" for c in failed)
            raise SetupStopped(
                "\nThe game is set up but will not start until this is put right:\n"
                f"{lines}\nThen run the same command again."
            )
        extra = f" ({notes} notes that do not stop you: `paracosm doctor` lists them)"
        self.say(
            "\nChecked: everything the game needs is in place" + (extra if notes else "") + "."
        )

    # -- 6b. the payment test, when asked for --------------------------------------------------

    def payment_test(self) -> None:
        """Every price 1 Star, and only the owner can buy. The game reads the switch when
        it starts, which is the next thing that happens."""
        svc = self._services()
        try:
            if svc.config.env == "production":
                raise SetupStopped("The payment test does not run on a production game.")
            svc.switches.set("payment_test", True, reason="start.sh --test-payments", by="setup")
        finally:
            svc.close()

    # -- 7. start ------------------------------------------------------------------------------

    def _write_command(self) -> None:
        """The short ``paracosm`` command, with this machine's paths filled in."""
        lay = self.layout
        template = (lay.app / "deploy" / WRAPPER_TEMPLATE).read_text(encoding="utf-8")
        filled = (
            template.replace("@APP@", str(lay.app))
            .replace("@PYTHON@", str(lay.app / "python"))
            .replace("@CONFIG@", str(lay.config))
            .replace("@KEYS@", str(lay.keys))
            .replace("@USER@", lay.user or "")
            .replace("@SERVICE@", SERVICE if self.as_service else "")
        )
        lay.command.parent.mkdir(parents=True, exist_ok=True)
        lay.command.write_text(filled, encoding="utf-8")
        os.chmod(lay.command, 0o755)

    def _hand_over(self) -> None:
        """Give the service's own user what is its own. Setup ran as the administrator."""
        lay = self.layout
        if not (lay.user and self.system.is_admin()):
            return
        for target in (lay.data, lay.backups, lay.keys):
            self.system.run(["chown", "-R", f"{lay.user}:{lay.user}", str(target)])
        self.system.run(["chgrp", lay.user, str(lay.config)])
        os.chmod(lay.config, 0o640)
        os.chmod(lay.keys, 0o600)

    def launch(self, keys: Mapping[str, str]) -> int:
        self._write_command()
        self._hand_over()
        if self.as_service:
            return self._start_service()
        return self._run_here(keys)

    def _start_service(self) -> int:
        lay = self.layout
        assert lay.units is not None
        lay.units.mkdir(parents=True, exist_ok=True)
        for unit in UNIT_FILES:
            shutil.copy2(lay.app / "deploy" / unit, lay.units / unit)
        for command in (
            ["systemctl", "daemon-reload"],
            ["systemctl", "enable", SERVICE, BACKUP_TIMER],
            ["systemctl", "restart", BACKUP_TIMER],
            ["systemctl", "restart", SERVICE],
        ):
            code, said = self.system.run(command)
            if code != 0:
                _, log = self.system.run(["journalctl", "-u", SERVICE, "-n", "15", "--no-pager"])
                raise SetupStopped(
                    f"\nThe service could not be started ({' '.join(command)}):\n"
                    f"  {said[-400:]}\n{log[-1200:]}\n"
                    "The game itself is set up. Paste these lines back to Claude."
                )
        waited = 0.0
        while waited < START_WAIT_SECONDS:
            code, state = self.system.run(["systemctl", "is-active", SERVICE])
            if code == 0 and state.strip() == "active":
                self.stopped_to_update = False
                self._goodbye(running=True)
                return 0
            self.clock.sleep(2.0)
            waited += 2.0
        _, log = self.system.run(["journalctl", "-u", SERVICE, "-n", "15", "--no-pager"])
        raise SetupStopped(
            "\nThe service was started but has not come up. Its last words:\n"
            f"{log[-1200:]}\n"
            "Paste these lines back to Claude."
        )

    def _run_here(self, keys: Mapping[str, str]) -> int:
        lay = self.layout
        self._goodbye(running=False)
        game = [str(lay.app / "python"), "-m", "paracosm", "--config", str(lay.config), "run"]
        if lay.user and self.system.is_admin():
            game = ["runuser", "-u", lay.user, "--", *game]  # never as the administrator
        self.system.replace_process(game, self._engine_env(keys))
        return 0

    def _goodbye(self, *, running: bool) -> None:
        name = self.me.get("username") or "your bot"
        command = self.layout.command if self.layout.kind == "home" else Path("paracosm")
        if running:
            self.say(
                f"\nParacosm is running as @{name}. Go to Telegram: your Start has been "
                "answered.\nYou can close this window. The game keeps running, and comes "
                "back by itself after a restart.\n"
                if self.first_time
                else f"\nParacosm is up to date and running as @{name}.\n"
            )
            self.say(f"  {command} status    is it running?")
            self.say(f"  {command} logs      what it has been doing")
            self.say(f"  {command} stop      stop it ({command} start brings it back)")
        else:
            answered = " Go to Telegram: your Start is about to be answered."
            self.say(
                f"\nStarting Paracosm as @{name} in this window."
                + (answered if self.first_time else "")
                + "\nIt runs until you press Ctrl+C or close the window.\n"
            )
        self.say(f"  {command} report    a short report to paste back to Claude")
        self.say("  /invite            in Telegram, sent to your bot: a link that lets a friend in")
        if self.test_payments:
            self.say(
                "\nThe payment test is on: every price is 1 Star, and only you can buy.\n"
                "In Telegram, send /paytest to your bot and follow its five steps. You need\n"
                "a few Stars in your Telegram account (Settings, My Stars).\n"
                f"When you are done:  {command} paytest off"
            )
        self.say(
            "\nTo update the game later, paste the same line you started with."
            if running
            else "\nTo start it again later, or to update it, paste the same line you started with."
        )


def default_layout(system: System, *, home: Path | None = None, root: Path | None = None) -> Layout:
    """A server's layout for an administrator, a folder of one's own for anybody else."""
    if root is not None:
        return Layout.server(root)
    if system.is_admin():
        return Layout.server()
    return Layout.home(home or (Path.home() / "paracosm"))
