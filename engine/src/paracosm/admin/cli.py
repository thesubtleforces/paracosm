"""The command line: ``python -m paracosm <command>``.

Destructive commands live here and nowhere else. Nothing a player can type in a chat
reaches them.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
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


def cmd_budget(args: argparse.Namespace, svc: Services) -> int:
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


def cmd_version(args: argparse.Namespace, svc: Services) -> int:
    print(f"paracosm {__version__} (schema {svc.db.schema_version()}, env {svc.config.env})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="paracosm", description="Paracosm engine tools")
    parser.add_argument("--config", type=Path, default=None, help="path to paracosm.toml")
    parser.add_argument("--home", type=Path, default=None, help="data folder (overrides config)")
    sub = parser.add_subparsers(dest="command", required=True)

    budget = sub.add_parser("budget", help="show spending against each budget line")
    budget.add_argument("action", nargs="?", choices=["show", "add"], default="show")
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
