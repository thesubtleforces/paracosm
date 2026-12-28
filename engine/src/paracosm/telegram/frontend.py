"""The Telegram front end: updates in, actions out.

It runs on the poller's thread and must return quickly, so it only looks up who is
acting, asks the gate, and queues the work behind the table's other turns.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from paracosm.admin.health import check_health
from paracosm.app import Services
from paracosm.billing.entitlements import PLAY_AS_DAYS, day_said
from paracosm.billing.sales import BILL_TELL_JOB
from paracosm.community.board import BoardError
from paracosm.community.desk import DESK_DELIVER_JOB, DeskItem
from paracosm.community.loop import day_name, send_note, set_away, ship, to_board
from paracosm.core.actions import Action, parse_callback
from paracosm.core.counter import DESK_NOTIFY_JOB
from paracosm.core.engine import Engine
from paracosm.core.jobs import Job
from paracosm.safety.invites import PREFIX as INVITE_PREFIX
from paracosm.telegram.client import (
    Bot,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
    Upload,
    button,
    inline_keyboard,
)
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.paytest import TAP_PREFIX, PaymentRecorder, PaymentTest
from paracosm.telegram.poller import Inbox
from paracosm.telegram.router import Routed, route
from paracosm.telegram.stars import Stars

PLATFORM = "telegram"
BOT_NAME_KEY = "bot:username"  # the bot's own name, written down at each start
REFUSAL_REPEAT_SECONDS = 300.0  # how often a closed-door notice may repeat in one chat
OWNER_COMMANDS = ("status", "pause", "resume", "maintenance", "invite", "allow")
INVITED_BY_MAKER = "invited by the maker in Telegram"  # the note beside their name on the list
LIVE_MAX_BYTES = 10 * 1024 * 1024  # what Telegram takes for the moving half of a live photo
# The maker's side of the board and the notes, from their own chat.
MAKER_COMMANDS = ("items", "additem", "ship", "decline", "move", "retitle", "note", "away",
                  "back")  # fmt: skip
BOARD_FROM = ("feedback", "rating", "report")  # what a player said that may become an item
DESK_TAP = "dk:"
# What a paused account may still do: ask for help, read the rules, and delete its data.
OPEN_TO_RESTRICTED = ("support", "paysupport", "terms", "privacy", "deletemydata", "help")


def desk_card(item: DeskItem, pending: int = 0) -> str:
    """One desk item as the maker reads it. The player is shown only by their internal id."""
    context = dict(item.context)
    scene, move = context.pop("scene", None), context.pop("action", None)
    lines = [f"🗂 {item.kind} · {item.id}"]
    if item.due_at is not None:
        due = datetime.fromtimestamp(item.due_at, tz=UTC).strftime("%d %b %H:%M UTC")
        lines.append(f"⏰ answer by {due}")
    where = " · ".join(
        f"{key} {value}" for key, value in context.items() if value not in (None, "")
    )
    lines.append(f"Player {item.player_id or 'unknown'}" + (f" · {where}" if where else ""))
    if item.text:
        lines.extend(["", item.text])
    if move:
        lines.extend(["", f"Their move: {move}"])
    if scene:
        lines.extend(["", f"The scene they reported:\n{scene}"])
    lines.extend(["", "Reply to this message to answer the player."])
    return "\n".join(lines)


def vendor_file(studio: Any, address: str) -> bytes | None:
    """A made clip, fetched from the vendor's own file host and from nowhere else, small
    enough for Telegram to take as the moving half of a live photo."""
    if not studio.config.from_vendor(address):
        return None
    try:
        data, _kind = studio.fetch(address, max_bytes=LIVE_MAX_BYTES, timeout=30.0)
    except Exception:  # a clip that cannot be fetched is sent by its address, as before
        return None
    return bytes(data)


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
        # Outside production the shape of what Telegram says about money is written down,
        # and the maker can run the payment test from their own chat.
        self.recorder = PaymentRecorder(services) if services.config.env != "production" else None
        self.stars = Stars(services, bot, deliverer, self.recorder)
        self.paytest = (
            PaymentTest(services, self.stars, deliverer.notice, self.recorder)
            if self.recorder is not None
            else None
        )
        deliverer.wants = services.config.tries
        engine.register(PLATFORM, deliverer)
        engine.shop.sellers[PLATFORM] = self.stars
        site = str(services.config.section("api").get("site") or "").rstrip("/")
        username = str(self.me.get("username") or "")
        if site.startswith("https://"):  # Telegram opens a Mini App only over https
            deliverer.table_url = f"{site}/table"
            if username and self.me.get("has_main_web_app"):
                # Set in BotFather by the maker. Telegram hands the table's name to the
                # Mini App, and the API shows that table only to someone seated at it.
                deliverer.group_table_link = lambda table_id: (
                    f"https://t.me/{username}?startapp={table_id}"
                )
        if username:
            services.db.kv_set(BOT_NAME_KEY, username)  # so that the CLI can write whole links
            # A link that opens this bot with a start code, and Telegram's own "share"
            # page, where a player picks the chat to send that link to.
            engine.start_links[PLATFORM] = lambda code: f"https://t.me/{username}?start={code}"
            engine.share_links[PLATFORM] = lambda link, words: (
                f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(words, safe='')}"
            )
        if engine.studio is not None:
            # Telegram keeps what it is sent, and a picture follows its scene as a message of
            # its own: which story and which scene a piece belongs to are not needed.
            engine.studio.shows[PLATFORM] = lambda chat, kind, source, caption, story="", of=0: (
                deliverer.show(chat, kind, source, caption)
            )
            studio = engine.studio
            deliverer.fetch = lambda address: vendor_file(studio, address)
        engine.documents[PLATFORM] = lambda chat, name, data, caption: (
            deliverer.media(chat, "document", Upload(name, data, "text/plain; charset=utf-8"),
                            caption) is not None
        )  # fmt: skip

    # -- the desk ----------------------------------------------------------------------------

    def job_handlers(self) -> dict[str, Callable[[Job], None]]:
        """Background work that needs Telegram, to add to the engine's own."""
        return {
            DESK_NOTIFY_JOB: self.notify_desk,
            DESK_DELIVER_JOB: self._deliver_job,
            **self.stars.job_handlers(),
            BILL_TELL_JOB: self._tell_about_money,
        }

    def _tell_about_money(self, job: Job) -> None:
        """In their chat with the bot if they have one; otherwise wherever they play."""
        if self.stars.reaches(str(job.payload.get("player_id", ""))):
            self.stars.tell_job(job)
        else:
            self.engine.bill_tell_job(job)

    def _deliver_job(self, job: Job) -> None:
        self.deliver_answers()

    def notify_desk(self, job: Job) -> None:
        """Show a new desk item to the maker, in their own chat with the bot."""
        owner = self.svc.config.owner_telegram_id
        item = self.svc.desk.get(str(job.payload.get("item_id", "")))
        if owner is None or item is None or item.desk_ref:
            return
        markup = None
        if item.kind in BOARD_FROM and item.text.strip():
            # One tap turns what a player said into an item everyone can vote for.
            markup = inline_keyboard(
                [[button("➕ Put on the board", f"{DESK_TAP}board:{item.id}")]]
            )
        message_id = self.deliverer.notice(int(owner), desk_card(item), markup)
        if message_id is None:
            raise RuntimeError("the desk item could not be shown to the maker")  # retried
        self.svc.desk.set_ref(item.id, f"{PLATFORM}:{message_id}")

    def deliver_answers(self) -> int:
        """Send every answer the maker has written to the player it is for: to a chat
        here, and at their own table for a player who plays somewhere with no chat."""
        sent = self.engine.deliver_answers(skip=(PLATFORM,))
        ids = self.svc.identities
        for reply in self.svc.desk.undelivered():
            table = ids.get_table(reply.item.table_id or "")
            if table is None or table.platform != PLATFORM:
                continue  # shown at their table (above), or a table that is gone
            chats = [int(table.external_id)]
            if table.kind == "group":
                # An answer is for the player who asked, not for their whole table: it goes
                # to their own chat with the bot if they have one.
                own = next(
                    (ext for platform, ext in ids.identities_of(reply.item.player_id or "")
                     if platform == PLATFORM),
                    None,
                )  # fmt: skip
                if own is not None:
                    chats.insert(0, int(own))

            def send(reply_id: int = reply.id, chats: list[int] = chats,
                     text: str = reply.text) -> bool:  # fmt: skip
                if not self.svc.desk.waiting(reply_id):
                    return True  # queued twice, and already sent: once is enough
                note = self.svc.strings.t("support.from_maker", text=text)
                for chat in chats:
                    if self.deliverer.notice(chat, note) is not None:
                        self.svc.desk.mark_delivered(reply_id)
                        break
                return True

            # Behind whatever that table is doing, so a note never lands inside a scene.
            self.svc.queues.submit(table.id, send)
            sent += 1
        return sent

    def _owner_desk(self, routed: Routed, update_id: int) -> bool:
        """The maker answering the desk from their own chat. True if this update was that."""
        if not self.svc.gate.is_owner(PLATFORM, routed.user_id):
            return False
        chat_id = int(routed.chat_id or 0)
        strings, desk = self.svc.strings, self.svc.desk
        name = str(routed.data.get("name", "")).lower() if routed.action_kind == "command" else ""
        tapped = str(routed.data.get("data", "")) if routed.action_kind == "tap" else ""
        if not routed.is_group and (name == "paytest" or tapped.startswith(TAP_PREFIX)):
            self._payment_test(routed, name, tapped)
            self.inbox.done(update_id)
            return True
        if not routed.is_group and tapped.startswith(DESK_TAP):
            self._desk_tap(routed, tapped[len(DESK_TAP) :])
            self.inbox.done(update_id)
            return True
        if not routed.is_group and name in MAKER_COMMANDS:
            self.deliverer.notice(chat_id, self._maker_command(name, routed.text.strip()))
            self.inbox.done(update_id)
            return True
        if routed.is_group:
            if name != "allowhere":
                return False  # in a group the maker is a player like any other
            # The quickest way to let a group in: the maker says so, in the group.
            self.svc.identities.allow(PLATFORM, chat_id, note="allowed by the maker, in the chat")
            self.deliverer.notice(chat_id, "This chat is on the list now.")
            # A group that was not on the list when the game arrived was told nothing then.
            if not self.svc.db.kv_get(f"hello:{chat_id}"):
                self.svc.db.kv_set(f"hello:{chat_id}", "1")
                self.deliverer.notice(chat_id, self._table_hello())
            else:
                self.deliverer.notice(chat_id, strings.t("table.help"))
            self.inbox.done(update_id)
            return True
        if name == "desk":
            items = desk.items()
            lines = [f"{i.kind} · {i.id} · {i.text[:60] or '(no words)'}" for i in items]
            overdue = {i.id for i in desk.overdue()}
            lines = [("⏰ " if i.id in overdue else "") + line
                     for i, line in zip(items, lines, strict=True)]  # fmt: skip
            self.deliverer.notice(chat_id, "\n".join(lines) or strings.t("desk.empty"))
        elif name == "close":
            item = desk.find(routed.text.strip())
            if item is not None:
                desk.close(item.id)
            self.deliverer.notice(
                chat_id, f"Closed {item.id}." if item else strings.t("desk.unknown")
            )
        elif name == "playas":
            self.deliverer.notice(chat_id, *self._play_as(routed.text.strip()))
        elif name in OWNER_COMMANDS:
            self.deliverer.notice(chat_id, self._owner_command(name, routed.text.strip()))
        elif routed.action_kind == "typed" and routed.data.get("reply_to_message_id"):
            item = desk.by_ref(f"{PLATFORM}:{routed.data['reply_to_message_id']}")
            if item is None:
                return False  # a reply to something else: the maker is playing, not answering
            desk.reply(item.id, routed.text)
            delivered = self.deliver_answers()
            self.deliverer.notice(chat_id, strings.t("desk.sent" if delivered else "desk.gone"))
        else:
            return False
        self.inbox.done(update_id)
        return True

    def _desk_tap(self, routed: Routed, what: str) -> None:
        """A button under a desk card."""
        callback_id = routed.data.get("callback_id")
        verb, _, item_id = what.partition(":")
        said = "That button does nothing any more."
        markup: dict[str, Any] | None = None
        if verb == "as":
            said, markup = self._play_as(item_id)
        if verb == "board":
            try:
                item = to_board(self.svc, item_id)
                said = f"On the board: {item.title}\n{item.id} · /retitle {item.id} <better words>"
            except BoardError as refused:
                said = f"Not put on the board: {refused}."
        if callback_id:
            try:
                self.bot.answer_callback(str(callback_id))
            except (TelegramError, TelegramTimeout, TelegramUnreachable):
                pass
        self.deliverer.notice(int(routed.chat_id or 0), said, markup)

    def _maker_command(self, name: str, arg: str) -> str:
        """The board and the notes, from the maker's own chat. Each of these is said to
        players, so each is the maker's own act: nothing here happens unasked."""
        svc = self.svc
        first, _, rest = arg.partition(" ")
        try:
            if name == "ship":
                done = ship(svc, first, rest.strip())
                if done.news is None:
                    return f"{done.item.title} had already shipped. Nobody is told twice."
                return f"Shipped: {done.item.title}. {done.told} told, and it is in /news."
            if name == "decline":
                item = svc.board.find(first)
                if item is None:
                    return "There is no such item. /items lists them."
                svc.board.move(item.id, "declined", rest)
                return f"Declined: {item.title}. The board says why."
            if name == "move":
                item = svc.board.find(first)
                if item is None:
                    return "There is no such item. /items lists them."
                svc.board.move(item.id, rest.strip().lower())
                return f"{item.title} is under {rest.strip().lower()} now."
            if name == "retitle":
                item = svc.board.find(first)
                if item is None:
                    return "There is no such item. /items lists them."
                svc.board.retitle(item.id, rest)
                return "Retitled."
            if name == "additem":
                added = svc.board.add(arg)
                return f"On the board, under Asked for: {added.title} ({added.id})"
            if name in ("away", "back"):
                days = float(first) if name == "away" and first.replace(".", "", 1).isdigit() else 0
                until = set_away(svc, days)
                if until is None:
                    return "You are back: notes to the desk are answered as usual."
                return (
                    f"Away until {day_name(until)}. Players who write are told so. Payment "
                    "questions keep their two-day deadline: /back ends this early."
                )
            if name == "note":
                if not arg:
                    return (
                        "Say what the note says: /note <a few lines>. It goes to everyone "
                        "who asked for notes."
                    )
                entry, told = send_note(svc, arg)
                return f"Sent to {told} who asked for notes, and kept in the log ({entry.id})."
        except (BoardError, ValueError) as refused:
            return f"Not done: {refused}."
        lines = [f"{i.id} · {i.status} · {i.votes} · {i.title}" for i in svc.board.items()]
        return "\n".join(lines) or "The board is empty. /additem <title> adds to it."

    def wanted(self, update: dict[str, Any]) -> bool:
        """Whether an update is for the bot at all. A group's own talk is not, and the
        poller is told so before the update is written anywhere."""
        recorder = self.recorder
        if recorder is not None:
            # Seen here because here every update passes exactly once, wanted or not.
            self._guarded(lambda: recorder.update(update, everything=self.svc.sales.testing))
        routed = route(update, bot_id=int(self.me["id"]), bot_username=str(self.me["username"]))
        return routed.kind != "drop"

    def _guarded(self, work: Callable[[], Any]) -> None:
        """The payment test watches; nothing it does may ever cost a turn or a payment."""
        try:
            work()
        except Exception as exc:
            self.svc.events.log(
                "turn.failed", step="paytest", error=type(exc).__name__, detail=str(exc)[:200]
            )

    def _payment_test(self, routed: Routed, name: str, tapped: str) -> None:
        test = self.paytest
        callback_id = routed.data.get("callback_id")
        if callback_id:
            try:
                self.bot.answer_callback(str(callback_id))
            except (TelegramError, TelegramTimeout, TelegramUnreachable):
                pass
        if test is None:
            self.deliverer.notice(int(routed.chat_id or 0), "There is no payment test here.")
        elif name == "paytest":
            self._guarded(lambda: test.command(routed.text.strip()))
        else:
            self._guarded(lambda: test.tapped(tapped[len(TAP_PREFIX) :]))

    def _play_as(self, arg: str) -> tuple[str, dict[str, Any] | None]:
        """The maker stands as one plan exactly, to see it as its holder does: a Visitor, or
        any plan there is, on sale or not. Asked plainly, it offers each as a button. It is
        their own account that changes, and it puts itself back after a few days."""
        svc, strings = self.svc, self.svc.strings
        # Only the maker's own private chat leads here, so the maker is who is asking.
        me = svc.identities.player_for(PLATFORM, str(svc.config.owner_telegram_id))
        which = arg.split()[0].lower() if arg.split() else ""
        if which == "off":
            svc.entitlements.play_as(me.id, "")
            return strings.t("playas.off"), None
        test = None
        if which:
            # A name that is no plan changes nothing: the buttons say which there are.
            with suppress(ValueError):
                test = svc.entitlements.play_as(me.id, which)
        free = svc.catalogue.free.name
        held = svc.entitlements.standing(me).held
        name = held.name if held is not None else free
        if test is not None and test.expires_at is not None:
            return strings.t("playas.on", name=name, date=day_said(test.expires_at)), None
        lines = [strings.t("playas.ask", days=f"{PLAY_AS_DAYS:g}")]
        running = svc.entitlements.playing_as(me.id)
        if running is not None and running.expires_at is not None:
            lines.append(strings.t("playas.now", name=name, date=day_said(running.expires_at)))
        plans = sorted(svc.catalogue.plans.values(), key=lambda plan: plan.rank)
        rows = [[button(free, f"{DESK_TAP}as:visitor")]]
        rows += [[button(plan.name, f"{DESK_TAP}as:{plan.key}")] for plan in plans]
        if running is not None:
            rows.append([button(strings.t("playas.back"), f"{DESK_TAP}as:off")])
        return "\n".join(lines), inline_keyboard(rows)

    def _owner_command(self, name: str, arg: str) -> str:
        """What the maker can do from their own chat. None of it deletes anything: deleting
        a player's data, dropping a table and blocking for good are command-line only."""
        svc = self.svc
        if name == "invite":
            first, _, note = arg.partition(" ")
            uses = int(first) if first.isdigit() else 1
            invite = svc.invites.new(uses, note.strip() if first.isdigit() else arg)
            link = f"https://t.me/{self.me['username']}?start={invite.payload}"
            people = "one person" if invite.uses_left == 1 else f"{invite.uses_left} people"
            pick = f"https://t.me/botinvite/{self.me['username']}"
            return (
                f"An invitation for {people}:\n{link}\n\n"
                f"Or pick up to ten people yourself, with no link to send: {pick}"
            )
        if name == "allow":
            who = arg.split()[0] if arg.split() else ""
            if not who.lstrip("-").isdigit():
                return "Say who: /allow <their Telegram id>. Or send them an /invite link."
            svc.identities.allow(PLATFORM, who, note="allowed by the maker")
            return f"{who} is on the list."
        arg = arg.lower()
        if name == "pause":
            svc.switches.set("free_play_paused", True, reason="the maker paused it", by="owner")
            # Remembered as the maker's own pause, so that no alarm lifts it.
            svc.db.kv_set("alarm:free_play_paused", "0")
            return "New free stories are paused. Stories already begun carry on. /resume lifts it."
        if name == "resume":
            svc.switches.set("free_play_paused", False, reason="the maker resumed it", by="owner")
            svc.db.kv_set("alarm:free_play_paused", "0")
            return "Free play has resumed."
        if name == "maintenance":
            if arg not in ("on", "off"):
                state = "on" if svc.switches.get("maintenance") else "off"
                return f"Maintenance is {state}. /maintenance on or /maintenance off changes it."
            svc.switches.set("maintenance", arg == "on", reason="the maker", by="owner")
            return (
                "Maintenance is on: players are told the Game Master has stepped away."
                if arg == "on" else "Maintenance is off: the table is open again."
            )  # fmt: skip
        report = check_health(svc)
        seed, free = svc.ledger.seed_total(), svc.ledger.line("free_play")
        lines = [
            "All is well." if report["ok"] else "⚠️ " + "; ".join(report["problems"]),
            f"Waiting for an answer: {report['waiting']}. Waiting in line: "
            f"{svc.admissions.waiting()}. Open desk items: {len(svc.desk.items())}.",
            f"Seed budget: ${seed.used:.2f} of ${seed.limit or 0:.2f}. "
            f"Free play: ${free.used:.2f} of ${free.limit or 0:.2f}.",
        ]
        if svc.switches.get("payments_enabled"):
            paying = svc.db.scalar(
                "SELECT COUNT(DISTINCT player_id) FROM subscriptions "
                "WHERE status IN ('active', 'cancelled', 'failed')"
            )
            month = svc.sales.receipts_usd(svc.clock.now() - 30 * 86_400)
            lines.append(f"Paying players: {int(paying or 0)}. Received in 30 days: about "
                         f"${month:.2f}.")  # fmt: skip
        if report["switches_on"]:
            lines.append("Switches on: " + ", ".join(report["switches_on"]))
        return "\n".join(lines)

    def on_update(self, update: dict[str, Any]) -> None:
        update_id = int(update["update_id"])
        routed = route(update, bot_id=int(self.me["id"]), bot_username=str(self.me["username"]))
        if routed.kind == "drop":
            self.inbox.done(update_id)
        elif routed.kind == "service" and routed.reason == "invited":
            self._invited(routed, update_id)
        elif routed.kind == "service":
            self._service(routed)
            self.inbox.done(update_id)
        elif routed.kind == "fast":
            try:
                self._fast(routed)
            except Exception as exc:
                # Money is never dropped: the update stays in the inbox, is tried again at
                # the next start, and the books are checked against Telegram's either way.
                self.svc.events.log(
                    "turn.failed", step="payment", error=type(exc).__name__, detail=str(exc)[:300]
                )
                return
            self.inbox.done(update_id)
        else:
            self._action(routed, update_id)

    # -- actions -----------------------------------------------------------------------------

    def _open_to_restricted(self, routed: Routed) -> bool:
        """A paused account can still ask for help, read the rules and delete its data."""
        if routed.is_group:
            return False
        if routed.action_kind == "command":
            return str(routed.data.get("name", "")).lower() in OPEN_TO_RESTRICTED
        if routed.action_kind == "tap":
            parsed = parse_callback(str(routed.data.get("data", "")))
            return parsed is not None and parsed[2].startswith("delete:")
        return False

    def _action(self, routed: Routed, update_id: int) -> None:
        assert routed.chat_id is not None and routed.user_id is not None
        if self._owner_desk(routed, update_id):
            return
        ids = self.svc.identities
        code = str(routed.data.get("payload") or "") if routed.action_kind == "start" else ""
        player = ids.player_for(
            PLATFORM, routed.user_id, display_name=routed.user_name, source=code or None
        )
        if code.startswith(INVITE_PREFIX) and self.svc.invites.redeem(code, player.id):
            # An invitation, opened: this person is let in from now on.
            ids.allow(PLATFORM, routed.user_id, note=f"invited ({code})")
            self.svc.events.log(
                "share.start_code_used", player_id=player.id, kind="invite",
                idem=f"invite:{code}:{player.id}",  # counted once, however often it is opened
            )  # fmt: skip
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
        if verdict.reason == "access.restricted" and self._open_to_restricted(routed):
            verdict = type(verdict).ok()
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
            self._refuse(routed, table.id, verdict.reason, update_id, **verdict.values)
            return
        if not self.svc.limiter.allow(player.id):
            # Dropped, not queued: a flood must never build a backlog behind a table.
            self._refuse(routed, table.id, "access.slow_down", update_id)
            return
        origin: dict[str, Any] = {"chat_id": routed.chat_id, "user_id": routed.user_id}
        if routed.data.get("callback_id"):
            origin["callback_id"] = routed.data["callback_id"]
        if routed.data.get("message_id") is not None:
            origin["message_id"] = routed.data["message_id"]
        if routed.data.get("ephemeral"):
            origin["ephemeral"] = int(routed.data["ephemeral"])
        parsed = parse_callback(str(routed.data.get("data") or ""))
        if parsed is not None and parsed[2].isdigit() and routed.data.get("tapped"):
            # One of a scene's own choices: the scene keeps it, greyed, when it loses the rest.
            origin["tapped"] = str(routed.data["tapped"])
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

    def notify_seated(self) -> int:
        """Tell players who were waiting in line that their seat is ready."""
        told = 0
        for player_id in self.svc.admissions.to_notify():
            chat = next(
                (ext for platform, ext in self.svc.identities.identities_of(player_id)
                 if platform == PLATFORM),
                None,
            )  # fmt: skip
            if chat is not None:
                self.deliverer.notice(int(chat), self.svc.strings.t("access.seat_ready"))
                told += 1
            self.svc.admissions.mark_notified(player_id)
        return told

    def _refuse(
        self, routed: Routed, table_id: str, reason: str, update_id: int, **values: Any
    ) -> None:
        """Answer a refused player, at most once every few minutes per chat."""
        chat_id = int(routed.chat_id or 0)
        now = self.svc.clock.now()
        callback_id = routed.data.get("callback_id")
        recently = (
            now - self._refused_at.get(chat_id, -REFUSAL_REPEAT_SECONDS) < REFUSAL_REPEAT_SECONDS
        )
        text = self.svc.strings.t(reason, **values)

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

    def _invited(self, routed: Routed, update_id: int) -> None:
        """The maker picked this person in their own Telegram, with the invitation link
        Telegram gives a bot's owner. They are let in as the holder of an invitation is,
        and welcomed as if they had pressed Start: Telegram lets the bot write first."""
        owner = self.svc.config.owner_telegram_id
        if owner is None or routed.data.get("inviter") != int(owner):
            # Nobody is let in on the word of someone this game does not know as its maker.
            self.svc.events.log("access.denied", reason="access.inviter_unknown")
            self.inbox.done(update_id)
            return
        assert routed.user_id is not None
        self.svc.identities.allow(PLATFORM, routed.user_id, note=INVITED_BY_MAKER)
        start = {"payload": "", "message_id": routed.data.get("message_id")}
        self._action(replace(routed, kind="action", reason="", action_kind="start", data=start),
                     update_id)  # fmt: skip

    def _service(self, routed: Routed) -> None:
        if routed.reason == "migrate":
            self.svc.identities.migrate_table(PLATFORM, routed.data["old"], routed.data["new"])
        elif routed.reason == "membership":
            self._added_to_group(routed)

    def _added_to_group(self, routed: Routed) -> None:
        """Say hello, once, when the bot is added to a group it is allowed to play in."""
        chat_id = routed.chat_id
        if chat_id is None or not routed.is_group:
            return
        if routed.data.get("status") not in ("member", "administrator"):
            return
        svc = self.svc
        invited = svc.config.access_mode != "allowlist" or svc.identities.is_allowed(
            PLATFORM, [x for x in (chat_id, routed.user_id) if x is not None]
        )
        if not invited or svc.switches.get("maintenance"):
            return  # a closed door says nothing at all
        if svc.db.kv_get(f"hello:{chat_id}"):
            return
        svc.db.kv_set(f"hello:{chat_id}", "1")
        table = svc.identities.table_for(PLATFORM, chat_id, "group")

        def hello() -> bool:
            self.deliverer.notice(int(chat_id), self._table_hello())
            return True

        svc.queues.submit(table.id, hello)

    def _table_hello(self) -> str:
        """What a group is told first: who is speaking, and how a table plays."""
        strings = self.svc.strings
        return f"{strings.t('table.hello')}\n\n{strings.t('table.help')}"

    def _fast(self, routed: Routed) -> None:
        """Updates that must be answered at once and never wait behind a turn: everything
        to do with money."""
        if routed.reason == "pre_checkout":
            self.stars.precheckout(routed.data.get("query") or {})
        elif routed.reason == "successful_payment" and routed.user_id is not None:
            payment = routed.data.get("payment") or {}
            self.stars.payment(routed.user_id, payment)
            test, user = self.paytest, routed.user_id
            if test is not None and self.svc.sales.testing:
                self._guarded(lambda: test.paid(user, payment))
        elif routed.reason == "refunded_payment":
            self.stars.refund(routed.data.get("payment") or {})
        elif routed.reason == "subscription":
            self.stars.subscription(routed.data.get("event") or {})
