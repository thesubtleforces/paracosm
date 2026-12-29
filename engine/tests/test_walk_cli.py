"""`paracosm walks`: the maker gives the game the video vendor's key, and sees how scenes stand."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media.fal import KEY_ENV as FAL_KEY_ENV
from paracosm.media.reactor import KEY_ENV, Reactor
from paracosm.media.reactor_standin import DIRECTOR, KEY, Vendor
from paracosm.media.walk import READY, _hash
from test_appstore import Asked

SITE = "https://play.example"


class Terminal:
    """`paracosm walks` run at a terminal, with the vendor and the person stood in."""

    def __init__(
        self, svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:  # fmt: skip
        from paracosm.admin import cli, setup

        self.svc, self.cli, self.capsys, self.monkeypatch = svc, cli, capsys, monkeypatch
        self.vendor = Vendor(svc.clock)
        self.keys = tmp_path / "keys.env"
        self.keys.write_text("PARACOSM_BOT_TOKEN=kept-as-it-was\n")
        self.person = Asked()

        def reactor(key: str) -> Reactor:
            return Reactor(key, http=self.vendor.http, raw=self.vendor.raw, clock=svc.clock)

        monkeypatch.setattr(cli, "Reactor", reactor)
        monkeypatch.setattr(cli, "_video_vendor", lambda svc, key: reactor(key))
        monkeypatch.setattr(setup, "Console", lambda: self.person)
        monkeypatch.setenv("PARACOSM_KEYS_FILE", str(self.keys))
        monkeypatch.delenv(KEY_ENV, raising=False)

    def run(
        self, action: str = "status", *answers: str, again: bool = False,
        count: int | str | None = None,
    ) -> tuple[int, str]:  # fmt: skip
        self.person = Asked(*answers)
        asked = argparse.Namespace(action=action, again=again, count=count)
        code = self.cli.cmd_walks(asked, self.svc)
        said = self.capsys.readouterr()
        return code, said.out + said.err

    def saved(self) -> dict[str, str]:
        from paracosm.admin.setup import read_env

        return read_env(self.keys)

    def restart(self) -> None:
        for name, value in self.saved().items():
            self.monkeypatch.setenv(name, value)


def terminal(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], site: str, access: str = 'mode = "open"',
) -> tuple[Terminal, Services]:  # fmt: skip
    path = tmp_path / "fresh.toml"
    # The game's own pages, built today: they say they can show both kinds of scene.
    pages = tmp_path / "pages"
    pages.mkdir(exist_ok=True)
    (pages / "index.html").write_text("<html></html>")
    (pages / "can.json").write_text('{"walk": ["keys", "world", "directed"]}')
    address = f'site = "{site}"\n' if site else ""
    path.write_text(f'[access]\n{access}\n[api]\npages = "{pages}"\n{address}')
    monkeypatch.delenv(FAL_KEY_ENV, raising=False)
    svc = build_services(load_config(path, home=home), clock)
    return Terminal(svc, tmp_path, monkeypatch, capsys), svc


@pytest.fixture
def desk(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Iterator[Terminal]:  # fmt: skip
    made, svc = terminal(tmp_path, home, clock, monkeypatch, capsys, SITE)
    yield made
    svc.close()


def test_the_key_is_asked_for_checked_saved_and_scenes_are_opened(desk: Terminal) -> None:
    code, said = desk.run()
    assert code == 0 and "Scenes: no key (run `paracosm walks on`)." in said
    code, said = desk.run("on", KEY)
    assert code == 0, said
    assert desk.person.prompts == ["Reactor key (hidden): "]
    assert desk.saved() == {"PARACOSM_BOT_TOKEN": "kept-as-it-was", KEY_ENV: KEY}
    assert KEY not in said  # the key is never said back
    assert "may run 5 scenes at once; the game will hold 4 at most" in said
    assert ("a second of a scene at $0.0278: about $2.92 for a whole one of 60 seconds, the "
            "building of its world included") in " ".join(said.split())  # fmt: skip
    assert "Scenes are open. It takes effect when the game restarts." in said
    assert desk.svc.switches.get("walks") is True
    # Open is not the same as offered, and it says what is missing: here a still to open
    # on, and a plan that includes scenes.
    assert "Nobody is offered one yet." in said
    assert "the game has no key for it: `paracosm media on` asks for one" in said
    assert "A plan must include them, or one must be on sale" in said
    assert "paracosm walks pilot" not in said  # the doors are open: there is no pilot's plan
    desk.restart()
    code, said = desk.run()
    assert "Scenes: open." in said and "Held at the vendor now: 0 of 4 places" in said
    # With the key in place it is not asked for again, unless asked to.
    code, said = desk.run("on")
    assert code == 0 and desk.person.prompts == []
    code, said = desk.run("off")
    assert code == 0 and desk.svc.switches.get("walks") is False
    assert desk.run()[1].startswith("Scenes: closed.")


def test_a_key_the_vendor_will_not_take_is_not_saved_and_opens_nothing(desk: Terminal) -> None:
    code, said = desk.run("on", "rk_somebody_elses")
    assert code == 1 and "would not take that key" in said
    assert KEY_ENV not in desk.saved() and desk.svc.switches.get("walks") is False
    desk.vendor.down = True
    code, said = desk.run("on", KEY)
    assert code == 1 and "could not be reached just now" in said
    assert KEY_ENV not in desk.saved()
    code, said = desk.run("on", "")
    assert code == 2 and "No key was given." in said


def test_without_an_address_for_the_page_the_key_is_kept_and_scenes_stay_shut(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    desk, svc = terminal(tmp_path, home, clock, monkeypatch, capsys, "")
    try:
        code, said = desk.run("on", KEY)
        assert code == 0 and desk.saved()[KEY_ENV] == KEY
        assert "Scenes are not open yet." in said and "paracosm site <address>" in said
        assert svc.switches.get("walks") is False
        desk.restart()
        assert "the site has no address yet" in desk.run()[1]
        code, said = desk.run("try")
        assert code == 1 and "Run `paracosm walks on` first." in said
    finally:
        svc.close()


def test_an_account_with_no_credit_is_said_where_the_maker_looks_and_opening_clears_it(
    desk: Terminal,
) -> None:
    from paracosm.media import funds

    desk.run("on", KEY)
    desk.restart()
    code, said = desk.run()
    assert code == 0 and "no credit" not in said
    funds.ran_dry(desk.svc, "scene")
    code, said = desk.run()
    whole = " ".join(said.split())
    assert "Scenes: closed." in whole
    assert ("The video vendor's account has no credit left: nothing can be started there. Add "
            "credit at the vendor, then `paracosm walks on`.") in whole  # fmt: skip
    # A refusal to start anything is not known to be for want of credit: the vendor answers
    # the same for a key that has reached its own limit, and for billing never set up.
    funds.back(desk.svc)
    funds.ran_dry(desk.svc, "start")
    assert funds.tell(desk.svc) is not None  # told once already: how it stands is still said
    refused = " ".join(desk.run()[1].split())
    assert (
        "The video vendor will start nothing for the game: it answers that payment is "
        "required. It gives that answer for three things and does not say which."
    ) in refused
    assert "give it to the game with `paracosm walks on --again`" in refused
    assert "billing is not set up there yet: finish it. Then `paracosm walks on`." in refused
    assert "has no credit left: nothing can be started" not in refused
    # Opening scenes again is the maker saying it is put right: it is forgotten.
    code, said = desk.run("on", KEY)
    assert (
        code == 0
        and "The vendor's account had run out of credit. That is taken as put right" in said
    )
    assert not funds.dry(desk.svc)
    desk.restart()
    code, said = desk.run("on", KEY)
    assert "had run out of credit" not in said and "no credit" not in desk.run()[1]


def test_the_maker_is_given_one_link_to_tap(desk: Terminal) -> None:
    assert desk.run("try")[0] == 1  # not before scenes are open
    desk.run("on", KEY)
    desk.restart()
    code, said = desk.run("try")
    assert code == 0 and "Open this on your phone within ten minutes. It works once:" in said
    link = next(line.strip() for line in said.splitlines() if line.strip().startswith(SITE))
    secret = link.split("/walk#", 1)[1]
    row: Any = desk.svc.db.query_one("SELECT * FROM walks")
    assert row["status"] == READY and row["means"] == "maker" and row["pass_hash"] == _hash(secret)
    assert secret not in str(dict(row))
    assert row["pass_expires"] == pytest.approx(desk.svc.clock.now() + 600)
    whole = " ".join(said.split())
    assert "about $2.92 at the vendor" in whole
    # A world is built on the vendor's clock, and plays in a phone's own browser.
    assert "Open it in your phone's own browser" in whole and "half a minute to build" in whole
    assert "the page stops there, before anything is started" in whole
    assert "`paracosm walks try photo` opens the same place like a photograph" in whole


def test_the_maker_may_try_the_directed_scene_while_stories_keep_theirs(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    desk.vendor.prices[DIRECTOR] = "0.0400"
    code, said = desk.run("try", count="act")
    assert code == 0, said
    whole = " ".join(said.split())
    # Its own half is run first, on its own model, and booked at that model's own price,
    # which was read from the vendor's list as the command began.
    assert "  yes  the scene was told to build its world" in said
    started = next(body for body in desk.vendor.sent if "extra_configs" in body)
    told = json.loads(started["extra_configs"]["starting_input"])["commands"][0]["data"]
    assert told["layout"] == "Stable" and "perspective" not in told
    assert "From 0 to 180 seconds, the woman in the grey coat stays in place" in told["prompt"]
    run: Any = desk.svc.db.query_one("SELECT * FROM vendor_runs")
    assert run["model"] == DIRECTOR and run["what"] == "rehearsal"
    assert run["cost_usd"] == pytest.approx(run["seconds"] * 0.04)
    assert desk.svc.db.kv_get(f"walk.price:{DIRECTOR}").startswith("0.04|")
    # The link opens a scene made for that model, and the words say what to look for.
    row: Any = desk.svc.db.query_one("SELECT * FROM walks")
    assert (row["model"], row["means"], row["cap_seconds"]) == (DIRECTOR, "maker", 65)
    assert "a woman at a bell rope, and two acts to choose between" in whole
    assert (
        "The moment waits 45 seconds for your tap, and the act is left 20 seconds to play" in whole
    )
    assert "about $3.20 at the vendor, and $4.40 at most" in whole
    assert "Nobody has seen one of these play yet, so say what you saw" in whole
    assert "like a photograph" not in whole and "It plays for" not in whole
    # What the maker can read afterwards, and the two things one command each can change:
    # what holds the moment, and whether a later try opens the place this one builds.
    assert (
        "`paracosm walks` says which act was tapped and when, when the scene showed it, and "
        "whether it had sound."
    ) in whole
    held_by_words = (
        "If she does not wait for your tap, one command has the model's own pause hold the "
        "moment instead: paracosm set scenes.hold pause"
    )
    kept_place = (
        "The vendor keeps the place a try builds. Your next try opens it again, and is spared "
        "the half minute of building: about $1.80 less. `paracosm walks` says when a try did."
    )
    kept_clip = (
        "Your browser records the act as it plays, and the game sends you the clip in your "
        "chat with the bot. To have nothing recorded: paracosm set scenes.keep_clips false"
    )
    assert held_by_words in whole and kept_place in whole and kept_clip in whole
    assert "held by the model's own pause" not in whole
    desk.svc.config = replace(
        desk.svc.config, scenes_hold="pause", scenes_keep_places=False, scenes_keep_clips=False
    )
    code, other = desk.run("try", count="act")
    other = " ".join(other.split())
    assert code == 0 and held_by_words not in other and "The vendor keeps the place" not in other
    assert "records the act" not in other
    assert (
        "The moment is held by the model's own pause: the picture stands still a few seconds "
        "after it opens, and goes on at your tap. To have it held by its words alone, as it "
        "first was: paracosm set scenes.hold words"
    ) in other
    desk.svc.config = replace(
        desk.svc.config, scenes_hold="words", scenes_keep_places=True, scenes_keep_clips=True
    )
    # The scene stories are given is as it was, and so is trying it.
    code, plain = desk.run("try")
    assert code == 0 and "about $2.92 at the vendor" in " ".join(plain.split())
    newest: Any = desk.svc.db.query_one("SELECT * FROM walks ORDER BY created_at DESC, rowid DESC")
    assert newest["model"] == "reactor/happy-oyster-adventure"


def test_opening_scenes_keeps_the_vendors_price_for_the_model_scenes_run_on(desk: Terminal) -> None:
    from paracosm.media.config import load_media
    from paracosm.media.walk import standing

    desk.vendor.prices["reactor/happy-oyster-adventure"] = "0.0300"
    code, said = desk.run("on", KEY)
    assert code == 0 and "a second of a scene at $0.0300" in " ".join(said.split())
    media = load_media()
    assert standing(desk.svc.db, desk.svc.clock, media.walk)["price"] == 0.03
    # It is that model's price and no other's: the directed scene keeps its own figure.
    assert standing(desk.svc.db, desk.svc.clock, media.act)["price"] == 0.035


def test_the_command_takes_a_number_for_the_pilot_and_two_words_for_a_try() -> None:
    from paracosm.admin.cli import _walks_extra

    assert _walks_extra("act") == "act" and _walks_extra("photo") == "photo"
    assert _walks_extra("2") == 2
    with pytest.raises(ValueError):
        _walks_extra("acts")


def test_a_directed_scene_is_not_tried_on_pages_that_cannot_show_one(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    desk, svc = terminal(tmp_path, home, clock, monkeypatch, capsys, SITE)
    (tmp_path / "pages" / "can.json").write_text('{"walk": ["keys", "world"]}')
    desk.run("on", KEY)
    desk.restart()
    code, said = desk.run("try", count="act")
    assert code == 1 and "No scene to try yet" in said and "Nothing was started" in said
    assert not desk.vendor.sessions and svc.db.query("SELECT 1 FROM walks") == []
    assert desk.run("try")[0] == 0  # the scene those pages can show is tried as ever
    svc.close()


def test_trying_a_scene_runs_the_games_own_half_first_and_books_it(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    code, said = desk.run("try")
    assert code == 0, said
    assert "First the game's own half of a scene, with nobody watching" in said
    for step in ("the still was handed to the vendor", "a token was made",
                 "a scene was started with the token", "the token read its own scene",
                 "the scene was told to build its world, and the vendor did not refuse its "
                 "picture or its words"):  # fmt: skip
        assert f"  yes  {step}" in said
    # A world is not run to its end with nobody watching, and the vendor records none.
    assert "three steps" not in said and "recording" not in said
    started = next(body for body in desk.vendor.sent if "extra_configs" in body)
    told = json.loads(started["extra_configs"]["starting_input"])["commands"]
    assert [one["command"] for one in told] == ["create_world"]
    assert told[0]["data"]["perspective"] == "third_person"
    assert told[0]["data"]["prompt"].startswith("Hand-painted storybook gouache illustration")
    assert told[0]["data"]["first_frame_image"]["upload_id"] in desk.vendor.files
    run: Any = desk.svc.db.query_one("SELECT * FROM vendor_runs")
    assert run["what"] == "rehearsal" and run["closed"] == 1 and run["seconds"] > 0
    assert f"It ran {run['seconds']:.0f} seconds at the vendor: ${run['cost_usd']:.2f}" in said
    booked: Any = desk.svc.db.query_one("SELECT * FROM usage_ledger WHERE kind = 'walk'")
    assert booked["budget"] == "media_tests" and booked["cost_usd"] == run["cost_usd"]
    assert "If it does not play, `paracosm walks` says how far it got." in said
    assert not desk.vendor.open_sessions()


def test_a_scene_this_machine_cannot_start_gets_no_link_and_the_vendors_answer(
    desk: Terminal,
) -> None:
    desk.run("on", KEY)
    desk.restart()
    desk.vendor.funds = False
    code, said = desk.run("try")
    assert code == 1
    assert "  yes  a token was made" in said
    assert "  NO   could not start a scene with that token: 402" in said
    assert (
        "The vendor answers that payment is required. It gives that answer for three things "
        "and does not say which."
    ) in " ".join(said.split())
    assert "paracosm walks on --again" in said and "Then run this again." in said
    assert "No link was made: a scene cannot be started from this machine yet." in said
    assert desk.svc.db.query("SELECT 1 FROM walks") == []  # nothing to open, so nothing made
    assert "/walk#" not in said
    desk.vendor.funds = True
    # The step that could never be tried where the game was built says so of itself.
    desk.vendor.token_starts = False
    code, said = desk.run("try")
    assert code == 1 and "could not start a scene with that token: 403" in said
    assert "the part that could not be tried where the game was built" in " ".join(said.split())
    desk.vendor.token_starts = True
    desk.vendor.busy = 1
    code, said = desk.run("try")
    assert code == 1 and "Run this again in a minute." in said
    assert desk.run("try")[0] == 0
    # A model that will not take the picture or the words it is started with says so by
    # ending the scene, and no link is made for one that would only do the same.
    desk.vendor.gives_up = "START_REFUSED"
    code, said = desk.run("try")
    assert code == 1 and "could not have the model take its picture and its words" in said
    assert "/walk#" not in said
    # What is only odd is marked, and the link is made all the same.
    desk.vendor.gives_up = "STOPPED"
    code, said = desk.run("try")
    assert code == 0 and "  ?    the vendor ended the scene by itself within a few seconds" in said
    assert "A line marked ? stops nothing" in said and "/walk#" in said


def test_the_link_is_sent_to_the_maker_in_their_own_chat_as_a_button(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    desk, svc = terminal(tmp_path, home, clock, monkeypatch, capsys, SITE,
                         'mode = "open"\nowner_telegram_id = 999')  # fmt: skip
    sent: list[tuple[str, dict[str, Any]]] = []

    class Telegram:
        def __init__(self, token: str, base: str = "") -> None:
            assert token == "kept-as-it-was"  # the bot's own token, from the keys file

        def call(self, method: str, params: Any = None, *, timeout: float = 15.0) -> Any:
            sent.append((method, dict(params or {})))
            if desk.vendor.down:
                raise OSError("Telegram is away")
            return {"message_id": 1}

    monkeypatch.setattr(desk.cli, "BotAPI", Telegram)
    try:
        desk.run("on", KEY)
        desk.restart()
        code, said = desk.run("try")
        assert code == 0 and "The link is in your chat with the bot, as a button" in said
        link = next(line.strip() for line in said.splitlines() if line.strip().startswith(SITE))
        ((method, params),) = sent
        assert method == "sendMessage" and params["chat_id"] == 999
        (button,) = params["reply_markup"]["inline_keyboard"][0]
        assert button["url"] == link and "Step inside" in button["text"]
        assert link not in params["text"]  # the address is the button's, not the words'
        # A chat that cannot be reached loses nothing: the link is still printed.
        monkeypatch.setattr(Telegram, "call", lambda *a, **k: (_ for _ in ()).throw(OSError()))
        code, said = desk.run("try")
        assert code == 0 and "Open this on your phone within ten minutes." in said
    finally:
        svc.close()


def test_what_became_of_the_last_scenes_is_listed(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    assert "The last scenes" not in desk.run()[1]  # none has been started
    desk.run("try")
    now = desk.svc.clock.now()
    with desk.svc.db.tx() as conn:  # the maker's test scene, started once and never joined
        conn.execute(
            "UPDATE walks SET tries = 1, session_made = ?, seconds = 40, cost_usd = 0.28, "
            "page_step = 'join', page_why = 'TRANSPORT_ERROR', vendor_state = 'PENDING'",
            (now,),
        )
    said = " ".join(desk.run()[1].split())
    assert "The last scenes, newest first:" in said
    assert ("your test scene: did not play. Its page could not join the scene at the vendor "
            "(TRANSPORT_ERROR). 1 start, 40 seconds at the vendor, $0.28, booked to the "
            "game.") in said  # fmt: skip


def test_the_stand_ins_own_key_never_reaches_the_vendor_itself(
    desk: Terminal, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app's browser test runs the maker's commands with the stand-in's key, from a
    network where a request to the vendor would be let through with a real key put in
    its place. Trying a scene there must spend nothing and reach nobody."""
    from paracosm.admin import cli

    def real(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the real vendor's client was made for the stand-in's key")

    monkeypatch.undo()  # the command as it really is, with nothing stood in for it
    monkeypatch.setattr(cli, "Reactor", real)
    vendor = cli._video_vendor(desk.svc, KEY)
    assert vendor.me()["account"] and vendor.http.__self__.__class__.__name__ == "Vendor"
    with pytest.raises(AssertionError):
        cli._video_vendor(desk.svc, "rk_a_key_of_the_makers_own")


def test_the_days_count_is_shown_beside_the_vendors(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    audit = ('{"day": "2027-01-14", "drift": ["reactor/lingbot-world-2"], "models": '
             '{"reactor/lingbot-world-2": {"vendor_sessions": 3, "vendor_seconds": 400, '
             '"sessions": 2, "seconds": 190}}}')  # fmt: skip
    desk.svc.db.kv_set("walk.audit", audit)
    said = desk.run()[1]
    assert "The vendor's count beside the game's, for 2027-01-14:" in said
    assert ("reactor/lingbot-world-2: the vendor counted 3 started and 400 seconds; the game "
            "2 started and 190 seconds  <-- the vendor counted more") in said  # fmt: skip


def test_scenes_the_daily_check_closed_are_opened_again_and_stay_open(desk: Terminal) -> None:
    desk.run("on", KEY)
    desk.restart()
    # The game notes whose key it holds, and from when: no earlier day is ever judged.
    when, _, account = (desk.svc.db.kv_get("walk.since") or "").partition("|")
    assert float(when) == desk.svc.clock.now() and account
    # The daily check finds the vendor ahead, and closes scenes.
    audit = ('{"day": "2027-01-14", "drift": ["reactor/lingbot-world-2"], "seen": false, '
             '"models": {"reactor/lingbot-world-2": {"vendor_sessions": 4, "vendor_seconds": '
             '212, "sessions": 0, "seconds": 0}}}')  # fmt: skip
    desk.svc.db.kv_set("walk.audit", audit)
    desk.svc.switches.set("walks", False, by="audit")
    # Trying one says why there is none, and what opens them. It used to say "run
    # `paracosm walks on` first" to someone who had.
    code, said = desk.run("try")
    assert code == 1 and "The daily check closed scenes: for 2027-01-14" in " ".join(said.split())
    assert "Run `paracosm walks on` first." not in said
    assert "<-- the vendor counted more" in desk.run()[1]
    assert "(you have looked)" not in desk.run()[1]
    # `paracosm walks on` is the answer: the key is not asked for again.
    code, said = desk.run("on")
    assert code == 0 and desk.person.prompts == []
    assert "is marked as seen" in said and "Scenes are open." in said
    assert desk.svc.switches.get("walks") is True
    assert "<-- the vendor counted more (you have looked)" in desk.run()[1]
    assert desk.run("try")[0] == 0
    # Opening them a second time has nothing left to answer.
    assert "is marked as seen" not in desk.run("on")[1]
    # Closed by the maker's own hand, there is no check to blame.
    desk.run("off")
    code, said = desk.run("try")
    assert code == 1 and "Run `paracosm walks on` first." in said


def test_a_run_that_nothing_held_is_said_to_the_maker_and_only_when_there_was_one(
    desk: Terminal,
) -> None:
    desk.run("on", KEY)
    desk.restart()
    assert "nothing in the game holding them" not in desk.run()[1]
    desk.svc.ledger.record(
        budget="media_tests", kind="walk", cost_usd=0.21, units=30.0, ok=False,
        note="a run nothing held", idem="orphan:3f2b9c1e-6a1d-4c7e-9b2a-0d5e8f1a2b3c",
    )  # fmt: skip
    said = " ".join(desk.run()[1].split())
    assert ("Of those, 1 ran at the vendor with nothing in the game holding them. Each was "
            "ended and booked to the game.") in said  # fmt: skip


def test_in_a_pilot_it_says_how_to_offer_scenes_and_then_who_is_offered_one(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """On the maker's own machine `paracosm walks on` worked and said only that nobody was
    offered a scene: scenes belong to a plan a pilot does not sell, and payments were off."""
    from paracosm.admin import doctor as doctoring
    from paracosm.admin import settings

    made, svc = terminal(tmp_path, home, clock, monkeypatch, capsys, SITE, 'mode = "allowlist"')
    try:
        code, said = made.run("on", KEY)
        assert code == 0 and "Scenes are open." in said
        assert "Nobody is offered one yet." in said
        assert "While the doors are closed, give everyone you have let in so many a month:" in said
        assert "  paracosm walks pilot 2" in said and "sell.walk" not in said
        code, said = made.run("pilot")
        assert code == 0 and "The pilot's plan includes no scenes yet." in said
        assert "paracosm walks pilot <how many a month>" in said and "about $2.92" in said

        # The number is a setting: the short command changes it with `paracosm set`.
        path = tmp_path / "fresh.toml"
        monkeypatch.setenv("PARACOSM_CONFIG", str(path))
        code, said = made.run("pilot", count=2)
        assert code == 0 and "pilot_walks = 2" in said and "when the game restarts" in said
        assert settings.read(path, "access.pilot_walks") == 2
        assert "access.pilot_walks" in settings.known()
        code, said = made.run("pilot", count=99)
        assert code == 1 and "must be a whole number from 0 to 30" in said
        assert settings.read(path, "access.pilot_walks") == 2  # and nothing was changed
    finally:
        svc.close()

    # The game restarts with the setting, and with a key for the stills a scene opens on.
    monkeypatch.setenv(FAL_KEY_ENV, "fal-key")
    monkeypatch.setenv(KEY_ENV, KEY)
    svc = build_services(load_config(tmp_path / "fresh.toml", home=home), clock)
    try:
        made = Terminal(svc, tmp_path, monkeypatch, capsys)
        monkeypatch.setenv(KEY_ENV, KEY)
        code, said = made.run()
        assert "Scenes: open." in said
        assert "Offered when a story of their own ends, to:" in said
        assert "everyone you have let in while the doors are closed: 2 a month each" in said
        # And how to offer the other scene in its place, in one line.
        whole = " ".join(said.split())
        assert (
            "try one first with `paracosm walks try act`): paracosm set scenes.at decision" in whole
        )
        settings.apply(tmp_path / "fresh.toml", "scenes.at", "decision")
        assert settings.read(tmp_path / "fresh.toml", "scenes.at") == "decision"
        later = build_services(load_config(tmp_path / "fresh.toml", home=home), clock)
        try:
            desk = Terminal(later, tmp_path, monkeypatch, capsys)
            monkeypatch.setenv(KEY_ENV, KEY)
            code, said = desk.run()
            whole = " ".join(said.split())
            assert "Offered at the last decision of a story of their own, to:" in whole
            assert "The act they tap in it is their answer." in whole
            assert "as before: paracosm set scenes.at ending" in whole
            # Its pages must be able to show a directed scene, and these can.
            assert "cannot show the kind of scene" not in whole
            # What is said of money is the directed scene's own: its price, and what one
            # usually comes to.
            assert "(at $0.0350 a second" in whole
            code, said = desk.run("pilot")
            assert "A scene costs you about $2.80 at the vendor" in " ".join(said.split())
            # And trying one, with no word after it, tries the scene stories are given.
            code, said = desk.run("try")
            assert code == 0 and "two acts to choose between" in " ".join(said.split())
            tried: Any = later.db.query_one("SELECT model FROM walks ORDER BY rowid DESC")
            assert tried["model"] == DIRECTOR
        finally:
            later.close()
            settings.apply(tmp_path / "fresh.toml", "scenes.at", "ending")
        code, said = made.run("pilot")
        assert "may step into 2 scenes a month while the doors are closed" in said
        checks = doctoring.Doctor(svc, None, env={KEY_ENV: KEY, FAL_KEY_ENV: "k"}).run()
        offered = next(c for c in checks if c.name == "scenes offered")
        assert offered.status == doctoring.PASS and "2 a month each" in offered.detail
        # Without the picture key the checker says what stands in the way.
        checks = doctoring.Doctor(svc, None, env={KEY_ENV: KEY}).run()
        offered = next(c for c in checks if c.name == "scenes offered")
        assert offered.status == doctoring.WARN and "paracosm media on" in offered.detail
    finally:
        svc.close()


def test_the_checker_says_where_scenes_stand(desk: Terminal) -> None:
    from paracosm.admin import doctor as doctoring

    def said(env: dict[str, str]) -> dict[str, str]:
        checks = doctoring.Doctor(desk.svc, None, env=env).run()
        return {c.name: f"{c.status} {c.detail}" for c in checks}

    assert said({})["scenes"].startswith("PASS none can be stepped into (walks is off)")
    desk.svc.switches.set("walks", True)
    assert said({})["scenes"].startswith(f"WARN walks is on, but {KEY_ENV} is not set")
    held = said({KEY_ENV: KEY})
    assert held["scenes"] == "PASS open: 4 at once at most, booked at $0.0278 a second"
    assert (
        "a scene to step into (`paracosm walks try`, on your phone)" in held["never run for real"]
    )
    desk.svc.ledger.record(budget="free_play", kind="walk", cost_usd=0.63)
    assert "a scene to step into" not in said({KEY_ENV: KEY}).get("never run for real", "")
    desk.svc.db.kv_set("walk.audit", '{"day": "2027-01-14", "drift": ["reactor/x"], "models": {}}')
    assert said({KEY_ENV: KEY})["scenes"].startswith(
        "WARN on 2027-01-14 the video vendor counted more scene time than the game did"
    )
    # Once the maker has looked and opened scenes again, it is no longer a warning.
    desk.svc.db.kv_set(
        "walk.audit", '{"day": "2027-01-14", "drift": ["reactor/x"], "models": {}, "seen": true}'
    )
    assert said({KEY_ENV: KEY})["scenes"].startswith("PASS open")
    desk.svc.switches.set("walks", False)
    desk.svc.db.kv_set("walk.audit", '{"day": "2027-01-15", "drift": [], "models": {}}')
    assert said({KEY_ENV: KEY})["scenes"].startswith("PASS closed (the key is here")


def test_with_pages_that_cannot_show_the_scene_nothing_is_tried_and_it_says_why(
    desk: Terminal, tmp_path: Path
) -> None:
    desk.run("on", KEY)
    desk.restart()
    # The pages on this machine are from before scenes moved to the world model.
    (tmp_path / "pages" / "can.json").unlink()
    code, said = desk.run("try")
    whole = " ".join(said.split())
    assert code == 1 and "No scene to try yet" in whole
    assert "cannot show the kind of scene the game now runs" in whole
    assert "`paracosm update` brings the game and its pages to the newest version" in whole
    assert "Nothing was started, and nothing was spent." in whole
    assert "/walk#" not in said and desk.vendor.sessions == {}
    assert desk.svc.db.query("SELECT 1 FROM walks") == []
    code, said = desk.run()
    assert code == 0 and "Scenes: waiting for their page (see below)." in said
    assert "cannot show the kind of scene the game now runs" in " ".join(said.split())
    # Once the pages say they can, the same command goes on as ever.
    (tmp_path / "pages" / "can.json").write_text('{"walk": ["keys", "world"]}')
    assert desk.run("try")[0] == 0
