"""The app as a front end: the same engine, the same queues, a different way of showing.

Telegram shows a turn by editing a message. The app is handed the turn as a record and
draws it itself, so "delivering" here is only writing down that the record is ready. A
record is fetched by the id the app made for it, which is why asking twice for the same
turn returns the same turn, and a table's feed is its turns in order, which is how the
app picks up what the game said unasked (the card after an ending, a picture).
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any

from paracosm import RULES_VERSION, __version__
from paracosm.api import apple_id
from paracosm.api.sessions import Newcomers, Session, Sessions, device_id, telegram_user
from paracosm.app import Services
from paracosm.billing.appstore import MANAGE_URL, STORE_SYNC_JOB, NotHeard, StoreUnreachable
from paracosm.billing.entitlements import day_of
from paracosm.billing.sales import IN_THE_WAY, MAX_REFUNDS_FOR_ONE_OFFS, REFUNDS_FLAG, STORES
from paracosm.community import legal
from paracosm.core.actions import Action, Reply, make_callback, start_key
from paracosm.core.commons import MEDIA
from paracosm.core.engine import Engine, shelf_line
from paracosm.core.heroes import AGE_HERO, AGE_ME, OWN
from paracosm.game.models import (
    CampaignState,
    Character,
    dump_state,
    load_state,
    strongest_first,
)
from paracosm.game.narrator import in_order_met, planned
from paracosm.game.pacing import chapter_count, clock_text, status_line
from paracosm.game.places import found_places, place_now
from paracosm.game.saga import place
from paracosm.game.spine import CELLS, Spine
from paracosm.game.text import first_namings
from paracosm.game.verbs import best_at, strength
from paracosm.game.worlds import World
from paracosm.ids import TABLE, is_id
from paracosm.media import faces, maps
from paracosm.media.palette import checked, is_light
from paracosm.media.prompts import ARCH
from paracosm.media.walk import WalkRefused
from paracosm.notify.push import BadAddress
from paracosm.safety.invites import PREFIX as INVITE_PREFIX
from paracosm.store import mediastore
from paracosm.store.identities import Player, TableRef
from paracosm.store.tables import TableStore, TurnRow
from paracosm.telegram.frontend import BOT_NAME_KEY

PLATFORM = "app"
# What a chat shows as a card and the app shows on a screen of its own. A chat's story, read
# through the app inside Telegram, leaves these out: they are not part of the story.
OWN_PAGES = ("passport",)
# What is said about a hero of the player's own: said where it was asked (under the faces,
# or in the chat), and left out of the story's page at every table.
NOT_THE_STORY = ("hero",)
SHARED_TABLE = "apptable:"  # an install that plays at its account's first table
WAIT_SECONDS = 25.0  # how long a request waits for its turn before saying "still coming"
HERO_MARGIN = 10.0  # how long past a writer's own time the box waits for a hero
# What the box may be asked back, and the button of the game's that each answer is.
ANSWERS = {"hero": AGE_HERO, "me": AGE_ME}
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
KINDS = {"start": "start", "tap": "tap", "text": "typed", "command": "command"}
TOOL_KEYS = ("t:say", "t:x")
MAX_TEXT = 1000
ART_FILE = "opening.jpg"
# A ready hero's face, drawn once and kept beside the story: hero-1.jpg is the first of
# the story's cast.
HERO_FACE = re.compile(r"hero-([1-9])\.jpg")
KEPT_AT = "/v1/kept/"  # where a picture kept beside a story is fetched from, by its owner
OWN_FACE = "hero"  # in place of a story there: the face of the player's own hero
FADE_MARGIN = 600.0  # a vendor's file is not listed in its last few minutes


class Refused(Exception):
    """A request the API will not act on. ``code`` is for the app, the words for a person."""

    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


class AppDeliverer:
    """The app's way of being shown a turn: nothing is pushed, the record is fetched."""

    # The app reads a table from the last place it has, and never looks behind it. So
    # something said late is given a new place, after what the app may already have read.
    reads_by_place = True

    def __init__(self, services: Services) -> None:
        self.clock = services.clock
        self._lock = threading.Lock()
        self._stale: dict[str, float] = {}
        self._progress: dict[str, str] = {}

    def begin(self, action: Action, delivery: dict[str, Any]) -> dict[str, Any]:
        return {**delivery, "chat_id": action.origin.get("chat_id")}

    def progress(
        self, action: Action, delivery: dict[str, Any], text: str,
        roll: Mapping[str, Any] | None = None,
    ) -> None:  # fmt: skip
        with self._lock:
            self._progress[action.id] = text

    def finish(
        self, action: Action, seq: int, delivery: dict[str, Any], reply: Reply
    ) -> dict[str, Any]:
        with self._lock:
            self._progress.pop(action.id, None)
        return {**delivery, "shown_at": self.clock.now()}

    def stale(self, action: Action) -> None:
        now = self.clock.now()
        with self._lock:
            self._stale[action.id] = now
            for old in [key for key, at in self._stale.items() if now - at > 600]:
                del self._stale[old]

    def origin(self, external_id: str) -> Mapping[str, Any]:
        return {"chat_id": external_id}

    def was_stale(self, action_id: str) -> bool:
        with self._lock:
            return action_id in self._stale

    def progress_of(self, action_id: str) -> str:
        with self._lock:
            return self._progress.get(action_id, "")


class AppFrontend:
    def __init__(self, services: Services, engine: Engine, worlds_dir: Path | None = None) -> None:
        self.svc = services
        self.engine = engine
        self.sessions = Sessions(services.db, services.clock)
        self.deliverer = AppDeliverer(services)
        self.worlds_dir = worlds_dir
        section = services.config.section("api")
        self.site = str(section.get("site") or "").rstrip("/")
        self.min_version = str(section.get("min_app_version") or "")
        # How many new players one address may make in a day (0: no limit).
        self.newcomers = Newcomers(services.clock, int(section.get("new_installs_per_address", 5)))
        self.apple_keys = apple_id.AppleKeys(services.clock)
        # Who a Sign in with Apple token names. The drill puts a stand-in here.
        self.who_at_apple: Callable[[str, Session], str | None] = self._ask_apple
        engine.register(PLATFORM, self.deliverer)
        if self.site:
            # The web build is static pages, so a start code rides in the address's query.
            engine.start_links[PLATFORM] = lambda code: f"{self.site}/?s={code}"
        if engine.studio is not None:
            engine.studio.shows[PLATFORM] = self._show_media
            # The app keeps nothing it is shown, so the game keeps the pictures worth
            # keeping, and this is the address the app fetches one from.
            engine.studio.keeps[PLATFORM] = lambda story, name: f"{KEPT_AT}{story}/{name}"
            # The app stands a scene's picture in a low arch: it is drawn for that.
            engine.studio.frames[PLATFORM] = ARCH

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    # -- signing in ----------------------------------------------------------------------------

    def _signed_in(self, player: Player, platform: str, external_id: str) -> dict[str, Any]:
        token, expires = self.sessions.issue(player.id, platform, external_id)
        return {"token": token, "expires_at": expires, "new": player.age_confirmed_at is None}

    def sign_in_device(self, install: str, source: str = "", address: str = "") -> dict[str, Any]:
        external = device_id(install)
        if external is None:
            raise Refused(400, "bad_install", "the app must show its own secret to sign in")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source or "x"):
            source = ""
        ids = self.svc.identities
        invited = source.startswith(INVITE_PREFIX)
        # Until the maker opens the app to everyone, a new install needs an invitation. A
        # browser cannot prove it is one device and not a thousand, so this door ships shut.
        known = ids.find_player(PLATFORM, external) is not None
        by_invitation = not known and not self.svc.switches.get("app_devices")
        if by_invitation and not (invited and self.svc.invites.good(source)):
            raise Refused(
                403, "devices_closed",
                "that invitation has been used, or has ended" if invited
                else "the app is not open to new players yet",
            )  # fmt: skip
        if not known and not by_invitation and not self.newcomers.allow(address):
            # Nothing proves an install is one phone and not a script. This holds how many
            # new players one address can make in a day; an invitation is its own proof.
            raise Refused(
                429, "too_many_installs",
                "too many new players have started from this connection today. Try again "
                "tomorrow",
            )  # fmt: skip
        player = ids.player_for(PLATFORM, external, source=source or None)
        if invited and self.svc.invites.redeem(source, player.id):
            ids.allow(PLATFORM, external, note=f"invited ({source})")
        elif by_invitation:
            # Someone else used the invitation's last place in the same moment.
            ids.forget_player(player.id)
            raise Refused(403, "devices_closed", "that invitation has been used, or has ended")
        return self._signed_in(player, PLATFORM, external)

    def age_signal(self, session: Session, lower: Any) -> dict[str, Any]:
        """The store's own word on the age of whoever holds the device: the lower end of
        the range it gives. Under 18, the account stops playing, as it does when a player
        says so themselves. Anything else changes nothing: adults are asked nothing more."""
        player = self._player(session)
        if isinstance(lower, bool) or not isinstance(lower, int) or not 0 <= lower <= 120:
            raise Refused(400, "bad_request", "an age is a whole number")
        if lower >= 18:
            return {"adult": True, "message": ""}
        table = self._table(session, player, create=False)
        words = self.engine.guard.minor(player.id, table.id if table else "", where="store")
        return {"adult": False, "message": words}

    def sign_in_apple(self, session: Session, token: str) -> dict[str, Any]:
        """Keep this account with an Apple ID, or find the account an Apple ID already
        keeps. The app is already signed in as its own install; this adds a second way
        back to the same account, which is what a new phone needs."""
        svc = self.svc
        audience = str(svc.config.section("apple").get("bundle_id") or "")
        if session.platform != PLATFORM or not audience:
            raise Refused(404, "not_here", "Sign in with Apple is not set up here")
        mine = self._player(session)
        who = self.who_at_apple(token, session)
        if who is None:
            raise Refused(401, "bad_apple_token", "that did not come from Apple, or is old")
        kept = svc.identities.find_player(apple_id.PLATFORM, who)
        if kept is None:
            svc.identities.attach(mine.id, apple_id.PLATFORM, who)
            svc.events.log("player.linked", player_id=mine.id)
            return {"kept": True, "found": False}
        if kept.id == mine.id:
            return {"kept": True, "found": False}
        # An account is already kept with this Apple ID: this install becomes that account.
        # If nothing has been played on this install yet, it also sits down at that
        # account's own table, where its stories are. If something has, those stories
        # stay on this phone and the others stay on theirs: two tables' stories are not
        # shuffled into one.
        own = self._table(session, mine, create=False)
        held = map(svc.identities.get_table, svc.identities.private_tables_of(kept.id))
        theirs = sorted(
            (table for table in held if table is not None and table.platform == PLATFORM),
            key=lambda table: table.created_at,
        )
        together = bool(theirs) and not self._has_stories(own)
        # While the doors are closed, whoever was let in is still let in from this phone.
        self._join(mine, kept, session.external_id)
        if together:
            svc.db.kv_set(SHARED_TABLE + session.external_id, theirs[0].id)
        return {"kept": True, "found": True, "stories": "here" if together else "apart"}

    def _ask_apple(self, token: str, session: Session) -> str | None:
        """The number Apple gives for whoever signed this token, or None if it is not
        Apple's, is old, or was not made for this very install: a token shown again from
        somewhere else names nobody here."""
        audience = str(self.svc.config.section("apple").get("bundle_id") or "")
        return apple_id.verify(
            token, self.apple_keys.for_token(token), audience=audience,
            now=self.svc.clock.now(), nonce=self.nonce_for(session)["nonce"],
        )  # fmt: skip

    def nonce_for(self, session: Session) -> dict[str, Any]:
        """What the app hands Apple, so that Apple's answer is good for this install only."""
        made = hashlib.sha256(f"paracosm-apple:{session.external_id}".encode()).hexdigest()
        return {"nonce": made}

    def sign_in_telegram(self, init_data: str) -> dict[str, Any]:
        token = self.svc.config.bot_token or ""
        user = telegram_user(init_data, token, self.svc.clock.now())
        if user is None:
            raise Refused(401, "bad_telegram_data", "that did not come from Telegram, or is old")
        player = self.svc.identities.player_for("telegram", str(user["id"]))
        return self._signed_in(player, "telegram", str(user["id"]))

    def site_info(self) -> dict[str, Any]:
        """What the site's front page says to anyone: where the game can be played."""
        section = self.svc.config.section("api")
        bot = self.svc.db.kv_get(BOT_NAME_KEY) or ""
        return {
            "version": __version__,
            "telegram": f"https://t.me/{bot}" if bot else "",
            "ios": str(section.get("ios_url") or ""),
            "devices": self.svc.switches.get("app_devices"),
            # What the front page says, from the one catalogue every platform reads: two
            # lines that have already begun a story, the Game Master, the promise.
            "words": {
                "opening": self._t("lobby.opening"),
                "welcome": self._t("lobby.welcome"),
                "word": self._t("about.word"),
                "promise": self._t("about.promise"),
                "promise_more": self._t("about.promise_more"),
                "plain": self._t("about.plain"),
            },  # fmt: skip
            # What fills the blanks in the terms and notices, so that the app's pages
            # read as the chat's file does.
            "legal": {**legal.facts(self.svc.config), "draft": legal.is_draft(self.svc.config)},
        }

    def legal_text(self, name: str) -> dict[str, Any]:
        """One of the terms and notices, as the chat's file has it, for the app's pages."""
        words = legal.markdown(name, self.svc.config)
        if words is None:
            raise Refused(404, "not_found", "there is no such document")
        return {"name": name, "title": legal.title(words), "markdown": words,
                "version": self.svc.config.terms_version,
                "draft": legal.is_draft(self.svc.config)}  # fmt: skip

    def session(self, token: str) -> Session:
        found = self.sessions.find(token)
        if found is None:
            raise Refused(401, "signed_out", "sign in again")
        if found.platform == PLATFORM and self.engine.push is not None:
            # Someone in the app is not sent a notification about what is in front of them.
            self.engine.push.seen(found.player_id)
        return found

    # -- notifications on this phone -----------------------------------------------------------

    def push_state(self, session: Session) -> dict[str, Any]:
        """Whether this game tells phones anything, whether this phone has asked to be
        told, and whether its player has asked to be reminded of a story left waiting."""
        push = self.engine.push
        player = self._player(session)
        here = push is not None and session.platform == PLATFORM
        return {
            "open": bool(here and push.on()),
            "on": bool(here and push.is_on(session.external_id)),
            "reminders": self.engine.nudges.wants(player.id),
        }

    def push_on(self, session: Session, address: str, reminders: Any = None) -> dict[str, Any]:
        """This phone may be told: here is where. With ``reminders`` the player also asks,
        in the same breath, to be reminded of a story left waiting."""
        push = self.engine.push
        if push is None or session.platform != PLATFORM:
            raise Refused(404, "not_here", "notifications are for the app on a phone")
        player = self._player(session)
        try:
            push.register(player.id, session.external_id, address)
        except BadAddress as bad:
            raise Refused(400, "bad_address", str(bad)) from None
        if reminders is True:
            self.engine.nudges.set(player.id, True)
        return self.push_state(session)

    def push_off(self, session: Session) -> dict[str, Any]:
        """This phone is not to be told anything any more."""
        if self.engine.push is not None and session.platform == PLATFORM:
            self.engine.push.turn_off(session.external_id)
        return self.push_state(session)

    # -- where a session plays -----------------------------------------------------------------

    def _player(self, session: Session) -> Player:
        player = self.svc.identities.get_player(session.player_id)
        if player is None or not self.svc.identities.identities_of(player.id):
            raise Refused(401, "signed_out", "that account is gone")
        return player

    def _table(self, session: Session, player: Player, create: bool = True) -> TableRef | None:
        ids = self.svc.identities
        if session.platform == PLATFORM:
            # An install that found its account from another phone plays at that account's
            # own table, so that the stories begun there are here too.
            shared = self.svc.db.kv_get(SHARED_TABLE + session.external_id)
            table = ids.get_table(shared) if shared else None
            if table is not None and table.host_player_id == player.id:
                return table
        if session.platform == PLATFORM and create:
            return ids.table_for(PLATFORM, session.external_id, "private",
                                 host_player_id=player.id)  # fmt: skip
        return ids.find_table(session.platform, session.external_id)

    def _has_stories(self, table: TableRef | None) -> bool:
        if table is None or not TableStore.exists(self.svc.config.home, table.id):
            return False
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            return bool(store.campaigns())

    # -- turns ---------------------------------------------------------------------------------

    def act(
        self,
        session: Session,
        body: Mapping[str, Any],
        *,
        wait: float | None = None,
        more: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make one move and wait a while for its turn. Asking again with the same id
        returns the same turn, whether or not it had finished the first time.

        ``more`` is what one of the game's own screens adds to a move it makes for the
        player. It is never read from what an app sends as a turn."""
        if session.platform != PLATFORM:
            raise Refused(403, "play_in_chat", "in Telegram, play happens in the chat")
        client_id = str(body.get("id") or "")
        kind = KINDS.get(str(body.get("kind") or ""))
        if not CLIENT_ID_RE.match(client_id) or kind is None:
            raise Refused(400, "bad_turn", "a turn needs an id of its own and a kind")
        player = self._player(session)
        table = self._table(session, player)
        assert table is not None
        action_id = f"app:{player.id}:{client_id}"
        known = self._record(table.id, action_id, client_id)
        if known is not None:
            return known
        verdict = self.svc.gate.admit(
            platform=PLATFORM, player=player, user_external_id=session.external_id,
            chat_external_id=session.external_id,
        )  # fmt: skip
        if not verdict.allowed:
            self.svc.events.log(verdict.event or "access.denied", player_id=player.id,
                                table_id=table.id, reason=verdict.reason)  # fmt: skip
            crisis = self.engine.guard.crisis_text(str(body.get("text") or ""))
            words = crisis or self._t(verdict.reason, **verdict.values)
            return {"id": client_id, "status": "refused", "reply": _notice(words)}
        if not self.svc.limiter.allow(player.id):
            return {"id": client_id, "status": "refused",
                    "reply": _notice(self._t("access.slow_down"))}  # fmt: skip
        text = str(body.get("text") or "")[:MAX_TEXT]
        data: dict[str, Any] = {}
        if kind == "start":
            payload = str(body.get("payload") or "")
            data["payload"] = payload if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", payload) else ""
        elif kind == "tap":
            data["data"] = str(body.get("data") or "")[:64]
        elif kind == "command":
            name = str(body.get("name") or "").lower()
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name):
                raise Refused(400, "bad_turn", "that is not a command")
            data["name"] = name
        data.update(more or {})
        action = Action(
            id=action_id, platform=PLATFORM, player_id=player.id, table_id=table.id, kind=kind,
            text=text, data=data, received_at=self.svc.clock.now(),
            origin={"chat_id": session.external_id},
        )  # fmt: skip
        future = self.engine.submit(action)
        try:
            future.result(timeout=WAIT_SECONDS if wait is None else wait)
        except FutureTimeout:
            pass
        return self.turn(session, client_id)

    def turn(self, session: Session, client_id: str) -> dict[str, Any]:
        if not CLIENT_ID_RE.match(client_id):
            raise Refused(400, "bad_turn", "that is not a turn's id")
        player = self._player(session)
        table = self._table(session, player, create=False)
        action_id = f"app:{player.id}:{client_id}"
        found = self._record(table.id, action_id, client_id) if table is not None else None
        if found is not None:
            return found
        if self.deliverer.was_stale(action_id):
            return {"id": client_id, "status": "stale",
                    "reply": _notice(self._t("system.stale_button"))}  # fmt: skip
        return {"id": client_id, "status": "pending",
                "progress": self.deliverer.progress_of(action_id)}  # fmt: skip

    def _record(self, table_id: str, action_id: str, client_id: str) -> dict[str, Any] | None:
        if not TableStore.exists(self.svc.config.home, table_id):
            return None
        with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
            turn = store.turn_by_action(action_id)
        if turn is None or turn.reply is None or turn.phase not in ("committed", "delivered"):
            return None
        return record(turn, client_id)

    def feed(self, session: Session, after: int, limit: int = 50) -> dict[str, Any]:
        """A table's turns in order, after the last one the app has."""
        player = self._player(session)
        table = self._table(session, player, create=False)
        if table is None or not TableStore.exists(self.svc.config.home, table.id):
            return {"turns": [], "last_seq": 0, "look": None, "art": "", "faces": {},
                    "now": self.svc.clock.now()}  # fmt: skip
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            turns = store.turns_after(max(0, after), max(1, min(100, limit)))
            campaign = store.campaign()
            # The faces of those the story has met, for the line under the scene that
            # introduced each: by the name the story knows them by.
            met = {m["name"]: m["face"] for m in self._people_in(store, table, player) if m["face"]}
        # The colours of the story at this table now. The story screen asks for the feed
        # after every move, so it changes its colours as a new story begins.
        state = load_state(campaign.state) if campaign is not None and campaign.state else None
        mine = f"app:{player.id}:"
        shown = []
        for turn in turns:
            client_id = turn.action_id[len(mine) :] if turn.action_id.startswith(mine) else ""
            made = record(turn, client_id)
            said = made["reply"]
            page = (turn.reply or {}).get("extra", {}).get("page")
            if page in NOT_THE_STORY:
                continue  # said where it was asked, and no part of the story's page
            if table.platform != PLATFORM:
                # In a chat a picture follows its scene as a message of its own, and is no
                # turn of this feed: a place kept for it here would never be filled.
                said["pictured"] = False
                if page in OWN_PAGES:
                    # Asked for in the chat, where it is a card. Here it has a tab of its
                    # own, and in the middle of the story it is one more thing to read past.
                    continue
            if said["kind"] == "media" and self._faded(table.id, turn, said["url"]):
                if not said["text"]:
                    continue  # the vendor has deleted it: nothing is left to show
                # Its picture is gone, and what was written under it is not: a chronicle
                # restored from a backup still reads.
                said.update(kind="notice", media="", url="")
            if said["kind"] != "none":
                shown.append(made)
        # "The last one you have" never runs ahead of what has been shown. A move still
        # being written already holds its place in the order, and an app told of that
        # place would ask only for what comes after it: the scene itself would never be
        # shown, and every button under the scene before it would be a moment too old.
        # With the colours, the story's picture where it has one: an ending stands under it.
        # And the time by the game's own clock, which each turn's ``at`` was read from: how
        # long ago a scene was told is then the same on every device, whatever its clock.
        return {"turns": shown, "last_seq": turns[-1].seq if turns else max(0, after),
                "look": look_of(state),
                "art": self._dress(state.world_id)["art"] if state is not None else "",
                "faces": met, "now": self.svc.clock.now()}  # fmt: skip

    # -- pictures, clips and voice, as items in the feed ----------------------------------------

    def _show_media(
        self, chat: str, kind: str, source: str | Path, caption: str = "", story: str = "",
        of: int = 0,
    ) -> str | None:  # fmt: skip
        table = self.svc.identities.find_table(PLATFORM, chat)
        if table is None:
            return None
        if isinstance(source, Path):
            # One of the starter worlds' own pictures: the app fetches it from here.
            url = f"/v1/art/{source.parent.name}/{source.name}"
        else:
            url = str(source)
        # One occasion is one piece shown for one scene: shown twice by a job that ran
        # twice, it is one item. The same picture for another scene is another item.
        key = hashlib.sha256(f"{kind}:{url}:{caption}:{of}".encode()).hexdigest()[:24]
        self.engine.system_action(
            table.id, MEDIA, key=f"media:{key}",
            data={"media": kind, "url": url, "caption": caption[:1024], "story": story,
                  "of": of},
        )  # fmt: skip
        return url

    # -- the page of a scene being stepped into ------------------------------------------------

    def walk(self, step: str, body: Mapping[str, Any], bearer: str = "") -> dict[str, Any]:
        """One of the five things a scene's page asks: to trade its pass, to begin, to say
        it is still there, to say which act of a directed scene was tapped, to say it has
        left. The page is nobody's session. What it holds is a pass, then the token the
        pass was traded for; a page that is leaving cannot set a header, so the token may
        also come in the body."""
        walks = self.engine.walks
        if walks is None:
            raise Refused(404, "not_found", "there is nothing at that address")
        # A browser that is also signed in to the game sends its own session's token as
        # a header on every request. That is not the scene's: the body's is.
        token = str(body.get("token") or "") or bearer
        try:
            if step == "open":
                opened: dict[str, Any] = walks.open(str(body.get("pass") or ""))
                return opened
            if step == "enter":
                # ``in``: the page says it was opened in a browser inside another app.
                entered: dict[str, Any] = walks.enter(token, body.get("can"), body.get("in"))
                return entered
            # A page may also say how far it has got (``at``, a step from a fixed list),
            # the vendor's own short code for what stopped it (``why``) and what its
            # buttons did (``did``, a count in one fixed form). Each is checked where it
            # is written down; anything else it sends there is dropped.
            if step == "beat":
                # ``place``: the vendor's name for the place the scene built, which only
                # its page hears, so that a later start can open the same place.
                beating: dict[str, Any] = walks.beat(
                    token, body.get("live") is True, body.get("at"), body.get("why"),
                    body.get("did"), body.get("place"),
                )  # fmt: skip
                return beating
            if step == "act":
                # ``deed``: which of the scene's acts, by its place in the list it was given.
                acted: dict[str, Any] = walks.act(token, body.get("deed"))
                return acted
            left: dict[str, Any] = walks.leave(
                token, body.get("at"), body.get("why"), body.get("did"), body.get("place")
            )
            return left
        except WalkRefused as refused:
            raise Refused(refused.status, refused.code, refused.words) from None

    def walk_clip(self, data: bytes, bearer: str) -> dict[str, Any]:
        """The clip a scene's page recorded of its act, handed over as the scene ends."""
        walks = self.engine.walks
        if walks is None:
            raise Refused(404, "not_found", "there is nothing at that address")
        try:
            kept: dict[str, Any] = walks.clip(bearer, data)
            return kept
        except WalkRefused as refused:
            raise Refused(refused.status, refused.code, refused.words) from None

    def walk_still(self, body: Mapping[str, Any], bearer: str = "") -> tuple[bytes, str]:
        """The picture a scene opens on, for the page that holds the scene. A world is
        built by the engine's own word to the vendor, with the picture already there;
        this is for the page that finds no world begun and has to hand it over itself."""
        walks = self.engine.walks
        if walks is None:
            raise Refused(404, "not_found", "there is nothing at that address")
        try:
            found: tuple[bytes, str] = walks.still(str(body.get("token") or "") or bearer)
            return found
        except WalkRefused as refused:
            raise Refused(refused.status, refused.code, refused.words) from None

    def kept(self, session: Session, story: str, name: str) -> tuple[bytes, str]:
        """A picture the game keeps beside one of this player's stories. Only their own
        table is ever looked in: nobody is handed a picture from anyone else's."""
        player = self._player(session)
        if story == OWN_FACE:
            # The face of their own hero, which is no one story's: theirs, by the name
            # written beside their hero, and nobody else's by any name.
            mine = self.engine.heroes.face(player.id) == name
            face = mediastore.read_face(self.svc.config.home, name) if mine else None
            if face is None:
                raise Refused(404, "not_found", "there is no such picture")
            return face
        table = self._table(session, player, create=False)
        found = (
            mediastore.read(self.svc.config.home, table.id, story, name)
            if table is not None
            else None
        )
        if found is None:
            raise Refused(404, "not_found", "there is no such picture")
        return found

    def _faded(self, table_id: str, turn: TurnRow, url: str) -> bool:
        """Whether a picture, clip or voice in the feed can no longer be shown. What the
        vendor made is deleted a day later, and is not listed after that; a picture the
        game kept is listed for as long as it is kept."""
        if url.startswith(KEPT_AT):
            story, _, name = url[len(KEPT_AT) :].partition("/")
            return mediastore.find(self.svc.config.home, table_id, story, name) is None
        if url.startswith("/"):
            return False  # one of the game's own pictures, which ship with it
        studio = self.engine.studio
        lasts = float(studio.config.expire_seconds) if studio is not None else 86_400.0
        return self.svc.clock.now() - turn.created_at > lasts - FADE_MARGIN

    def art(self, world_id: str, name: str) -> Path | None:
        """A starter world's own picture, or the face of one of its ready heroes, if it
        has one. Nothing else is ever served."""
        world = self.engine.worlds.get(world_id)
        if self.worlds_dir is None or world is None:
            return None
        face = HERO_FACE.fullmatch(name)
        if name != ART_FILE and (face is None or int(face.group(1)) > len(world.cast)):
            return None
        found = self.worlds_dir / world_id / name
        return found if found.is_file() else None

    def face(self, world_id: str, name: str) -> Path | None:
        """The face of someone a story's hero meets, kept beside the story's plan on this
        machine. Its address is a name nobody can work out who has not been sent it, and
        it is only ever sent to someone whose story has introduced that person."""
        if self.svc.config.people_faces == faces.OFF:
            return None
        return faces.find(self.svc.config.home / "worlds", world_id, name)

    def map_picture(self, world_id: str, name: str) -> Path | None:
        """A story's map, kept beside its plan on this machine. Like a face, its address
        is a name nobody can work out who has not been sent it, and it is sent only to
        someone playing that story."""
        if not self.svc.config.maps_drawn:
            return None
        return maps.find(self.svc.config.home / "worlds", world_id, name)

    def story_map(self, table: TableRef | None) -> dict[str, Any] | None:
        """The map of the story at a table, as a screen draws it: where each of its
        plan's places lies, which of them the story has come to, where it is now, and
        the picture of them all where one was drawn. A place the story has not come to
        is a mark with no name: that there is somewhere there is all that is said of
        it. None for a story whose plan lists no places (one begun before plans did)."""
        svc = self.svc
        if table is None or not TableStore.exists(svc.config.home, table.id):
            return None
        with TableStore(svc.config.home, table.id, svc.clock) as store:  # it only reads
            campaign = store.campaign()
            if campaign is None or not campaign.state or not campaign.spine:
                return None
            kept = store.meta_get(f"{maps.KEPT_KEY}{campaign.id}")
        state, spine = load_state(campaign.state), Spine.from_json(campaign.spine)
        if not spine.places or any(each.at not in CELLS for each in spine.places):
            return None
        found, here = found_places(state, spine), place_now(state, spine)
        home, art = svc.config.home, ""
        if svc.config.maps_drawn:
            file = maps.map_name(state.style, spine.places)
            if maps.find(home / "worlds", state.world_id, file) is not None:
                art = f"/v1/map/{state.world_id}/{file}"
            elif kept and mediastore.find(home, table.id, campaign.id, str(kept)):
                # Drawn for this story alone, and kept beside it.
                art = f"{KEPT_AT}{campaign.id}/{kept}"
        places = []
        for index, each in enumerate(spine.places):
            x, y = CELLS[each.at]
            told: dict[str, Any] = {"x": round(x, 4), "y": round(y, 4), "found": index in found}
            if index in found:
                told.update(name=each.name, here=index == here)
            places.append(told)
        return {
            "art": art,
            "places": places,
            "found": len(found),
            "of": len(spine.places),
            "words": self._t("map.found", found=len(found), of=len(spine.places)),
            "here": self._t("map.here", place=at) if (at := state.scene.location) else "",
        }

    def people(self, table: TableRef | None, viewer: Player) -> list[dict[str, Any]]:
        """Who the story at a table has met, in the order they were met: what each is
        called, who they are in the story's own words, where they were met, and their
        face where there is one to show. Nobody the story has not introduced is here,
        and nothing of the plan behind it but that face."""
        svc = self.svc
        if table is None or not TableStore.exists(svc.config.home, table.id):
            return []
        with TableStore(svc.config.home, table.id, svc.clock) as store:  # it only reads
            return self._people_in(store, table, viewer)

    def _people_in(
        self, store: TableStore, table: TableRef, viewer: Player
    ) -> list[dict[str, Any]]:
        home = self.svc.config.home
        campaign = store.campaign()
        if campaign is None or not campaign.state:
            return []
        state = load_state(campaign.state)
        if not state.people:
            return []
        spine = Spine.from_json(campaign.spine) if campaign.spine else None
        shown = self._faces_shown(table, viewer)
        told = []
        for name in in_order_met(state):
            who = state.people[name]
            person = planned(name, spine)
            file = (
                faces.face_name(state.style, person.look)
                if shown and person is not None and person.look.strip()
                else ""
            )
            at = ""
            if file and self.face(state.world_id, file) is not None:
                at = f"/v1/face/{state.world_id}/{file}"
            elif file:
                # Drawn when they were met, and kept beside this story alone.
                kept = store.meta_get(f"{faces.KEPT_KEY}{campaign.id}:{file}")
                if kept and mediastore.find(home, table.id, campaign.id, str(kept)):
                    at = f"{KEPT_AT}{campaign.id}/{kept}"
            met = state.met_at.get(name)
            where = ""
            if met is not None and met.chapter:
                where = (
                    self._t("people.where", place=met.place, n=met.chapter)
                    if met.place
                    else self._t("people.chapter", n=met.chapter)
                )
            told.append({"name": name, "who": who, "where": where, "face": at})
        return told

    def _faces_shown(self, table: TableRef, viewer: Player) -> bool:
        """Whether faces are shown at this table at all. Where the maker has kept them
        for plans that keep characters recognisable, it is the plan the table plays on
        that says: its host's, at a table of several."""
        mode = self.svc.config.people_faces
        if mode != faces.PLANS:
            return mode == faces.EVERYONE
        payer: Player | None = viewer
        if table.kind == "group" and table.host_player_id:
            payer = self.svc.identities.get_player(table.host_player_id)
        plan = self.svc.entitlements.standing(payer).plan if payer is not None else None
        return bool(plan is not None and plan.consistent_characters)

    def _own_face(self, name: str) -> str:
        """Where the face of a player's own hero is fetched from, by them. "" for a hero
        whose face was never drawn, is still being drawn, or is no longer there."""
        kept = mediastore.find_face(self.svc.config.home, name)
        return f"{KEPT_AT}{OWN_FACE}/{kept.name}" if kept is not None else ""

    def heroes(
        self, world: World, own: Character | None = None, mine: str = ""
    ) -> list[dict[str, Any]]:
        """Who can be played in a story on the shelf, in the story's own order: the first
        is who a chat's one tap begins as. Each with what they are best at, their face
        where one is drawn, and what choosing them sends. ``own`` is the viewer's own
        hero, who stands last and is marked as theirs, and ``mine`` whose they are."""
        told: list[dict[str, Any]] = []
        for n, hero in enumerate(world.cast):
            best, what = best_at(self.svc.strings, hero.stats)  # the first, on a tie
            file = f"hero-{n + 1}.jpg"
            told.append({
                "name": hero.name, "concept": hero.concept, "look": hero.look,
                "best": best,
                # The same in a sentence, with what that strength is in plain words:
                # said under the faces for the one chosen.
                "means": self._t("hero.means", name=hero.name.split()[0], stat=best, what=what),
                "face": f"/v1/art/{world.id}/{file}" if self.art(world.id, file) else "",
                "data": make_callback(RULES_VERSION, 0, start_key(world.id, n)),
            })  # fmt: skip
        if own is not None:
            begin = make_callback(RULES_VERSION, 0, start_key(world.id, OWN))
            # Their face, where their plan draws faces: kept for them alone, and said to
            # be coming while it is drawn, so that a screen may look again in a moment.
            # Both from one look at the record: a face that arrives between two looks
            # would be neither there nor coming.
            name, coming = self.engine.heroes.face_state(mine)
            told.append({
                **self.own_hero(own), "face": self._own_face(name), "coming": coming,
                "own": True, "data": begin,
            })  # fmt: skip
        return told

    def own_hero(self, hero: Character) -> dict[str, Any]:
        """A player's own hero, as the app shows them."""
        best, what = best_at(self.svc.strings, hero.stats)
        means = self._t("hero.means", name=hero.name.split()[0], stat=best, what=what)
        # Someone who preys on people is played at R, and whoever is about to choose them
        # is told so where they choose.
        rated = self._t("hero.at_r", name=hero.name.split()[0]) if hero.preys else ""
        return {
            "name": hero.name, "concept": hero.concept, "look": hero.look, "best": best,
            "means": " ".join(part for part in (means, rated) if part),
            "items": list(hero.inventory),
        }  # fmt: skip

    def describe_hero(self, session: Session, body: Mapping[str, Any]) -> dict[str, Any]:
        """Make a hero of the player's own from a sentence they wrote in the app.

        It is a move at their table like any other, and takes the same road: the door,
        the pace, the lines nothing crosses, the day's limit, one at a time in the
        table's own order, and made once however often one request is sent. Answers
        with the hero, or with nobody and the Game Master's word on why not.

        The game may ask one thing back (``ask``: is an age they gave their own, or the
        hero's?). The answer comes here too, as ``answer``, in place of a sentence.
        """
        client_id = str(body.get("id") or "")
        answer = str(body.get("answer") or "")
        if answer in ANSWERS:
            move = {"id": client_id, "kind": "tap",
                    "data": make_callback(RULES_VERSION, 0, ANSWERS[answer])}  # fmt: skip
        else:
            move = {"id": client_id, "kind": "command", "name": "hero",
                    "text": str(body.get("sentence") or "")}  # fmt: skip
        # A form of the app's own: it asks again by itself, and nothing typed elsewhere is
        # waited for. Its button says "I am 18 or over" for whoever has yet to say so,
        # and the app says when that was the button pressed.
        more = {"form": True, **({"agree": True} if body.get("agree") is True else {})}
        # The box has no second asking, so it waits out the time a writer is given.
        wait = self.engine.stories.opening_seconds + HERO_MARGIN
        made = self.act(session, move, wait=wait, more=more)
        player = self._player(session)
        hero = self.engine.heroes.own(player.id) if self._made(session, player, client_id) else None
        if hero is not None:
            return {"hero": self.own_hero(hero), "words": "", "ask": []}
        # Nobody: the Game Master's word on why not. A move still being made when the wait
        # ran out has said nothing yet, and is told of as one that did not work.
        said = made.get("reply") or {}
        asks = [
            {"label": choice["label"], "answer": name}
            for choice in said.get("choices") or []
            for name, key in ANSWERS.items()
            if choice.get("key") == key
        ]
        words = str(said.get("text") or "") or self._t("own.failed")
        return {"hero": None, "words": words, "ask": asks}

    def _made(self, session: Session, player: Player, client_id: str) -> bool:
        """Whether the move with this id made a hero: its own reply says so."""
        table = self._table(session, player, create=False)
        if table is None or not TableStore.exists(self.svc.config.home, table.id):
            return False
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            turn = store.turn_by_action(f"app:{player.id}:{client_id}")
        return bool(turn is not None and ((turn.reply or {}).get("extra") or {}).get("made"))

    # -- what the app's own screens show --------------------------------------------------------

    def home(self, session: Session) -> dict[str, Any]:
        svc = self.svc
        player = self._player(session)
        table = self._table(session, player, create=False)
        state, last_seq = self._state(table)
        standing = svc.entitlements.standing(player)
        founder = svc.sales.founder(player.id)
        worlds = []
        own = self.engine.heroes.own(player.id)
        # Whether they have said they may play, under the terms now in force.
        agreed = player.age_confirmed and player.terms_version == svc.config.terms_version
        for world in self.engine.worlds.playable():
            has_art = self.art(world.id, ART_FILE) is not None
            # ``data`` is what the shelf's own button for this world sends: tapping it is
            # the player's confirmation of their age, as it is in Telegram.
            begin = make_callback(RULES_VERSION, 0, start_key(world.id))
            worlds.append({"id": world.id, "title": world.title, "pitch": world.pitch,
                           # The story's own two lines: on its card, under its name.
                           "hook": world.hook,
                           "genre": world.genre, "emoji": world.emoji, "data": begin,
                           "art": f"/v1/art/{world.id}/{ART_FILE}" if has_art else "",
                           # Who can be played, and the colours the app wears while it
                           # asks: choosing one is the first thing done inside a story.
                           "heroes": self.heroes(world, own, player.id),
                           "look": self._dress(world.id)["look"]})  # fmt: skip
        daily = None
        if self.engine.daily.on():
            today = svc.daily.today()
            if today is not None:
                play = svc.daily.play(today.day, player.id)
                daily = {"serial": today.entry.serial, "chapter": today.entry.chapter,
                         "title": today.entry.world.title, "begun": play is not None,
                         "finished": bool(play and play.finished)}  # fmt: skip
        return {
            "version": __version__,
            "player": {
                "new": player.age_confirmed_at is None,
                "stories_finished": player.stories_finished,
                "plan": standing.plan.name if standing.plan else svc.catalogue.free.name,
                "founder": founder.number if founder else None,
                "linked": sorted({p for p, _ in svc.identities.identities_of(player.id)}),
            },
            "open": summary(state) if state is not None and not state.ended else None,
            "worlds": worlds,
            "daily": daily,
            "news": [{"title": n.title, "kind": n.kind, "at": n.created_at}
                     for n in svc.news.latest(3)],
            "last_seq": last_seq,
            # What the shelf says, in the order it says it: the Game Master's greeting,
            # what the stories are, the age line. (Each story's own two lines are with it.)
            "words": {"welcome": self.engine.welcome("lobby", player.id, arriving=True),
                      "adults": self._t("lobby.adults"),
                      "shelf": shelf_line(svc.strings, len(worlds), "lobby",
                                          self.engine.branching()),
                      "word": self._t("about.word"),
                      # Choosing who to play. The blanks are the app's to fill: how many
                      # there are to choose from, what one is best at, the one chosen.
                      "hero": {"ask": self._t("hero.ask"),
                               "line": self._t("hero.line", count="{count}"),
                               "best": self._t("hero.best", stat="{stat}"),
                               "begin": self._t("hero.begin", name="{name}"),
                               # A hero of the player's own: the mark on their tile, the
                               # line that opens a box to write in, and the box's words.
                               "yours": self._t("hero.yours"),
                               "write": self._t("hero.write"),
                               "write_again": self._t("hero.write_again"),
                               # The box's button, which for whoever has yet to say
                               # they may play says that too, as a story's own does.
                               "make": self._t("hero.make" if agreed else "hero.make_adult"),
                               "agree": not agreed,
                               "write_ask": self._t("own.ask"),
                               "placeholder": self._t("own.placeholder")}},
        }  # fmt: skip

    # -- plans, and what was bought in the app ---------------------------------------------------

    def plans(self, session: Session) -> dict[str, Any]:
        """What the app's Plans screen shows: where this player stands, what there is to
        buy, and the name they buy under. The prices shown to a buyer are the store's own;
        the ones here are for a screen that has no store to ask."""
        svc, store = self.svc, self.engine.appstore
        player = self._player(session)
        standing = svc.entitlements.standing(player)
        sub = svc.sales.current(player.id, IN_THE_WAY)
        selling = bool(
            store is not None and session.platform == PLATFORM and player.status == "active"
            and store.selling()
        )  # fmt: skip
        held = None
        if standing.held is not None:
            until = (
                sub.expires_at if sub else (standing.grant.expires_at if standing.grant else None)
            )
            held = {
                "plan": standing.held.key, "name": standing.held.name, "source": standing.source,
                "platform": sub.platform if sub else "", "state": sub.status if sub else "",
                "date": day_of(until) if until else "",
            }  # fmt: skip
        elsewhere = sub is not None and sub.platform not in STORES
        refunds = int(svc.flags.get(player.id, REFUNDS_FLAG) or 0)
        plans = [
            {"id": plan.id, "key": plan.key, "name": plan.name, "rank": plan.rank,
             "usd": plan.usd, "apple": plan.apple, "blurb": self.engine.shop.blurb(plan)}
            for plan in svc.catalogue.on_sale() if plan.apple
        ]  # fmt: skip
        extras = [
            {"id": item.id, "name": item.name, "usd": item.usd, "apple": item.apple,
             "about": self._t(f"plans.about.{item.key}")}
            for item in svc.catalogue.products.values()
            if item.enabled and item.apple and refunds < MAX_REFUNDS_FOR_ONE_OFFS
        ]  # fmt: skip
        words = self._t("plans.small_print_store")
        if not selling:
            words = self._t("plans.not_selling")
        elif elsewhere and sub is not None:
            words = self._t("plans.elsewhere", name=svc.catalogue.name(sub.product))
        return {
            "selling": selling,
            # A plan held through Telegram is changed there: buying another here would
            # leave them paying for two.
            "may_buy_plan": selling and not elsewhere,
            "sandbox": bool(store is not None and store.accept_sandbox),
            "store_user": store.store_user(player.id) if selling and store is not None else "",
            # The purchase provider's public key for the app: it ships to every buyer.
            "sdk_key": store.app_key() if selling and store is not None else "",
            "held": held,
            "lines": self.engine.shop._standing_lines(player, standing),
            "plans": plans if selling else [],
            "extras": extras if selling else [],
            "manage": MANAGE_URL,
            "words": words,
        }

    def store_sync(self, session: Session) -> dict[str, Any]:
        """The app has bought or restored something: ask the store now, then say where
        the player stands."""
        store = self.engine.appstore
        player = self._player(session)
        if store is None or session.platform != PLATFORM:
            raise Refused(403, "not_here", "purchases are made in the app")
        try:
            found = store.sync(player.id)
        except StoreUnreachable:
            # The purchase is safe with the store. It is asked again, and will be found.
            for store_user in store.store_users(player.id):
                store.jobs.add(STORE_SYNC_JOB, payload={"store_user": store_user}, delay=30.0)
            raise Refused(
                503, "store_unreachable",
                "the store could not be reached just now. Your purchase is safe, and will "
                "show here shortly",
            ) from None  # fmt: skip
        return {**self.plans(session), "found": found}

    def store_notice(self, body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
        """A notice from the purchase provider. It is answered as soon as it is written
        down: the asking it leads to is done afterwards, as a job."""
        store = self.engine.appstore
        if store is None:
            raise Refused(404, "not_found", "there is nothing at that address")
        try:
            return {"ok": True, "heard": store.hear(body, headers)}
        except NotHeard as refused:
            raise Refused(refused.status, "not_heard", str(refused)) from None

    def _state(self, table: TableRef | None) -> tuple[CampaignState | None, int]:
        if table is None or not TableStore.exists(self.svc.config.home, table.id):
            return None, 0
        with TableStore(self.svc.config.home, table.id, self.svc.clock) as store:
            campaign = store.campaign()
            last = store.last_seq()
        if campaign is None or not campaign.state:
            return None, last
        return load_state(campaign.state), last

    def _group_table(self, session: Session, player: Player, at: str) -> TableRef:
        """A group's table, for someone seated at it. Anyone else is told there is no
        such table, whether or not there is."""
        table = self.svc.identities.get_table(at) if is_id(at, TABLE) else None
        state, _ = self._state(table)
        seated = state is not None and state.seat_of(player.id) is not None
        if table is None or table.kind != "group" or session.platform != table.platform:
            seated = False
        if not seated:
            raise Refused(404, "not_found", "there is no such table for you")
        assert table is not None
        return table

    def passport(self, session: Session) -> dict[str, Any]:
        """The passport as the app draws it: each ending found, in the arch of its story;
        the endings still unfound in stories the player has finished once; what was kept.

        In a chat the same things are a card of words (``/passport``). Nothing here is
        told that the card does not tell: how many endings a story has is said under
        every ending, and which ones remain is not said anywhere.
        """
        player = self._player(session)
        book = self.svc.passport
        # For each story on the shelf, the endings it has today: what is counted against.
        today = self.engine.worlds.endings_today()
        endings: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        # What was kept: one thing from each story finished, the newest telling's. Each
        # is drawn in its story's own colours, as its endings are.
        kept: dict[str, dict[str, Any]] = {}
        for stamp in book.stamps(player.id, limit=200):  # the newest first
            if stamp.keepsake and stamp.world_id not in kept:
                kept[stamp.world_id] = {"item": stamp.keepsake, "story": stamp.title,
                                        **self._dress(stamp.world_id)}  # fmt: skip
            which = (stamp.world_id, stamp.ending_id or stamp.ending_title)
            if which in seen:
                continue  # found again: one arch
            seen.add(which)
            endings.append({"world": stamp.world_id, "story": stamp.title,
                            "title": stamp.ending_title, "turns": stamp.turns,
                            **self._dress(stamp.world_id)})  # fmt: skip
        # And a place for each story on the shelf that nothing has been kept from yet: a
        # collection shows what it has room for. Only the shelf's own stories are named,
        # which a player can see there anyway.
        to_keep = [
            {"story": world.title, **self._dress(world.id)}
            for world in self.engine.worlds.playable() if world.id not in kept
        ]  # fmt: skip
        shelves = book.gallery(player.id, today)
        unfound = [
            {"world": shelf.world_id, "story": shelf.title, "left": shelf.total - shelf.found,
             # What tapping it sends: the shelf's own button for that story.
             "data": make_callback(RULES_VERSION, 0, f"start:{shelf.world_id}"),
             **self._dress(shelf.world_id)}
            for shelf in shelves if shelf.world_id in today and shelf.found < shelf.total
        ]  # fmt: skip
        # Every ending there is: the ones found, and the ones still to find, which are
        # today's endings of each story on the shelf that this player has not reached.
        # An ending found under an earlier plan of a story is one found, and takes
        # nothing away from the ones its story has to find today. A story on no shelf
        # (one of the player's own, a Daily) adds what was found of it and no more: it
        # cannot be gone back to, so nothing of it is left to find.
        left = sum(len(has - book.found(player.id, world_id)) for world_id, has in today.items())
        there = len(endings) + left
        founder = self.svc.sales.founder(player.id)
        t = self.svc.strings.t
        return {
            "founder": founder.number if founder else None,
            "found": len(endings),
            "of": there,
            "endings": endings[:60],
            "unfound": unfound[:12],
            "keepsakes": list(kept.values())[:24],
            "to_keep": to_keep[:24],
            "words": {
                "line": t("passport.line"),
                "count": t("passport.count", found=len(endings), of=there),
                "not_yet": t("passport.not_yet"),
                "kept": t("passport.kept"),
                "kept_how": t("passport.kept_how"),
                "kept_none": t("passport.kept_none"),
                "kept_from": t("passport.kept_from", title="{title}"),
                "carried": t("passport.carried"),
                "empty": t("passport.empty"),
                "founder": t("passport.founder", n=founder.number) if founder else "",
            },
        }

    def _dress(self, world_id: str) -> dict[str, Any]:
        """What a story on the shelf is drawn with: its picture, and its own colours. A
        story that is not on the shelf has neither here."""
        world = self.engine.worlds.get(world_id)
        if world is None:
            return {"art": "", "look": None}
        has_art = self.art(world.id, ART_FILE) is not None
        look = checked(world.look)
        return {"art": f"/v1/art/{world.id}/{ART_FILE}" if has_art else "",
                "look": {**look, "light": is_light(look)} if look else None}  # fmt: skip

    def table_view(self, session: Session, at: str = "") -> dict[str, Any]:
        """The story's standing, as the map, the sheet, the bag and the quest log show it.
        Only what a player is meant to see: nothing of the plan behind it. ``at`` names a
        group's table, for a player opening it from that group's chat."""
        player = self._player(session)
        if at:
            table: TableRef | None = self._group_table(session, player, at)
        else:
            table = self._table(session, player, create=False)
        state, _ = self._state(table)
        if state is None:
            return {"story": None}
        chapter = state.current_chapter()
        mine = [seat for seat in state.seats if seat.player_id == player.id] or state.seats[:1]
        return {
            "story": {
                **summary(state),
                "stakes": state.stakes,
                "saga": state.saga.aim if state.saga else "",
                "chapter": {
                    "n": state.chapter + 1,
                    "of": chapter_count(state),
                    "title": chapter.title if chapter else "",
                    "objectives": [
                        {"label": o.label, "done": o.done, "total": o.total}
                        for o in (chapter.objectives if chapter else [])
                    ],
                },
                "clock": (
                    {"left": state.clock.left, "unit": state.clock.unit,
                     "until": state.clock.until,
                     # As the line under every scene says it: "1 hour until", never
                     # "1 hours", and "no hours left until" at the end.
                     "words": clock_text(state)}
                    if state.clock is not None else None
                ),
                "here": state.scene.location,
                "places": list(state.places),
                # The story's map, where its plan lists its places: None, and the places
                # above are the list the app shows in its place.
                "map": self.story_map(table),
                "recap": [line for line in state.recap.split("\n") if line.strip()],
                "ended": state.ended,
                "party": state.party,
            },
            "heroes": [
                {"name": s.name, "concept": s.concept, "hp": s.hp, "hp_max": s.hp_max,
                 "conditions": list(s.conditions), "stats": dict(s.stats),
                 # The same five as lines to read: what comes most easily first, each
                 # with what it is in plain words.
                 "strengths": [
                     {"stat": strength(self.svc.strings, stat)[0], "value": s.modifier(stat),
                      "what": strength(self.svc.strings, stat)[1]}
                     for stat in strongest_first(s.stats)
                 ],
                 "inventory": list(s.inventory), "mine": s in mine,
                 "look": s.look, "face": self._face(state.world_id, s)}
                for s in state.seats if s.player_id or not state.party
            ],
            # What the hero's card says over its strengths.
            "words": {"strengths": self._t("sheet.strengths")},
            # Who the story has introduced so far, and nobody it has not.
            "people": self.people(table, player),
        }  # fmt: skip

    def _face(self, world_id: str, seat: Character) -> str:
        """Where the face of a story's hero is: one of its ready heroes whose face was
        drawn, or a hero of the player's own who has one. A hero that a described world
        made has none here."""
        if self.engine.heroes.is_own(seat):
            return self._own_face(self.engine.heroes.face(seat.player_id))
        world = self.engine.worlds.get(world_id)
        for told in self.heroes(world) if world is not None else []:
            if told["name"] == seat.name:
                return str(told["face"])
        return ""

    # -- joining an app account to a Telegram one -----------------------------------------------

    def link(self, session: Session, code: str) -> dict[str, Any]:
        """Fold this app account into the Telegram account a code stands for."""
        svc = self.svc
        if session.platform != PLATFORM:
            raise Refused(403, "not_here", "a code is typed into the app")
        mine = self._player(session)
        into_id = self.sessions.redeem(code)
        into = svc.identities.get_player(into_id) if into_id else None
        if into is None or not svc.identities.identities_of(into.id):
            raise Refused(400, "bad_code", "that code is wrong, used or out of date")
        if into.id == mine.id:
            return {"linked": True}
        self._join(mine, into, session.external_id)
        return {"linked": True}

    def _join(self, mine: Player, into: Player, device: str = "") -> None:
        """Fold one account into another: its stories, what it bought and what it kept
        become the other's, and this install is signed in as the other from now on."""
        svc = self.svc
        if mine.status != "active" or into.status != "active":
            raise Refused(403, "account_paused", "a paused account cannot be joined to another")
        tables = svc.identities.private_tables_of(mine.id)
        self.engine.heroes.joined(svc.identities.merge(mine.id, into.id))
        for table_id in tables:
            self._queue_reseat(table_id, mine.id, into.id)
        allowed = any(
            svc.identities.is_allowed(platform, [external])
            for platform, external in svc.identities.identities_of(into.id)
        )
        if allowed and device:
            svc.identities.allow(PLATFORM, device, note="joined to another account")
        svc.events.log("player.linked", player_id=into.id)

    def _queue_reseat(self, table_id: str, old: str, new: str) -> None:
        def work() -> bool:
            return self._reseat(table_id, old, new)

        self.svc.queues.submit(table_id, work).result(timeout=60)

    def _reseat(self, table_id: str, old: str, new: str) -> bool:
        """In every story at a table, the seats one account held are the other's now."""
        if not TableStore.exists(self.svc.config.home, table_id):
            return False
        with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
            for campaign in store.campaigns():
                if not campaign.state:
                    continue
                state = load_state(campaign.state)
                changed = False
                for seat in state.seats:
                    if seat.player_id == old:
                        seat.player_id, changed = new, True
                if changed:
                    store.save_state(campaign.id, dump_state(state))
        return True


# -- records -----------------------------------------------------------------------------------


def _notice(text: str) -> dict[str, Any]:
    return shape(Reply(kind="notice", text=text))


def summary(state: CampaignState) -> dict[str, Any]:
    return {
        "title": state.title,
        "goal": state.goal,
        "status": status_line(state),
        "turn": state.turn,
        "form": state.form,
        "place": place(state.saga) if state.saga else "",
        "look": look_of(state),
    }


def look_of(state: CampaignState | None) -> dict[str, Any] | None:
    """A story's own colours as the app is given them, or None for the quiet look. Read
    again as they are sent: a set kept from before a rule changed is still held to it."""
    look = checked(state.look) if state is not None else {}
    return {**look, "light": is_light(look)} if look else None


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def shape(reply: Reply) -> dict[str, Any]:
    """A reply as the app is given it: the words and the parts, and for each choice what
    to send back when it is tapped."""
    extra = reply.extra
    seq = int(extra.get("choice_seq") or 0)
    choices = []
    for choice in reply.choices:
        owned = choice.key.isdigit() or choice.key in TOOL_KEYS
        data = "" if choice.url else make_callback(RULES_VERSION, seq if owned else 0, choice.key)
        choices.append({"key": choice.key, "label": choice.label, "emoji": choice.emoji,
                        "kind": choice.kind, "url": choice.url, "data": data,
                        "chance": choice.chance, "risk": choice.risk})  # fmt: skip
    return {
        "kind": reply.kind,
        "text": reply.text,
        "dice": reply.dice_line,
        # The same roll as numbers, for the app to draw: None where nothing was rolled,
        # or the player has asked for the dice to be hidden.
        "roll": dict(extra["roll"]) if isinstance(extra.get("roll"), Mapping) else None,
        "status": reply.status_line,
        "hint": reply.hint,
        "say": reply.free_text_hint,
        "pin": reply.pin,
        "title": str(extra.get("title") or ""),
        # Before the first scene of a story built for its player: who they are, where,
        # and what has brought them here. Empty anywhere else.
        "premise": str(extra.get("premise") or ""),
        "goal": str(extra.get("goal_line") or ""),
        "hero": str(extra.get("hero_line") or ""),
        # Where the story has just come to: said over the scene. Empty where it has
        # not moved.
        "place": str(extra.get("place") or ""),
        "stats": str(extra.get("stats") or ""),
        # Under an ending of a story with more than one: how many are found now, as
        # numbers and as words. None anywhere else.
        "endings": dict(extra["endings"]) if isinstance(extra.get("endings"), dict) else None,
        # Who this scene introduced: what each is called and who they are. Their faces
        # are in the feed, by name.
        "met": [
            {"name": str(met.get("name") or ""), "who": str(met.get("who") or "")}
            for met in _listed(extra.get("met"))
            if isinstance(met, Mapping) and met.get("name")
        ],
        # The words in the text that are the name of someone this scene introduces,
        # where each is first said: a screen sets them a little heavier.
        "named": [
            reply.text[start:end]
            for start, end in first_namings(
                reply.text,
                [
                    str(met.get("name") or "")
                    for met in _listed(extra.get("met"))
                    if isinstance(met, Mapping)
                ],
            )
        ],  # fmt: skip
        "round": str(extra.get("round_line") or ""),
        "aside": bool(extra.get("aside")),
        "toast": str(extra.get("toast") or ""),
        "ask": bool(extra.get("force_reply")),
        "placeholder": str(extra.get("placeholder") or ""),
        "media": str(extra.get("media") or ""),
        "url": str(extra.get("url") or ""),
        # A scene that is to have a picture of its own says so, and the picture says which
        # scene it is of (that scene's ``seq``): the app keeps the picture's place over the
        # scene from the start. 0: a piece that is of no one scene, or an older turn.
        "pictured": bool(extra.get("pictured")),
        "of": int(extra.get("of") or 0),
        # One of the app's own screens that says this better than a card can ("plans").
        "open": str(extra.get("open") or ""),
        "choices": choices,
    }


def record(turn: TurnRow, client_id: str = "") -> dict[str, Any]:
    reply = Reply.from_json(turn.reply or {})
    return {"id": client_id, "seq": turn.seq, "status": "done", "at": turn.created_at,
            "reply": shape(reply)}  # fmt: skip
