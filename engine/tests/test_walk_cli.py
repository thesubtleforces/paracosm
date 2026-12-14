"""`paracosm walks`: the maker gives the game the video vendor's key, and sees how scenes stand."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.media.reactor import KEY_ENV, Reactor
from paracosm.media.reactor_standin import KEY, Vendor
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
        monkeypatch.setattr(setup, "Console", lambda: self.person)
        monkeypatch.setenv("PARACOSM_KEYS_FILE", str(self.keys))
        monkeypatch.delenv(KEY_ENV, raising=False)

    def run(self, action: str = "status", *answers: str, again: bool = False) -> tuple[int, str]:
        self.person = Asked(*answers)
        code = self.cli.cmd_walks(argparse.Namespace(action=action, again=again), self.svc)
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
    capsys: pytest.CaptureFixture[str], site: str,
) -> tuple[Terminal, Services]:  # fmt: skip
    path = tmp_path / "fresh.toml"
    address = f'[api]\nsite = "{site}"\n' if site else ""
    path.write_text(f'[access]\nmode = "open"\n{address}')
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
    assert "a second of a scene at $0.0070: about $0.73 for a whole one of 90 seconds" in said
    assert "Scenes are open. It takes effect when the game restarts." in said
    assert desk.svc.switches.get("walks") is True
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
    assert "about $0.73 at the vendor" in " ".join(said.split())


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


def test_the_checker_says_where_scenes_stand(desk: Terminal) -> None:
    from paracosm.admin import doctor as doctoring

    def said(env: dict[str, str]) -> dict[str, str]:
        checks = doctoring.Doctor(desk.svc, None, env=env).run()
        return {c.name: f"{c.status} {c.detail}" for c in checks}

    assert said({})["scenes"].startswith("PASS none can be stepped into (walks is off)")
    desk.svc.switches.set("walks", True)
    assert said({})["scenes"].startswith(f"WARN walks is on, but {KEY_ENV} is not set")
    held = said({KEY_ENV: KEY})
    assert held["scenes"] == "PASS open: 4 at once at most, booked at $0.0070 a second"
    assert (
        "a scene to step into (`paracosm walks try`, on your phone)" in held["never run for real"]
    )
    desk.svc.ledger.record(budget="free_play", kind="walk", cost_usd=0.63)
    assert "a scene to step into" not in said({KEY_ENV: KEY}).get("never run for real", "")
    desk.svc.db.kv_set("walk.audit", '{"day": "2027-01-14", "drift": ["reactor/x"], "models": {}}')
    assert said({KEY_ENV: KEY})["scenes"].startswith(
        "WARN on 2027-01-14 the video vendor counted more scene time than the game did"
    )
    desk.svc.switches.set("walks", False)
    desk.svc.db.kv_set("walk.audit", '{"day": "2027-01-15", "drift": [], "models": {}}')
    assert said({KEY_ENV: KEY})["scenes"].startswith("PASS closed (the key is here")
