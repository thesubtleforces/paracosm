"""Dice and consequences: honest numbers, a fixed scale, and costs decided before the roll."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from helpers import FixedDice
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.mechanics import (
    Check,
    Dice,
    Resolution,
    apply,
    effective_mode,
    make_threat,
    outcome_of,
    resolve,
    roll_d20,
    roll_record,
)
from paracosm.game.models import DC, CampaignState, dump_state, from_json, load_state, to_json
from paracosm.game.worlds import new_campaign_state


def fresh() -> CampaignState:
    return new_campaign_state(demo_world(), demo_spine(), player_id="pl_test")


def check(**kw: object) -> Check:
    base: dict[str, object] = {"seat": "a", "stat": "wits", "difficulty": "routine"}
    base.update(kw)
    return Check(**base)  # type: ignore[arg-type]


# -- the dice themselves ---------------------------------------------------------------


def test_the_real_dice_are_fair() -> None:
    dice = Dice()  # the system's random source, as used in play
    counts = Counter(dice.d(20) for _ in range(40_000))
    assert set(counts) == set(range(1, 21))
    expected = 40_000 / 20
    chi_square = sum((n - expected) ** 2 / expected for n in counts.values())
    assert chi_square < 60, f"d20 looks loaded (chi-square {chi_square:.1f})"


def test_advantage_helps_and_disadvantage_hurts_by_the_expected_amount() -> None:
    dice = Dice(random.Random(11))
    means = {}
    for mode in ("disadvantage", "normal", "advantage"):
        means[mode] = sum(roll_d20(dice, 0, 11, mode).kept for _ in range(20_000)) / 20_000
    assert means["disadvantage"] == pytest.approx(7.175, abs=0.15)
    assert means["normal"] == pytest.approx(10.5, abs=0.15)
    assert means["advantage"] == pytest.approx(13.825, abs=0.15)


@pytest.mark.parametrize(
    ("kept", "total", "dc", "outcome"),
    [
        (20, 18, 25, "critical"),  # a natural 20 succeeds whatever the total
        (1, 12, 8, "fumble"),  # a natural 1 fails whatever the total
        (15, 19, 14, "strong"),
        (12, 14, 14, "success"),
        (11, 13, 14, "failure"),
        (5, 9, 14, "hard_failure"),
    ],
)
def test_outcomes_follow_the_classic_rule(kept: int, total: int, dc: int, outcome: str) -> None:
    assert outcome_of(kept, total, dc) == outcome


def test_the_difficulty_scale_is_fixed() -> None:
    assert DC == {"easy": 8, "routine": 11, "hard": 14, "heroic": 17, "legendary": 20}
    with pytest.raises(ValueError):
        check(difficulty="trivial")
    with pytest.raises(ValueError):
        check(stat="luck")
    with pytest.raises(ValueError):
        check(risk="doom")


def test_conditions_and_help_cancel_one_for_one() -> None:
    hero = fresh().seats[0]
    assert effective_mode("normal", hero, "might") == "normal"
    hero.conditions.append("wounded")
    assert effective_mode("normal", hero, "might") == "disadvantage"
    assert effective_mode("advantage", hero, "might") == "normal"
    assert effective_mode("normal", hero, "wits") == "normal"  # wounds do not dull the mind


# -- consequences ------------------------------------------------------------------------


def test_success_moves_the_objective_and_failure_costs_what_was_committed() -> None:
    state = fresh()
    hero = state.seats[0]
    win = resolve(state, hero, check(objective="lamp_faults", risk="harm"), FixedDice([15]))
    assert win.success and win.progressed == "lamp_faults" and win.damage_taken == 0
    apply(state, hero, win)
    assert state.chapters[0].objectives[0].done == 1 and state.turns_since_progress == 0

    lose = resolve(state, hero, check(objective="lamp_faults", risk="harm"), FixedDice([4, 3]))
    assert not lose.success and lose.progressed is None and lose.damage_taken == 3
    apply(state, hero, lose)
    assert hero.hp == 7 and state.turns_since_progress == 1
    assert state.chapters[0].objectives[0].done == 1


def test_no_roll_actions_and_impossible_ones() -> None:
    state = fresh()
    hero = state.seats[0]
    certain = resolve(
        state, hero, check(stat=None, difficulty=None, objective="lamp_faults"), FixedDice()
    )
    assert certain.roll is None and certain.echo == "none" and certain.progressed == "lamp_faults"
    impossible = resolve(state, hero, check(impossible=True, objective="lamp_faults"), FixedDice())
    assert impossible.roll is None and impossible.progressed is None
    question = resolve(state, hero, check(kind="question", stat=None, difficulty=None), FixedDice())
    assert question.roll is None and question.progressed is None


def test_time_and_trouble_risks() -> None:
    state = fresh()
    hero = state.seats[0]
    assert state.clock is not None and (state.clock.left, state.clock.every_turns) == (3, 4)
    late = resolve(state, hero, check(risk="time"), FixedDice([3]))
    assert late.clock_ticks == 1
    apply(state, hero, late)
    # One setback costs about half a step of the clock, not a whole one.
    assert (state.clock.left, state.clock.turns_into_step) == (3, 2)
    apply(state, hero, resolve(state, hero, check(risk="time"), FixedDice([3])))
    assert (state.clock.left, state.clock.turns_into_step) == (2, 0)
    trouble = resolve(state, hero, check(risk="trouble"), FixedDice([8]))
    assert trouble.complication and trouble.damage_taken == 0


def test_a_fight_uses_the_threats_numbers_not_the_narrators() -> None:
    state = fresh()
    hero = state.seats[0]
    state.scene.threat = make_threat("the keeper, cornered", "tough")
    assert (state.scene.threat.defense, state.scene.threat.hp, state.scene.threat.die) == (
        13,
        12,
        6,
    )
    miss = resolve(state, hero, check(stat="might", attack=True), FixedDice([9, 5]))
    assert miss.fought and miss.roll is not None and miss.roll.dc == 13
    assert miss.damage_taken == 5  # the threat's own die
    hit = resolve(state, hero, check(stat="might", attack=True), FixedDice([16, 4]))
    assert hit.damage_dealt == 4 and not hit.threat_defeated
    apply(state, hero, hit)
    assert state.scene.threat is not None and state.scene.threat.hp == 8
    crit = resolve(
        state,
        hero,
        check(stat="might", attack=True, objective="lamp_faults"),
        FixedDice([20, 6, 5]),
    )
    assert crit.damage_dealt == 11 and crit.threat_defeated and crit.progressed == "lamp_faults"
    apply(state, hero, crit)
    assert state.scene.threat is None


def test_being_struck_down_without_permadeath_costs_but_does_not_kill() -> None:
    state = fresh()
    hero = state.seats[0]
    hero.hp = 3
    res = resolve(state, hero, check(risk="heavy_harm"), FixedDice([2, 9]))
    assert res.downed and not res.died and res.death_save is None and res.clock_ticks == 1
    apply(state, hero, res)
    assert hero.hp == 5 and "scarred" in hero.conditions and not hero.dead


def test_permadeath_rolls_a_real_last_chance() -> None:
    for die, lives in ((18, True), (4, False)):
        state = fresh()
        state.settings.permadeath = True
        hero = state.seats[0]
        hero.hp = 2
        res = resolve(state, hero, check(risk="heavy_harm"), FixedDice([2, 8, die]))
        assert res.downed and res.death_save is not None and res.death_save.dc == 14
        apply(state, hero, res)
        assert hero.dead is (not lives)
        if lives:
            assert hero.hp == 1 and "scarred" in hero.conditions


def test_rest_heals_once_per_chapter_and_spends_time() -> None:
    state = fresh()
    hero = state.seats[0]
    hero.hp = 4
    first = resolve(state, hero, check(kind="rest", stat=None, difficulty=None), FixedDice([5]))
    assert first.healed == 5 and first.clock_ticks == 1
    apply(state, hero, first)
    assert hero.hp == 9
    second = resolve(state, hero, check(kind="rest", stat=None, difficulty=None), FixedDice([6]))
    assert second.healed == 0


def test_a_resolution_survives_being_saved_and_loaded() -> None:
    state = fresh()
    hero = state.seats[0]
    res = resolve(state, hero, check(mode="advantage", risk="harm", objective="lamp_faults"),
                  FixedDice([3, 17]))  # fmt: skip
    again = from_json(Resolution, to_json(res))
    assert again == res and again.roll is not None and again.roll.dice == (3, 17)
    record = roll_record(res, hero.name, 5)
    assert record is not None
    assert record["dice"] == [3, 17] and record["kept"] == 17 and record["committed_by"] == "choice"
    assert load_state(dump_state(state)) == state
