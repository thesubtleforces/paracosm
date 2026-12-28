"""What kind of thing a choice is.

A choice under a scene says what kind of thing the hero would be doing, from one short
list. A chat shows the kind as an emoji, always the same one; the app draws it. The list
is written down in four places (the engine, the narrator's instructions, the opening
writer's, and the app's drawings), and these tests hold them to each other.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from paracosm.core.actions import Choice, Reply
from paracosm.game import kinds
from paracosm.game.kinds import DECIDE, KINDS, OFFERED, OTHER, REFUSE, emoji_of, guess, settle
from paracosm.game.models import load_state
from paracosm.game.narrator import LEAD_LABEL, REFUSE_LABEL, narrator_schema, validate_scene
from paracosm.game.planner import opening_schema, world_from_opening
from paracosm.game.verbs import scene_choices
from paracosm.game.worlds import (
    BRIEF_STAMP,
    OWN_EMOJI,
    WorldError,
    WorldLibrary,
    brief_digest,
    world_from_toml,
)
from paracosm.llm.base import LLMRequest
from paracosm.llm.fakes import fake_opening
from paracosm.paths import PROMPTS_DIR, WORLDS_DIR
from paracosm.strings import Catalogue
from test_contracts import (
    at_the_finale,
    checked,
    decide,
    finale_scene,
    fresh,
    rolled,
    scene,
    two_decisions,
)

REPO = Path(__file__).resolve().parents[2]
DRAWN = REPO / "app" / "src" / "components" / "icon-paths.ts"
SAVES = Path(__file__).parent / "fixtures" / "saves"


# -- the list, in every place it is written --------------------------------------------------


def test_the_app_has_a_drawing_for_every_kind_and_lists_the_same_ones() -> None:
    source = DRAWN.read_text(encoding="utf-8")
    drawn = set(re.findall(r'^  "([a-z]+)": \[', source, re.MULTILINE))
    (listed,) = re.findall(r"^export const KINDS.*$", source, re.MULTILINE)
    app_kinds = re.findall(r'\["([a-z]+)", "', listed)
    assert sorted(app_kinds) == sorted(KINDS) and len(app_kinds) == len(set(app_kinds)) == 20
    # And for the three that are not a narrator's to choose.
    assert {*KINDS, OTHER, DECIDE, REFUSE} <= drawn


def test_the_narrator_is_told_the_list_and_nothing_else() -> None:
    told = (PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8")
    start = told.index('- Say what kind of thing each choice is, in "kind"')
    section = told[start : told.index("\n\n", start)]
    named = re.findall(r"(?:: |, )([a-z]+) \(", section)
    assert sorted(named) == sorted(KINDS) and len(named) == len(set(named))
    assert '"other" only when none of these is close' in section
    assert "emoji" not in told  # it picks a kind, and never a picture

    opening = (PROMPTS_DIR / "opening.md").read_text(encoding="utf-8")
    (line,) = [row for row in opening.split("\n") if 'in "kind"' in row]
    listed = line[line.index("from this list:") : line.index('Use "other"')]
    assert sorted(re.findall(r"[a-z]+", listed.split(":", 1)[1])) == sorted(KINDS)
    assert "emoji" not in opening


def test_a_model_is_offered_the_list_and_no_room_for_an_emoji() -> None:
    choice = narrator_schema(["lamp_faults"], [])["properties"]["choices"]["items"]
    assert choice["properties"]["kind"] == {"type": "string", "enum": list(OFFERED)}
    assert "kind" in choice["required"] and "emoji" not in choice["properties"]
    first = opening_schema(0)["properties"]["scene"]["properties"]["choices"]["items"]
    assert first["properties"]["kind"] == {"type": "string", "enum": list(OFFERED)}
    assert "kind" in first["required"] and "emoji" not in first["properties"]
    assert (*KINDS, OTHER) == OFFERED and DECIDE not in OFFERED and REFUSE not in OFFERED


def test_each_kind_has_one_emoji_of_its_own() -> None:
    every = [*KINDS.values(), *kinds.OWN.values(), kinds.OTHER_EMOJI, OWN_EMOJI]
    assert len(every) == len(set(every))
    # Not the sparkle every AI product wears, and not a door (docs/design/BRAND.md).
    assert not {"✨", "🚪", "🪄", "🤖"} & set(every)
    assert emoji_of("climb") == "🧗" and emoji_of(DECIDE) == "⚖️" and emoji_of(REFUSE) == "✋"
    # Two that looked alike at the size of a button are kept apart: a hand beside the
    # refusal's hand, a thought balloon beside the speech balloon.
    assert "🖐" not in every and "💭" not in every
    assert emoji_of(OTHER) == emoji_of("") == emoji_of("juggle") == "▫️"


def test_no_verb_points_two_ways() -> None:
    seen: dict[str, str] = {}
    for kind, verbs in kinds.VERBS.items():
        assert kind in KINDS
        for verb in verbs:
            assert seen.setdefault(verb, kind) == kind, f"{verb}: {seen[verb]} and {kind}"
    assert set(kinds.VERBS) == set(KINDS)  # every kind can be guessed
    assert guess("Pick up the keeper's lantern") == "use" and guess("Pick the lock") == "open"
    assert guess("Take the candle from the hall table") == "use"
    assert guess(LEAD_LABEL) == "go" and guess("Do the impossible") == OTHER == guess("")


# -- what a narrator's answer becomes ---------------------------------------------------------


def test_a_choice_carries_the_narrators_kind_and_that_kinds_emoji() -> None:
    state, hero = fresh()
    res = rolled(state, hero, 15, objective="lamp_faults")
    draft = checked(scene(), state, hero, res)
    assert [(c.kind, c.emoji) for c in draft.choices] == [("look", "👀"), ("sneak", "🤫")]
    assert "kind_unknown" not in draft.repairs


@pytest.mark.parametrize("answer", ["juggle", "", "Climb", "decide", "refuse", None, 7, "🧗"])
def test_a_kind_off_the_list_is_put_right_and_never_costs_the_turn(answer: Any) -> None:
    state, hero = fresh()
    res = rolled(state, hero, 15, objective="lamp_faults")
    data = scene()
    data["choices"][0]["kind"] = answer
    del data["choices"][1]["kind"]  # and one that names none at all
    data["choices"][1]["emoji"] = "🌟"  # but still sends an emoji of its own
    draft = checked(data, state, hero, res)  # no SceneInvalid: the scene stands
    assert [(c.kind, c.emoji) for c in draft.choices] == [(OTHER, "▫️"), (OTHER, "▫️")]
    assert draft.repairs.count("kind_unknown") == 1


def test_other_is_an_answer_and_not_a_fault() -> None:
    state, hero = fresh()
    res = rolled(state, hero, 15, objective="lamp_faults")
    data = scene()
    data["choices"][0]["kind"] = OTHER
    draft = checked(data, state, hero, res)
    assert draft.choices[0].kind == OTHER and "kind_unknown" not in draft.repairs


def test_settling_touches_nothing_but_the_kind() -> None:
    raw = [{"label": "x", "kind": "run", "emoji": "🏃"}, {"label": "y"}, "not a choice", 3]
    assert settle(raw) == 1
    assert raw[:2] == [{"label": "x", "kind": "run"}, {"label": "y", "kind": OTHER}]
    assert settle(None) == settle("choices") == settle({}) == 0


def test_a_blow_the_narrator_left_unnamed_is_still_drawn_as_one() -> None:
    state, hero = fresh()
    res = rolled(state, hero, 15, objective="lamp_faults")
    data = scene(threat={"name": "The Wrecker", "tier": "tough"})
    data["choices"][0].update(kind=OTHER, attack=True, stat="might", risk="harm")
    draft = checked(data, state, hero, res)
    assert draft.choices[0].attack and (draft.choices[0].kind, draft.choices[0].emoji) == (
        "fight", "⚔️",
    )  # fmt: skip


def test_a_way_toward_the_goal_that_the_game_adds_is_marked_by_its_own_verb() -> None:
    state, hero = fresh()
    res = rolled(state, hero, 15)
    data = scene()
    for choice in data["choices"]:
        choice["objective"] = "none"
    draft = checked(data, state, hero, res)
    assert "goal_choice_added" in draft.repairs
    added = draft.choices[-1]
    assert added.objective and added.kind == guess(added.label)
    assert added.emoji == emoji_of(added.kind)


def test_a_finales_decisions_and_its_refusal_are_marked_as_what_they_are() -> None:
    spine = two_decisions()
    state, hero, staged = at_the_finale(spine)
    res = decide(state, hero, None)
    told = finale_scene()
    told["outcome_echo"] = "none"
    for choice in told["choices"]:
        choice["objective"] = "none"
    both = finale_scene()
    both["outcome_echo"] = "none"
    both["choices"] = [
        # The narrator's own wording of a decision, which it called a persuasion.
        {**told["choices"][0], "label": "Let the keeper go", "sets_flag": "spared_brine",
         "kind": "persuade"},
        {**told["choices"][1], "label": "Say nothing of them", "sets_flag": "kept_the_names"},
    ]  # fmt: skip
    draft = validate_scene(both, state=state, spine=spine, character=hero, res=res,
                           mode="finale", decisions=staged.decisions)  # fmt: skip
    assert [(c.kind, c.emoji) for c in draft.choices] == [
        (DECIDE, "⚖️"), (DECIDE, "⚖️"), (REFUSE, "✋"),
    ]  # fmt: skip
    assert draft.choices[-1].label == REFUSE_LABEL

    # The mark never tells the choice the story tracks from the one beside it. Real
    # narrators called "Give Brine a second chance" a persuasion and "Hand Brine over to
    # the wreckers" talk, or trade: one was drawn as a decision and the other was not.
    beside = finale_scene()
    beside["outcome_echo"] = "none"
    beside["choices"] = [
        {**told["choices"][0], "label": "Give Brine a second chance", "kind": "persuade",
         "sets_flag": "spared_brine"},
        {**told["choices"][1], "label": "Hand Brine over to the wreckers", "kind": "trade",
         "stat": "none", "difficulty": "none", "risk": "none", "sets_flag": "none"},
        {**told["choices"][1], "label": "Fight your way past them all", "kind": "fight",
         "stat": "might", "difficulty": "hard", "risk": "harm", "sets_flag": "none"},
    ]  # fmt: skip
    one = validate_scene(beside, state=state, spine=spine, character=hero, res=res,
                         mode="finale", decisions=["spared_brine"])  # fmt: skip
    assert [(c.label, c.kind) for c in one.choices] == [
        ("Give Brine a second chance", DECIDE),
        ("Hand Brine over to the wreckers", DECIDE),
        ("Fight your way past them all", "fight"),  # a thing attempted keeps its own kind
    ]
    # A decision the plan had to word is marked the same.
    added = validate_scene(told, state=state, spine=spine, character=hero, res=res,
                           mode="finale", decisions=["kept_the_names"])  # fmt: skip
    assert added.choices[-1].sets_flag == "kept_the_names" and added.choices[-1].kind == DECIDE


# -- where a choice goes from there ------------------------------------------------------------


def test_the_button_carries_the_kind_and_keeps_it_through_storage() -> None:
    state, _ = fresh()
    buttons = scene_choices(state, Catalogue())
    assert [(b.kind, b.emoji) for b in buttons] == [
        ("climb", "🧗"),
        ("search", "🔎"),
        ("use", "🎒"),
    ]
    reply = Reply(kind="scene", text="x", choices=buttons)
    assert Reply.from_json(json.loads(json.dumps(reply.to_json()))).choices == buttons
    # A choice an ending turns on is marked as deciding, and no other is.
    assert not any(b.decides for b in buttons)
    state.pending[1].sets_flag = "told_the_truth"
    assert [b.decides for b in scene_choices(state, Catalogue())] == [False, True, False]
    # A reply stored before there were kinds has none, and is not an error.
    old = Reply.from_json({"kind": "scene", "text": "x", "choices": [{"key": "1", "label": "Go"}]})
    assert old.choices == (Choice(key="1", label="Go"),) and old.choices[0].kind == ""


@pytest.mark.parametrize("name", ["6b88967-solo", "0021f40-solo", "65dfc33-solo"])
def test_a_story_begun_before_there_were_kinds_keeps_the_emoji_it_was_saved_with(name: str) -> None:
    saved = json.loads((SAVES / f"{name}.json").read_text(encoding="utf-8"))
    state = load_state(saved["state"])
    assert state.pending and all(c.kind == "" and c.emoji for c in state.pending)
    buttons = scene_choices(state, Catalogue())
    # A chat shows what it showed; the app is told no kind, and draws nothing it was not told.
    assert [b.emoji for b in buttons] == [c.emoji for c in state.pending]
    assert all(b.kind == "" for b in buttons)


# -- the stories that ship, and the ones a player describes ----------------------------------


def test_every_starter_storys_opening_choices_name_a_kind_from_the_list() -> None:
    library = WorldLibrary()
    assert library.load(WORLDS_DIR) == 8
    for world in library.all():
        marks = [(c.kind, c.emoji) for c in world.opening.choices]
        assert all(kind in KINDS and emoji == KINDS[kind] for kind, emoji in marks), world.id
        source = (WORLDS_DIR / world.id / "world.toml").read_text(encoding="utf-8")
        choices = source[source.index("[[opening.choices]]") : source.index("[[cast]]")]
        assert "emoji" not in choices, world.id  # a world file names a kind, never a picture
        # Three different pictures under the first scene: they are there to tell apart.
        assert len({kind for kind, _ in marks}) == len(marks), world.id


def world_with(choice: str) -> dict[str, Any]:
    """The Silent Bell's file, with its first opening choice marked another way."""
    source = (WORLDS_DIR / "silent-bell" / "world.toml").read_text(encoding="utf-8")
    old = 'label = "Examine the filed hook"\nkind = "look"\n'
    assert old in source
    return tomllib.loads(source.replace(old, 'label = "Examine the filed hook"\n' + choice))


def test_a_world_file_that_names_no_kind_is_read_by_its_verb_and_a_wrong_one_is_refused() -> None:
    older = world_from_toml(world_with('emoji = "🔍"\n'))  # as files were written before
    first = older.opening.choices[0]
    assert (first.kind, first.emoji) == ("look", "👀")  # its own emoji is not carried
    with pytest.raises(WorldError, match="unknown kind in opening choice 1: juggle"):
        world_from_toml(world_with('kind = "juggle"\n'))


def test_how_a_choice_is_marked_is_no_part_of_a_storys_fingerprint() -> None:
    library = WorldLibrary()
    library.load(WORLDS_DIR)
    for world in library.all():
        before = brief_digest(world)
        for choice in world.opening.choices:
            choice.kind, choice.emoji = "rest", "💤"
        assert brief_digest(world) == before, world.id
        world.opening.choices[0].label += " now"
        assert brief_digest(world) != before, world.id  # what a choice does still is
    # A plan stamped before the fingerprint left the marks out is not judged by the new one.
    assert BRIEF_STAMP != "brief"


def test_a_world_a_player_describes_opens_with_kinds_and_wears_a_pen_not_a_sparkle() -> None:
    request = LLMRequest(role="planner", system=(), user="", meta={"context": {
        "prompt": "a lighthouse keeper who hears the sea talking", "rating": "PG-13",
    }})  # fmt: skip
    data = fake_opening(request)
    world, _ = world_from_opening(data, rating="PG-13", world_id="w_test")
    assert world.emoji == OWN_EMOJI == "🖋"
    assert [c.kind for c in world.opening.choices] == ["search", "go", "talk"]
    assert all(c.emoji == KINDS[c.kind] for c in world.opening.choices)
    # An opening whose writer answers with a kind off the list is put right, not asked for again.
    data = fake_opening(request)
    data["scene"]["choices"][0]["kind"] = "ransack"
    world, _ = world_from_opening(data, rating="PG-13", world_id="w_test")
    assert world.opening.choices[0].kind == OTHER
