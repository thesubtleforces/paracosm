"""Dice and consequences: honest numbers, a fixed scale, and costs decided before the roll."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from helpers import FixedDice
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.mechanics import (
    MAX_TRIED,
    Check,
    Dice,
    Resolution,
    apply,
    chance,
    choice_chance,
    effective_mode,
    make_threat,
    needed,
    outcome_of,
    resolve,
    roll_d20,
    roll_numbers,
    roll_record,
    rolled_words,
    said,
    tried,
    verdict,
)
from paracosm.game.models import (
    DC,
    NEAR_MISS,
    SUCCESSES,
    CampaignState,
    PendingChoice,
    dump_state,
    from_json,
    load_state,
    to_json,
)
from paracosm.game.worlds import new_campaign_state


def fresh() -> CampaignState:
    return new_campaign_state(demo_world(), demo_spine(), player_id="pl_test")


def check(**kw: object) -> Check:
    base: dict[str, object] = {
        "seat": "a", "stat": "wits", "difficulty": "routine", "intent": "Search the keeper's desk",
    }  # fmt: skip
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
        (11, 13, 14, "narrow"),  # a miss by one: it works, at a cost
        (9, 11, 14, "narrow"),  # and by three
        (8, 10, 14, "failure"),  # by four it does not
        (5, 7, 14, "failure"),
        (4, 6, 14, "hard_failure"),  # by eight, badly
    ],
)
def test_outcomes_follow_the_classic_rule(kept: int, total: int, dc: int, outcome: str) -> None:
    assert outcome_of(kept, total, dc) == outcome


def test_every_face_of_the_die_reads_as_the_rule_says() -> None:
    """The classic scale, and one thing added to it: a miss by three or less still works.
    Played for real on the scale alone, 46 rolls in 100 failed."""
    assert NEAR_MISS == 3 and "narrow" in SUCCESSES
    order = ["fumble", "hard_failure", "failure", "narrow", "success", "strong", "critical"]
    for dc in (*DC.values(), 10, 13, 16):  # every difficulty, and every threat's defence
        for modifier in range(-2, 5):
            read = [outcome_of(face, face + modifier, dc) for face in range(1, 21)]
            assert read[0] == "fumble" and read[-1] == "critical"
            # A better face is never a worse result.
            ranks = [order.index(outcome) for outcome in read]
            assert ranks == sorted(ranks), (dc, modifier)
            for face, outcome in zip(range(2, 20), read[1:-1], strict=True):
                margin = face + modifier - dc
                assert (outcome in SUCCESSES) == (margin >= -NEAR_MISS), (dc, modifier, face)
                assert (outcome == "narrow") == (-NEAR_MISS <= margin < 0)
                assert (outcome == "strong") == (margin >= 5)
                # A plain failure is four faces wide, as it was on the classic scale.
                assert (outcome == "failure") == (-NEAR_MISS - 4 <= margin < -NEAR_MISS)


def test_the_chance_a_player_is_shown_is_the_share_of_the_die_that_works() -> None:
    # What the owner was shown when the rule was chosen: best skill, average, weak.
    assert [chance(m, DC["routine"]) for m in (2, 0, -1)] == [75, 65, 60]
    assert [chance(m, DC["hard"]) for m in (2, 0, -1)] == [60, 50, 45]
    # One die: counted face by face. Two dice: counted pair by pair, as they are thrown.
    for dc in (8, 11, 14, 17, 20, 13):
        for modifier in (-1, 0, 2, 4):
            faces = [roll_d20(FixedDice([face]), modifier, dc).success for face in range(1, 21)]
            assert chance(modifier, dc) == min(99, max(1, round(sum(faces) * 5)))
            for mode in ("advantage", "disadvantage"):
                pairs = [
                    roll_d20(FixedDice([a, b]), modifier, dc, mode).success
                    for a in range(1, 21)
                    for b in range(1, 21)
                ]
                assert chance(modifier, dc, mode) == min(99, max(1, round(sum(pairs) / 4)))
    # Never certain and never hopeless: a 1 always fails and a 20 always works.
    assert chance(30, 8) == 95 and chance(-30, 20) == 5
    assert chance(30, 8, "advantage") == 99 and chance(-30, 20, "disadvantage") == 1
    # What the die itself must show for a clean success, the skill counted in.
    assert (needed(2, 11), needed(-1, 14), needed(30, 8), needed(-30, 20)) == (9, 15, 2, 20)


def test_the_chance_on_a_choice_is_the_chance_its_roll_will_have() -> None:
    """A button's number and the roll behind it are worked out by the same code, from the
    hero as they stand: their skill, a threat's defence, a wound that makes it two dice."""
    state = fresh()
    hero = state.seats[0]

    def rolled_share(choice: PendingChoice) -> int:
        won = 0
        for a in range(1, 21):
            for b in range(1, 21):
                test = check(stat=choice.stat, difficulty=choice.difficulty, attack=choice.attack)
                won += resolve(state, hero, test, FixedDice([a, b, 1, 1, 1])).success
        return min(99, max(1, round(won / 4)))

    climb = PendingChoice(key="1", label="Climb", stat="agility", difficulty="hard")
    think = PendingChoice(key="2", label="Think", stat="wits", difficulty="routine")
    strike = PendingChoice(key="3", label="Strike", stat="might", difficulty="easy", attack=True)
    walk = PendingChoice(key="4", label="Walk on")
    assert choice_chance(state, hero, walk) is None  # not rolled for: it simply works
    assert (choice_chance(state, hero, think), choice_chance(state, hero, climb)) == (75, 55)
    for choice in (climb, think, strike):
        assert choice_chance(state, hero, choice) == rolled_share(choice), choice.label
    # With a threat in the scene, an attack is against its defence, not the step named.
    state.scene.threat = make_threat("the keeper, cornered", "tough")
    assert choice_chance(state, hero, strike) == chance(0, 13) == rolled_share(strike)
    # Wounded, a test of the body is the worse of two dice, and the button says so.
    hero.conditions.append("wounded")
    assert choice_chance(state, hero, climb) == chance(1, 14, "disadvantage") == 30
    assert choice_chance(state, hero, think) == 75
    for choice in (climb, think, strike):
        assert choice_chance(state, hero, choice) == rolled_share(choice), choice.label


def test_a_near_miss_works_and_pays_what_was_at_risk() -> None:
    """It moves the story on as a success does, and the cost lands as it would have on a
    failure: the clock and wounds keep their bite, and fewer turns go by with nothing won."""
    for risk, dice, paid in (
        ("harm", [8, 4], {"damage_taken": 4}),
        ("heavy_harm", [7, 9], {"damage_taken": 9}),
        ("time", [6], {"clock_ticks": 1}),
        ("trouble", [8], {"complication": True}),
        ("none", [8], {}),
    ):
        state = fresh()
        hero = state.seats[0]  # Wits +2 against 11: a 6, 7 or 8 is a miss by three or less
        res = resolve(state, hero, check(objective="lamp_faults", risk=risk), FixedDice(dice))
        assert res.outcome == "narrow" and res.success and res.echo == "success", risk
        assert res.progressed == "lamp_faults"
        assert res.cost is bool(paid)
        for field, value in paid.items():
            assert getattr(res, field) == value, (risk, field)
        apply(state, hero, res)
        assert state.chapters[0].objectives[0].done == 1 and state.turns_since_progress == 0
        assert hero.hp == 10 - res.damage_taken
    # One face lower and it is a failure: the same cost, and nothing won.
    state = fresh()
    hero = state.seats[0]
    lost = resolve(state, hero, check(objective="lamp_faults", risk="harm"), FixedDice([5, 4]))
    assert lost.outcome == "failure" and lost.progressed is None and lost.damage_taken == 4
    # A decision the story tracks is settled by a near miss as by any success.
    state = fresh()
    spared = resolve(state, state.seats[0], check(sets_flag="spared_brine"), FixedDice([7]))
    assert spared.outcome == "narrow" and spared.flag_set == "spared_brine"


def test_a_near_miss_in_a_fight_is_a_blow_landed_and_a_blow_taken() -> None:
    state = fresh()
    hero = state.seats[0]
    state.scene.threat = make_threat("the keeper, cornered", "tough")  # defence 13
    traded = resolve(state, hero, check(stat="might", attack=True), FixedDice([11, 4, 5]))
    assert traded.outcome == "narrow" and traded.fought
    assert (traded.damage_dealt, traded.damage_taken) == (4, 5)
    assert traded.extra_dice == {"damage_dealt": [4], "damage_taken": [5]}
    apply(state, hero, traded)
    assert state.scene.threat is not None and state.scene.threat.hp == 8 and hero.hp == 5


def test_only_a_save_made_on_its_mark_saves_a_life() -> None:
    """A near miss works at a cost. A last chance has nothing left to pay with."""
    for die, lives in ((13, True), (12, False), (10, False)):  # Spirit +1 against 14
        state = fresh()
        state.settings.permadeath = True
        hero = state.seats[0]
        hero.hp = 2
        res = resolve(state, hero, check(risk="heavy_harm"), FixedDice([2, 8, die]))
        assert res.death_save is not None and res.died is (not lives), die


def test_a_roll_is_told_in_plain_words_and_in_numbers_a_screen_can_draw() -> None:
    state = fresh()
    hero = state.seats[0]
    clean = resolve(state, hero, check(), FixedDice([16]))
    assert roll_numbers(clean) == {
        # What was tried, as the line of the roll says it; then the numbers.
        "what": "Search the keeper's desk",
        "stat": "Wits", "chance": 75, "rolled": 16, "rolled_text": "16", "needed": 9,
        "works_from": 6, "works": True, "verdict": "it works, cleanly",
    }  # fmt: skip
    close = resolve(state, hero, check(risk="time"), FixedDice([7]))
    assert (roll_numbers(close) or {})["verdict"] == "close: it works, at a cost"
    free = resolve(state, hero, check(), FixedDice([7]))
    assert (roll_numbers(free) or {})["verdict"] == "close: it works, only just"
    assert (
        roll_numbers(resolve(state, hero, check(stat=None, difficulty=None), FixedDice())) is None
    )
    assert [verdict(o) for o in ("critical", "success", "failure", "hard_failure", "fumble")] == [
        "a natural 20: it works, and better than hoped", "it works", "it fails",
        "it fails, badly", "a natural 1: it fails, and worse",
    ]  # fmt: skip
    assert rolled_words((16,), 16) == "16"
    assert rolled_words((3, 17), 17, "advantage") == "17 (the better of 3 and 17)"
    assert rolled_words((3, 17), 3, "disadvantage") == "3 (the worse of 3 and 17)"
    two = resolve(state, hero, check(mode="advantage"), FixedDice([3, 17]))
    numbers = roll_numbers(two)
    assert numbers is not None and numbers["chance"] == 94
    assert numbers["rolled_text"] == "17 (the better of 3 and 17)"
    # A legendary test on a weak skill: only the top face works, and the numbers say so.
    hero.stats["might"] = -1
    long_shot = resolve(state, hero, check(stat="might", difficulty="legendary"), FixedDice([19]))
    assert roll_numbers(long_shot) == {
        "what": "Search the keeper's desk",
        "stat": "Might", "chance": 15, "rolled": 19, "rolled_text": "19", "needed": 20,
        "works_from": 18, "works": True, "verdict": "close: it works, only just",
    }  # fmt: skip
    # What was tried, tidied: a referee's third person becomes a label's command, a long
    # one is cut at a word, and a verdict stands as a sentence.
    assert tried("Tries to pick the lock.") == "Pick the lock"
    assert tried("  she attempts to   slip past the guard ") == "Slip past the guard"
    assert tried("I try to slip past the guard") == "Slip past the guard"
    assert tried("I search the desk") == "Search the desk"  # never "i search", at a table
    assert tried("Inspect the lamp") == "Inspect the lamp"  # a word that begins with I is not "I"
    assert tried("Climb to the lamp room") == "Climb to the lamp room"
    assert tried("") == ""
    assert len(tried("word " * 40)) <= MAX_TRIED + 1 and tried("word " * 40).endswith("…")
    assert said("close: it works, at a cost") == "Close: it works, at a cost."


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
