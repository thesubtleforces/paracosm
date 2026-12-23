"""The launch's gates: what must be true before each switch, and who can say so."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import Bench, make_bench
from paracosm.admin import gates
from paracosm.admin.cli import main
from paracosm.admin.doctor import FAIL, PASS, Check
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from test_stats import begin, play_out

ALICE, BOB, CARA, DAN = 111, 222, 333, 444
DAY = 86_400.0


def services_with(tmp_path: Path, home: Path, clock: FakeClock, extra: str = "") -> Services:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = 999\n{extra}')
    return build_services(load_config(path, home=home), clock)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    services = services_with(tmp_path, home, clock)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc)
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara"), (DAN, "Dan")):
        bench.tg.add_user(user, name)
    return bench


def step(steps: list[gates.Step], name: str) -> gates.Step:
    return next(s for s in steps if s.id == name)


def by_id(results: list[gates.Result]) -> dict[str, gates.Result]:
    return {r.gate.id: r for r in results}


FINE = gates.Sight(doctor=lambda: [Check(PASS, "python", "3.13")], plans_missing=lambda: [])


def test_the_launch_file_is_whole_and_every_gate_in_it_can_be_judged(svc: Services) -> None:
    steps = gates.steps_for(svc)
    assert [s.id for s in steps] == ["pilot", "cold", "opening", "payments", "beta", "launch",
                                     "review", "ultra", "long"]  # fmt: skip
    for one in steps:
        results = gates.judge(svc, one, FINE)  # no check or number is asked for that nobody wrote
        assert len(results) == len(one.gates) and one.turn
        assert gates.render(one, results).startswith(one.name)
    # A gate that is the maker's to say is never one the game could have looked at.
    assert {"played_both", "pilots_goal", "cold_finished", "cold_goal", "cold_prefer",
            "refund_rule", "apple_account", "device_list", "apple_approved",
            "sandbox_purchase", "age_signal", "long_read"} <= set(
        gates.word_gates(steps)
    )  # fmt: skip


def test_a_fresh_game_is_not_ready_for_its_pilot_and_says_what_is_missing(svc: Services) -> None:
    pilot = step(gates.steps_for(svc), "pilot")
    found = by_id(gates.judge(svc, pilot, FINE))
    assert found["doctor"].holds and found["starter_plans"].holds
    assert found["real_telegram"].state == gates.NO
    assert (
        found["backup_drill"].state == gates.NO and found["backup_drill"].detail == "never run here"
    )
    assert found["played_both"].state == gates.UNSAID
    said = gates.render(pilot, list(found.values()))
    assert "2 of 5 hold. Not yet." in said
    assert "? You have played one short and one full-length story" in said
    assert "to do it: paracosm backup drill" in said
    assert "When they all hold:  paracosm invite new" in said


def test_when_everything_holds_the_step_says_which_switch_to_turn(
    svc: Services, clock: FakeClock
) -> None:
    pilot = step(gates.steps_for(svc), "pilot")
    svc.db.kv_set("verified:telegram", "1")
    gates.record_drill(svc, True)
    gates.say(svc, "played_both", True, "the lighthouse, twice")
    results = gates.judge(svc, pilot, FINE)
    assert all(r.holds for r in results)
    said = gates.render(pilot, results)
    assert "All 5 hold. When you are ready:  paracosm invite new" in said
    assert "you said so on" in said and "the lighthouse, twice" in said
    # A drill that is too old, or that failed, no longer counts.
    clock.advance(31 * DAY)
    assert (
        by_id(gates.judge(svc, pilot, FINE))["backup_drill"].detail
        == "the last one was 31 days ago"
    )
    gates.record_drill(svc, False)
    assert by_id(gates.judge(svc, pilot, FINE))["backup_drill"].detail == "the last one failed"


def test_the_checker_failing_fails_the_gate_with_its_own_words(svc: Services) -> None:
    pilot = step(gates.steps_for(svc), "pilot")
    broken = gates.Sight(
        doctor=lambda: [Check(PASS, "python", "3.13"),
                        Check(FAIL, "data folder", "/srv/paracosm cannot be written to")],
        plans_missing=lambda: ["silent-bell", "glass-orchard"],
    )  # fmt: skip
    found = by_id(gates.judge(svc, pilot, broken))
    assert found["doctor"].detail == "data folder: /srv/paracosm cannot be written to"
    assert found["starter_plans"].detail == "2 still to write: paracosm worlds build"


def test_a_number_says_too_few_until_there_is_enough_to_tell_and_then_yes_or_no(
    bench: Bench, svc: Services, tmp_path: Path
) -> None:
    launch = tmp_path / "launch.toml"
    launch.write_text(
        '[[step]]\nid = "cold"\nname = "The cold test"\nturn = "invite"\nwindow_days = 28\n'
        '[[step.gate]]\nid = "ending_rate"\nmeasure = "ending_rate"\nat_least = 0.60\n'
        'needs = 3\nsay = "6 in 10 stories reached an ending"\n'
        '[[step.gate]]\nid = "reply_seconds"\nmeasure = "reply_half_within_s"\nat_most = 15\n'
        'say = "Half of all moves were answered within 15 seconds"\n'
    )
    cold = gates.load(launch)[0]
    assert by_id(gates.judge(svc, cold))["ending_rate"].detail == (
        "nothing yet, from 0 of the 3 it takes to tell"
    )
    begin(bench, ALICE)
    play_out(bench, ALICE)
    begin(bench, BOB)  # begun, and left
    found = by_id(gates.judge(svc, cold))
    assert found["ending_rate"].state == gates.TOO_FEW
    assert found["ending_rate"].detail == "50% so far, from 2 of the 3 it takes to tell"
    assert found["reply_seconds"].holds and found["reply_seconds"].detail.endswith("seconds now")
    begin(bench, CARA)  # a third story, also left: one in three ended
    found = by_id(gates.judge(svc, cold))
    assert found["ending_rate"].state == gates.NO and found["ending_rate"].detail == "33% now"
    play_out(bench, BOB)
    play_out(bench, CARA)
    found = by_id(gates.judge(svc, cold))
    assert found["ending_rate"].holds and found["ending_rate"].detail == "100% now"
    # The maker's own number, from their settings, replaces the file's.
    stricter = gates.load(launch, {"reply_seconds": 0.0001})[0]
    assert by_id(gates.judge(svc, stricter))["reply_seconds"].state == gates.NO


def test_settings_decide_the_gates_that_are_settings(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    bare = services_with(tmp_path, home, clock)
    try:
        opening = step(gates.steps_for(bare), "opening")
        found = by_id(gates.judge(bare, opening, FINE))
        assert found["terms"].detail == 'the version is still "draft-1"'
        assert found["maker"].state == gates.NO and found["backups_leave"].state == gates.NO
        assert found["backups_leave"].detail == "not set: backup.age_recipient and backup.ship"
        payments = by_id(gates.judge(bare, step(gates.steps_for(bare), "payments"), FINE))
        assert payments["seller"].state == gates.NO and payments["econ"].state == gates.NO
        assert payments["paytest"].state == gates.NO
    finally:
        bare.close()
    ready = services_with(
        tmp_path, home, clock,
        '[legal]\nterms_version = "2027-01"\nseller = "Lantern & Reed LLC"\n'
        '[maker]\nname = "Ada"\n[storage]\nencrypted = true\n'
        '[backup]\nage_recipient = "age1xyz"\nship = ["rsync", "{file}", "box:/b/"]\n'
        "[gates]\nreturned_rate = 0.5\n",
    )  # fmt: skip
    try:
        steps = gates.steps_for(ready)
        found = by_id(gates.judge(ready, step(steps, "opening"), FINE))
        for name in ("terms", "maker", "encrypted", "backups_leave", "doctor"):
            assert found[name].holds, name
        assert found["terms"].detail == "version 2027-01" and found["maker"].detail == "Ada"
        payments = step(steps, "payments")
        assert by_id(gates.judge(ready, payments, FINE))["seller"].detail == "Lantern & Reed LLC"
        assert next(g for g in payments.gates if g.id == "returned_rate").at_least == 0.5
    finally:
        ready.close()


def test_the_command_lists_judges_and_takes_the_makers_word(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[backup]\ndir = "' + str(tmp_path / "backups") + '"\n')
    base = ["--config", str(path), "--home", str(home)]
    assert main([*base, "gates"]) == 0
    listed = capsys.readouterr().out
    assert "pilot" in listed and "<- you are here" in listed.splitlines()[2]
    assert listed.count("<- you are here") == 1
    assert main([*base, "gates", "pilot"]) == 1
    assert "Not yet." in capsys.readouterr().out
    assert main([*base, "gates", "nowhere"]) == 2
    assert "The steps: pilot, cold, opening" in capsys.readouterr().err
    assert main([*base, "gates", "say", "played_both", "maybe"]) == 2
    assert "played_both" in capsys.readouterr().err  # it lists the gates that are yours
    assert main([*base, "gates", "say", "doctor", "yes"]) == 2  # not yours to say
    capsys.readouterr()
    assert main([*base, "gates", "say", "played_both", "yes", "both", "ended", "well"]) == 0
    assert "Written down" in capsys.readouterr().out
    # The restore drill writes its own result down, where the gate looks for it.
    assert main([*base, "backup", "drill"]) == 0
    capsys.readouterr()
    assert main([*base, "gates", "pilot"]) == 1
    said = capsys.readouterr().out
    assert "✓ A backup has been unpacked and compared" in said
    assert "✓ You have played one short and one full-length story" in said
    assert "both ended well" in said
    assert "✗ The bot has answered on the real Telegram" in said


def test_the_beta_waits_for_a_drill_with_phones_and_a_provider_that_has_been_heard(
    svc: Services, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from paracosm.billing.appstore import APP_KEY_ENV, HEARD_KEY, KEY_ENV, REFUSED_KEY

    for name in (KEY_ENV, APP_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    beta = step(gates.steps_for(svc), "beta")

    def found() -> dict[str, gates.Result]:
        return by_id(gates.judge(svc, beta, FINE))

    # The drill: run here, with phones in it and things going wrong, and not long ago.
    assert found()["drill_phones"].detail == "never run here"
    gates.record_isolation(svc, True, chats=200, phones=0, faults=True)
    assert "no phones in it" in found()["drill_phones"].detail
    gates.record_isolation(svc, False, chats=200, phones=50, faults=True)
    assert found()["drill_phones"].detail == "the last one failed"
    gates.record_isolation(svc, True, chats=200, phones=50, faults=True)
    held = found()["drill_phones"]
    assert held.holds and held.detail == "200 chats and 50 phones, 0 days ago"
    clock.advance(31 * DAY)
    assert found()["drill_phones"].detail == "the last one was 31 days ago"
    said = gates.render(beta, list(found().values()))
    assert "paracosm drill --chats 200 --apps 50 --faults" in said

    # The purchase provider: both keys, and one of its notices heard since the last refusal.
    assert "no key to ask" in found()["purchases"].detail
    monkeypatch.setenv(KEY_ENV, "sk_the_secret_one")
    assert "no key of its own" in found()["purchases"].detail
    monkeypatch.setenv(APP_KEY_ENV, "appl_the_public_one")
    assert found()["purchases"].detail == "no notice from the provider has been heard yet"
    svc.db.kv_set(HEARD_KEY, json.dumps({"at": clock.now(), "kind": "TEST"}))
    assert found()["purchases"].holds
    svc.db.kv_set(REFUSED_KEY, json.dumps({"at": clock.now() + 5, "why": "not signed"}))
    assert "turned away" in found()["purchases"].detail
    assert found()["sandbox_purchase"].state == gates.UNSAID


def test_the_launch_wants_apples_test_purchases_to_count_because_its_reviewers_buy_that_way(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    for extra, holds in (("", True), ("[apple]\naccept_sandbox = false\n", False)):
        one = services_with(tmp_path, home, clock, extra)
        try:
            launch = by_id(gates.judge(one, step(gates.steps_for(one), "launch"), FINE))
            assert launch["sandbox_counts"].holds is holds
            assert launch["age_signal"].state == gates.UNSAID
        finally:
            one.close()


def test_long_stories_wait_for_one_to_have_been_read_and_name_their_switch(svc: Services) -> None:
    from paracosm.admin.flags import SWITCHES

    long = step(gates.steps_for(svc), "long")
    found = by_id(gates.judge(svc, long, FINE))
    assert found["long_read"].state == gates.UNSAID and found["doctor"].holds
    said = gates.render(long, list(found.values()))
    assert said.startswith("Long stories: Epic, and a world without end")
    assert 'to do it: read "A long story on real models" in docs/design/STORY-STRUCTURE.md' in said
    # What it sends the maker to read is there to be read.
    written = Path(__file__).resolve().parents[2] / "docs" / "design" / "STORY-STRUCTURE.md"
    assert "\n### A long story on real models" in written.read_text(encoding="utf-8")
    assert said.endswith(
        "1 of 2 hold. Not yet.\nWhen they all hold:  paracosm switch long_stories on"
    )
    # The switch it names is one the game has, and it is the one that holds them back.
    assert long.turn.split()[2] in SWITCHES and "Epic and Without end" in SWITCHES["long_stories"]
    gates.say(svc, "long_read", True, "five arcs, nothing forgotten")
    found = by_id(gates.judge(svc, long, FINE))
    assert found["long_read"].holds
    assert gates.render(long, list(found.values())).endswith(
        "All 2 hold. When you are ready:  paracosm switch long_stories on"
    )


def test_the_ultra_tier_waits_for_a_key_a_scene_that_played_and_counts_that_agree(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.media.reactor import KEY_ENV
    from paracosm.media.walk import AUDIT_KEY

    monkeypatch.delenv(KEY_ENV, raising=False)
    one = services_with(tmp_path, home, clock, '[api]\nsite = "https://play.example"\n')
    try:
        ultra = step(gates.steps_for(one), "ultra")

        def found() -> dict[str, gates.Result]:
            return by_id(gates.judge(one, ultra, FINE))

        assert "paracosm walks on" in found()["walk_key"].detail
        monkeypatch.setenv(KEY_ENV, "rk_the_games_own")
        assert found()["walk_key"].holds
        assert found()["walk_seen"].state == gates.UNSAID  # only the maker can say so
        assert found()["walk_played"].detail == "no scene has played from here yet"
        one.ledger.record(budget="free_play", kind="walk", cost_usd=0.63, ok=False)
        assert not found()["walk_played"].holds  # one that never played is not one that played
        one.ledger.record(budget="free_play", kind="walk", cost_usd=0.63)
        assert found()["walk_played"].holds
        assert "not been set beside" in found()["walk_count"].detail
        one.db.kv_set(AUDIT_KEY, '{"day": "2027-01-14", "drift": ["reactor/x"], "models": {}}')
        assert (
            found()["walk_count"].detail
            == "on 2027-01-14 the vendor counted more than the game did"
        )
        one.db.kv_set(AUDIT_KEY, '{"day": "2027-01-15", "drift": [], "models": {}}')
        assert found()["walk_count"].holds
        said = gates.render(ultra, list(found().values()))
        assert "paracosm walks try" in said and "paracosm econ --measured" in said
    finally:
        one.close()
    bare = services_with(tmp_path, home, clock)
    try:
        key = by_id(gates.judge(bare, step(gates.steps_for(bare), "ultra"), FINE))["walk_key"]
        assert key.detail == "the site has no address, so a scene's page cannot be reached"
    finally:
        bare.close()
