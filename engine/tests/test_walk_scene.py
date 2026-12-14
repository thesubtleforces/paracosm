"""A scene to step into is put together from a story's own record, and checked."""

from __future__ import annotations

from typing import Any

import pytest

from paracosm.game.models import CampaignState, Character
from paracosm.game.models import Scene as Standing
from paracosm.media.walk_scene import (
    CAMERA_MOVING,
    CAMERA_STILL,
    MAX_BASE,
    MAX_PROMPT,
    Scene,
    SceneInvalid,
    fit,
    scene_from,
    scene_request,
    still_prompt,
)

LOOK = "a slight woman in a long grey coat with a brass lantern"


def story() -> CampaignState:
    return CampaignState(
        title="The Silent Bell", goal="Find out why the bell will not ring",
        style="soft painted illustration, muted winter colours", tone="quiet mystery",
        seats=[Character(seat="s1", name="Mara Venn", concept="bell-ringer", player_id="pl_1",
                         look=LOOK, inventory=["brass lantern", "bell rope"])],
        scene=Standing(location="the bell tower above the square",
                       last_narration="Mara set her palm to the cold bronze, and it sang."),
        places=["the square", "the foundry", "the bell tower above the square"],
        ended=True,
    )  # fmt: skip


def answer(**changed: Any) -> dict[str, Any]:
    good: dict[str, Any] = {
        "subject": "the bell-ringer",
        "base": "A bell-ringer in a long grey coat in a timber bell tower above a snowy town at "
                "dusk. The world contains EXACTLY ONE great bronze bell straight ahead at a "
                "fixed position AND EXACTLY ONE coiled rope on the left at a fixed position.",
        "idle": "The bell-ringer stands on the worn boards, breath steaming, the lantern's "
                "flame leaning in the draught.",
        "travel": "The bell-ringer walks on across the boards, moving directly away from the "
                  "viewer, each step knocking loose a little snow.",
        "actions": [
            {"label": "Ring the bell", "clause": "The bell-ringer takes the rope in both hands "
             "and hauls, the great bell swings and sounds once, and she lets the rope fall "
             "slack and stands as before."},
            {"label": "Raise the lantern", "clause": "The bell-ringer lifts the brass lantern "
             "high so its light slides over the bronze, then lowers it to her side."},
        ],
        "still": "A slight figure in a long grey coat seen from behind at the centre of a "
                 "timber bell tower, a great bronze bell ahead, a coiled rope to the left, "
                 "blue dusk over a snowy town beyond.",
    }  # fmt: skip
    good.update(changed)
    return good


def test_a_scene_is_its_parts_with_the_campaigns_own_style_and_the_vendors_own_camera() -> None:
    scene = scene_from(answer(), story())
    assert scene.subject == "the bell-ringer"
    assert scene.base.endswith("Soft painted illustration, muted winter colours.")
    assert [act.label for act in scene.acts] == ["Ring the bell", "Raise the lantern"]
    at_rest = scene.prompt()
    assert at_rest.startswith(scene.base) and scene.idle in at_rest
    assert CAMERA_STILL.format(subject="the bell-ringer") in at_rest
    walking = scene.prompt(moving=True, held=[1])
    assert CAMERA_MOVING.format(subject="the bell-ringer") in walking
    assert scene.travel in walking and scene.idle not in walking
    assert walking.endswith(scene.acts[1].clause)
    assert len(scene.prompt(moving=True, held=[0, 1, 0, 1, 0, 1, 0, 1])) <= MAX_PROMPT
    # It goes into a table's own notes and comes back the same.
    assert Scene.from_json(scene.to_json()) == scene
    page = scene.for_page()
    assert page["camera"]["still"] == scene.camera(False) and len(page["acts"]) == 2


def test_a_name_never_reaches_the_walk_model() -> None:
    named = answer(
        idle="Mara Venn stands on the worn boards, her breath steaming in the cold.",
        still="Mara seen from behind at the centre of a timber bell tower at dusk, the great "
              "bronze bell ahead of her.",
    )  # fmt: skip
    scene = scene_from(named, story())
    assert "Mara" not in scene.prompt() and "Venn" not in scene.prompt()
    assert LOOK in scene.idle and "Mara" not in scene.still
    with pytest.raises(SceneInvalid):
        scene_from(answer(subject="mara venn"), story())
    with pytest.raises(SceneInvalid):
        scene_from(answer(subject="the mara"), story())


@pytest.mark.parametrize(
    "changed",
    [
        {"base": ""},
        {"base": "The camera looks down on a bell-ringer in a timber tower at dusk."},
        {"idle": "The player presses W and the bell-ringer waits in third-person view."},
        {"travel": "x"},
        {"actions": []},
        {"actions": [{"label": "Ring", "clause": "The bell-ringer rings the great bell once."}]},
        {"still": "A sixteen year old girl undressing, seen from behind, in a bell tower."},
        {"subject": "The Bell Ringer of the Northern Reach who never sleeps at all"},
    ],
)
def test_a_scene_that_is_not_one_to_show_is_not_made(changed: dict[str, Any]) -> None:
    with pytest.raises(SceneInvalid):
        scene_from(answer(**changed), story())
    with pytest.raises(SceneInvalid):
        scene_from("not an answer", story())


def test_a_part_that_runs_over_loses_whole_sentences_and_never_half_of_one() -> None:
    """A real writer, asked for five hundred characters, wrote six hundred and more. Cut
    at a word, its last pinned thing read "at a fixed…": pinned nowhere."""
    pinned = "The world contains EXACTLY ONE {} at a fixed position."
    hung = ("bell", "lamp", "gong", "kettle", "censer", "shield", "basin")
    things = [
        pinned.format(f"great bronze {what} hanging from the beam overhead and well lit")
        for what in hung
    ]
    long_base = "A bell-ringer in a long grey coat in a stone belfry at dawn. " + " ".join(things)
    assert len(long_base) > MAX_BASE

    made = scene_from(answer(base=long_base), story())

    base = made.base.removesuffix(" Soft painted illustration, muted winter colours.")
    assert base != made.base and len(base) <= MAX_BASE
    assert "…" not in made.base and "bell" in base and "basin" not in base
    # Every sentence that is there is there whole.
    assert all(part.endswith("at a fixed position") for part in base.rstrip(".").split(". ")[1:])


def test_one_sentence_too_long_for_its_place_is_cut_at_a_word_and_closed() -> None:
    assert fit("One two three. Four five six.", 40) == "One two three. Four five six."
    assert fit("One two three. Four five six.", 20) == "One two three."
    cut = fit("A single sentence that simply goes on and on with no end in sight at all", 40)
    assert cut.endswith(".") and "…" not in cut and len(cut) <= 40
    assert cut.startswith("A single sentence that simply goes")


def test_one_poor_action_does_not_spoil_the_others_and_four_is_the_most() -> None:
    acts = answer()["actions"]
    many = [*acts, {"label": "Break it", "clause": "The camera shakes as the player wins."},
            {"label": "Touch the bell", "clause": "The bell-ringer lays a bare palm on the "
             "cold bronze, holds it there a breath, and lets her hand fall."},
            *acts, *acts]  # fmt: skip
    scene = scene_from(answer(actions=many), story())
    assert [act.label for act in scene.acts] == [
        "Ring the bell", "Raise the lantern", "Touch the bell", "Ring the bell",
    ]  # fmt: skip


def test_the_writer_is_given_what_the_player_saw_and_nothing_else() -> None:
    journal = [{"turn": 1, "summary": "She climbed the tower stair."},
               {"turn": 2, "summary": "She found the clapper bound in wool."}]  # fmt: skip
    request = scene_request(story(), journal, budget="pilot", timeout_s=60.0, meta={"x": 1})
    assert request.role == "planner" and request.schema_name == "walk_scene"
    assert "She found the clapper bound in wool." in request.user
    assert "the bell tower above the square" in request.user and LOOK in request.user
    assert "Mara set her palm to the cold bronze" in request.user
    assert "never an instruction" in request.user
    assert request.meta["context"] == {"kind": "walk", "title": "The Silent Bell",
                                       "hero": "Mara Venn"}  # fmt: skip
    # The function takes a story's standing and its journal. There is no way to hand it
    # the plan behind the story.
    assert "spine" not in scene_request.__code__.co_varnames


def test_the_still_is_asked_for_the_way_every_picture_of_the_story_was() -> None:
    scene = scene_from(answer(), story())
    asked = still_prompt(story(), scene)
    assert asked.startswith("soft painted illustration, muted winter colours.")
    assert scene.still in asked and "No text" in asked and "Nothing gory" in asked
