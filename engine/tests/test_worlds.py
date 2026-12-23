"""The starter worlds: their public briefs, their hidden plans, and the tool that writes them."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from helpers import FixedDice, make_engine, make_router
from paracosm.admin import cli
from paracosm.admin import doctor as doctoring
from paracosm.app import Services
from paracosm.game.pacing import finale_room
from paracosm.game.planner import STANDARD_ARRAY, plan_request, plan_schema, turn_budget
from paracosm.game.spine import SHAPES, Spine
from paracosm.game.text import count_words
from paracosm.game.worlds import (
    BRIEF_STAMP,
    PLAN_META_FILE,
    PLAN_VERSION,
    World,
    WorldError,
    WorldLibrary,
    brief_digest,
    plan_stale,
    read_plan,
    read_plan_meta,
    write_plan,
)
from paracosm.llm.base import FakeLLM, LLMError, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_plan, fake_planner, fake_referee
from paracosm.paths import ENGINE_ROOT, PROMPTS_DIR, WORLDS_DIR
from paracosm.terminal import TerminalSession
from paracosm.tools.worldbuild import build_plans

STARTERS = ("glass-ledger", "hawthorn-door", "heron-nights", "karrow-ford", "saffron-gate",
            "silent-bell", "six-lights-below", "wither-hollow")  # fmt: skip


def briefs() -> WorldLibrary:
    library = WorldLibrary()
    library.load(WORLDS_DIR)
    return library


def planned(services: Services) -> tuple[WorldLibrary, Path]:
    """The starter worlds with scripted plans written to a data folder, as a deploy would."""
    library, spines_dir = briefs(), services.config.home / "worlds"
    results = build_plans(make_router(services), library, spines_dir, services.clock,
                          scripted=True, say=lambda line: None)  # fmt: skip
    assert [r.status for r in results] == ["planned"] * len(STARTERS)
    return library, spines_dir


# -- the public briefs ---------------------------------------------------------------------------


def test_there_are_eight_starter_worlds_one_for_each_story_shape() -> None:
    library = briefs()
    assert tuple(w.id for w in library.all()) == STARTERS
    assert sorted(w.shape for w in library.all()) == sorted(SHAPES)
    assert library.playable() == []  # a brief alone is not playable: its plan is not in the repo
    assert set(library.problems.values()) == {"no plan yet"}
    assert len({w.title for w in library.all()}) == len(STARTERS)
    assert len({w.emoji for w in library.all()}) == len(STARTERS)


@pytest.mark.parametrize("world_id", STARTERS)
def test_a_starter_world_is_ready_to_play_from_its_first_line(world_id: str) -> None:
    world = briefs().get(world_id)
    assert world is not None and world.rating == "PG-13"
    assert len(world.goal) <= 100, "must fit a pin"
    # What a new player reads before they choose: the kind of story, who they are in it,
    # what they must do and what is lost if they do not. A line of atmosphere told a
    # player in the live test nothing about what they were looking at.
    assert 1 <= len(world.genre.split()) <= 4 and world.genre == world.genre.lower()
    assert world.pitch.startswith("You "), "a description begins with who the player is"
    assert 2 <= world.pitch.count(". ") + 1 <= 3 and len(world.pitch) <= 230
    assert " or " in world.pitch or " before " in world.pitch, "it says what is at stake"
    assert world.goal.endswith(".") and world.stakes and world.tone and world.style
    assert world.clock is not None and 3 <= int(world.clock["steps"]) <= 5

    opening = world.opening
    assert 60 <= count_words(opening.narration) <= 90, count_words(opening.narration)
    assert opening.location and opening.situation and opening.picture
    assert "you" in opening.narration.lower().split()  # second person, like every scene
    rolled = [c for c in opening.choices if c.stat]
    free = [c for c in opening.choices if not c.stat]
    assert len(opening.choices) == 3 and len(rolled) == 2 and len(free) == 1
    assert len({c.stat for c in rolled}) == 2, "the two rolled choices suit different heroes"
    assert all(len(c.label) <= 40 and c.emoji for c in opening.choices), "labels fit a button"

    (objective,) = world.first_objectives
    assert all(c.objective == objective["id"] for c in rolled)  # both work toward the goal
    assert 2 <= int(objective["total"]) <= 3 and objective["lead"] and world.first_chapter_title

    # Six heroes, so that a table of six has a seat for everyone.
    assert len(world.cast) == 6 and len({h.name for h in world.cast}) == 6
    assert len({max(h.stats, key=lambda s: h.stats[s]) for h in world.cast[:4]}) == 4, (
        "the first four heroes have four different strengths"
    )
    assert len({max(h.stats, key=lambda s: h.stats[s]) for h in world.cast}) == 5, (
        "between the six, every strength is somebody's"
    )
    for hero in world.cast:
        assert sorted(hero.stats.values(), reverse=True) == list(STANDARD_ARRAY), hero.name
        assert hero.hp_max == 10 + hero.stats["might"] and hero.hp == hero.hp_max
        assert len(hero.inventory) == 2 and hero.concept and hero.look
    # Every rolled opening choice is something at least one ready hero is good at.
    assert all(any(h.stats[c.stat] >= 1 for h in world.cast) for c in rolled if c.stat)


def test_no_hidden_plan_is_kept_in_the_repository() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "--", str(ENGINE_ROOT)],
        capture_output=True, text=True, check=True, cwd=ENGINE_ROOT,
    ).stdout.split()  # fmt: skip
    assert tracked, "git lists no engine files: is the test running outside the repository?"
    assert [name for name in tracked if name.endswith(("spine.json", "plan-meta.json"))] == []
    assert not list(WORLDS_DIR.glob("**/spine.json"))


def test_the_planner_is_told_about_every_hero_and_the_fixed_shape() -> None:
    world = briefs().get("glass-ledger")
    assert world is not None
    request = plan_request(world, form="full", rating="PG-13", budget="starter_content",
                           timeout_s=60, meta={}, shape=world.shape)  # fmt: skip
    assert "Shape (fixed): heist" in request.user
    for hero in world.cast:
        assert f"{hero.name}, {hero.concept}" in request.user
    assert "must work for any of them" in request.user
    assert "stethoscope" not in request.user  # no plan may lean on one hero's belongings
    assert "Chapters to plan: 3 (they will run about 7, 9, 8 turns)" in request.user


def test_the_plan_writer_is_told_every_kind_of_story_and_what_a_romance_may_be() -> None:
    told = (PROMPTS_DIR / "planner.md").read_text(encoding="utf-8")
    (line,) = [row for row in told.splitlines() if row.startswith('"shape":')]
    # The same kinds the code knows, and no other: a plan names one of them.
    named = line.split(":", 2)[2].split(".")[0].replace(" or ", ", ")
    assert tuple(kind.strip() for kind in named.split(",")) == SHAPES
    assert plan_schema()["properties"]["shape"]["enum"] == list(SHAPES)
    assert ("quest" in SHAPES and "romance" in SHAPES) and len(SHAPES) == 8
    # A quest and a romance are said in a sentence each, since their names alone say little
    # of what the plan must hold.
    assert "A quest wins something from a guarded place and carries it back" in line
    assert "its two flags are choices about whom the hero lets close" in line
    assert "the goal the hero is given runs beside it" in line
    # Whoever may be loved: an adult, free to say no, there for any hero, and never two of
    # one kind. And nothing explicit, in a romance as anywhere.
    for rule in (
        'anyone the hero may come to love is in "people": an adult',
        "whose look says their age and whether they are a man or a woman",
        "free to say no",
        "drawn to the hero whoever the hero is",
        "Where there are two of them, one is a man and one is a woman.",
        "Nothing in a romance is explicit.",
    ):
        assert rule in line, rule
    # The two that ship are one of each.
    door, heron = briefs().get("hawthorn-door"), briefs().get("heron-nights")
    assert door is not None and heron is not None
    assert (door.shape, heron.shape) == ("quest", "romance")
    assert "never explicit" in heron.tone and heron.rating == "PG-13"


# -- hidden plans in the data folder -------------------------------------------------------------


def test_plans_are_written_to_the_data_folder_and_make_the_worlds_playable(
    services: Services,
) -> None:
    library, spines_dir = planned(services)
    assert [w.id for w in library.playable()] == list(STARTERS)
    assert services.config.home in spines_dir.parents and ENGINE_ROOT not in spines_dir.parents

    fresh = WorldLibrary()
    assert fresh.load(WORLDS_DIR, spines_dir) == len(STARTERS)
    assert len(fresh.playable()) == len(STARTERS) and fresh.problems == {}
    for world in fresh.all():
        spine = fresh.spine(world.id)
        assert spine is not None and spine.shape == world.shape  # the brief's shape wins
        assert [c.turn_limit for c in spine.chapters] == [7, 9, 8]
        assert spine.chapters[0].title == world.first_chapter_title
        assert spine.chapters[0].objectives[0].lead == world.first_objectives[0]["lead"]
        meta = read_plan_meta(spines_dir, world.id)
        assert meta["scripted"] is True and meta[BRIEF_STAMP] == brief_digest(world)

    live = WorldLibrary()  # a live game refuses stand-in plans
    live.load(WORLDS_DIR, spines_dir, allow_scripted=False)
    assert live.playable() == [] and "development only" in live.problems["silent-bell"]


def test_building_again_keeps_good_plans_unless_forced(services: Services) -> None:
    library, spines_dir = planned(services)
    router = make_router(services)
    said: list[str] = []
    again = build_plans(router, library, spines_dir, services.clock, say=said.append)
    assert {r.status for r in again} == {"kept"} and said == []
    forced = build_plans(router, library, spines_dir, services.clock, only=["silent-bell"],
                         force=True, say=said.append)  # fmt: skip
    assert [(r.world_id, r.status) for r in forced] == [("silent-bell", "planned")]
    assert len(said) == 1 and "3 chapters" in said[0]
    with pytest.raises(KeyError, match="no such world: atlantis"):
        build_plans(router, library, spines_dir, services.clock, only=["atlantis"])
    rows = services.db.query("SELECT budget FROM usage_ledger WHERE role = 'planner'")
    assert len(rows) == len(STARTERS) + 1 and {r["budget"] for r in rows} == {"starter_content"}


def test_building_a_plan_says_when_its_finale_would_decide_nothing_one_way(
    services: Services,
) -> None:
    """Such a plan plays, and its early choice is lived with. The maker is told, and how
    to have it written again."""

    def side_by_side(request: LLMRequest) -> dict[str, Any]:
        # Endings as they were written when both choices were put in the finale.
        plan = fake_planner(request)
        if "endings" in plan:
            plan["endings"][1]["when"] = [{"flag": "kept_her_secret", "value": True}]
        return plan

    model = FakeLLM({"planner": side_by_side}, name="fake")
    said: list[str] = []
    build_plans(make_router(services, {"fake": model}), briefs(), services.config.home / "w",
                services.clock, only=["silent-bell"], scripted=True, say=said.append)  # fmt: skip
    assert len(said) == 2 and "a choice where chapter 1 closes, 4 places" in said[0]
    assert "its finale decides nothing when the early choice goes one way" in said[1]
    assert "`paracosm worlds build silent-bell --force` writes it again" in said[1]
    said.clear()
    build_plans(make_router(services), briefs(), services.config.home / "w2", services.clock,
                only=["silent-bell"], scripted=True, say=said.append)  # fmt: skip
    assert len(said) == 1  # a plan as it is asked for: nothing more to say


def age(spines_dir: Path, world_id: str, version: int | None, scripted: bool = True) -> None:
    """Make a stored plan look as if an older version of the game had written it."""
    path = spines_dir / world_id / "plan-meta.json"
    meta = json.loads(path.read_text())
    meta["scripted"] = scripted
    if version is None:
        meta.pop("version", None)  # written before plans carried a version at all
    else:
        meta["version"] = version
    path.write_text(json.dumps(meta))


def test_plans_written_for_an_older_version_of_the_game_are_written_again_when_asked(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    """What an update fixes in how a story is planned (who its people are, what a label
    may give away) reaches a player only through a new plan. An old plan still plays."""
    library, spines_dir = planned(services)
    assert read_plan_meta(spines_dir, "silent-bell")["version"] == PLAN_VERSION
    assert not any(plan_stale(spines_dir, world_id) for world_id in STARTERS)
    age(spines_dir, "silent-bell", None)
    age(spines_dir, "karrow-ford", PLAN_VERSION - 1, scripted=False)
    assert plan_stale(spines_dir, "silent-bell") and plan_stale(spines_dir, "karrow-ford")
    assert not plan_stale(spines_dir, "glass-ledger")
    assert not plan_stale(spines_dir, "nowhere")  # no plan is not an old plan

    fresh = WorldLibrary()
    assert fresh.load(WORLDS_DIR, spines_dir) == len(STARTERS) and len(fresh.playable()) == len(
        STARTERS
    )  # they play
    checks = doctoring.Doctor(services, fresh, env={}).run()
    (old,) = [c for c in checks if c.name == "starter plans"]
    assert old.status == doctoring.WARN and "2 were written for an older version" in old.detail
    assert "karrow-ford, silent-bell" in old.detail and "worlds build --stale" in old.detail
    code, out = run_cli(services, capsys, "worlds")
    line = next(row for row in out.splitlines() if row.startswith("karrow-ford"))
    assert code == 0 and "written for an older version of the game" in line

    router = make_router(services)
    said: list[str] = []
    kept = build_plans(router, library, spines_dir, services.clock, say=said.append)
    assert {r.status for r in kept} == {"kept"} and said == []  # not unless asked
    again = build_plans(router, library, spines_dir, services.clock, stale=True, say=said.append)
    rewritten = sorted(r.world_id for r in again if r.status == "planned")
    assert rewritten == ["karrow-ford", "silent-bell"]
    assert sum(r.status == "kept" for r in again) == len(STARTERS) - 2
    assert not any(plan_stale(spines_dir, world_id) for world_id in STARTERS)
    checks = doctoring.Doctor(services, library, env={}).run()
    assert not [c for c in checks if c.name == "starter plans"]

    age(spines_dir, "wither-hollow", 1)
    code, out = run_cli(services, capsys, "worlds", "build", "--stale", "--fake-llm")
    assert code == 0 and out.count("planned by fake") == 1
    assert "wither-hollow        planned by fake" in out


def test_a_plan_stamped_before_the_fingerprint_changed_is_not_said_to_have_a_changed_brief(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    """What a fingerprint covers has changed twice: how a choice is marked left it, and
    then how a story is drawn. Each time every fingerprint changed with it. A plan stamped
    the old way is kept under the old name and is not judged by the new one, so nobody is
    told to pay for six plans again over something no plan depends on."""
    library, spines_dir = planned(services)

    def stamp(world_id: str, **note: str) -> None:
        path = spines_dir / world_id / PLAN_META_FILE
        meta = json.loads(path.read_text(encoding="utf-8"))
        for name in ("brief", "brief2", BRIEF_STAMP):
            meta.pop(name, None)
        path.write_text(json.dumps({**meta, **note, "scripted": False}), encoding="utf-8")

    glass = library.get("glass-ledger")
    assert glass is not None
    stamp("silent-bell", brief2="0123456789abcdef")  # as a game installed yesterday has it
    stamp("wither-hollow", brief="0123456789abcdef")  # and one installed last week
    stamp("glass-ledger", **{BRIEF_STAMP: brief_digest(glass)})  # stamped today, unchanged
    stamp("karrow-ford", **{BRIEF_STAMP: "0123456789abcdef"})  # a brief that did change
    code, out = run_cli(services, capsys, "worlds")
    rows = {row.split()[0]: row for row in out.splitlines() if row.split()[:1]}
    assert code == 0
    for unchanged in ("silent-bell", "wither-hollow", "glass-ledger"):
        assert "the brief has changed" not in rows[unchanged], unchanged
    assert "(the brief has changed since: consider --force)" in rows["karrow-ford"]


def _planner(answer: Any) -> dict[str, FakeLLM]:
    return {
        "fake": FakeLLM({"referee": fake_referee, "narrator": fake_narrator, "planner": answer})
    }


def test_a_plan_that_fails_its_checks_is_not_stored(services: Services) -> None:
    def thin(request: LLMRequest) -> dict[str, Any]:
        plan = fake_plan(request)
        plan["chapters"] = plan["chapters"][:1]  # a plan that cannot carry a story to an ending
        return plan

    def down(request: LLMRequest) -> dict[str, Any]:
        raise LLMError("server", "the planner is down")

    library, spines_dir = briefs(), services.config.home / "worlds"
    for planner, why in ((thin, "1 chapters where 3 were asked for"), (down, "no model answered")):
        said: list[str] = []
        results = build_plans(make_router(services, _planner(planner)), library, spines_dir,
                              services.clock, only=["karrow-ford"], say=said.append)  # fmt: skip
        assert [r.status for r in results] == ["failed"] and why in results[0].detail
        assert "FAILED" in said[0] and not (spines_dir / "karrow-ford").exists()
    assert library.playable() == []


def test_a_stored_plan_that_no_longer_fits_its_brief_is_not_played(services: Services) -> None:
    library, spines_dir = planned(services)
    world = library.get("wither-hollow")
    spine = library.spine("wither-hollow")
    assert world is not None and spine is not None

    other_opening = [{"id": "ghosts", "label": "ghosts", "total": 2}]
    edited = World(**{**vars(world), "first_objectives": other_opening})
    plan, why = read_plan(spines_dir, edited)
    assert (
        plan is None and "opens with ['house_secrets'] but the brief opens with ['ghosts']" in why
    )
    with pytest.raises(WorldError, match="opens with"):
        write_plan(spines_dir, edited, spine, model="x", scripted=False, planned_at="now")

    path = spines_dir / "wither-hollow" / "spine.json"
    broken = json.loads(path.read_text())
    broken["endings"] = []
    path.write_text(json.dumps(broken))
    assert read_plan(spines_dir, world) == (
        None,
        "the plan is not playable: a spine needs at least one ending",
    )
    path.write_text("{ not json")
    assert read_plan(spines_dir, world)[1] == "the plan file cannot be read: JSONDecodeError"
    reloaded = WorldLibrary()
    reloaded.load(WORLDS_DIR, spines_dir)
    assert (
        "wither-hollow" not in [w.id for w in reloaded.playable()]
        and len(reloaded.playable()) == len(STARTERS) - 1
    )


def test_a_world_folder_must_carry_its_own_id(tmp_path: Path) -> None:
    source = (WORLDS_DIR / "silent-bell" / "world.toml").read_text(encoding="utf-8")
    (tmp_path / "wrong-name").mkdir()
    (tmp_path / "wrong-name" / "world.toml").write_text(source, encoding="utf-8")
    with pytest.raises(WorldError, match="must match its folder name"):
        WorldLibrary().load(tmp_path)


# -- playing them --------------------------------------------------------------------------------


@pytest.mark.parametrize("world_id", STARTERS)
@pytest.mark.parametrize("form", ["short", "full"])
def test_every_starter_world_plays_to_an_ending_as_any_of_its_heroes(
    services: Services, world_id: str, form: str
) -> None:
    library, _ = planned(services)
    world = library.get(world_id)
    assert world is not None
    for index, hero in enumerate(world.cast):
        engine = make_engine(services, worlds=library, dice=FixedDice(seed=index))
        engine.story_form = lambda player, form=form: form
        session = TerminalSession(services, engine, io.StringIO(), who=f"{world_id}-{form}-{index}")
        session.start(world_id)
        opening = session.deliverer.last
        assert opening is not None and opening.kind == "scene"
        assert world.goal in str(opening.extra.get("goal_line"))
        assert opening.status_line.startswith("Chapter 1 of 3 · 0 of ")
        assert [c.key for c in opening.choices] == ["1", "2", "3", "cast"]
        if index:
            session.send("4")  # "Play someone else"
            session.send(str(index + 1))
        for step in range(60):
            if session.ended():
                break
            session.send("2" if step % 3 == 1 else "1")
        state = session.state()
        assert state is not None and state.ended, f"{world_id}/{form}/{hero.name}: no ending"
        assert state.seats[0].name == hero.name
        assert state.turn <= turn_budget(form) + finale_room(state)
        ending = session.deliverer.replies[-1]
        assert ending.kind == "ending" and ending.extra.get("title")


# -- the command ---------------------------------------------------------------------------------


def run_cli(services: Services, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    parser = cli.build_parser()
    parsed = parser.parse_args(list(args))
    code = parsed.func(parsed, services)
    return code, capsys.readouterr().out


def test_the_worlds_command_lists_and_builds(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run_cli(services, capsys, "worlds")
    assert code == 0 and out.count("NOT PLAYABLE: no plan yet") == len(STARTERS)

    code, out = run_cli(services, capsys, "worlds", "build", "silent-bell", "--fake-llm")
    assert code == 0 and (
        "silent-bell          planned by fake: 3 chapters, 3 endings, a choice where "
        "chapter 1 closes, 4 places" in out
    )
    assert out.count("NOT PLAYABLE") == len(STARTERS) - 1 and "SCRIPTED: development only" in out

    code, out = run_cli(services, capsys, "worlds", "build", "--fake-llm")
    assert (
        code == 0
        and out.count("planned by fake") == len(STARTERS) - 1
        and "NOT PLAYABLE" not in out
    )
    assert (
        Spine.from_json(
            json.loads((services.config.home / "worlds" / "karrow-ford" / "spine.json").read_text())
        ).shape
        == "siege"
    )

    code, _ = run_cli(services, capsys, "worlds", "build", "nowhere", "--fake-llm")
    assert code == 2
    assert len(cli.build_engine(services, fake=True).worlds.playable()) == len(STARTERS)
