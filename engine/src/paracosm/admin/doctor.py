"""``paracosm doctor``: everything that should be true before strangers play, checked.

Each line is PASS, WARN or FAIL with one sentence that says what to do. A FAIL means do
not open the doors. With ``--live`` the bot's own settings are read from Telegram, since
the two that matter most (privacy mode, and no topics in private chats) are set in
BotFather and cannot be seen from this machine any other way.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paracosm.admin.backup import list_backups, made_at
from paracosm.admin.watchdog import heartbeat_age
from paracosm.api.server import site_for
from paracosm.api.site import SiteError
from paracosm.app import Services
from paracosm.billing.appstore import APP_KEY_ENV as STORE_APP_KEY
from paracosm.billing.appstore import AUTH_ENV as STORE_AUTH
from paracosm.billing.appstore import KEY_ENV as STORE_KEY
from paracosm.billing.appstore import SIGNING_ENV as STORE_SIGNING
from paracosm.billing.appstore import SWITCH as STORE_SWITCH
from paracosm.config import SEED_LINES
from paracosm.game.worlds import WorldLibrary, plan_stale
from paracosm.net import port_state
from paracosm.notify.push import SWITCH as PUSH_SWITCH
from paracosm.notify.push import last_trouble
from paracosm.store.db import MIGRATIONS

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
ENCRYPTED_FILESYSTEMS = ("ecryptfs", "fuse.gocryptfs", "fuse.encfs", "fuse.cryfs")
MIN_FREE_BYTES = 1 << 30
BACKUP_STALE_HOURS = 26
# What to do about each thing the push service says is wrong with a notification.
PUSH_HINTS = {
    "InvalidCredentials": "the app's push key at Apple is missing or was revoked. "
    "`eas credentials` in the app folder makes a new one",
    "UNAUTHORIZED": "push security is on at Expo, and EXPO_ACCESS_TOKEN in the keys file "
    "is missing or wrong",
    "MessageRateExceeded": "too many went to one phone at once. It passes by itself",
}

# The commands Telegram shows in its menu, by where the bot is being talked to.
PRIVATE_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Open the shelf of stories"),
    ("new", "Put this story aside and choose another"),
    ("build", "Describe a world and play it"),
    ("hero", "Describe someone of your own to play"),
    ("help", "How to play"),
    ("sheet", "Your character"),
    ("quests", "Your goal and where things stand"),
    ("recap", "The story so far"),
    ("rolls", "Every roll, and what was set before it"),
    ("plans", "Your plan, and what a plan gives"),
    ("me", "Where you stand: your plan, your stories, your marks"),
    ("passport", "The endings you have found and what you kept"),
    ("saves", "Your stories: come back to one, take a copy, or delete it"),
    ("board", "What is being worked on, and your vote"),
    ("news", "What changed"),
    ("about", "Who makes this"),
    ("feedback", "Tell the maker one thing"),
    ("report", "Report the last scene"),
    ("support", "Ask a person for help"),
    ("paysupport", "A question about a payment"),
    ("terms", "The terms, in short"),
    ("privacy", "What is kept, and why"),
    ("deletemydata", "Delete your stories and your account"),
)
# What the game needs of the bot's own settings at Telegram. A bot can set these for
# itself (setMySettings, Bot API 10.5), so a fix puts them right and nobody is sent to
# BotFather. False for the first is privacy mode ON: the bot is sent only what is
# addressed to it. Topics in private chats add a fee to every Stars purchase.
OWN_SETTINGS: tuple[tuple[str, bool], ...] = (
    ("can_read_all_group_messages", False),
    ("has_topics_enabled", False),
)
FIX = "`paracosm doctor --live --fix`"
# At a table these are a player's own. Telegram can show such a command, and its answer,
# to the one who sent it and to nobody else ("ephemeral" commands, Bot API 10.2). Which
# they are was the owner's choice (Review 13): what a table shares stays in front of it.
PRIVATE_AT_A_TABLE = ("sheet", "report", "help", "terms", "privacy")
GROUP_COMMANDS: tuple[tuple[str, str], ...] = (
    ("start", "Open the shelf of stories for this table"),
    ("join", "Take a seat"),
    ("leave", "Give up your seat"),
    ("table", "Who is playing, and the pace"),
    ("look", "The scene again"),
    ("sheet", "Your character"),
    ("quests", "The goal and where things stand"),
    ("recap", "The story so far"),
    ("rolls", "Every roll, and what was set before it"),
    ("pace", "Host: live, relaxed or post"),
    ("next", "Host: close the round now"),
    ("new", "Host: put this story aside"),
    ("deletetable", "Host: delete this table's stories"),
    ("report", "Report the last scene"),
    ("help", "How to play at a table"),
    ("terms", "The terms, in short"),
    ("privacy", "What is kept, and why"),
)


@dataclass(frozen=True)
class Check:
    status: str
    name: str
    detail: str


def mount_of(path: Path, mounts: str | None = None) -> tuple[str, str, str] | None:
    """The (device, mount point, filesystem) a path lives on, from the kernel's table."""
    if mounts is None:
        try:
            mounts = Path("/proc/mounts").read_text()
        except OSError:
            return None
    target = str(path.resolve())
    best: tuple[str, str, str] | None = None
    for line in mounts.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, point, kind = parts[0], parts[1].replace("\\040", " "), parts[2]
        inside = target == point or target.startswith(point.rstrip("/") + "/")
        if inside and (best is None or len(point) > len(best[1])):
            best = (device, point, kind)
    return best


def looks_encrypted(mount: tuple[str, str, str] | None) -> bool:
    if mount is None:
        return False
    device, _, kind = mount
    return device.startswith("/dev/mapper/") or kind in ENCRYPTED_FILESYSTEMS


def _integrity(path: Path) -> str:
    conn = sqlite3.connect(path)
    try:
        return str(conn.execute("PRAGMA integrity_check").fetchone()[0])
    except sqlite3.Error as exc:
        return str(exc)
    finally:
        conn.close()


class Doctor:
    def __init__(
        self,
        svc: Services,
        library: WorldLibrary | None = None,
        *,
        env: Mapping[str, str] | None = None,
        bot_call: Callable[[str, dict[str, Any] | None], Any] | None = None,
        routes: Mapping[str, Any] | None = None,
        ports: Callable[[int], str] = port_state,
    ) -> None:
        self.svc = svc
        self.library = library
        self.env = os.environ if env is None else env
        self.bot_call = bot_call  # None: the bot's own settings are not looked at
        self.routes = routes  # the loaded models.toml, when the caller has it
        self.ports = ports  # who holds a port of this machine: free, game or other
        self.checks: list[Check] = []

    def add(self, status: str, name: str, detail: str) -> None:
        self.checks.append(Check(status, name, detail))

    @property
    def prod(self) -> bool:
        return self.svc.config.env == "prod"

    def _serious(self) -> str:
        """How bad a missing safeguard is: it stops a launch, and only nags in development."""
        return FAIL if self.prod else WARN

    # -- the checks ------------------------------------------------------------------------

    def storage(self) -> None:
        home = Path(self.svc.config.home)
        if self.svc.config.section("storage").get("mounted") and not os.path.ismount(home):
            # A volume that has to be opened by hand after a restart. Starting without it
            # would begin an empty game in the folder underneath, on the bare disk.
            self.add(
                FAIL, "data volume",
                f"{home} is meant to be a volume of its own and nothing is mounted there. "
                "Open it and mount it, then start the game again.",
            )  # fmt: skip
            return
        try:
            probe = home / ".doctor-probe"
            probe.write_text("ok")
            probe.unlink()
            self.add(PASS, "data folder", f"{home} is writable")
        except OSError as exc:
            self.add(FAIL, "data folder", f"{home} cannot be written to: {exc}")
        free = shutil.disk_usage(home).free
        if free < MIN_FREE_BYTES:
            self.add(WARN, "disk space", f"only {free / (1 << 20):.0f} MB free under {home}")
        else:
            self.add(PASS, "disk space", f"{free / (1 << 30):.1f} GB free")
        asserted = bool(self.svc.config.section("storage").get("encrypted"))
        mount = mount_of(home)
        if looks_encrypted(mount):
            self.add(PASS, "encryption at rest", f"{home} is on an encrypted volume")
        elif asserted:
            self.add(PASS, "encryption at rest", "the config says the volume is encrypted")
        else:
            self.add(
                self._serious(), "encryption at rest",
                f"{home} does not look like an encrypted volume. Telegram requires player data "
                "to be encrypted at rest. Put it on one, or set [storage] encrypted = true if "
                "the disk is encrypted in a way that cannot be seen from here.",
            )  # fmt: skip

    def databases(self) -> None:
        home = Path(self.svc.config.home)
        latest = max(version for version, _ in MIGRATIONS)
        version = self.svc.db.schema_version()
        if version == latest:
            self.add(PASS, "database schema", f"version {version}")
        else:
            self.add(FAIL, "database schema", f"version {version}, expected {latest}")
        result = _integrity(home / "main.db")
        self.add(PASS if result == "ok" else FAIL, "main database", result)
        tables = sorted((home / "tables").glob("*/table.db")) if (home / "tables").is_dir() else []
        broken = [t.parent.name for t in tables[:200] if _integrity(t) != "ok"]
        if broken:
            self.add(FAIL, "table databases", f"{len(broken)} damaged: {', '.join(broken[:5])}")
        else:
            checked = min(len(tables), 200)
            self.add(PASS, "table databases", f"{checked} of {len(tables)} checked, all whole")

    def settings(self) -> None:
        cfg = self.svc.config
        if cfg.owner_telegram_id is None:
            self.add(
                self._serious(), "owner",
                "no owner_telegram_id is set: the desk has nobody to tell, and alarms go nowhere",
            )  # fmt: skip
        else:
            self.add(PASS, "owner", "set")
        if cfg.terms_version.startswith("draft"):
            status = FAIL if cfg.access_mode == "open" else WARN
            self.add(
                status, "terms",
                f"players accept terms version \"{cfg.terms_version}\". Approve the terms and "
                "set [legal] terms_version before the doors open.",
            )  # fmt: skip
        else:
            self.add(PASS, "terms", f"version {cfg.terms_version}")
        links = cfg.section("links")
        missing = [name for name in ("terms", "privacy") if not str(links.get(name, "")).strip()]
        if missing:
            self.add(
                WARN, "links",
                f"no [links] {' or '.join(missing)}: /terms and /privacy show only the summary",
            )  # fmt: skip
        else:
            self.add(PASS, "links", "terms and privacy link to their full text")
        if cfg.access_mode == "open":
            self.add(WARN, "doors", "open: anyone on Telegram can play")
        else:
            invited = len(self.svc.identities.allowlist())
            self.add(PASS, "doors", f"closed, with {invited} on the allowlist")
        for name, on in self.svc.switches.all().items():
            if on and name in ("maintenance", "free_play_paused", "sales_stopped", "media_paused"):
                self.add(WARN, f"switch {name}", "is on")

    def secrets(self) -> None:
        """Whether each secret is present. Their values are never read out."""
        if self.env.get("PARACOSM_BOT_TOKEN"):
            self.add(PASS, "bot token", "present")
        else:
            self.add(self._serious(), "bot token", "PARACOSM_BOT_TOKEN is not set")
        have_openrouter = bool(self.env.get("OPENROUTER_API_KEY"))
        have_anthropic = bool(self.env.get("ANTHROPIC_API_KEY"))
        if have_openrouter or have_anthropic:
            which = [n for n, ok in (("OpenRouter", have_openrouter),
                                     ("Anthropic", have_anthropic)) if ok]  # fmt: skip
            self.add(PASS, "model keys", " and ".join(which))
        else:
            self.add(
                self._serious(), "model keys",
                "neither OPENROUTER_API_KEY nor ANTHROPIC_API_KEY is set: only the scripted "
                "stand-in models can run",
            )  # fmt: skip

    def pictures(self) -> None:
        """What the game can show: its starter worlds' own pictures, and whatever a key adds."""
        from paracosm.media.studio import OPENING_FILE
        from paracosm.paths import WORLDS_DIR

        every = self.library.all() if self.library is not None else []
        # Only a world with a folder of its own has anywhere to keep a picture.
        worlds = [w for w in every if (WORLDS_DIR / w.id / "world.toml").is_file()]
        have = [w.id for w in worlds if (WORLDS_DIR / w.id / OPENING_FILE).is_file()]
        if worlds and len(have) < len(worlds):
            missing = sorted({w.id for w in worlds} - set(have))
            self.add(WARN, "starter pictures", f"no opening picture for: {', '.join(missing)}")
        elif worlds:
            self.add(PASS, "starter pictures", f"{len(have)} of {len(worlds)} worlds open with one")
        if self.svc.switches.get("media_paused"):
            return  # said already, among the switches that are on
        if self.env.get("FAL_KEY"):
            self.add(
                PASS, "pictures", "a key is set: pictures, clips and voice for plans with them"
            )
            self._people_faces()
            self._maps()
        else:
            self.add(
                PASS, "pictures",
                "no FAL_KEY: the game is words and its starter pictures. "
                "`paracosm media on` adds the rest",
            )  # fmt: skip

    def _people_faces(self) -> None:
        """Whether the people in the stories have the faces the maker asked for."""
        from paracosm.media import faces
        from paracosm.tools.starterart import people_wanted

        mode = self.svc.config.people_faces
        if mode != faces.EVERYONE:
            said = "off" if mode == faces.OFF else "drawn as each is met, on plans with pictures"
            self.add(PASS, "faces", f"of the people a hero meets: {said} (faces.people)")
            return
        if self.library is None:
            return
        missing = people_wanted(self.library, self.svc.config.home / "worlds")
        if missing:
            self.add(
                WARN, "faces",
                f"{missing} of the people in the stories have no face yet. "
                "`paracosm worlds art --people` draws them (under a cent each)",
            )  # fmt: skip
        else:
            self.add(PASS, "faces", "everyone in the stories' plans who has a look has a face")

    def _maps(self) -> None:
        """Whether the stories have the maps the maker asked for."""
        from paracosm.tools.starterart import maps_wanted

        if not self.svc.config.maps_drawn:
            self.add(PASS, "maps", "of the stories' places: off (maps.drawn)")
            return
        if self.library is None:
            return
        missing = maps_wanted(self.library, self.svc.config.home / "worlds")
        if missing:
            self.add(
                WARN, "maps",
                f"{missing} of the stories {'has' if missing == 1 else 'have'} no map yet. "
                "`paracosm worlds art --maps` draws them (about a cent each)",
            )  # fmt: skip
        else:
            self.add(PASS, "maps", "every story whose plan lists its places has its map")

    def scenes(self) -> None:
        """Scenes to step into: whether one could be started, and whether the video
        vendor's count has kept step with the game's."""
        from paracosm.media.config import load_media
        from paracosm.media.reactor import KEY_ENV as VIDEO_KEY
        from paracosm.media.walk import SWITCH, offered, standing

        on, key = self.svc.switches.get(SWITCH), bool(self.env.get(VIDEO_KEY))
        site = str(self.svc.config.section("api").get("site") or "")
        if not on and not key:
            self.add(PASS, "scenes", "none can be stepped into (walks is off): `paracosm walks on`")
            return
        if on and not key:
            self.add(WARN, "scenes", f"walks is on, but {VIDEO_KEY} is not set: none is offered. "
                     "`paracosm walks on` asks for the key")  # fmt: skip
            return
        if on and not site:
            self.add(WARN, "scenes", "walks is on, but the site has no address (api.site), so "
                     "the page that shows a scene cannot be reached: none is offered")  # fmt: skip
            return
        found = standing(self.svc.db, self.svc.clock, load_media().walk)
        audit = found["audit"]
        if audit and audit.get("drift") and not audit.get("seen"):
            self.add(WARN, "scenes", f"on {audit['day']} the video vendor counted more scene "
                     f"time than the game did ({', '.join(audit['drift'])}): `paracosm walks` "
                     "shows both counts, and `paracosm walks on` opens scenes again")  # fmt: skip
            return
        state = "open" if on else "closed (the key is here: `paracosm walks on` opens them)"
        self.add(PASS, "scenes", f"{state}: {found['places']} at once at most, booked at "
                 f"${found['price']:.4f} a second")  # fmt: skip
        if not on:
            return
        # Open is not the same as offered: the button is shown only where it leads somewhere.
        who, missing = offered(self.svc, self.env)
        if missing:
            self.add(WARN, "scenes offered", "to nobody yet: " + "; ".join(missing))
        elif not who:
            hint = (
                "`paracosm walks pilot 2` gives everyone you have let in two a month"
                if self.svc.config.access_mode == "allowlist"
                else "a plan on sale must include them, or `paracosm set sell.walk true`"
            )
            self.add(WARN, "scenes offered", f"to nobody yet: no plan in use includes them. {hint}")
        else:
            self.add(PASS, "scenes offered", "to " + "; ".join(who))

    def app_purchases(self) -> None:
        """Plans bought in the iPhone app: whether the game can ask about them, and
        whether it is told when one changes."""
        env, config, on = self.env, self.svc.config, self.svc.switches.get(STORE_SWITCH)
        asks = bool(env.get(STORE_KEY))
        if not on and not asks:
            self.add(PASS, "app purchases", "nothing is sold in the app (apple_payments is off)")
            return
        if on and not asks:
            self.add(
                FAIL if self.prod else WARN, "app purchases",
                f"apple_payments is on, but {STORE_KEY} is not set: the game cannot ask the "
                "purchase provider what anyone holds, so nothing bought would be given. "
                "`paracosm purchases on` sets it up",
            )  # fmt: skip
            return
        if not (env.get(STORE_AUTH) or env.get(STORE_SIGNING)):
            self.add(
                WARN, "app purchases",
                f"notices from the purchase provider are not listened to: set {STORE_AUTH} or "
                f"{STORE_SIGNING} (`paracosm purchases on` does). Until then a change is "
                "found when the app asks, or when a plan's month runs out",
            )  # fmt: skip
        elif on and not (env.get(STORE_APP_KEY) or config.section("apple").get("sdk_key")):
            self.add(
                WARN, "app purchases",
                "apple_payments is on, but the app is handed no key of its own to open the "
                "store with, so its Plans screen has nothing to show. `paracosm purchases "
                "on` asks for it",
            )  # fmt: skip
        elif on and config.section("apple").get("accept_sandbox", True) is False:
            self.add(
                WARN, "app purchases",
                "Apple's test purchases do not count (apple.accept_sandbox is false). Apple's "
                "reviewers buy that way, so a version sent for review now would be sent "
                "back: paracosm set apple.accept_sandbox true",
            )  # fmt: skip
        else:
            state = "on sale" if on else "ready, and not on sale (apple_payments is off)"
            self.add(PASS, "app purchases", f"the game can ask and is told: {state}")

    def app_notifications(self) -> None:
        """Notifications on players' phones: whether any are sent, and whether the push
        service is taking them."""
        on = self.svc.switches.get(PUSH_SWITCH)
        phones = int(self.svc.db.scalar("SELECT COUNT(*) FROM push_addresses") or 0)
        asked = f"{phones} phone(s) have asked to be told"
        if not on:
            self.add(PASS, "notifications", f"none are sent (app_notifications is off); {asked}")
            return
        if not int(self.svc.config.section("api").get("port") or 0):
            self.add(
                WARN, "notifications",
                "app_notifications is on, but the app has no way in ([api] port is not set), "
                "so no phone can ask to be told",
            )  # fmt: skip
            return
        trouble = last_trouble(self.svc.db)
        if trouble is not None and self.svc.clock.now() - trouble[1] < 7 * 86_400:
            hint = PUSH_HINTS.get(trouble[0], "see docs/launch/INCIDENTS.md, notifications")
            self.add(
                WARN, "notifications",
                f"the push service last refused one with {trouble[0]}, and none has gone "
                f"through since: {hint}",
            )  # fmt: skip
            return
        self.add(PASS, "notifications", f"on: {asked}")

    def app_door(self) -> None:
        """The app's way in, if this game has one."""
        section = self.svc.config.section("api")
        port = int(section.get("port") or 0)
        if not port:
            self.add(PASS, "app", "no API port is set: the game is reached through Telegram only")
            return
        host = str(section.get("host") or "127.0.0.1")
        if host not in ("127.0.0.1", "::1", "localhost"):
            self.add(
                FAIL, "app",
                f"the API listens on {host}: it must listen on this machine only and be "
                "reached through a tunnel, so that the box has no open port",
            )  # fmt: skip
            return
        try:
            pages = site_for(dict(section))
        except SiteError as wrong:
            self.add(FAIL, "app", str(wrong))
            return
        if self.ports(port) == "other":
            site = str(section.get("site") or "").replace("https://", "").rstrip("/")
            fix = (
                f"`paracosm site {site}` moves the game to a free port and points the tunnel at it"
                if site
                else "`paracosm set api.port <a free port>` moves it"
            )
            self.add(
                WARN, "app",
                f"port {port} on this machine is held by another program, so the game's "
                f"site and app cannot open (play in Telegram is not affected). {fix}",
            )  # fmt: skip
            return
        if not section.get("site"):
            self.add(WARN, "app", f"the API is on port {port}, but [api] site is not set: links "
                     "on cards and the button under a scene have nowhere to point")  # fmt: skip
        elif pages is None and not section.get("origins"):
            self.add(
                WARN, "app",
                "the app's pages are not served from here, and [api] origins names no other "
                "address that may call the API: the web build cannot work",
            )  # fmt: skip
        else:
            where = f"with the app's pages ({len(pages)} files)" if pages else "the API alone"
            self.add(PASS, "app", f"listens on this machine only, port {port}, {where}")
        if self.svc.switches.get("app_devices"):
            self.add(
                WARN, "app",
                "open to any install or browser: who may play is the doors' business, but "
                "nothing yet proves that an install is one device and not a script",
            )  # fmt: skip
        else:
            self.add(
                PASS, "app",
                "new installs need an invitation; inside Telegram it is each player's own "
                "table view (`paracosm switch app_devices on` opens it to everyone)",
            )  # fmt: skip

    def models(self) -> None:
        if self.routes is None:
            return
        known = set(self.routes.get("models", {}))
        problems = []
        for role, tiers in self.routes.get("roles", {}).items():
            for tier, chain in tiers.items():
                if not chain:
                    problems.append(f"{role}/{tier} has no model")
                problems.extend(f"{role}/{tier} names unknown model {m}" for m in chain
                                if m not in known)  # fmt: skip
                if len(chain) == 1 and tier == "default":
                    problems.append(f"{role}/{tier} has no second model for an outage")
        if problems:
            self.add(FAIL, "model routes", "; ".join(problems))
        else:
            self.add(PASS, "model routes", "every role has a model and a fallback")

    def hidden_reasoning(self) -> None:
        """Hosts that reasoned although the model was told not to, in the last day. The
        game keeps away from such a host by itself; this is so that the maker knows."""
        rows = self.svc.db.query(
            "SELECT props FROM events WHERE name = 'model.reasoned' AND ts >= ?",
            (self.svc.clock.now() - 86_400.0,),
        )
        seen: dict[tuple[str, str], int] = {}
        for row in rows:
            try:
                props = json.loads(row["props"] or "{}")
            except ValueError:
                continue
            key = (str(props.get("model") or "?"), str(props.get("host") or "?"))
            seen[key] = seen.get(key, 0) + 1
        if not seen:
            return
        told = "; ".join(f"{model} at {host}, {count} time(s)"
                         for (model, host), count in sorted(seen.items()))  # fmt: skip
        self.add(
            WARN, "hidden reasoning",
            f"told not to reason, and reasoned all the same in the last day: {told}. That "
            "cuts scenes short; each was asked for again elsewhere, and the game keeps away "
            "from such a host for six hours. To keep away for good, name it under the "
            "model in config/models.toml: avoid_hosts = [\"the host\"]",
        )  # fmt: skip

    def worlds(self) -> None:
        if self.library is None:
            return
        playable = self.library.playable()
        problems = dict(getattr(self.library, "problems", {}) or {})
        if problems:
            names = ", ".join(sorted(problems))
            # In development the built-in demonstration story stands in for them.
            self.add(
                FAIL if (not playable and self.prod) else WARN, "starter worlds",
                f"{len(playable)} can be played; not ready: {names}. Run `paracosm worlds build`.",
            )  # fmt: skip
        elif not playable:
            self.add(self._serious(), "starter worlds", "none: run `paracosm worlds build`")
        else:
            self.add(PASS, "starter worlds", f"{len(playable)} ready, each with its hidden plan")
        spines_dir = self.svc.config.home / "worlds"
        old = sorted(w.id for w in playable if plan_stale(spines_dir, w.id))
        if old:
            self.add(
                WARN, "starter plans",
                f"{len(old)} were written for an older version of the game ({', '.join(old)}). "
                "They play, without what has been fixed since. `paracosm worlds build --stale` "
                "writes them again (about $1 with the top writer).",
            )  # fmt: skip

    def money_and_desk(self) -> None:
        spent = [
            n for n in (*SEED_LINES, "free_play") if (self.svc.ledger.line(n).fraction or 0) >= 1
        ]
        if spent:
            self.add(WARN, "budget lines", f"spent: {', '.join(spent)}")
        else:
            self.add(PASS, "budget lines", "none is spent")
        late = self.svc.desk.overdue()
        if late:
            self.add(WARN, "the desk", f"{len(late)} items are past their deadline")
        else:
            self.add(PASS, "the desk", "nothing is overdue")
        self.selling()

    def selling(self) -> None:
        """What has to be true before a stranger's money is taken."""
        svc = self.svc
        plans = svc.catalogue.on_sale()
        over = [p.name for p in plans if p.backstop_usd_per_day <= 0]
        if not plans:
            self.add(WARN, "price list", "no plan is switched on in tiers.toml")
        elif over:
            self.add(WARN, "price list", f"no daily backstop set for: {', '.join(over)}")
        else:
            listed = ", ".join(f"{p.name} {p.stars} Stars" for p in plans)
            self.add(PASS, "price list", listed)
        if svc.switches.get("payment_test") and svc.config.env == "production":
            self.add(
                FAIL, "payment test",
                "the payment test is switched on in production, where it does nothing. "
                "Switch it off: paracosm paytest off",
            )  # fmt: skip
        if svc.sales.testing:
            self.add(
                WARN, "payments",
                "PAYMENT TEST: every price is 1 Star and only the maker can buy. "
                "`paracosm paytest off` puts the real prices back",
            )  # fmt: skip
            return
        selling = svc.switches.get("payments_enabled")
        if not selling:
            if svc.switches.get("offers_enabled"):
                self.add(WARN, "offers", "are on while payments are off: nothing will be shown")
            self.add(PASS, "payments", "off: nothing can be bought")
            return
        missing = []
        if not str(svc.config.section("legal").get("seller") or "").strip():
            missing.append("who the seller is ([legal] seller)")
        if not str(svc.config.section("links").get("terms") or "").strip():
            missing.append("a link to the full terms ([links] terms)")
        if svc.db.kv_get("econ:measured") is None:
            missing.append("`paracosm econ --measured` has never been run on real costs")
        if missing:
            self.add(FAIL, "payments", "on, but missing: " + "; ".join(missing))
        else:
            self.add(PASS, "payments", "on, with a named seller, linked terms and measured costs")
        checked = svc.db.kv_get("stars:reconciled")
        age = None if checked is None else (svc.clock.now() - float(checked)) / 3600
        if age is None or age > 26:
            self.add(WARN, "the books", "not checked against Telegram's in the last day")
        else:
            self.add(PASS, "the books", f"checked against Telegram's {age:.0f} hours ago")

    def backups(self) -> None:
        section = self.svc.config.section("backup")
        folder = str(section.get("dir") or "").strip()
        if not folder:
            self.add(
                self._serious(), "backups",
                "no [backup] dir is set, so nothing is backed up. Set it, and enable the "
                "backup timer.",
            )  # fmt: skip
            return
        archives = list_backups(Path(folder))
        when = made_at(archives[0]) if archives else None
        if when is None:
            self.add(self._serious(), "backups", f"no backup has been made in {folder}")
            return
        hours = (self.svc.clock.now() - when) / 3600
        if hours > BACKUP_STALE_HOURS:
            self.add(self._serious(), "backups", f"the newest is {hours:.0f} hours old")
        else:
            self.add(PASS, "backups", f"{len(archives)} kept, the newest {hours:.0f} hours old")
        if not str(section.get("age_recipient") or "").strip():
            self.add(
                self._serious(), "backup encryption",
                "no [backup] age_recipient: backups leave this machine unencrypted, or not at all",
            )  # fmt: skip
        else:
            self.add(PASS, "backup encryption", "encrypted to a key this machine does not hold")

    def never_verified(self) -> None:
        """What has not yet met the real service from this installation."""
        untested = []
        if not self.svc.db.kv_get("verified:telegram"):
            untested.append("Telegram (the bot has never run here with a real token)")
        real = int(self.svc.db.scalar(
            "SELECT COUNT(*) FROM usage_ledger WHERE kind = 'llm' AND ok = 1 AND model != 'fake'"
        ) or 0)  # fmt: skip
        if real == 0:
            untested.append("the models (no real call is in the ledger)")
        media = int(self.svc.db.scalar(
            "SELECT COUNT(*) FROM usage_ledger WHERE kind IN ('image', 'video', 'voice', 'walk')"
        ) or 0)  # fmt: skip
        if media == 0 and self.env.get("FAL_KEY"):
            untested.append("pictures, clips and voice")
        played = int(self.svc.db.scalar(
            "SELECT COUNT(*) FROM usage_ledger WHERE kind = 'walk' AND ok = 1"
        ) or 0)  # fmt: skip
        if played == 0 and self.env.get("REACTOR_API_KEY"):
            untested.append("a scene to step into (`paracosm walks try`, on your phone)")
        if untested:
            self.add(WARN, "never run for real", "; ".join(untested))
        else:
            self.add(PASS, "never run for real", "every outside service has answered at least once")

    def nightly(self) -> None:
        """The last nightly check of the model in use, as it left its verdict."""
        raw = self.svc.db.kv_get("nightly:last")
        try:
            verdict = json.loads(raw) if raw else None
        except ValueError:
            verdict = None
        if not isinstance(verdict, dict):
            self.add(WARN, "nightly check", "has never run: enable the nightly timer")
            return
        hours = (self.svc.clock.now() - float(verdict.get("at") or 0)) / 3600
        if verdict.get("ok") is False:
            what = "; ".join(str(f) for f in verdict.get("failures") or [])
            self.add(self._serious(), "nightly check", f"failed {hours:.0f} hours ago: {what}")
        elif hours > 48:
            self.add(WARN, "nightly check", f"last ran {hours:.0f} hours ago")
        else:
            self.add(PASS, "nightly check", f"passed {hours:.0f} hours ago")

    def running(self) -> None:
        age = heartbeat_age(self.svc.db, self.svc.clock)
        if age is None:
            self.add(WARN, "heartbeat", "the bot has never polled from this data folder")
        elif age > 120:
            self.add(WARN, "heartbeat", f"the bot last polled {age:.0f} seconds ago: not running")
        else:
            self.add(PASS, "heartbeat", f"polled {age:.0f} seconds ago")

    def bot(self, fix: bool = False) -> None:
        """The bot's settings as Telegram has them. Needs the token and the network.
        With ``fix`` the game puts right what a bot may set for itself: its command menu,
        its group privacy and topics in private chats."""
        if self.bot_call is None:
            return
        try:
            me = self.bot_call("getMe", None)
            hook = self.bot_call("getWebhookInfo", None)
        except Exception as exc:  # the doctor reports; it does not fall over
            self.add(FAIL, "bot settings", f"Telegram could not be asked: {type(exc).__name__}")
            return
        me, set_now = self._own_settings(me) if fix else (me, ())
        # Without a fix, the way to put it right is one command. After a fix that
        # Telegram refused, it is the hand-made way.
        by_hand = "Turn it on in BotFather (Bot Settings, Group Privacy)"
        refused = f"Telegram would not let the bot change it. {by_hand}"
        way = refused if fix else f"{FIX} turns it on"
        if me.get("can_read_all_group_messages"):
            self.add(
                FAIL, "group privacy",
                f"privacy mode is OFF: Telegram sends the bot every message in its groups. {way}; "
                "then remove the bot from each group and add it again. The engine drops such "
                "messages unread, but it should never be sent them.",
            )  # fmt: skip
        elif "can_read_all_group_messages" in set_now:
            self.add(
                WARN, "group privacy",
                "it was off, and has been turned on just now. Telegram applies that to a group "
                "only when the bot joins it: remove the bot from each group it is in and add "
                "it again.",
            )  # fmt: skip
        else:
            self.add(PASS, "group privacy", "on: the bot is sent only what is addressed to it")
        if me.get("can_join_groups") is False:
            self.add(WARN, "groups", "the bot cannot be added to groups, so there are no tables")
        if me.get("has_topics_enabled"):
            way = (
                "Telegram would not let the bot change it. Turn them off in BotFather"
                if fix
                else f"{FIX} turns them off"
            )
            self.add(
                FAIL, "private topics",
                "topics are enabled in private chats, which adds a 15% fee to every Stars "
                f"purchase. {way}.",
            )  # fmt: skip
        elif "has_topics_enabled" in set_now:
            self.add(
                PASS, "private topics",
                "they were on, and have been turned off just now: they add a fee to every sale",
            )  # fmt: skip
        if str(hook.get("url") or ""):
            self.add(
                FAIL, "webhook",
                "a webhook is set, so long polling will get nothing. Remove it (deleteWebhook).",
            )  # fmt: skip
        else:
            self.add(PASS, "webhook", "none: the bot is free to poll")
        self._commands(fix)

    def _own_settings(self, me: Any) -> tuple[Any, tuple[str, ...]]:
        """Set what the game needs of the bot's own settings, where Telegram has them
        otherwise. Gives the settings as they stand afterwards, and which were changed."""
        assert self.bot_call is not None
        wrong = {name: want for name, want in OWN_SETTINGS if bool(me.get(name)) != want}
        if not wrong:
            return me, ()
        try:
            self.bot_call("setMySettings", wrong)
            after = self.bot_call("getMe", None)
        except Exception:  # refused, or out of reach: the checks say what is still wrong
            return me, ()
        return after, tuple(name for name, want in wrong.items() if bool(after.get(name)) == want)

    def _commands(self, fix: bool) -> None:
        assert self.bot_call is not None
        scopes: Sequence[tuple[str, tuple[tuple[str, str], ...]]] = (
            ("all_private_chats", PRIVATE_COMMANDS),
            ("all_group_chats", GROUP_COMMANDS),
        )
        stale = []
        telegram = self.svc.config.section("telegram")
        private = PRIVATE_AT_A_TABLE if telegram.get("private_answers", True) else ()
        for scope, wanted in scopes:
            want = menu(wanted, private if scope == "all_group_chats" else ())
            # Telegram may not say back which commands it was told are private, so for
            # those the game goes by its own note of the menu it last set.
            note, marked = f"telegram:menu:{scope}", json.dumps(want, sort_keys=True)
            try:
                have = self.bot_call("getMyCommands", {"scope": {"type": scope}})
                same = have == want or (
                    _unmarked(have) == _unmarked(want) and self.svc.db.kv_get(note) == marked
                )
                if not same and fix:
                    self.bot_call("setMyCommands", {"scope": {"type": scope}, "commands": want})
                    self.svc.db.kv_set(note, marked)
                elif not same:
                    stale.append(scope)
            except Exception:
                stale.append(scope)
        if stale:
            self.add(
                WARN, "command menu",
                f"out of date for {', '.join(stale)}: run {FIX}",
            )  # fmt: skip
        else:
            self.add(PASS, "command menu", "matches what the game answers to")

    # -- all of it ---------------------------------------------------------------------------

    def run(self, *, fix: bool = False) -> list[Check]:
        self.add(PASS, "python", sys.version.split()[0])
        for step in (
            self.storage, self.databases, self.settings, self.secrets, self.models,
            self.hidden_reasoning, self.worlds,
            self.pictures, self.scenes, self.app_door, self.app_purchases,
            self.app_notifications,
            self.money_and_desk, self.backups,
            self.never_verified,
            self.nightly, self.running,
        ):  # fmt: skip
            step()
        self.bot(fix)
        return self.checks


def menu(commands: Sequence[tuple[str, str]], private: Sequence[str] = ()) -> list[dict[str, Any]]:
    """A command menu as Telegram is given it, with the commands that are for their
    sender alone marked so."""
    return [
        {
            "command": name,
            "description": text,
            **({"is_ephemeral": True} if name in private else {}),
        }
        for name, text in commands
    ]


def _unmarked(commands: Any) -> list[tuple[str, str]]:
    """A menu's names and descriptions, whatever else Telegram says of each command."""
    if not isinstance(commands, list):
        return []
    return [(str(c.get("command")), str(c.get("description"))) for c in commands]


def render(checks: Sequence[Check]) -> str:
    lines = [f"{c.status:<5} {c.name}: {c.detail}" for c in checks]
    fails = sum(1 for c in checks if c.status == FAIL)
    warns = sum(1 for c in checks if c.status == WARN)
    verdict = (
        "do not open the doors"
        if fails
        else ("fit to run" if not warns else "fit to run, with things to look at")
    )
    lines.append(f"\n{fails} failed, {warns} to look at: {verdict}.")
    return "\n".join(lines)


def exit_code(checks: Sequence[Check], strict: bool = False) -> int:
    if any(c.status == FAIL for c in checks):
        return 1
    return 1 if strict and any(c.status == WARN for c in checks) else 0
