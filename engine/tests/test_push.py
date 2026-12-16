"""What the game tells a player's phone, and the maker's answers reaching players in the app."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.admin.doctor import Doctor
from paracosm.admin.retention import sweep
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.core.commons import ANSWER, CHRONICLE, REMINDER, UNASKED_JOB
from paracosm.core.jobs import MAX_ATTEMPTS
from paracosm.net import HttpError, HttpUnreachable
from paracosm.notify.push import PUSH_JOB, SHARED_TABLE, TOKEN_ENV, BadAddress, Push, last_trouble
from test_api import ALICE, TOKEN, Client, Rig, signed

DAY = 86_400.0
PHONE, OTHER_PHONE = "ExponentPushToken[aaaaaaaaaaaaaaaaaaaaaa]", "ExponentPushToken[bbbbbbbbbb]"
ANSWERED = "Thank you. The lighthouse door is fixed in the next version."
FROM_MAKER = "A note from the maker of the game:\n\n" + ANSWERED
# Everything a notification may ever hold, whatever it is about.
LINES = {
    REMINDER: ("A story is waiting", "It is just as you left it."),
    ANSWER: ("The maker has answered", "The answer to your note is in the game."),
    CHRONICLE: ("Your chronicle is ready", "Three chapters, each with a picture of its own."),
}


class PushService:
    """The push service, answering as its own documentation says it does."""

    def __init__(self) -> None:
        self.taken: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.fail: list[Exception] = []  # what the next sends meet, one each
        self.dead: set[str] = set()  # addresses refused when they are sent to
        self.receipts: dict[str, dict[str, Any]] = {}
        self.asked_about: list[list[str]] = []
        self.tickets = 0

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        assert method == "POST" and url.startswith("https://exp.host/--/api/v2/push/")
        self.headers.append(dict(kwargs.get("headers") or {}))
        body = kwargs["body"]
        if url.endswith("/getReceipts"):
            self.asked_about.append(list(body["ids"]))
            return 200, {}, {"data": {i: self.receipts[i] for i in body["ids"]
                                      if i in self.receipts}}  # fmt: skip
        if self.fail:
            raise self.fail.pop(0)
        if body["to"] in self.dead:
            return 200, {}, {"data": {
                "status": "error",
                "message": f'"{body["to"]}" is not a registered push notification recipient',
                "details": {"error": "DeviceNotRegistered"},
            }}  # fmt: skip
        self.taken.append(body)
        self.tickets += 1
        ticket = f"TICKET-{self.tickets:04d}"
        self.receipts[ticket] = {"status": "ok"}
        return 200, {}, {"data": {"status": "ok", "id": ticket}}


class Phones:
    """A game with the app's API, a push service behind it, and one player in the app
    whose phone has said yes to notifications."""

    def __init__(self, svc: Services, tmp_path: Path, clock: FakeClock, **env: str) -> None:
        self.svc, self.clock = svc, clock
        self.rig = Rig(svc, tmp_path)
        self.service = PushService()
        self.push = Push(svc, http=self.service, env=env).install(self.rig.bench.engine)
        svc.switches.set("app_notifications", True)
        self.app = self.rig.client()
        self.app.sign_in()
        self.app.tap(self.app.turn("start")["reply"], "The Drowned Light")
        self.rig.settle()
        session = self.rig.front.sessions.find(self.app.token)
        assert session is not None
        self.player, self.install = session.player_id, session.external_id
        table = svc.identities.find_table("app", self.install)
        assert table is not None
        self.table = table.id

    def allow(self, app: Client | None = None, address: str = PHONE, **more: Any) -> Any:
        status, body = (app or self.app).call("POST", "/v1/push", {"address": address, **more})
        assert status == 200, body
        return body

    def away(self) -> None:
        """The player puts the phone down: long enough not to be "in the app"."""
        self.clock.advance(300)

    def work(self) -> None:
        for _ in range(3):
            self.rig.settle()

    def write(self, text: str = "the lighthouse door would not open") -> str:
        self.app.turn("command", name="feedback", text=text)
        item = self.svc.desk.items()[-1]
        assert item.text == text
        return item.id

    def answer(self, item_id: str, text: str = ANSWERED) -> None:
        """The maker answers, as `paracosm desk reply` does: the words, then the job."""
        self.svc.desk.reply(item_id, text)
        self.rig.bench.engine.deliver_answers()
        self.work()

    def notes(self, app: Client | None = None) -> list[str]:
        return [turn["reply"]["text"] for turn in (app or self.app).feed(after=0)
                if turn["reply"]["kind"] == "notice"]  # fmt: skip

    def pending(self, kind: str) -> int:
        return self.rig.bench.engine.jobs.pending(kind)


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[api]\nport = 8787\nsite = "https://play.example"\n'
        'pages = ""\nnew_installs_per_address = 0\n'
    )
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("app_devices", True)
    yield services
    services.close()


@pytest.fixture
def phones(svc: Services, tmp_path: Path, clock: FakeClock) -> Iterator[Phones]:
    made = Phones(svc, tmp_path, clock)
    yield made
    made.rig.api.stop()


# -- the maker's answers reach players in the app -------------------------------------------------


def test_the_makers_answer_is_shown_at_the_table_of_a_player_in_the_app(phones: Phones) -> None:
    item = phones.write()
    assert FROM_MAKER not in phones.notes()
    phones.answer(item)
    assert phones.notes().count(FROM_MAKER) == 1
    assert phones.svc.desk.undelivered() == []
    # Asked for again, nothing more is said.
    assert phones.rig.bench.engine.deliver_answers() == 0
    phones.work()
    assert phones.notes().count(FROM_MAKER) == 1


def test_the_running_bot_sends_app_players_their_answers_too(phones: Phones) -> None:
    """The maker answers from Telegram, and the bot is what delivers: it must not pass
    over a player who has no chat."""
    item = phones.write()
    phones.svc.desk.reply(item, ANSWERED)
    assert phones.rig.bench.frontend.deliver_answers() == 1
    phones.work()
    assert phones.notes().count(FROM_MAKER) == 1 and phones.svc.desk.undelivered() == []


def test_an_answer_asked_for_twice_before_it_is_shown_is_shown_once(phones: Phones) -> None:
    item = phones.write()
    phones.svc.desk.reply(item, ANSWERED)
    engine = phones.rig.bench.engine
    assert engine.deliver_answers() == 1 and engine.deliver_answers() == 1  # both are queued
    phones.work()
    assert phones.notes().count(FROM_MAKER) == 1
    assert phones.pending(UNASKED_JOB) == 0


def test_an_answer_the_game_died_before_showing_is_shown_when_it_comes_back(
    phones: Phones,
) -> None:
    item = phones.write()
    phones.svc.desk.reply(item, ANSWERED)
    # The process ends with the answer written and nothing shown. A new one starts.
    phones.rig.restart(phones.app)
    Push(phones.svc, http=phones.service, env={}).install(phones.rig.bench.engine)
    assert phones.rig.bench.engine.deliver_answers() == 1
    phones.work()
    assert phones.notes().count(FROM_MAKER) == 1 and phones.svc.desk.undelivered() == []


def test_a_telegram_players_answer_goes_to_their_chat_once_however_often_it_is_queued(
    phones: Phones,
) -> None:
    bench = phones.rig.bench
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/feedback the map is lovely")
    item = next(i for i in phones.svc.desk.items() if i.text == "the map is lovely")
    phones.svc.desk.reply(item.id, ANSWERED)
    bench.frontend.deliver_answers()
    bench.frontend.deliver_answers()
    phones.work()
    assert [t for t in bench.tg.texts(ALICE) if ANSWERED in t] == [FROM_MAKER]
    # Nothing of it went to a phone: Telegram tells its own players.
    assert phones.service.taken == []


# -- a phone says yes, and no ---------------------------------------------------------------------


def test_a_phone_says_where_it_can_be_told_and_can_take_it_back(phones: Phones) -> None:
    status, state = phones.app.call("GET", "/v1/push")
    assert (status, state) == (200, {"open": True, "on": False, "reminders": False})
    assert phones.allow() == {"open": True, "on": True, "reminders": False}
    # The same phone with a new address: the old one is let go.
    phones.allow(address=OTHER_PHONE)
    rows = phones.svc.db.query("SELECT token, player_id, install FROM push_addresses")
    assert [tuple(row) for row in rows] == [(OTHER_PHONE, phones.player, phones.install)]
    status, state = phones.app.call("POST", "/v1/push/off", {})
    assert (status, state["on"]) == (200, False) and phones.push.count() == 0


def test_saying_yes_can_ask_for_reminders_in_the_same_breath(phones: Phones) -> None:
    assert phones.allow(reminders=True)["reminders"] is True
    assert phones.rig.bench.engine.nudges.wants(phones.player)
    # Turning notifications off does not undo it: reminders are stopped where they are shown.
    assert phones.app.call("POST", "/v1/push/off", {})[1]["reminders"] is True


def test_only_a_real_address_is_kept(phones: Phones) -> None:
    too_long = "ExponentPushToken[" + "a" * 300 + "]"
    for bad in ("", "hello", "ExponentPushToken[]", "ExponentPushToken[abc def ghi jkl]",
                too_long, "https://exp.host/ExponentPushToken[x]"):  # fmt: skip
        status, body = phones.app.call("POST", "/v1/push", {"address": bad})
        assert (status, body["error"]) == (400, "bad_address"), bad
    with pytest.raises(BadAddress):
        phones.push.register(phones.player, phones.install, "ExpoPushToken")
    assert phones.push.count() == 0
    phones.push.register(phones.player, phones.install, "ExpoPushToken[the-newer_spelling:1]")
    assert phones.push.count() == 1


def test_a_browser_inside_telegram_has_no_phone_to_tell(phones: Phones) -> None:
    mini = phones.rig.client()
    status, body = mini.call(
        "POST", "/v1/session/telegram", {"init_data": signed(ALICE, clock=phones.clock)}
    )
    assert status == 200
    mini.token = body["token"]
    assert mini.call("GET", "/v1/push")[1] == {"open": False, "on": False, "reminders": False}
    assert mini.call("POST", "/v1/push", {"address": PHONE})[0] == 404
    assert phones.push.count() == 0


def test_an_account_is_told_on_five_phones_at_most(phones: Phones) -> None:
    for number in range(7):
        phones.clock.advance(1)
        phones.push.register(phones.player, f"dev_{number}", f"ExponentPushToken[phone-{number}xx]")
    kept = [row["install"] for row in phones.svc.db.query(
        "SELECT install FROM push_addresses ORDER BY id")]  # fmt: skip
    assert kept == ["dev_2", "dev_3", "dev_4", "dev_5", "dev_6"]


# -- what is sent ---------------------------------------------------------------------------------


def test_the_makers_answer_is_told_to_the_phone_in_a_fixed_line(phones: Phones) -> None:
    phones.allow()
    item = phones.write()
    phones.away()
    phones.answer(item)
    (sent,) = phones.service.taken
    assert sent == {
        "to": PHONE, "title": LINES[ANSWER][0], "body": LINES[ANSWER][1],
        "data": {"what": "answer"}, "ttl": 3 * 86_400, "collapseId": "paracosm-answer",
        "sound": "default",
    }  # fmt: skip
    # The maker's words are in the game, and nowhere in what crossed to the phone's maker.
    assert "lighthouse" not in json.dumps(sent)
    assert phones.svc.events.count("push.sent") == 1
    # The answer is at the table, where the notification leads.
    assert phones.notes().count(FROM_MAKER) == 1


def test_nothing_is_sent_while_the_switch_is_off(phones: Phones) -> None:
    phones.allow()
    phones.svc.switches.set("app_notifications", False)
    assert phones.app.call("GET", "/v1/push")[1]["open"] is False
    item = phones.write()
    phones.away()
    phones.answer(item)
    assert phones.service.taken == [] and phones.pending(PUSH_JOB) == 0
    assert phones.notes().count(FROM_MAKER) == 1  # the answer itself is still shown


def test_nothing_is_sent_to_a_player_who_is_in_the_app(phones: Phones) -> None:
    phones.allow()
    item = phones.write()  # they have only just written it: the app is open
    phones.answer(item)
    assert phones.service.taken == []
    assert phones.notes().count(FROM_MAKER) == 1


def test_a_switch_turned_off_between_deciding_and_sending_sends_nothing(phones: Phones) -> None:
    phones.allow()
    item = phones.write()
    phones.away()
    phones.svc.desk.reply(item, ANSWERED)
    phones.rig.bench.engine.deliver_answers()
    assert phones.svc.queues.join(timeout=20)
    runner = phones.rig.bench.jobs
    while phones.pending(PUSH_JOB) == 0:
        assert runner.run_one()  # other work first, then the deciding: one phone to tell
    phones.svc.switches.set("app_notifications", False)
    phones.work()
    assert phones.service.taken == []


def test_a_reminder_is_quiet_and_names_no_story(phones: Phones, clock: FakeClock) -> None:
    phones.allow(reminders=True)
    engine = phones.rig.bench.engine
    clock.advance(6 * DAY)
    for _ in range(2):  # the hour reminders go out may be tomorrow
        if engine.nudges.sweep():
            break
        clock.advance(DAY / 2)
    phones.work()
    (sent,) = phones.service.taken
    assert (sent["title"], sent["body"]) == LINES[REMINDER]
    assert sent["interruptionLevel"] == "passive" and "sound" not in sent
    assert sent["ttl"] == 86_400 and sent["data"] == {"what": "reminder"}
    assert "Drowned" not in json.dumps(sent)
    # The card itself, with the story's name, is in the game for when they open it.
    cards = [t["reply"]["text"] for t in phones.app.feed(after=0) if t["reply"]["kind"] == "card"]
    assert any(text.startswith("🕯 The Drowned Light is as you left it.") for text in cards)


def test_a_finished_chronicle_is_told(phones: Phones) -> None:
    phones.allow()
    phones.away()
    engine = phones.rig.bench.engine
    engine.said_unasked(phones.player, phones.table, CHRONICLE, "chronicle:c_1")
    engine.said_unasked(phones.player, phones.table, CHRONICLE, "chronicle:c_1")  # said twice
    phones.work()
    (sent,) = phones.service.taken
    assert (sent["title"], sent["body"]) == LINES[CHRONICLE]


def test_whatever_it_is_about_a_notification_holds_only_the_games_own_lines(
    phones: Phones,
) -> None:
    for what, (title, body) in LINES.items():
        made = phones.push.message(PHONE, what)
        assert (made["title"], made["body"], made["data"]) == (title, body, {"what": what})
        assert set(made) <= {"to", "title", "body", "data", "ttl", "collapseId", "sound",
                             "interruptionLevel"}  # fmt: skip
    # Anything the game does not know how to say is not said.
    phones.allow()
    phones.away()
    phones.rig.bench.engine.said_unasked(phones.player, phones.table, "gossip", "x")
    phones.work()
    assert phones.service.taken == []


def test_a_phone_is_told_only_of_the_table_it_sits_at(phones: Phones) -> None:
    """One account on two phones that keep their own stories: what is said at one phone's
    table is not announced on the other. A phone that plays at the same table is told."""
    phones.allow()
    second = "dev_" + "2" * 32
    phones.push.register(phones.player, second, OTHER_PHONE)
    item = phones.write()
    phones.away()
    phones.answer(item)
    assert [sent["to"] for sent in phones.service.taken] == [PHONE]
    # The second phone found this account and plays at its table.
    phones.svc.db.kv_set(SHARED_TABLE + second, phones.table)
    again = phones.write("and the bell?")
    phones.away()
    phones.answer(again, "The bell too.")
    assert {sent["to"] for sent in phones.service.taken[1:]} == {PHONE, OTHER_PHONE}
    assert len(phones.service.taken) == 3


def test_a_stopped_account_is_told_nothing(phones: Phones) -> None:
    phones.allow()
    item = phones.write()
    phones.away()
    phones.svc.identities.set_status(phones.player, "restricted")
    phones.answer(item)
    assert phones.service.taken == []


def test_the_access_token_is_sent_only_when_the_maker_has_one(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    made = Phones(svc, tmp_path, clock, **{TOKEN_ENV: "expo-access-token-for-push"})
    try:
        made.allow()
        made.away()
        made.rig.bench.engine.said_unasked(made.player, made.table, ANSWER, "one")
        made.work()
        assert made.service.headers[-1] == {"Authorization": "Bearer expo-access-token-for-push"}
        made.push.env = {}
        made.rig.bench.engine.said_unasked(made.player, made.table, ANSWER, "two")
        made.work()
        assert made.service.headers[-1] == {} and len(made.service.taken) == 2
    finally:
        made.rig.api.stop()


# -- when the push service, or the phone, is not there --------------------------------------------


def tell(phones: Phones, occasion: str = "one") -> None:
    phones.rig.bench.engine.said_unasked(phones.player, phones.table, ANSWER, occasion)
    phones.work()


@pytest.mark.parametrize(
    "trouble", [HttpUnreachable("exp.host"), HttpError(503, "busy"), HttpError(429, "slow down")]
)
def test_a_push_service_that_is_away_is_tried_again_and_the_phone_told_once(
    phones: Phones, clock: FakeClock, trouble: Exception
) -> None:
    phones.allow()
    phones.away()
    phones.service.fail = [trouble]
    tell(phones)
    assert phones.service.taken == [] and phones.pending(PUSH_JOB) == 1  # waiting its turn
    clock.advance(61)
    phones.work()
    assert len(phones.service.taken) == 1 and phones.pending(PUSH_JOB) == 0
    clock.advance(DAY)
    phones.work()
    assert len(phones.service.taken) == 1


def test_after_three_tries_a_notification_is_let_go(phones: Phones, clock: FakeClock) -> None:
    phones.allow()
    phones.away()
    phones.service.fail = [HttpUnreachable("exp.host") for _ in range(MAX_ATTEMPTS)]
    tell(phones)
    for _ in range(MAX_ATTEMPTS):
        clock.advance(600)
        phones.work()
    assert phones.service.taken == [] and phones.pending(PUSH_JOB) == 0
    assert phones.service.fail == []
    # The next one is not held up by it.
    tell(phones, "two")
    assert len(phones.service.taken) == 1


def test_a_refusal_that_will_not_change_is_not_tried_again_and_the_maker_is_told(
    phones: Phones, clock: FakeClock
) -> None:
    phones.allow()
    phones.away()
    refused = {"errors": [{"code": "UNAUTHORIZED", "message": "The bearer token is invalid"}]}
    phones.service.fail = [HttpError(401, json.dumps(refused))]
    tell(phones)
    assert phones.service.taken == [] and phones.pending(PUSH_JOB) == 0
    found = last_trouble(phones.svc.db)
    assert found is not None and found[0] == "UNAUTHORIZED"
    assert phones.svc.events.count("push.failed") == 1
    checks = {c.name: c for c in Doctor(phones.svc, env={}).run()}
    assert checks["notifications"].status == "WARN"
    assert "UNAUTHORIZED" in checks["notifications"].detail
    assert "EXPO_ACCESS_TOKEN" in checks["notifications"].detail
    # Once one goes through, the warning is gone.
    tell(phones, "two")
    assert last_trouble(phones.svc.db) is None
    checks = {c.name: c for c in Doctor(phones.svc, env={}).run()}
    assert checks["notifications"].status == "PASS"
    assert checks["notifications"].detail == "on: 1 phone(s) have asked to be told"


def test_an_address_the_push_service_calls_dead_is_dropped_at_once(phones: Phones) -> None:
    phones.allow()
    phones.away()
    phones.service.dead.add(PHONE)
    tell(phones)
    assert phones.push.count() == 0 and phones.svc.events.count("push.dropped") == 1
    assert phones.app.call("GET", "/v1/push")[1]["on"] is False
    phones.away()
    tell(phones, "two")
    assert phones.service.taken == [] and phones.pending(PUSH_JOB) == 0


def test_an_address_found_dead_afterwards_is_dropped_when_the_receipt_is_read(
    phones: Phones, clock: FakeClock
) -> None:
    phones.allow()
    phones.away()
    tell(phones)
    tell(phones, "two")
    first, second = "TICKET-0001", "TICKET-0002"
    # Too soon: the push service is not asked for a quarter of an hour.
    assert phones.push.check_receipts() == 0 and phones.service.asked_about == []
    clock.advance(16 * 60)
    phones.service.receipts[second] = {
        "status": "error", "message": "The recipient device is not registered with APNs",
        "details": {"error": "DeviceNotRegistered"},
    }  # fmt: skip
    del phones.service.receipts[first]  # not known yet
    assert phones.push.check_receipts() == 1
    assert phones.service.asked_about == [[first, second]]
    assert phones.push.count() == 0 and phones.svc.events.count("push.dropped") == 1
    # The one with no answer yet is asked about again, and for a day at most.
    assert phones.push.check_receipts() == 0 and phones.service.asked_about[-1] == [first]
    clock.advance(DAY)
    assert phones.push.check_receipts() == 0 and len(phones.service.asked_about) == 2
    assert phones.svc.db.query("SELECT * FROM push_tickets") == []


def test_a_receipt_that_names_another_fault_is_remembered_for_the_maker(
    phones: Phones, clock: FakeClock
) -> None:
    phones.allow()
    phones.away()
    tell(phones)
    clock.advance(16 * 60)
    phones.service.receipts["TICKET-0001"] = {
        "status": "error", "message": "The APNs credentials are invalid",
        "details": {"error": "InvalidCredentials"},
    }  # fmt: skip
    assert phones.push.check_receipts() == 1
    assert phones.push.count() == 1  # the phone is fine: the fault is the maker's key
    found = last_trouble(phones.svc.db)
    assert found is not None and found[0] == "InvalidCredentials"
    checks = {c.name: c for c in Doctor(phones.svc, env={}).run()}
    assert "eas credentials" in checks["notifications"].detail


def test_a_push_service_that_cannot_be_asked_leaves_the_tickets_for_next_time(
    phones: Phones, clock: FakeClock
) -> None:
    phones.allow()
    phones.away()
    tell(phones)
    clock.advance(16 * 60)
    working = phones.push.http

    def down(*args: Any, **kwargs: Any) -> Any:
        raise HttpUnreachable("exp.host")

    phones.push.http = down
    assert phones.push.check_receipts() == 0
    phones.push.http = working
    assert phones.push.check_receipts() == 1
    assert phones.svc.db.query("SELECT * FROM push_tickets") == []


# -- accounts -------------------------------------------------------------------------------------


def test_deleting_the_account_lets_go_of_its_phone(phones: Phones) -> None:
    phones.allow()
    asked = phones.app.turn("command", name="deletemydata")["reply"]
    phones.app.tap(asked, "Delete everything")
    phones.work()
    assert phones.push.count() == 0
    assert phones.svc.db.query("SELECT * FROM push_addresses") == []


def test_an_account_joined_to_another_keeps_its_phone(phones: Phones) -> None:
    phones.allow()
    bench = phones.rig.bench
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/link")
    code = bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0]
    assert phones.app.call("POST", "/v1/link", {"code": code})[0] == 200
    joined = phones.svc.identities.player_for("telegram", ALICE)
    assert [row["player_id"] for row in phones.svc.db.query(
        "SELECT player_id FROM push_addresses")] == [joined.id]  # fmt: skip
    # What is said at the app's table is still told to the phone that sits at it.
    phones.away()
    phones.rig.bench.engine.said_unasked(joined.id, phones.table, ANSWER, "after")
    phones.work()
    assert [sent["to"] for sent in phones.service.taken] == [PHONE]


def test_an_address_and_a_ticket_are_not_kept_past_their_use(
    phones: Phones, clock: FakeClock
) -> None:
    phones.allow()
    phones.away()
    tell(phones)
    assert phones.push.count() == 1
    assert len(phones.svc.db.query("SELECT * FROM push_tickets")) == 1
    clock.advance(2 * DAY)
    sweep(phones.svc.db, clock)
    assert phones.svc.db.query("SELECT * FROM push_tickets") == [] and phones.push.count() == 1
    # Each time the app opens it says the address still holds. One that has said nothing
    # for half a year belongs to a phone that is gone.
    clock.advance(100 * DAY)
    phones.push.register(phones.player, phones.install, PHONE)
    clock.advance(100 * DAY)
    sweep(phones.svc.db, clock)
    assert phones.push.count() == 1
    clock.advance(81 * DAY)
    sweep(phones.svc.db, clock)
    assert phones.push.count() == 0


def test_the_checker_says_how_notifications_stand(phones: Phones) -> None:
    svc = phones.svc
    svc.switches.set("app_notifications", False)
    off = {c.name: c for c in Doctor(svc, env={}).run()}["notifications"]
    assert off.status == "PASS" and "app_notifications is off" in off.detail
    svc.switches.set("app_notifications", True)
    on = {c.name: c for c in Doctor(svc, env={}).run()}["notifications"]
    assert (on.status, on.detail) == ("PASS", "on: 0 phone(s) have asked to be told")
