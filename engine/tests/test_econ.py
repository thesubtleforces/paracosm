"""The economics: the pricing tables rebuilt from the price list, from stated assumptions
and from the cost log, and the maker's own commands about money."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from paracosm.admin import doctor as doctoring
from paracosm.admin.cli import main
from paracosm.admin.econ import (
    ECON_PATH,
    MEASURED_KEY,
    MIN_TURNS,
    Measured,
    build_report,
    load_assumptions,
    measure,
    record_verdict,
    render,
)
from paracosm.app import Services
from paracosm.billing.plans import load_catalogue
from paracosm.clock import FakeClock

ALICE = 111
ROUTING = {
    "models": {
        "flash": {"model": "vendor/flash-1"},
        "small": {"model": "claude-small", "openrouter": "anthropic/claude-small"},
        "kimi": {"model": "vendor/kimi"},
        "fable": {"model": "claude-top", "openrouter": "anthropic/claude-top"},
    },
    "roles": {
        "narrator": {"default": ["flash", "small"], "premium": ["kimi"], "top": ["fable"]},
        "planner": {"default": ["flash"], "premium": ["kimi"], "top": ["fable"]},
    },
}


def by_plan(rows: list[dict], key: str = "plan") -> dict[str, dict]:
    return {row[key]: row for row in rows}


# -- the tables in the plan ------------------------------------------------------------------


def test_the_defaults_reproduce_the_pricing_tables() -> None:
    report = build_report(load_catalogue(), load_assumptions())
    plans = by_plan(report.plans)

    def line(plan: str) -> tuple[float, int, int, float, int, int]:
        row = plans[plan]
        return (
            row["typical_cost"],
            round(row["kept_typical"]["telegram"] * 100),
            round(row["kept_typical"]["iphone"] * 100),
            row["full_cost"],
            round(row["kept_full"]["telegram"] * 100),
            round(row["kept_full"]["iphone"] * 100),
        )

    # Plan | typical month costs | kept | every allowance used costs | kept
    assert line("resident") == (1.03, 68, 76, 1.95, 40, 54)
    assert line("worldbuilder") == (3.87, 60, 70, 6.30, 35, 51)
    # Architect's line moved twice. On 14 December 2026 a scene to step into was found to
    # be 80 cents with its building in it, where the plan had assumed 63 for its seconds
    # alone: (9.79, 50, 62, 13.64, 30, 46). On 15 December the maker chose the world model,
    # which is four times the price a second and is billed while its world is built: about
    # $3.02 a scene bought through the vendor in use. With two scenes a month the plan no
    # longer pays on Telegram when every allowance is used. It is not on sale.
    assert line("architect") == (14.23, 27, 44, 18.08, 7, 29)
    day = plans["daypass"]
    assert day["full_cost"] == 1.20
    assert round(day["kept_full"]["telegram"] * 100) == 38
    assert round(day["kept_full"]["iphone"] * 100) == 53
    assert plans["resident"]["receive"] == {"telegram": 3.25, "iphone": 4.24}
    assert plans["worldbuilder"]["receive"] == {"telegram": 9.75, "iphone": 12.74}
    assert plans["architect"]["receive"] == {"telegram": 19.5, "iphone": 25.49}

    # "each new payer carries about $5.50 of other people's free play on a Haiku-class
    # model and $2.30 on a Flash-class model"
    carried = report.free["per_payer"]["telegram"]
    assert carried == {"flash": 2.28, "haiku": 5.58}
    # "$50 a month ... well over 800 new players a month on a Flash-class model and about
    # 700 on a Haiku-class one"
    assert report.free["newcomers_per_50_usd"]["flash"] > 800
    assert 680 <= report.free["newcomers_per_50_usd"]["haiku"] <= 720

    # "about $6, $19 and $34 on Telegram; about $8, $29 and $55 on iPhone". Architect's
    # two are half that since its scenes moved to the world model (see above).
    worth = by_plan(report.lifetime, "platform")
    assert [round(v) for v in worth["telegram"]["by_plan"].values()] == [6, 19, 17]
    assert [round(v) for v in worth["iphone"]["by_plan"].values()] == [8, 29, 37]
    # "If churn runs 30% faster ... iPhone falls to about $5 and $21 for the first two"
    ai, bad, shock = report.bad_cases
    assert [round(v) for v in list(ai["by_plan"].values())[:2]] == [5, 21]
    # "In a bad case on Telegram (0.5% paying, 45% churn) Resident loses about $4"
    assert round(bad["by_plan"]["resident"]) == -4
    # "If text and image prices doubled it would keep about 20% in a typical month": so it
    # was with a scene at 80 cents. With scenes on the world model it would lose money.
    assert -0.08 <= shock["kept_typical"]["telegram"] <= -0.03

    held = [(row["payers_held"], row["receive"]) for row in report.scenarios]
    assert [payers for payers, _ in held] == [11, 58, 11, 43, 47, 160]
    for (_, income), about in zip(held, (70, 380, 90, 360, 400, 1300), strict=True):
        assert abs(income - about) / about < 0.03
    # "The $375 floor takes about 57 payers on Telegram or 44 on iPhone ... and about 94
    # or 63 to keep $375 after cost of goods": 103 or 66 with scenes on the world model.
    assert report.floor["payers_to_receive"] == {"telegram": 57, "iphone": 44}
    assert report.floor["payers_to_keep"] == {"telegram": 103, "iphone": 66}
    assert report.gate["holds"] and not report.gate["on_measured_costs"]


def test_the_middle_plan_would_not_have_paid_at_the_lower_price() -> None:
    """The stress test's third finding: at $9.99 a subscriber who uses every allowance
    leaves about 3% on Telegram and about a quarter on iPhone."""
    from dataclasses import replace

    catalogue = load_catalogue()
    middle = catalogue.plans["worldbuilder"]
    catalogue.plans["worldbuilder"] = replace(middle, stars=500, usd=9.99)
    row = by_plan(build_report(catalogue, load_assumptions()).plans)["worldbuilder"]
    assert round(row["kept_full"]["telegram"] * 100) == 3
    assert 24 <= round(row["kept_full"]["iphone"] * 100) <= 27


def test_the_printed_report_says_what_is_assumed() -> None:
    assumptions = load_assumptions()
    text = render(build_report(load_catalogue(), assumptions), assumptions)
    assert "Resident           3.25 / 4.24    $1.03  68% /  76%     $1.95  40% /  54%" in text
    assert "Architect" in text and "(not on sale)" in text
    assert "everyday_turn        $0.00120   assumed" in text
    assert "the gate holds" in text and "This is not yet a measurement" in text
    assert "about this many payers: 57 on Telegram or 44 on iPhone" in text
    assert "To keep it after costs: 103 on Telegram or 66 on iPhone" in text


# -- measuring -------------------------------------------------------------------------------


def book(services: Services, turn: str, role: str, model: str, usd: float, **more: object) -> None:
    services.ledger.record(
        budget=str(more.pop("line", "free_play")), kind=str(more.pop("kind", "llm")),
        cost_usd=usd, turn_id=turn or None, role=role or None, model=model or None,
        ok=bool(more.pop("ok", True)),
    )  # fmt: skip


def test_a_turns_cost_is_everything_booked_to_it_by_the_tier_that_wrote_it(
    services: Services,
) -> None:
    book(services, "t1", "referee", "vendor/flash-1", 0.0001)
    book(services, "t1", "narrator", "vendor/flash-1", 0.0003)
    book(services, "t2", "narrator", "vendor/flash-1", 0.0, ok=False)  # failed, tried again
    book(services, "t2", "narrator", "anthropic/claude-small", 0.0006)  # the fallback wrote it
    book(services, "t3", "narrator", "vendor/kimi", 0.007)
    book(services, "t4", "narrator", "claude-top", 0.05)
    book(services, "t5", "narrator", "someone/else", 9.0)  # not a model of ours: left out
    book(services, "t6", "narrator", "vendor/flash-1", 5.0, line="bakeoff")  # not play
    book(services, "", "planner", "vendor/flash-1", 0.001)
    book(services, "", "picture", "", 0.008, kind="image")
    book(services, "", "consistent", "", 0.009, kind="image")
    book(services, "", "", "", 0.2, kind="video")
    found = measure(services.db, routing=ROUTING)
    assert found["everyday_turn"] == Measured(pytest.approx(0.0005), 2)
    assert found["premium_turn"] == Measured(pytest.approx(0.007), 1)
    assert found["top_beat"] == Measured(pytest.approx(0.05), 1)
    assert found["plan_default"] == Measured(pytest.approx(0.002), 1)  # opening and plan
    assert found["picture"].value == pytest.approx(0.008)
    assert found["consistent_picture"].value == pytest.approx(0.009)
    assert found["cutscene"].value == pytest.approx(0.2)


def test_a_measured_cost_is_used_only_when_there_is_enough_of_it() -> None:
    catalogue, assumptions = load_catalogue(), load_assumptions()
    thin = {"everyday_turn": Measured(0.0004, MIN_TURNS - 1), "premium_turn": Measured(0.02, 3)}
    report = build_report(catalogue, assumptions, thin)
    assert report.unit["everyday_turn"] == 0.0012 and report.unit["premium_turn"] == 0.010
    assert not report.gate["on_measured_costs"]
    assert "too few to rely on" in render(report, assumptions)

    enough = {"everyday_turn": Measured(0.0004, MIN_TURNS), "premium_turn": Measured(0.02, 40)}
    report = build_report(catalogue, assumptions, enough)
    assert report.unit["everyday_turn"] == 0.0004 and report.unit["premium_turn"] == 0.02
    assert report.gate["on_measured_costs"] and report.gate["turns_measured"] == MIN_TURNS
    plans = by_plan(report.plans)
    assert plans["resident"]["typical_cost"] == pytest.approx(0.90, abs=0.01)  # cheaper turns
    assert plans["worldbuilder"]["typical_cost"] > 3.87  # dearer premium ones
    assert "haiku" not in report.free["per_newcomer"]  # no need to guess the class any more
    assert "measured, the mean of 200" in render(report, assumptions)


def test_the_gate_fails_when_real_costs_leave_too_little() -> None:
    catalogue, assumptions = load_catalogue(), load_assumptions()
    dear = {"everyday_turn": Measured(0.012, 500), "premium_turn": Measured(0.04, 100)}
    report = build_report(catalogue, assumptions, dear)
    assert not report.gate["holds"] and report.gate["worst_typical_on_telegram"] < 0.5
    assert "DOES NOT HOLD" in render(report, assumptions)


def test_only_a_run_on_real_costs_is_remembered(services: Services, clock: FakeClock) -> None:
    catalogue, assumptions = load_catalogue(), load_assumptions()
    assert not record_verdict(services.db, build_report(catalogue, assumptions), clock.now())
    assert services.db.kv_get(MEASURED_KEY) is None
    real = build_report(catalogue, assumptions, {"everyday_turn": Measured(0.0005, 900)})
    assert record_verdict(services.db, real, clock.now())
    kept = json.loads(services.db.kv_get(MEASURED_KEY) or "{}")
    assert kept["holds"] is True and kept["turns_measured"] == 900


# -- the maker's commands ------------------------------------------------------------------------


def test_a_scene_costs_what_the_scene_stories_are_given_costs(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # As shipped, a story's scene is its last place, to walk in.
    walked = load_assumptions()
    assert walked.unit["walk"] == pytest.approx(3.02) and "walk_at_decision" not in walked.unit
    # Where the maker has set stories to offer their last decision, a scene is that one.
    directed = load_assumptions(scenes_at="decision")
    assert directed.unit["walk"] == pytest.approx(2.87)
    assert "walk_at_decision" not in directed.unit  # never a line of its own
    cheaper = build_report(load_catalogue(), directed).to_json()
    dearer = build_report(load_catalogue(), walked).to_json()
    architect = by_plan(cheaper["plans"])["architect"], by_plan(dearer["plans"])["architect"]
    assert architect[0]["typical_cost"] == pytest.approx(architect[1]["typical_cost"] - 0.30)
    # A file of assumptions of the maker's own, written before there was such a scene,
    # still loads: a scene costs what that file says one costs.
    older = tmp_path / "econ.toml"
    older.write_text(
        "".join(
            line
            for line in ECON_PATH.read_text().splitlines(keepends=True)
            if not line.startswith("walk_at_decision")
        )
    )
    assert load_assumptions(older, scenes_at="decision").unit["walk"] == pytest.approx(3.02)
    # The command goes by the maker's own setting.
    assert main(["--home", str(home), "econ", "--defaults"]) == 0
    assert "walk                 $3.02000" in capsys.readouterr().out
    settings = tmp_path / "paracosm.toml"
    settings.write_text('[scenes]\nat = "decision"\n')
    assert main(["--config", str(settings), "--home", str(home), "econ", "--defaults"]) == 0
    assert "walk                 $2.87000" in capsys.readouterr().out


def test_econ_from_the_command_line(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "econ", "--defaults"]) == 0
    out = capsys.readouterr().out
    assert "What a plan leaves (Telegram / iPhone)" in out and "the gate holds" in out
    assert main(["--home", str(home), "econ", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["floor"]["payers_to_receive"]["telegram"] == 57
    assert main(["--home", str(home), "econ", "--measured"]) == 0
    assert "the log holds 0 everyday turns of real play" in capsys.readouterr().out


def test_plans_grants_and_founders_from_the_command_line(
    home: Path, services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    player = services.identities.player_for("telegram", ALICE)
    services.identities.confirm_age(player.id, "draft-1")
    base = ["--home", str(home)]
    assert main([*base, "plans"]) == 0
    out = capsys.readouterr().out
    assert "payments off, offers off, sales not stopped" in out
    assert "Resident" in out and "250 Stars" in out and "switched off" in out  # Architect

    assert main([*base, "grant", "give", str(ALICE), "nonsense"]) == 2
    assert main([*base, "grant", "give", str(ALICE), "resident", "--days", "14",
                 "--source", "gift"]) == 0  # fmt: skip
    assert "has Resident until" in capsys.readouterr().out
    assert main([*base, "grant", "list", player.id]) == 0
    out = capsys.readouterr().out
    # While the doors are closed everyone plays with the pilot's plan, and a smaller plan
    # given on top of it is kept but does not make their game smaller.
    assert "Worldbuilder (from pilot)" in out and "plan:resident" in out and "active" in out
    grant = services.grants.all(player.id)[0]
    assert main([*base, "grant", "revoke", grant.id]) == 0
    assert not services.grants.active(player.id)
    assert main([*base, "grant", "give", str(ALICE), "architect", "--days", "14",
                 "--source", "gift"]) == 0  # fmt: skip
    capsys.readouterr()
    assert main([*base, "grant", "list", player.id]) == 0
    out = capsys.readouterr().out
    assert "Architect (from gift)" in out and "0 of 800 turns" in out and "active" in out

    assert main([*base, "founder", "pilots"]) == 2  # says how many, and asks for --yes
    assert "gives a Founder number to 1 players" in capsys.readouterr().out
    assert main([*base, "founder", "pilots", "--yes"]) == 0
    assert f"No. 1    {player.id}  pilot" in capsys.readouterr().out
    assert main([*base, "founder", "add", "424242"]) == 1  # nobody by that id
    # Opening the doors ends the plan the pilot players were on. One command lets them
    # keep it for a while, and asking twice gives it once.
    capsys.readouterr()
    assert main([*base, "founder", "pilots", "--days", "30"]) == 2
    assert "a Founder number, and Worldbuilder for 30 days to 1 players" in (
        capsys.readouterr().out
    )
    assert main([*base, "founder", "pilots", "--yes", "--days", "30"]) == 0
    assert "1 players keep Worldbuilder until" in capsys.readouterr().out
    assert main([*base, "founder", "pilots", "--yes", "--days", "30"]) == 0
    # (The command runs on the real clock, so the grant is read whole, not as "active now".)
    kept = [g for g in services.grants.all(player.id) if g.source == "pilot"]
    assert len(kept) == 1 and kept[0].kind == "plan:worldbuilder" and kept[0].expires_at
    assert kept[0].expires_at - kept[0].starts_at == pytest.approx(30 * 86_400, abs=5)


def pay_directly(services: Services, charge: str, at: float | None = None) -> None:
    player = services.identities.player_for("telegram", ALICE)
    order = services.sales.open_order(player.id, "plan:resident", "telegram")
    services.sales.paid("telegram", ALICE, charge, order.payload, 250, paid_at=at)


def test_payments_refunds_and_the_statement_from_the_command_line(
    home: Path, services: Services, clock: FakeClock, capsys: pytest.CaptureFixture[str],
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    monkeypatch.delenv("PARACOSM_BOT_TOKEN", raising=False)
    services.switches.set("payments_enabled", True)
    pay_directly(services, "charge-one")
    base = ["--home", str(home)]
    assert main([*base, "payments", "--days", "100000"]) == 0
    assert "charge-one  plan:resident" in capsys.readouterr().out
    assert main([*base, "refund", "no-such-charge", "--yes"]) == 1
    assert main([*base, "refund", "charge-one"]) == 2  # money moves only with --yes
    assert "returns 250 Stars" in capsys.readouterr().err
    assert main([*base, "refund", "charge-one", "--yes", "--reason", "asked nicely"]) == 0
    assert "queued: it will be done when the bot next runs" in capsys.readouterr().out
    asked = services.sales.payment("charge-one")
    assert asked is not None and asked.refund_reason == "asked nicely"
    assert asked.refunded_at is None  # nothing is called refunded until Telegram has done it
    assert main([*base, "reconcile"]) == 2  # needs the bot's token

    services.sales.refunded("telegram", "charge-one")
    pay_directly(services, "charge-two")
    out_file = tmp_path / "out" / "statement.csv"
    from datetime import UTC, datetime

    month = datetime.fromtimestamp(clock.now(), tz=UTC).strftime("%Y-%m")
    # The command line reads the real clock, so the month is named.
    assert main([*base, "statement", str(out_file), "--month", month]) == 0
    said = capsys.readouterr().out
    assert "500 Stars in, 250 refunded, 250 net (about $3.25)" in said
    with open(out_file, newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert sorted((r["what"], r["charge_id"], r["stars"]) for r in rows) == [
        ("payment", "charge-one", "250"), ("payment", "charge-two", "250"),
        ("refund", "charge-one", "-250"),
    ]  # fmt: skip
    assert rows[0]["player"].startswith("pl_")
    # Nobody's Telegram id is in it: not as a value, and not inside one. (An id the game
    # made up may hold the same three digits by chance, among its other letters.)
    assert not re.search(rf"(?<![0-9a-f]){ALICE}(?![0-9a-f])", json.dumps(rows))
    assert main([*base, "statement", str(out_file), "--month", "December"]) == 2


# -- the doctor ----------------------------------------------------------------------------------


def checks(services: Services) -> dict[str, tuple[str, str]]:
    doctor = doctoring.Doctor(services)
    doctor.selling()
    return {c.name: (c.status, c.detail) for c in doctor.checks}


def test_the_doctor_will_not_pass_payments_that_are_not_ready(
    services: Services, clock: FakeClock, tmp_path: Path, home: Path
) -> None:
    found = checks(services)
    assert found["price list"] == ("PASS", "Resident 250 Stars, Worldbuilder 750 Stars")
    assert found["payments"] == ("PASS", "off: nothing can be bought")
    services.switches.set("offers_enabled", True)
    assert checks(services)["offers"][0] == "WARN"
    services.switches.set("payments_enabled", True)
    status, detail = checks(services)["payments"]
    assert status == "FAIL"
    assert "who the seller is" in detail and "full terms" in detail
    assert "never been run on real costs" in detail
    assert checks(services)["the books"][0] == "WARN"

    from paracosm.app import build_services
    from paracosm.config import load_config

    path = tmp_path / "ready.toml"
    path.write_text(
        '[legal]\nseller = "Example Games LLC"\n[links]\nterms = "https://example.com/terms"\n'
    )
    ready = build_services(load_config(path, home=home), clock)
    try:
        ready.db.kv_set(MEASURED_KEY, "{}")
        ready.db.kv_set("stars:reconciled", f"{clock.now() - 3600:.0f}")
        found = checks(ready)
        assert found["payments"][0] == "PASS" and found["the books"][0] == "PASS"
    finally:
        ready.close()
