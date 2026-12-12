"""The command line: ``python -m paracosm <command>``.

Destructive commands live here and nowhere else. Nothing a player can type in a chat
reaches them.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from paracosm import __version__
from paracosm.admin.flags import SWITCHES
from paracosm.app import Services, build_services
from paracosm.config import SEED_LINES, load_config
from paracosm.llm.costs import BudgetLine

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
    rows = svc.db.query(
        "SELECT ts, budget, kind, role, model, tokens_in, tokens_out, tokens_cached, "
        "tokens_reasoning, cost_usd, bundled, note FROM usage_ledger "
        "WHERE player_id IS NULL ORDER BY id"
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
    from paracosm.tools.fixtures import CANDIDATE_MODELS, record_models

    results = record_models(svc.ledger, args.models or CANDIDATE_MODELS, timeout_s=args.timeout)
    failed = [r.model for r in results if not r.ok]
    if failed:
        print("no usable answer from: " + ", ".join(failed), file=sys.stderr)
    return 1 if failed else 0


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
    fixtures.add_argument("what", choices=["models"])
    fixtures.add_argument("--models", nargs="*", default=None, help="OpenRouter model ids")
    fixtures.add_argument("--timeout", type=float, default=60.0)
    fixtures.set_defaults(func=cmd_fixtures)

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
