"""``paracosm site <address>``: the site and the app's API at an address of the maker's own.

The game listens on this machine only. One Cloudflare tunnel carries an address to it:
Cloudflare's program dials out from here, and requests for the address come back down
that connection, so the server never has an open port. This module does what Cloudflare's
own guide for a tunnel made at the command line says, in the same order: sign in, make a
tunnel, point the address at it, run it as a service.

Cloudflare's sign-in is the one thing it asks of the person: they open an address in a
browser and choose their domain. Everything else is found out or done here.

It is tested against a stand-in that behaves as Cloudflare's guide says its program does,
and was first run against Cloudflare itself on the maker's own machine in December 2026,
where it put the site at its address. If it stops on a machine, it says what it was doing
and what to paste back.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TUNNEL_SERVICE = "paracosm-tunnel"
UNIT_FILE = "paracosm-tunnel.service"
DEFAULT_PORT = 8787
KEYRING = Path("usr/share/keyrings/cloudflare-main.gpg")
APT_LIST = Path("etc/apt/sources.list.d/cloudflared.list")
KEY_URL = "https://pkg.cloudflare.com/cloudflare-main.gpg"
REPO_LINE = (
    "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] "
    "https://pkg.cloudflare.com/cloudflared any main\n"
)
DOWNLOADS = (
    "https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/"
    "downloads/"
)


class TunnelStopped(Exception):
    """The tunnel cannot be set up. The message says why, for whoever is at the terminal."""


def clean_host(given: str) -> str:
    """An address as a bare name: ``https://Play.Example.com/`` is ``play.example.com``."""
    host = given.strip().lower()
    host = re.sub(r"^https?://", "", host).split("/")[0].rstrip(".")
    if not HOST_RE.match(host):
        raise TunnelStopped(
            f"'{given}' is not an address I can use. Give the name alone, on a domain you "
            "have added to Cloudflare: for example play.example.com"
        )
    return host


@dataclass
class Tunnel:
    """One tunnel, from nothing to running. Every touch of the machine goes through
    ``run`` (a command, and what it printed), ``show`` (a command the person watches and
    answers) and ``fetch`` (a file from the network), so that all of it can be tried
    against stand-ins."""

    run: Callable[[list[str]], tuple[int, str]]
    show: Callable[[list[str]], int]
    say: Callable[[str], None]
    ask: Callable[[str], str]
    fetch: Callable[[str], bytes]
    home: Path  # the home folder of whoever runs this: where Cloudflare's program keeps things
    etc: Path  # /etc/paracosm
    units: Path  # /etc/systemd/system
    root: Path = Path("/")
    user: str = "paracosm"

    @property
    def settings(self) -> Path:
        return self.etc / "tunnel.yml"

    @property
    def credentials(self) -> Path:
        return self.etc / "tunnel.json"

    # -- Cloudflare's program -------------------------------------------------------------------

    def program(self) -> str:
        """Where Cloudflare's program is, installing it first if it is not here."""
        found = shutil.which("cloudflared")
        code, _ = self.run([found or "cloudflared", "--version"])
        if code == 0:
            return found or "cloudflared"
        if self.run(["apt-get", "--version"])[0] != 0:
            if self.run(["pacman", "--version"])[0] == 0:
                return self._from_pacman()
            raise TunnelStopped(
                "Cloudflare's tunnel program (cloudflared) is not installed, and this system "
                f"has no apt-get to install it with.\nInstall it from {DOWNLOADS}\n"
                "then run the same command again."
            )
        self.say("Installing Cloudflare's tunnel program from Cloudflare's own package list.")
        keyring, listing = self.root / KEYRING, self.root / APT_LIST
        keyring.parent.mkdir(parents=True, exist_ok=True)
        keyring.write_bytes(self.fetch(KEY_URL))
        keyring.chmod(0o644)
        listing.parent.mkdir(parents=True, exist_ok=True)
        listing.write_text(REPO_LINE, encoding="utf-8")
        for command in (["apt-get", "update"], ["apt-get", "install", "-y", "cloudflared"]):
            code, said = self.run(command)
            if code != 0:
                raise TunnelStopped(
                    f"Could not install Cloudflare's tunnel program ({' '.join(command)}):\n"
                    f"  {said[-400:]}"
                )
        found = shutil.which("cloudflared") or "cloudflared"
        if self.run([found, "--version"])[0] != 0:
            raise TunnelStopped("Cloudflare's tunnel program was installed but does not run.")
        return found

    def _from_pacman(self) -> str:
        """Arch, and what is built on it, carries Cloudflare's program in its own package
        list: there is no list of Cloudflare's to add."""
        self.say("Installing Cloudflare's tunnel program with this system's package manager.")
        command = ["pacman", "-S", "--needed", "--noconfirm", "cloudflared"]
        code, said = self.run(command)
        if code != 0:
            raise TunnelStopped(
                f"Could not install Cloudflare's tunnel program ({' '.join(command)}):\n"
                f"  {said[-400:]}\nInstall it from {DOWNLOADS}\nthen run the same command again."
            )
        found = shutil.which("cloudflared") or "cloudflared"
        if self.run([found, "--version"])[0] != 0:
            raise TunnelStopped("Cloudflare's tunnel program was installed but does not run.")
        return found

    def sign_in(self, program: str, host: str) -> None:
        """Cloudflare's own sign-in, in a browser. It leaves a certificate that lets this
        machine make tunnels and point addresses of the chosen domain at them."""
        certificate = self.home / ".cloudflared" / "cert.pem"
        if certificate.is_file():
            return
        domain = ".".join(host.split(".")[-2:])
        self.say(
            "\nCloudflare now asks you to sign in. It prints an address: open it in any\n"
            f"browser, sign in, and choose the domain {domain}. Then come back here.\n"
        )
        code = self.show([program, "tunnel", "login"])
        if code != 0 or not certificate.is_file():
            raise TunnelStopped(
                "Cloudflare's sign-in did not finish. Nothing was changed. Run the same "
                "command again when you are ready."
            )

    def existing(self) -> str:
        """The tunnel this machine already has, if it has one that is whole."""
        if not (self.settings.is_file() and self.credentials.is_file()):
            return ""
        found = UUID_RE.search(self.settings.read_text(encoding="utf-8"))
        return found.group(0) if found else ""

    def create(self, program: str, host: str) -> str:
        """Make a tunnel and keep its credentials where the service can read them."""
        folder = self.home / ".cloudflared"
        before = set(folder.glob("*.json")) if folder.is_dir() else set()
        # A name of its own each time: an old tunnel of the same name is never in the way.
        name = f"paracosm-{host.split('.')[0]}-{secrets.token_hex(2)}"
        code, said = self.run([program, "tunnel", "create", name])
        if code != 0:
            raise TunnelStopped(f"Cloudflare would not make the tunnel:\n  {said[-400:]}")
        made = sorted(set(folder.glob("*.json")) - before)
        if len(made) != 1:
            raise TunnelStopped(
                "Cloudflare made the tunnel, but its credentials file is not where its guide "
                f"says it would be ({folder}). What it said:\n  {said[-400:]}"
            )
        try:
            held: Any = json.loads(made[0].read_text(encoding="utf-8"))
        except ValueError:
            held = {}
        tunnel = str(held.get("TunnelID") or "") if isinstance(held, dict) else ""
        tunnel = tunnel or made[0].stem
        if not UUID_RE.fullmatch(tunnel):
            raise TunnelStopped(f"The tunnel's credentials file names no tunnel ({made[0]}).")
        self.etc.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made[0], self.credentials)
        self.credentials.chmod(0o600)
        self.run(["chown", f"{self.user}:{self.user}", str(self.credentials)])
        return tunnel

    def point(self, program: str, tunnel: str, host: str) -> None:
        """Point the address at the tunnel. An address that already leads somewhere is
        never repointed without the person saying so."""
        code, said = self.run([program, "tunnel", "route", "dns", tunnel, host])
        if code == 0:
            return
        if "already exists" not in said.lower():
            raise TunnelStopped(
                f"Cloudflare would not point {host} at the tunnel:\n  {said[-400:]}\n"
                "Is the domain added to the Cloudflare account you signed in to?"
            )
        answer = self.ask(
            f"{host} already leads somewhere else. Point it at the game instead? "
            "Type yes to do it: "
        )
        if answer.strip().lower() not in ("yes", "y"):
            raise TunnelStopped(f"{host} was left as it is. Choose another address and run again.")
        code, said = self.run([program, "tunnel", "route", "dns", "--overwrite-dns", tunnel, host])
        if code != 0:
            raise TunnelStopped(f"Cloudflare would not repoint {host}:\n  {said[-400:]}")

    # -- this machine ---------------------------------------------------------------------------

    def write(self, program: str, tunnel: str, host: str, port: int, template: Path) -> None:
        """The tunnel's settings, as Cloudflare's guide writes them, and its service file."""
        self.etc.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(
            f"# Written by `paracosm site`. It carries {host} to the game on this machine.\n"
            f"tunnel: {tunnel}\n"
            f"credentials-file: {self.credentials}\n"
            f"url: http://127.0.0.1:{port}\n",
            encoding="utf-8",
        )
        self.settings.chmod(0o644)
        unit = template.read_text(encoding="utf-8")
        unit = (
            unit.replace("@CLOUDFLARED@", program)
            .replace("@CONFIG@", str(self.settings))
            .replace("@USER@", self.user)
        )
        self.units.mkdir(parents=True, exist_ok=True)
        (self.units / UNIT_FILE).write_text(unit, encoding="utf-8")

    def start(self) -> None:
        for command in (
            ["systemctl", "daemon-reload"],
            ["systemctl", "enable", TUNNEL_SERVICE],
            ["systemctl", "restart", TUNNEL_SERVICE],
        ):
            code, said = self.run(command)
            if code != 0:
                _, log = self.run(["journalctl", "-u", TUNNEL_SERVICE, "-n", "15", "--no-pager"])
                raise TunnelStopped(
                    f"The tunnel's service could not be started ({' '.join(command)}):\n"
                    f"  {said[-300:]}\n{log[-1000:]}"
                )

    def up(self, host: str, port: int, template: Path) -> str:
        """Everything, in order. Returns the tunnel's id. Safe to run again: a tunnel
        this machine already has is kept, and only what is missing is done."""
        program = self.program()
        # Making a tunnel and pointing an address both need the sign-in. It is asked for
        # only when its certificate is not already here.
        self.sign_in(program, host)
        tunnel = self.existing() or self.create(program, host)
        self.point(program, tunnel, host)
        self.write(program, tunnel, host, port, template)
        self.start()
        return tunnel
