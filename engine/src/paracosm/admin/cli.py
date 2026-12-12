"""The command line: ``python -m paracosm <command>``.

Destructive commands live here and nowhere else. Nothing a player can type in a chat
reaches them.
"""

from __future__ import annotations

import argparse
import csv
import random
import signal
import sys
import threading
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from paracosm import __version__
from paracosm.admin.alarms import Alarms
from paracosm.admin.flags import SWITCHES
from paracosm.admin.watchdog import ping_if_alive, sd_notify
from paracosm.app import Services, build_services
from paracosm.config import SEED_LINES, load_config
from paracosm.core.engine import Engine
from paracosm.core.jobs import JobRunner
from paracosm.core.scheduler import Scheduler
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.mechanics import Dice
from paracosm.game.worlds import WorldLibrary, brief_digest, read_plan_meta
from paracosm.llm.costs import BudgetLine
from paracosm.llm.registry import build_router
from paracosm.paths import WORLDS_DIR
from paracosm.telegram.client import Bot, BotAPI
from paracosm.telegram.deliver import TelegramDeliverer
from paracosm.telegram.frontend import TelegramFrontend
from paracosm.telegram.poller import Poller
from paracosm.telegram.sender import PacedSender
from paracosm.terminal import play

Command = Callable[[argparse.Namespace, Services], int]


def _money(value: float | None) -> str:
    return "—" if value is None else f"${value:,.2f}"


def _budget_row(line: BudgetLine) -> str:
    pct = "" if line.fraction is None else f"{line.fraction * 100:5.1f}%"
    return (
        f"{line.name:<16} {_money(line.limit):>9} {_money(line.spent):>9} "
        f"{_money(line.bundled):>9} {_money(line.remaining):>10} {pct:>7}"
    )


def _export_spend(svc: Services, path: Path) -> int:
    """Write every pre-launch ledger row to a CSV the treasury can book."""
    marks = ", ".join("?" for _ in SEED_LINES)
    rows = svc.db.query(
        "SELECT ts, budget, kind, role, model, tokens_in, tokens_out, tokens_cached, "
        "tokens_reasoning, cost_usd, bundled, note FROM usage_ledger "
        f"WHERE budget IN ({marks}) ORDER BY id",
        tuple(SEED_LINES),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["utc", "line", "kind", "role", "model", "tokens_in", "tokens_out", "tokens_cached",
             "tokens_reasoning", "cost_usd", "own_vendor_key", "note"]
        )  # fmt: skip
        for r in rows:
            stamp = datetime.fromtimestamp(r["ts"], tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            writer.writerow(
                [stamp, r["budget"], r["kind"], r["role"] or "", r["model"] or "", r["tokens_in"],
                 r["tokens_out"], r["tokens_cached"], r["tokens_reasoning"],
                 f"{r['cost_usd']:.6f}", r["bundled"], r["note"] or ""]
            )  # fmt: skip
    print(f"wrote {len(rows)} rows to {path}")
    return 0


def cmd_budget(args: argparse.Namespace, svc: Services) -> int:
    if args.action == "export":
        if args.line is None:
            print("usage: paracosm budget export <file.csv>", file=sys.stderr)
            return 2
        return _export_spend(svc, Path(args.line))
    if args.action == "add":
        if args.line is None or args.usd is None:
            print("usage: paracosm budget add <line> <usd> [--note TEXT]", file=sys.stderr)
            return 2
        svc.ledger.record(
            budget=args.line, kind="manual", cost_usd=float(args.usd), note=args.note or None
        )
    lines = {line.name: line for line in svc.ledger.lines()}
    header = f"{'line':<16} {'limit':>9} {'cash':>9} {'bundled':>9} {'remaining':>10} {'used':>7}"
    print("Pre-launch seed")
    print(header)
    for name in SEED_LINES:
        if name in lines:
            print(_budget_row(lines.pop(name)))
    print(_budget_row(svc.ledger.seed_total()))
    if lines:
        print("\nStanding lines (rolling 30 days)")
        print(header)
        for line in lines.values():
            print(_budget_row(line))
    return 0


def cmd_allow(args: argparse.Namespace, svc: Services) -> int:
    if args.action == "add":
        svc.identities.allow(args.platform, args.external_id, args.note)
    elif args.action == "remove":
        svc.identities.disallow(args.platform, args.external_id)
    rows = svc.identities.allowlist()
    if not rows:
        print("The allowlist is empty: in allowlist mode only the owner can play.")
    for platform, external_id, note in rows:
        print(f"{platform:<10} {external_id:<16} {note or ''}")
    return 0


def cmd_switch(args: argparse.Namespace, svc: Services) -> int:
    if args.name is not None:
        if args.value is None:
            print("usage: paracosm switch <name> on|off [--reason TEXT]", file=sys.stderr)
            return 2
        svc.switches.set(args.name, args.value == "on", reason=args.reason or "", by="cli")
    for name, value in svc.switches.all().items():
        print(f"{name:<18} {'on ' if value else 'off'}  {SWITCHES[name]}")
    return 0


def cmd_fixtures(args: argparse.Namespace, svc: Services) -> int:
    from paracosm.tools.fixtures import CANDIDATE_MODELS, record_anthropic, record_models

    if args.what == "anthropic":
        router = build_router(svc.ledger, svc.events)
        direct = record_anthropic(router.models, svc.ledger, timeout_s=args.timeout)
        if not direct:
            print(
                "no Claude model is on the direct route: set ANTHROPIC_API_KEY for this "
                "process and try again",
                file=sys.stderr,
            )
            return 2
        for name, usable, what in direct:
            print(f"{'ok  ' if usable else 'FAIL'} {name:<16} {what}")
        return 0 if all(usable for _, usable, _ in direct) else 1
    results = record_models(svc.ledger, args.models or CANDIDATE_MODELS, timeout_s=args.timeout)
    failed = [r.model for r in results if not r.ok]
    if failed:
        print("no usable answer from: " + ", ".join(failed), file=sys.stderr)
    return 1 if failed else 0


def cmd_models(args: argparse.Namespace, svc: Services) -> int:
    """Show which model plays which role, and by which route each one is reached."""
    from paracosm.llm.anthropic_adapter import AnthropicModel
    from paracosm.tools.fixtures import ping_models

    router = build_router(svc.ledger, svc.events)
    print(f"{'model':<16} {'route':<11} id")
    for name, model in router.models.items():
        if isinstance(model, AnthropicModel):
            route, detail = "direct", f"{model.model} (thinking {model.thinking}, {model.effort})"
        else:
            route = "local" if "127.0.0.1" in getattr(model, "url", "") else "openrouter"
            detail = (
                f"{getattr(model, 'model', '?')} (reasoning {getattr(model, 'reasoning', None)})"
            )
        print(f"{name:<16} {route:<11} {detail}")
    print()
    for role, tiers in router.routes.items():
        for tier, chain in tiers.items():
            print(f"{role:<9} {tier:<8} {' -> '.join(chain)}")
    if not args.ping:
        return 0
    print()
    failed = False
    for name, usable, what in ping_models(router.models, svc.ledger, timeout_s=args.timeout):
        failed = failed or not usable
        print(f"{'ok  ' if usable else 'FAIL'} {name:<16} {what}")
    return 1 if failed else 0


def load_library(svc: Services) -> WorldLibrary:
    """The starter worlds, each with its hidden plan if one has been written."""
    library = WorldLibrary()
    # A scripted stand-in plan is for development: a live game never plays one.
    library.load(WORLDS_DIR, svc.config.home / "worlds", allow_scripted=svc.config.env != "prod")
    return library


def build_engine(svc: Services, *, fake: bool, seed: int | None = None) -> Engine:
    """The engine with its models and worlds, as the service and the terminal both use it."""
    router = build_router(svc.ledger, svc.events, fake=fake)
    library = load_library(svc)
    if not library.playable() and svc.config.env != "prod":
        library.add(demo_world(), demo_spine())  # a built-in story for development
    dice = Dice(random.Random(seed)) if seed is not None else Dice()
    return Engine(svc, router, library, dice)


def cmd_desk(args: argparse.Namespace, svc: Services) -> int:
    """Read and answer what players have told the maker."""
    from paracosm.core.jobs import Jobs
    from paracosm.telegram.frontend import DESK_DELIVER_JOB, desk_card

    desk = svc.desk
    if args.action == "list":
        overdue = {item.id for item in desk.overdue()}
        items = desk.items(status=None if args.all else "open")
        for entry in items:
            mark = "LATE" if entry.id in overdue else "    "
            print(f"{mark} {entry.id}  {entry.kind:<8} {entry.status:<8} {entry.text[:70]}")
        if not items:
            print(svc.strings.t("desk.empty"))
        return 0
    item = desk.find(args.item or "")
    if item is None:
        print(svc.strings.t("desk.unknown"), file=sys.stderr)
        return 2
    if args.action == "show":
        print(desk_card(item))
        for author, text in desk.thread(item.id):
            print(f"\n[{author}] {text}")
    elif args.action == "close":
        desk.close(item.id)
        print(f"closed {item.id}")
    elif args.action == "reply":
        text = " ".join(args.text).strip()
        if not text:
            print("usage: paracosm desk reply <id> <your answer>", file=sys.stderr)
            return 2
        desk.reply(item.id, text)
        # The running bot delivers it: this process may not be the one talking to players.
        Jobs(svc.db, svc.clock).add(DESK_DELIVER_JOB)
        print(f"answered {item.id}; it will be delivered by the running game")
    return 0


def cmd_bakeoff(args: argparse.Namespace, svc: Services) -> int:
    """Give every candidate model the same work, or (--quick) check the model in use."""
    from paracosm.tools.bakeoff import (
        Bakeoff,
        Candidate,
        dry_run_candidates,
        load_candidates,
        regression_failures,
        render,
        versus_models,
    )

    if args.dry_run:
        candidates, judges = dry_run_candidates()
    else:
        candidates, judges = load_candidates(groups=args.groups)
        if args.quick:
            # The nightly check: only the model the game is really using, by its real route.
            router = build_router(svc.ledger, svc.events)
            name = router.chain("narrator")[0]
            candidates, judges = [Candidate(name, router.models[name], "everyday")], judges[:1]
        elif args.models:
            unknown = sorted(set(args.models) - {c.name for c in candidates})
            if unknown:
                print("no such candidate: " + ", ".join(unknown), file=sys.stderr)
                return 2
            candidates = [c for c in candidates if c.name in args.models]
    stamp = datetime.fromtimestamp(svc.clock.now(), tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.out or (svc.config.home / "bakeoff" / stamp)
    line = args.line or ("nightly" if args.quick else "bakeoff")
    run = Bakeoff(
        svc.ledger, candidates, judges, out_dir, line=line, workers=args.workers,
        versus=[] if args.dry_run else versus_models(),
    )  # fmt: skip
    summary = run.run(quick=args.quick, judge=not args.no_judge)
    print()
    print(render(summary))
    print(f"full results: {out_dir / 'results.json'}")
    if summary.get("stopped"):
        print(f"stopped early: {summary['stopped']}", file=sys.stderr)
        return 1
    if args.quick:
        failures = regression_failures(summary)
        for failure in failures:
            print(f"REGRESSION {failure}", file=sys.stderr)
        return 1 if failures else 0
    return 0


def cmd_worlds(args: argparse.Namespace, svc: Services) -> int:
    from paracosm.tools.worldbuild import build_plans

    library = load_library(svc)
    spines_dir = svc.config.home / "worlds"
    failed = False
    if args.action == "build":
        router = build_router(svc.ledger, svc.events, fake=args.fake_llm)
        try:
            results = build_plans(
                router, library, spines_dir, svc.clock, only=args.ids, force=args.force,
                line=args.line, tier=args.tier, scripted=args.fake_llm,
            )  # fmt: skip
        except KeyError as unknown:
            print(str(unknown).strip("'\""), file=sys.stderr)
            return 2
        failed = any(r.status == "failed" for r in results)
        library = load_library(svc)
    print(f"{'world':<20} {'shape':<8} {'heroes':>6}  plan")
    for world in library.all():
        if library.spine(world.id) is None:
            status = "NOT PLAYABLE: " + library.problems.get(world.id, "no plan yet")
        else:
            meta = read_plan_meta(spines_dir, world.id)
            status = f"ready ({meta.get('model', 'unknown model')}, {meta.get('planned_at', '?')})"
            if meta.get("scripted"):
                status += " SCRIPTED: development only"
            elif meta.get("brief") not in (None, brief_digest(world)):
                status += " (the brief has changed since: consider --force)"
        print(f"{world.id:<20} {world.shape:<8} {len(world.cast):>6}  {status}")
    if not library.all():
        print(f"no worlds found in {WORLDS_DIR}")
    return 1 if failed else 0


def job_runner(engine: Engine) -> JobRunner:
    """The background jobs the engine needs: for now, writing the rest of a story's plan."""
    return JobRunner(engine.jobs, engine.job_handlers(), on_failure=engine.stories.plan_failed)


def cmd_play(args: argparse.Namespace, svc: Services) -> int:
    engine = build_engine(svc, fake=args.fake_llm, seed=args.seed)
    if args.line:
        engine.spend_line = args.line
    lines = None
    if args.script is not None:
        lines = Path(args.script).read_text(encoding="utf-8").splitlines()
    runner = job_runner(engine)
    return play(
        svc, engine, world_id=args.world, lines=lines, out=sys.stdout, after_each=runner.run_due
    )


def cmd_run(args: argparse.Namespace, svc: Services) -> int:
    token = svc.config.bot_token
    if not token:
        print("PARACOSM_BOT_TOKEN is not set", file=sys.stderr)
        return 2
    client = BotAPI(token, svc.config.telegram_api_base)
    bot = Bot(client)
    engine = build_engine(svc, fake=args.fake_llm)
    deliverer = TelegramDeliverer(PacedSender(client, svc.clock), svc.strings, svc.events)
    frontend = TelegramFrontend(svc, engine, bot, deliverer)
    poller = Poller(
        bot, svc.db, frontend.on_update, clock=svc.clock,
        long_poll_seconds=svc.config.long_poll_seconds, wanted=frontend.wanted,
    )  # fmt: skip
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    resumed = engine.recover()
    runner = job_runner(engine)
    for kind, handler in frontend.job_handlers().items():
        runner.register(kind, handler)
    runner.start(workers=2)
    chores = build_chores(svc, frontend, poller)
    threading.Thread(target=chores.run, args=(stop,), name="chores", daemon=True).start()
    sd_notify("READY=1")
    svc.events.log("ops.started", resumed=resumed, bot=str(frontend.me.get("username")))
    print(f"running as @{frontend.me.get('username')}; resumed {resumed} unfinished turns")
    try:
        poller.run(stop)
    finally:
        sd_notify("STOPPING=1")
        runner.stop()
        svc.queues.join(timeout=30)
    return 0


def build_chores(svc: Services, frontend: TelegramFrontend, poller: Poller) -> Scheduler:
    """The timed chores of a running bot."""
    owner = svc.config.owner_telegram_id

    def tell_maker(text: str) -> None:
        if owner is not None:
            frontend.deliverer.notice(int(owner), text)

    alarms = Alarms(svc, tell_maker)

    def seat_people() -> None:
        svc.admissions.admit_waiting(room=not svc.switches.get("free_play_paused"))
        frontend.notify_seated()

    def sweep() -> None:
        poller.inbox.prune()
        svc.desk.purge_old()

    chores = Scheduler(svc.clock, svc.events)
    chores.every(10, "watchdog", lambda: ping_if_alive(svc.db, svc.clock))
    chores.every(60, "seat people from the line", seat_people)
    chores.every(300, "alarms", alarms.check)
    chores.every(3600, "sweep", sweep)
    return chores


def cmd_version(args: argparse.Namespace, svc: Services) -> int:
    print(f"paracosm {__version__} (schema {svc.db.schema_version()}, env {svc.config.env})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="paracosm", description="Paracosm engine tools")
    parser.add_argument("--config", type=Path, default=None, help="path to paracosm.toml")
    parser.add_argument("--home", type=Path, default=None, help="data folder (overrides config)")
    sub = parser.add_subparsers(dest="command", required=True)

    budget = sub.add_parser("budget", help="show spending against each budget line")
    budget.add_argument("action", nargs="?", choices=["show", "add", "export"], default="show")
    budget.add_argument("line", nargs="?")
    budget.add_argument("usd", nargs="?", type=float)
    budget.add_argument("--note", default="")
    budget.set_defaults(func=cmd_budget)

    allow = sub.add_parser("allow", help="manage who may play while the doors are closed")
    allow.add_argument("action", nargs="?", choices=["list", "add", "remove"], default="list")
    allow.add_argument("external_id", nargs="?")
    allow.add_argument("--platform", default="telegram")
    allow.add_argument("--note", default=None)
    allow.set_defaults(func=cmd_allow)

    switch = sub.add_parser("switch", help="show or change a launch switch")
    switch.add_argument("name", nargs="?", choices=sorted(SWITCHES))
    switch.add_argument("value", nargs="?", choices=["on", "off"])
    switch.add_argument("--reason", default="")
    switch.set_defaults(func=cmd_switch)

    fixtures = sub.add_parser("fixtures", help="record real answers from real services")
    fixtures.add_argument("what", choices=["models", "anthropic"])
    fixtures.add_argument("--models", nargs="*", default=None, help="OpenRouter model ids")
    fixtures.add_argument("--timeout", type=float, default=60.0)
    fixtures.set_defaults(func=cmd_fixtures)

    models = sub.add_parser("models", help="show each model's route and each role's chain")
    models.add_argument("--ping", action="store_true", help="send each model one small call")
    models.add_argument("--timeout", type=float, default=60.0)
    models.set_defaults(func=cmd_models)

    desk = sub.add_parser("desk", help="read and answer what players have told you")
    desk.add_argument(
        "action", nargs="?", choices=["list", "show", "reply", "close"], default="list"
    )
    desk.add_argument("item", nargs="?", help="an item id, or the first few characters of one")
    desk.add_argument("text", nargs="*", help="your answer, for reply")
    desk.add_argument("--all", action="store_true", help="include answered and closed items")
    desk.set_defaults(func=cmd_desk)

    bakeoff = sub.add_parser("bakeoff", help="compare models on the same work, or check one")
    bakeoff.add_argument("--groups", nargs="*", default=None, help="everyday, premium, top")
    bakeoff.add_argument("--models", nargs="*", default=None, help="only these candidates")
    bakeoff.add_argument("--quick", action="store_true", help="nightly check of the model in use")
    bakeoff.add_argument("--dry-run", action="store_true", help="scripted models, no spending")
    bakeoff.add_argument("--no-judge", action="store_true", help="skip the judge models")
    bakeoff.add_argument("--line", default=None, help="budget line to charge")
    bakeoff.add_argument("--out", type=Path, default=None, help="where to write the results")
    bakeoff.add_argument("--workers", type=int, default=6)
    bakeoff.set_defaults(func=cmd_bakeoff)

    worlds = sub.add_parser("worlds", help="list the starter worlds or write their hidden plans")
    worlds.add_argument("action", nargs="?", choices=["list", "build"], default="list")
    worlds.add_argument("ids", nargs="*", help="only these worlds (default: all)")
    worlds.add_argument("--force", action="store_true", help="replace plans that already exist")
    worlds.add_argument("--fake-llm", action="store_true", help="scripted plans, no network")
    worlds.add_argument("--line", default="starter_content", help="budget line to charge")
    worlds.add_argument("--tier", default="top", help="which planner models to use")
    worlds.set_defaults(func=cmd_worlds)

    play_cmd = sub.add_parser("play", help="play a story in this terminal")
    play_cmd.add_argument("--world", default=None, help="start this world directly")
    play_cmd.add_argument("--script", type=Path, default=None, help="read inputs from a file")
    play_cmd.add_argument("--fake-llm", action="store_true", help="scripted models, no network")
    play_cmd.add_argument("--seed", type=int, default=None, help="seed the dice (tests only)")
    play_cmd.add_argument("--line", default=None, help="budget line to charge model calls to")
    play_cmd.set_defaults(func=cmd_play)

    run = sub.add_parser("run", help="run the Telegram bot")
    run.add_argument("--fake-llm", action="store_true", help="scripted models, no network")
    run.set_defaults(func=cmd_run)

    version = sub.add_parser("version", help="print the engine and schema version")
    version.set_defaults(func=cmd_version)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    wants_id = getattr(args, "command", None) == "allow" and args.action in ("add", "remove")
    if wants_id and not args.external_id:
        parser.error("allow add/remove needs an id")
    config = load_config(args.config, home=args.home)
    services = build_services(config)
    try:
        func: Command = args.func
        return func(args, services)
    finally:
        services.close()


if __name__ == "__main__":
    raise SystemExit(main())
