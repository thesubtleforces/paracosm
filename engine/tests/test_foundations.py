"""Catalogue, events, grants, switches, flags, the gate and the command line."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from paracosm.admin.cli import main
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.config import (
    ADDED_LINES,
    DEFAULT_BUDGETS,
    ONE_TIME_LINES,
    SEED_LINES,
    ConfigError,
    load_config,
)
from paracosm.events import UnknownEvent
from paracosm.strings import Catalogue, MissingString

# -- config ----------------------------------------------------------------------------


def test_defaults_ship_closed_and_off(tmp_path: Path) -> None:
    config = load_config(None, home=tmp_path)
    assert config.access_mode == "allowlist"
    assert not (config.maintenance or config.offers_enabled or config.payments_enabled)
    assert config.turn_budget_seconds == 20.0
    assert sum(DEFAULT_BUDGETS[name] for name in SEED_LINES) == 100.0
    # What the owner adds for one piece of work is a line of its own, on top of the seed
    # and never inside it: the seed is still the hundred dollars it was.
    assert ADDED_LINES == ("ad_hoc",) and DEFAULT_BUDGETS["ad_hoc"] == 10.0
    assert not set(ADDED_LINES) & set(SEED_LINES) and ONE_TIME_LINES == SEED_LINES + ADDED_LINES


def test_config_file_is_read_and_checked(tmp_path: Path) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text(
        'env = "staging"\n[access]\nmode = "open"\nowner_telegram_id = 42\n'
        "[budgets]\npilot = 30\n[turn]\nbudget_seconds = 18\n"
    )
    config = load_config(path, home=tmp_path)
    assert (config.env, config.access_mode, config.owner_telegram_id) == ("staging", "open", 42)
    assert config.budgets["pilot"] == 30.0 and config.budgets["bakeoff"] == 8.0
    assert config.turn_budget_seconds == 18.0
    path.write_text('[access]\nmode = "wide-open"\n')
    with pytest.raises(ConfigError):
        load_config(path, home=tmp_path)


def test_the_example_config_loads(tmp_path: Path) -> None:
    from paracosm.paths import CONFIG_DIR

    config = load_config(CONFIG_DIR / "paracosm.example.toml", home=tmp_path)
    assert config.access_mode == "allowlist" and config.budgets == DEFAULT_BUDGETS


# -- catalogue -------------------------------------------------------------------------


def test_every_catalogue_line_can_be_filled_in() -> None:
    catalogue = Catalogue()
    assert catalogue.keys(), "the catalogue is empty"
    for key in catalogue.keys():  # noqa: SIM118
        values = {name: "X" for name in catalogue.fields(key)}
        for index in range(catalogue.count(key)):
            assert catalogue.variant(key, index, **values).strip(), key


def test_missing_text_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "en.toml"
    path.write_text('[greeting]\nhello = "Hello, {name}."\nbye = ["So long.", "Farewell."]\n')
    catalogue = Catalogue(path)
    assert catalogue.t("greeting.hello", name="Ada") == "Hello, Ada."
    assert catalogue.variant("greeting.bye", 3) == "Farewell."
    with pytest.raises(MissingString):
        catalogue.t("greeting.hello")
    with pytest.raises(MissingString):
        catalogue.t("greeting.nope")


# -- events, grants, switches, flags ---------------------------------------------------------


def test_only_listed_events_can_be_logged(services: Services) -> None:
    assert services.events.log("story.started", player_id="pl_a", world="lighthouse")
    assert services.events.log("turn.delivered", idem="tn_1")
    assert not services.events.log("turn.delivered", idem="tn_1")
    assert services.events.count("turn.delivered") == 1
    assert services.events.recent("story.started")[0]["props"] == {"world": "lighthouse"}
    with pytest.raises(UnknownEvent):
        services.events.log("story.strated")


def test_grants_overlap_expire_and_revoke(services: Services, clock: FakeClock) -> None:
    grants = services.grants
    now = clock.now()
    plan = grants.give("pl_a", "plan:resident", "stars", expires_at=now + 30 * 86_400)
    founder = grants.give("pl_a", "founder", "founder", meta={"number": 7})
    again = grants.give("pl_a", "plan:resident", "stars", grant_id=plan.id)
    assert again.id == plan.id and len(grants.all("pl_a")) == 2
    assert grants.has("pl_a", "plan:resident") and grants.has("pl_a", "founder")
    assert not grants.has("pl_b", "founder")
    clock.advance(31 * 86_400)
    assert not grants.has("pl_a", "plan:resident") and grants.has("pl_a", "founder")
    grants.revoke(founder.id)
    assert grants.active("pl_a") == []
    with pytest.raises(ValueError):
        grants.give("pl_a", "plan:resident", "paypal")


def test_switches_ship_off_and_changes_are_logged(services: Services) -> None:
    switches = services.switches
    assert not any(switches.all().values())
    switches.set("maintenance", True, reason="deploy")
    assert switches.get("maintenance")
    assert services.events.recent("ops.switch")[0]["props"]["switch"] == "maintenance"
    with pytest.raises(KeyError):
        switches.get("free_money")


def test_flags_fall_back_to_defaults(services: Services) -> None:
    flags = services.flags
    assert flags.get("pl_a", "early_access") is None and not flags.is_on("pl_a", "early_access")
    flags.set("pl_a", "early_access", "on")
    assert flags.is_on("pl_a", "early_access") and not flags.is_on("pl_b", "early_access")
    flags.clear("pl_a", "early_access")
    assert not flags.is_on("pl_a", "early_access")


# -- the gate --------------------------------------------------------------------------


def _admit(services: Services, user: int, chat: int) -> tuple[bool, str]:
    player = services.identities.player_for("telegram", user)
    verdict = services.gate.admit(
        platform="telegram", player=player, user_external_id=user, chat_external_id=chat
    )
    return verdict.allowed, verdict.reason


def test_while_the_doors_are_closed_only_the_list_and_the_owner_play(services: Services) -> None:
    services.config = dataclasses.replace(services.config, owner_telegram_id=1)
    services.gate.config = services.config
    assert _admit(services, 500, 500) == (False, "access.closed")
    services.identities.allow("telegram", 500, "pilot player")
    services.identities.allow("telegram", -900, "pilot group")
    assert _admit(services, 500, 500) == (True, "")
    assert _admit(services, 600, -900) == (True, "")  # anyone seated at an allowed group
    assert _admit(services, 600, 600) == (False, "access.closed")
    assert _admit(services, 1, 1) == (True, "")  # the owner

    services.switches.set("maintenance", True)
    assert _admit(services, 500, 500) == (False, "system.maintenance")
    assert _admit(services, 1, 1) == (True, "")
    services.switches.set("maintenance", False)

    stranger = services.identities.player_for("telegram", 500)
    services.identities.set_status(stranger.id, "restricted")
    assert _admit(services, 500, 500) == (False, "access.restricted")
    services.identities.set_status(stranger.id, "blocked")
    assert _admit(services, 500, 500) == (False, "access.blocked")


# -- command line ----------------------------------------------------------------------


def test_budget_command_shows_the_seed(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "budget"]) == 0
    out = capsys.readouterr().out
    assert "Pre-launch seed" in out and "bakeoff" in out and "$100.00" in out
    assert (
        main(["--home", str(home), "budget", "add", "payment_tests", "4.99", "--note", "Stars"])
        == 0
    )
    out = capsys.readouterr().out
    assert "$4.99" in out and "$95.01" in out
    export = home / "spend.csv"
    assert main(["--home", str(home), "budget", "export", str(export)]) == 0
    lines = export.read_text().splitlines()
    assert lines[0].startswith("utc,line,kind") and "payment_tests,manual" in lines[1]
    assert lines[1].endswith(",4.990000,0,Stars")
    # Money the owner added on top of the seed is shown under its own heading, after the
    # seed's total, which it leaves as it was. It is in the statement that is written out.
    assert main(["--home", str(home), "budget", "add", "ad_hoc", "1.25", "--note", "a check"]) == 0
    out = capsys.readouterr().out
    seed, added = out.split("Added by the owner, on top of the seed")
    assert "seed               $100.00     $4.99" in seed and "ad_hoc" not in seed
    assert "ad_hoc              $10.00     $1.25     $0.00      $8.75" in added
    assert "ad_hoc" not in added.split("Standing lines")[1]
    assert main(["--home", str(home), "budget", "export", str(export)]) == 0
    assert (
        export.read_text().splitlines()[2].endswith(",ad_hoc,manual,,,0,0,0,0,1.250000,0,a check")
    )


def test_allow_and_switch_commands(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "allow"]) == 0
    assert "empty" in capsys.readouterr().out
    assert main(["--home", str(home), "allow", "add", "12345", "--note", "pilot"]) == 0
    assert "12345" in capsys.readouterr().out
    assert main(["--home", str(home), "allow", "remove", "12345"]) == 0
    assert "empty" in capsys.readouterr().out
    assert main(["--home", str(home), "switch", "maintenance", "on", "--reason", "test"]) == 0
    assert "maintenance        on" in capsys.readouterr().out
    assert main(["--home", str(home), "version"]) == 0
    assert "paracosm 0.1.0" in capsys.readouterr().out
