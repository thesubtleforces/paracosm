"""Write the hidden plans of the starter worlds.

A starter world's brief is public and lives in the repository: its pitch, its opening
scene, its ready heroes. Its plan is not. The plan is written by the planner model when
the game is deployed, checked like any other plan, and kept in the data folder beside
the player data. It is never committed, so reading the repository spoils nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from paracosm.clock import Clock
from paracosm.game.planner import PlanInvalid, plan_request, spine_from_plan
from paracosm.game.spine import Spine
from paracosm.game.worlds import World, WorldLibrary, plan_stale, write_plan
from paracosm.ids import JOB, new_id
from paracosm.llm.base import LLMError
from paracosm.llm.costs import BudgetExceeded
from paracosm.llm.roles import ModelRouter

PLAN_SECONDS = 180.0
PLAN_FORM = "full"  # planned at full length; a short story fits the same plan to fewer turns


@dataclass
class Built:
    world_id: str
    status: str  # planned | kept | failed
    detail: str = ""


def plan_world(
    router: ModelRouter, world: World, *, line: str, tier: str, tries: int = 2
) -> tuple[Spine, str]:
    """Ask the planner for one world's plan. Returns the checked plan and the model's name."""
    request = plan_request(
        world, form=PLAN_FORM, rating=world.rating, budget=line, timeout_s=PLAN_SECONDS,
        # A fresh id each time, so that every attempt's cost is its own line in the ledger.
        shape=world.shape, meta={"turn_id": f"worldbuild:{world.id}:{new_id(JOB)}"},
    )  # fmt: skip
    last = "no answer"
    for skip in range(min(tries, len(router.chain("planner", tier)))):
        result = router.call("planner", request, tier=tier, skip=skip)
        if result.refused:
            raise PlanInvalid("the planner declined this brief")
        try:
            return spine_from_plan(result.data, world, PLAN_FORM, shape=world.shape), result.model
        except PlanInvalid as bad:
            last = str(bad)
    raise PlanInvalid(last)


def build_plans(
    router: ModelRouter,
    library: WorldLibrary,
    spines_dir: Path,
    clock: Clock,
    *,
    only: Sequence[str] = (),
    force: bool = False,
    line: str = "starter_content",
    tier: str = "top",
    scripted: bool = False,
    say: Callable[[str], None] = print,
    parallel: int = 1,
    stale: bool = False,
) -> list[Built]:
    """Plan every starter world that has no usable plan yet (or all of them, with force).
    With ``stale``, also those whose plan was written for an older version of the game.

    ``parallel`` plans that many worlds at once. Each plan is one slow call to a model, so
    six side by side take about as long as one.
    """
    unknown = sorted(set(only) - {w.id for w in library.all()})
    if unknown:
        raise KeyError(f"no such world: {', '.join(unknown)}")
    results: list[Built] = []
    wanted: list[World] = []
    for world in library.all():
        if only and world.id not in only:
            continue
        outdated = stale and plan_stale(spines_dir, world.id)
        if not force and not outdated and library.spine(world.id) is not None:
            results.append(Built(world.id, "kept", "already planned"))
            continue
        wanted.append(world)

    def plan(world: World) -> tuple[Spine, str] | Exception:
        try:
            return plan_world(router, world, line=line, tier=tier)
        except (LLMError, PlanInvalid, BudgetExceeded) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=max(1, parallel), thread_name_prefix="plan") as pool:
        outcomes = list(pool.map(plan, wanted))
    for world, outcome in zip(wanted, outcomes, strict=True):
        if isinstance(outcome, Exception):
            results.append(Built(world.id, "failed", str(outcome)[:200]))
            say(f"{world.id:<20} FAILED  {str(outcome)[:120]}")
            continue
        spine, model = outcome
        stamp = datetime.fromtimestamp(clock.now(), tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        write_plan(spines_dir, world, spine, model=model, scripted=scripted, planned_at=stamp)
        library.add(world, spine)
        results.append(Built(world.id, "planned", model))
        early = next((flag for flag in spine.flags if flag.chapter), None)
        say(
            f"{world.id:<20} planned by {model}: {len(spine.chapters)} chapters, "
            f"{len(spine.endings)} endings, "
            + (f"a choice where chapter {early.chapter} closes" if early else "no choice put early")
            + (f", {len(spine.places)} places" if spine.places else ", no places for a map")
        )
        if not spine.finale_decides():
            # It plays, and its early choice is lived with. Written again, it may do better.
            say(
                f"{'':<20} its finale decides nothing when the early choice goes one way: "
                f"`paracosm worlds build {world.id} --force` writes it again"
            )
    return results
