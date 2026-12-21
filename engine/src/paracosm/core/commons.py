"""The commons: who makes this, what is being worked on, and where a player stands in it.

`/about`, `/board`, `/news`, `/me`, `/founders` and `/notes` are answered here by code,
beside the story and never in its way. The Game Master does not speak in this room: these
are the maker's words and the players' own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from paracosm.api.sessions import Sessions
from paracosm.community.board import VOTABLE, BoardItem
from paracosm.community.jam import Jam, JamError
from paracosm.community.loop import maker_name, month_start
from paracosm.core.actions import Action, Choice, Reply, amend
from paracosm.core.outcome import TurnOutcome
from paracosm.game.models import CampaignState
from paracosm.game.spine import Ending, Spine
from paracosm.game.text import number_word, shorten
from paracosm.safety.classifier import classify
from paracosm.store.identities import Player
from paracosm.store.tables import TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

COMMANDS = (
    "about", "board", "news", "me", "founders", "notes", "pick", "jam", "passport", "link",
)  # fmt: skip
PRIVATE_ONLY = ("board", "me", "founders", "notes", "pick", "jam", "passport", "link")
SHARE = "share"  # the game's own move after an ending: the card to pass on
SAY = "say"  # the game's own word to a table, by the name of one of its own lines
# The job that says "the game has just spoken at this table, and nobody was waiting for
# it": a reminder, the maker's answer, a chronicle that is ready. By itself it does
# nothing. A front end whose players are not looking at it (the app, with notifications
# on) takes it as the moment to tell their phone.
UNASKED_JOB = "said_unasked"
REMINDER, ANSWER, CHRONICLE = "reminder", "answer", "chronicle"
MEDIA = "media"  # the game's own move where a picture is an item in a feed (the app)
WALK = "walk"  # the game's own move: a scene to step into is ready (media/walk.py)
WALL_FLAG = "wall_name"  # "1" when a Founder has said their name may be shown
MAX_VOTE_BUTTONS = 6
DAY = 86_400.0


class Commons:
    def __init__(self, engine: Engine) -> None:
        self.e = engine
        self.svc = engine.svc
        self.jam = Jam(engine.svc.db, engine.svc.clock)

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    def _card(self, lines: list[str], choices: list[Choice] | None = None) -> TurnOutcome:
        return TurnOutcome(
            Reply(kind="card", text="\n".join(lines), choices=tuple(choices or ()),
                  extra={"aside": True})
        )  # fmt: skip

    @staticmethod
    def _own_page(outcome: TurnOutcome, page: str) -> TurnOutcome:
        """Mark what a chat shows as a card and the app shows on a screen of its own, so
        that a chat's story read through the app can leave it out (``OWN_PAGES`` there)."""
        outcome.reply = amend(outcome.reply, extra={**outcome.reply.extra, "page": page})
        return outcome

    def _private(self, action: Action) -> bool:
        table = self.e.table_of(action)
        return table is None or table.kind != "group"

    def _player(self, action: Action) -> Player | None:
        return self.svc.identities.get_player(action.player_id)

    def _maker(self) -> dict[str, str]:
        section = self.svc.config.section("maker")
        return {key: str(section.get(key) or "").strip()
                for key in ("name", "about", "devlog", "founders_room")}  # fmt: skip

    # -- commands and buttons ------------------------------------------------------------------

    def command(self, action: Action, name: str) -> TurnOutcome | None:
        if name not in COMMANDS:
            return None
        if name in PRIVATE_ONLY and not self._private(action):
            return self._notice("commons.private_only")
        if name == "about":
            return self.about()
        if name == "board":
            return self.board(action)
        if name == "news":
            return self.news()
        if name == "me":
            return self.me(action)
        if name == "founders":
            return self.founders(action)
        if name == "notes":
            return self.notes(action)
        if name == "pick":
            return self.pick(action)
        if name == "passport":
            return self.passport(action)
        if name == "link":
            return self.link_code(action)
        return self.world_jam(action, action.text.strip())

    def menu(self, action: Action, key: str) -> TurnOutcome | None:
        head, _, rest = key.partition(":")
        if head == "vote" and rest:
            return self._vote(action, rest)
        if head == "credit" and rest:
            return self._credit(action, rest)
        if key in ("notes:on", "notes:off"):
            self.svc.identities.set_notes(action.player_id, key == "notes:on")
            return self._notice("notes.on" if key == "notes:on" else "notes.off")
        if key in ("nudges:on", "nudges:off"):
            self.e.nudges.set(action.player_id, key == "nudges:on")
            return self._notice("nudge.on" if key == "nudges:on" else "nudge.off")
        if key in ("wall:on", "wall:off"):
            self.svc.flags.set(action.player_id, WALL_FLAG, "1" if key == "wall:on" else "0")
            return self._notice("founders.named" if key == "wall:on" else "founders.unnamed")
        if head == "pickvote" and rest:
            return self._pick_vote(action, rest)
        if head == "jamvote" and rest:
            return self._jam_vote(action, rest)
        if key == "board":
            return self.board(action)
        if key == "passport":
            return self.passport(action)
        return None

    # -- what an ending leaves behind ----------------------------------------------------------

    def kept(self, store: TableStore, campaign_id: str, seat: str, item: str) -> None:
        """Remember the last thing a hero picked up: it is what they keep when it ends."""
        store.meta_set(f"kept:{campaign_id}:{seat}", item[:80])

    def stamp_for(
        self,
        store: TableStore,
        campaign_id: str,
        state: CampaignState,
        spine: Spine | None,
        ending: Ending | None,
    ) -> dict[str, Any]:
        """What this ending leaves with each player, read off the story as it stands.
        Nothing here is written by a model."""
        keepsakes: dict[str, str] = {}
        for seat in state.seats:
            if not seat.player_id:
                continue
            carried_in = store.meta_get(f"carried:{campaign_id}:{seat.seat}") or ""
            gained = store.meta_get(f"kept:{campaign_id}:{seat.seat}") or ""
            if gained and gained in seat.inventory:
                keepsakes[seat.player_id] = gained
                continue
            # Nothing picked up along the way: what they carried through it all, and
            # not the keepsake an earlier story sent in with them.
            own = [item for item in seat.inventory if item != carried_in]
            if own:
                keepsakes[seat.player_id] = own[-1]
        starter = self.e.worlds.get(state.world_id) is not None
        return {
            "world": state.world_id,
            "starter": starter,
            # A story built on someone else's property is never named in anything made
            # to be passed around.
            "named": starter or not state.notes.get("inspired"),
            "title": state.title,
            "ending": state.ending_id or "",
            "ending_title": ending.title if ending else "",
            "endings_total": len(spine.endings) if spine else 0,
            "turns": state.turn,
            "keepsakes": keepsakes,
            "daily": int(state.notes.get("daily") or 0),
        }

    def story_ended(
        self,
        action: Action,
        turn_id: str,
        finished: list[str],
        stamp: dict[str, Any],
        *,
        fresh: bool,
    ) -> None:
        """Stamp each finisher's passport, once, and queue the card to pass on. Asking
        again for the same ending stamps nothing and makes the same card."""
        if not stamp:
            return
        if stamp.get("daily"):
            # Today's chapter is everyone's: it leaves no stamp of its own, and its card
            # is the one that says how everyone chose.
            self.e.daily.ended(action, turn_id, stamp)
            return
        svc = self.svc
        world = str(stamp.get("world") or "")
        if fresh:
            keepsakes = dict(stamp.get("keepsakes") or {})
            for player_id in finished:
                svc.passport.stamp(
                    player_id,
                    world_id=world,
                    title=str(stamp.get("title") or ""),
                    ending_id=str(stamp.get("ending") or ""),
                    ending_title=str(stamp.get("ending_title") or ""),
                    endings_total=int(stamp.get("endings_total") or 0),
                    keepsake=str(keepsakes.get(player_id) or ""),
                    turns=int(stamp.get("turns") or 0),
                )
        if action.platform not in self.e.start_links:
            return  # nowhere a start code could be opened from (a terminal)
        table = self.e.table_of(action)
        sharer = (table.host_player_id if table is not None else None) or action.player_id
        starter = bool(stamp.get("starter"))
        code = svc.passport.share(sharer, world if starter else "")
        svc.events.log(
            "share.card_made", player_id=sharer, table_id=action.table_id,
            idem=f"card:{turn_id}", world=world if starter else "custom",
        )  # fmt: skip
        self.e.system_action(
            action.table_id,
            SHARE,
            key=f"share:{turn_id}",
            data={
                "code": code,
                "starter": starter,
                "title": str(stamp.get("title") or "") if stamp.get("named") else "",
                "turns": int(stamp.get("turns") or 0),
                "endings": int(stamp.get("endings_total") or 0),
            },
        )

    def can_share(self, action: Action) -> bool:
        return action.platform in self.e.start_links and bool(action.data.get("code"))

    def share_card(self, action: Action) -> TurnOutcome:
        """The card that follows an ending: it says nothing of how the story went, and
        one tap sends it to a friend."""
        if not self.can_share(action):
            return TurnOutcome(Reply(kind="none", text=""))
        data = action.data
        link = self.e.start_links[action.platform](str(data["code"]))
        title, turns = str(data.get("title") or ""), int(data.get("turns") or 0)
        endings = int(data.get("endings") or 0)
        if data.get("starter"):
            many = endings > 1
            line = self._t("share.story" if many else "share.story_one",
                           title=title, turns=turns, endings=endings)  # fmt: skip
            # In a sentence a friend will read, the count is a word: "one of the three".
            words = self._t("share.words" if many else "share.words_one",
                            title=title, turns=turns, endings=number_word(endings))  # fmt: skip
            how = self._t("share.how")
        else:
            line = (self._t("share.own", title=title, turns=turns) if title
                    else self._t("share.own_unnamed", turns=turns))  # fmt: skip
            words = self._t("share.words_own")
            how = self._t("share.how_own")
        lines = [self._t("share.card_title"), line, "", how, link]
        send = self.e.share_links.get(action.platform)
        choices = (
            [Choice(key="share", label=self._t("share.send"), emoji="📣", url=send(link, words))]
            if send is not None
            else []
        )
        return self._card(lines, choices)

    def opened_with(self, action: Action, payload: str) -> tuple[str | None, str]:
        """What came with a start link: the story to open, and a line to open it with.

        A world's own id opens that world. The code on a friend's card opens the story the
        card was for. Anything else (an invitation, a word that says which post someone
        came from) is only where they came from, and opens the shelf."""
        if not payload:
            return None, ""
        if self.e.worlds.get(payload) is not None:
            return payload, ""
        shared = self.svc.passport.shared(payload)
        if shared is None:
            return None, ""
        sharer, world_id = shared
        world = self.e.worlds.get(world_id) if world_id else None
        self.svc.events.log(
            "share.start_code_used", player_id=action.player_id, table_id=action.table_id,
            idem=f"opened:{action.id}", kind="card", world=world.id if world else "custom",
            own=bool(sharer) and sharer == action.player_id,
        )  # fmt: skip
        if world is None:
            return None, self._t("share.opened_own")
        return world.id, self._t("share.opened", title=world.title)

    # -- /link ---------------------------------------------------------------------------------

    def link_code(self, action: Action) -> TurnOutcome:
        """A code that joins the app to this account: given here, typed there."""
        if action.platform == "app":
            return self._notice("link.from_telegram")
        code = Sessions(self.svc.db, self.svc.clock).link_code(action.player_id)
        return self._notice("link.code", code=code)

    # -- /passport -----------------------------------------------------------------------------

    def passport(self, action: Action) -> TurnOutcome:
        book = self.svc.passport
        # Counted against the endings each story has today: see ``Passport.gallery``.
        shelves = book.gallery(action.player_id, self.e.worlds.endings_today())
        if not shelves:
            return self._own_page(self._notice("passport.empty"), "passport")
        lines = [self._t("passport.title"), "", self._t("passport.endings")]
        for shelf in shelves[:12]:
            counted = self.e.worlds.get(shelf.world_id) is not None and shelf.total > 1
            if counted and shelf.found == 0:
                # Finished only as it was told before its plan was written again.
                lines.append(self._t("passport.shelf_anew", title=shelf.title, total=shelf.total))
            elif counted:
                lines.append(self._t("passport.shelf", title=shelf.title, found=shelf.found,
                                     total=shelf.total))  # fmt: skip
            else:
                lines.append(self._t("passport.shelf_one", title=shelf.title))
        if len(shelves) > 12:
            lines.append(self._t("passport.more", n=len(shelves) - 12))
        kept = book.keepsakes(action.player_id)
        if kept:
            lines.extend(["", self._t("passport.keepsakes")])
            lines.extend(self._t("passport.keepsake", item=item, title=title)
                         for item, title in kept)  # fmt: skip
            lines.append(self._t("passport.carried"))
        unfound = [s for s in shelves if self.e.worlds.get(s.world_id) and s.found < s.total]
        choices = [
            Choice(key=f"start:{shelf.world_id}", emoji="🔁",
                   label=shorten(self._t("passport.replay", title=shelf.title), 56))
            for shelf in unfound[:3]
        ]  # fmt: skip
        if unfound:
            lines.extend(["", self._t("passport.again")])
        return self._own_page(self._card(lines, choices), "passport")

    # -- /about --------------------------------------------------------------------------------

    def about(self) -> TurnOutcome:
        maker = self._maker()
        lines = [self._t("about.game")]
        if maker["name"]:
            lines.extend(["", self._t("about.maker", name=maker["name"])])
            if maker["about"]:
                lines.extend(["", maker["about"]])
        else:
            lines.extend(["", self._t("about.unsigned")])
        lines.extend(["", self._t("about.reach")])
        if maker["devlog"]:
            lines.extend(["", self._t("about.follow", link=maker["devlog"])])
        return TurnOutcome(Reply(kind="notice", text="\n".join(lines), extra={"aside": True}))

    # -- /board --------------------------------------------------------------------------------

    def board(self, action: Action) -> TurnOutcome:
        items = self.svc.board.items()
        mine = self.svc.board.voted(action.player_id)
        lines = [self._t("board.title")]

        def column(status: str, limit: int = 8) -> list[BoardItem]:
            return [i for i in items if i.status == status][:limit]

        def show(item: BoardItem) -> str:
            votes = self._t("board.votes", n=item.votes) if item.votes else ""
            yours = self._t("board.yours") if item.id in mine else ""
            return "  • " + item.title + "".join(f" · {extra}" for extra in (votes, yours) if extra)

        for status in ("now", "next", "considering"):
            found = column(status)
            if found:
                lines.extend(["", self._t(f"board.{status}")])
                lines.extend(show(item) for item in found)
        shipped = sorted(column("shipped", 50), key=lambda i: -(i.shipped_at or 0))[:5]
        if shipped:
            lines.extend(["", self._t("board.shipped")])
            lines.extend("  • " + item.title for item in shipped)
        declined = column("declined", 6)
        if declined:
            lines.extend(["", self._t("board.declined")])
            lines.extend(f"  • {item.title}: {item.reason}" for item in declined)
        if len(lines) == 1:
            lines.extend(["", self._t("board.empty")])
        open_to_me = [i for i in items if i.status in VOTABLE and i.id not in mine]
        choices = [
            Choice(key=f"vote:{item.id}", label=item.title[:44], emoji="👍")
            for item in open_to_me[:MAX_VOTE_BUTTONS]
        ]
        lines.extend(["", self._t("board.how" if choices else "board.how_ask")])
        return self._card(lines, choices)

    def _vote(self, action: Action, item_id: str) -> TurnOutcome:
        player = self._player(action)
        if player is None or player.stories_finished < 1:
            # A vote is for someone who has played a story through: it keeps the board
            # the players' own, and costs a passer-by nothing to earn.
            return self._notice("board.vote_after_ending")
        item = self.svc.board.get(item_id)
        result = self.svc.board.vote(item_id, action.player_id)
        title = item.title if item else ""
        return self._notice(f"board.{result}", title=title)

    def _credit(self, action: Action, item_id: str) -> TurnOutcome:
        if item_id not in self.svc.board.voted(action.player_id):
            return self._notice("board.gone", title="")
        self.svc.board.credit(item_id, action.player_id)
        return self._notice("board.credited")

    # -- /news ---------------------------------------------------------------------------------

    def news(self) -> TurnOutcome:
        entries = self.svc.news.latest(5)
        if not entries:
            return self._notice("news.none")
        now = self.svc.clock.now()
        lines = [self._t("news.title")]
        for entry in entries:
            days = int((now - entry.created_at) // DAY)
            when = self._t("news.today") if days < 1 else self._t("news.days_ago", n=days)
            mark = "✅" if entry.kind == "shipped" else "📰"
            lines.extend(["", f"{mark} {entry.title} · {when}"])
            if entry.kind == "shipped":
                names = self._credits(entry.title)
                if names:
                    lines.append(self._t("news.asked_by", names=names))
            if entry.body:
                lines.append(entry.body[:500])
        devlog = self._maker()["devlog"]
        if devlog:
            lines.extend(["", self._t("about.follow", link=devlog)])
        return TurnOutcome(Reply(kind="notice", text="\n".join(lines), extra={"aside": True}))

    def _credits(self, title: str) -> str:
        """The players who asked for a shipped item and said they may be named."""
        item = self.svc.board.find(title)
        if item is None:
            return ""
        names = []
        for player_id in self.svc.board.credited(item.id):
            player = self.svc.identities.get_player(player_id)
            if player is not None and player.display_name:
                names.append(player.display_name[:30])
        if len(names) > 4:
            return ", ".join(names[:4]) + self._t("news.and_others", n=len(names) - 4)
        return ", ".join(names)

    # -- /me -----------------------------------------------------------------------------------

    def marks(self, player: Player) -> list[str]:
        """What a player has done here, worked out from what the game already knows."""
        svc = self.svc
        found = []
        founder = svc.sales.founder(player.id)
        if founder is not None:
            found.append(self._t("marks.founder", n=founder.number))
        if player.stories_finished >= 20:
            found.append(self._t("marks.endings_20"))
        elif player.stories_finished >= 5:
            found.append(self._t("marks.endings_5"))
        elif player.stories_finished >= 1:
            found.append(self._t("marks.endings_1"))
        if svc.events.count("table.hosted", player_id=player.id):
            found.append(self._t("marks.host"))
        voices = svc.db.query(
            "SELECT v.kind, i.status FROM board_voices v JOIN board_items i ON i.id = v.item_id "
            "WHERE v.player_id = ?",
            (player.id,),
        )
        if any(r["kind"] == "asked" and r["status"] == "shipped" for r in voices):
            found.append(self._t("marks.asked_shipped"))
        elif voices:
            found.append(self._t("marks.voice"))
        return found

    def me(self, action: Action) -> TurnOutcome:
        player = self._player(action)
        if player is None:
            return self._notice("commons.private_only")
        svc = self.svc
        standing = svc.entitlements.standing(player)
        lines = [self._t("me.title")]
        lines.extend(self.e.shop._standing_lines(player, standing))
        lines.extend(["", self._t("me.stories", n=player.stories_finished)])
        if player.stories_finished:
            lines.append(self._t("me.passport"))
        marks = self.marks(player)
        if marks:
            lines.append(self._t("me.marks", marks=" · ".join(marks)))
        lines.extend(["", self._t("notes.state_on" if player.notes_opt_in else "notes.state_off")])
        choices = [
            Choice(key="notes:off", label=self._t("notes.stop"), emoji="🔕")
            if player.notes_opt_in
            else Choice(key="notes:on", label=self._t("notes.start"), emoji="✉️")
        ]
        reminded = self.e.nudges.wants(player.id)
        lines.append(self._t("nudge.state_on" if reminded else "nudge.state_off"))
        choices.append(
            Choice(key="nudges:off", label=self._t("nudge.stop"), emoji="🔕")
            if reminded
            else Choice(key="nudges:on", label=self._t("nudge.start"), emoji="🔔")
        )
        if svc.sales.founder(player.id) is not None:
            shown = svc.flags.get(player.id, WALL_FLAG) == "1"
            lines.append(self._t("founders.state_named" if shown else "founders.state_unnamed"))
            choices.append(
                Choice(key="wall:off", label=self._t("founders.hide"), emoji="🙈")
                if shown
                else Choice(key="wall:on", label=self._t("founders.show"), emoji="🏛")
            )
            room = self._maker()["founders_room"]
            if room:
                lines.extend(["", self._t("founders.room", link=room)])
        return self._card(lines, choices)

    # -- /founders -----------------------------------------------------------------------------

    def founders(self, action: Action) -> TurnOutcome:
        founders = self.svc.sales.founders()
        if not founders:
            return self._notice("founders.none")
        lines = [self._t("founders.title", n=len(founders), of=self.svc.catalogue.founders)]
        for founder in founders[:100]:
            player = self.svc.identities.get_player(founder.player_id)
            name = player.display_name if player is not None else None
            shown = bool(name) and self.svc.flags.get(founder.player_id, WALL_FLAG) == "1"
            who = str(name)[:30] if shown else self._t("founders.anon")
            lines.append(self._t("founders.line", n=founder.number, who=who))
        mine = self.svc.sales.founder(action.player_id)
        lines.extend(["", self._t("founders.you", n=mine.number) if mine
                      else self._t("founders.how")])  # fmt: skip
        return TurnOutcome(Reply(kind="notice", text="\n".join(lines), extra={"aside": True}))

    # -- /notes --------------------------------------------------------------------------------

    def notes(self, action: Action) -> TurnOutcome:
        player = self._player(action)
        on = bool(player and player.notes_opt_in)
        name = maker_name(self.svc) or self._t("notes.the_maker")
        lines = [self._t("notes.about", maker=name), "",
                 self._t("notes.state_on" if on else "notes.state_off")]  # fmt: skip
        choice = (
            Choice(key="notes:off", label=self._t("notes.stop"), emoji="🔕")
            if on
            else Choice(key="notes:on", label=self._t("notes.start"), emoji="✉️")
        )
        return self._card(lines, [choice])

    # -- the Founders' Pick (switched off until there are Founders to ask) ----------------------

    def pick(self, action: Action) -> TurnOutcome:
        if not self.svc.switches.get("founders_pick"):
            return self._notice("pick.closed")
        if self.svc.sales.founder(action.player_id) is None:
            return self._notice("pick.founders_only")
        items = self.svc.board.pickable()
        if not items:
            return self._notice("pick.nothing")
        counts = {item.id: n for item, n in self.svc.board.picks(self._month())}
        lines = [self._t("pick.title"), ""]
        lines.extend(f"  • {i.title}" + (f" · {counts[i.id]}" if i.id in counts else "")
                     for i in items)  # fmt: skip
        choices = [Choice(key=f"pickvote:{i.id}", label=i.title[:44], emoji="🏛")
                   for i in items[:MAX_VOTE_BUTTONS]]  # fmt: skip
        return self._card(lines, choices)

    def _month(self) -> float:
        return month_start(self.svc.clock.now())

    def _pick_vote(self, action: Action, item_id: str) -> TurnOutcome:
        if not self.svc.switches.get("founders_pick"):
            return self._notice("pick.closed")
        if self.svc.sales.founder(action.player_id) is None:
            return self._notice("pick.founders_only")
        result = self.svc.board.pick(item_id, action.player_id, self._month())
        item = self.svc.board.get(item_id)
        return self._notice(f"pick.{result}", title=item.title if item else "")

    # -- the world jam (switched off until there are players to enter it) ------------------------

    def world_jam(self, action: Action, words: str) -> TurnOutcome:
        if not self.svc.switches.get("world_jam"):
            return self._notice("jam.closed")
        player = self._player(action)
        if player is None or player.stories_finished < 1:
            return self._notice("jam.after_ending")
        if words:
            title, _, pitch = words.partition(":")
            if not pitch.strip():
                return self._notice("jam.how")
            # A world put before everyone is held to the same lines as one a player builds.
            if classify(words, "world_prompt") is not None or self.e.check_world_prompt(words):
                return self._notice("jam.refused")
            try:
                self.jam.enter(action.player_id, title, pitch)
            except JamError as refused:
                return self._notice(f"jam.{refused}")
            self.svc.events.log("jam.entered", player_id=action.player_id)
            return self._notice("jam.entered", title=" ".join(title.split())[:60])
        entries = self.jam.entries()
        voted = self.jam.voted(action.player_id)
        lines = [self._t("jam.title"), ""]
        lines.extend(
            f"  • {entry.title}: {entry.pitch}" + (f" · {entry.votes}" if entry.votes else "")
            for entry in entries
        )
        if not entries:
            lines.append(self._t("jam.empty"))
        lines.extend(["", self._t("jam.how")])
        choices = [
            Choice(key=f"jamvote:{entry.id}", label=entry.title[:44], emoji="🌍")
            for entry in entries
            if entry.id not in voted and entry.player_id != action.player_id
        ][:MAX_VOTE_BUTTONS]
        return self._card(lines, choices)

    def _jam_vote(self, action: Action, entry_id: str) -> TurnOutcome:
        if not self.svc.switches.get("world_jam"):
            return self._notice("jam.closed")
        player = self._player(action)
        if player is None or player.stories_finished < 1:
            return self._notice("jam.after_ending")
        try:
            self.jam.vote(entry_id, action.player_id)
        except JamError as refused:
            return self._notice(f"jam.{refused}")
        self.svc.events.log("jam.voted", player_id=action.player_id)
        return self._notice("jam.voted")
