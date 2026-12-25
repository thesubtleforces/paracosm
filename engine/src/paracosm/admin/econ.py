"""``paracosm econ``: what each plan costs to serve, what it leaves, and what that means.

The pricing in ``docs/design/PRICING.md`` was worked out from a price list
(``config/tiers.toml``) and a set of assumptions (``config/econ.toml``). This module turns
the two into the same tables, so that changing either shows at once what it does.

``--measured`` replaces each assumed cost with what the cost log shows, wherever the log
has enough to go on, and marks every number as measured or still assumed. Payments open
only after that has been run on real play, and it says in one line whether the gate holds.

Everything here is arithmetic on numbers in files and rows in the ledger. Nothing is
fetched, and nothing about a player leaves the machine.
"""

from __future__ import annotations

import json
import math
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from paracosm.billing.entitlements import DAYPASS
from paracosm.billing.plans import Catalogue, Plan
from paracosm.llm.registry import load_router_config
from paracosm.paths import CONFIG_DIR
from paracosm.store.db import MainDB

ECON_PATH = CONFIG_DIR / "econ.toml"
MEASURED_KEY = "econ:measured"
PLAY_LINES = ("pilot", "free_play", "paid_play", "comp_play")
MIN_TURNS = 200  # everyday turns the log must hold before its costs are taken as measured
MIN_SAMPLES = 20  # of anything else, before its measured cost replaces the assumption
USES = (
    "everyday_turns", "premium_turns", "top_beats", "pictures", "key_art", "voice",
    "cutscenes", "walks", "builds", "chronicles",
)  # fmt: skip
TEXT_OR_IMAGE = (
    "everyday_turn", "everyday_turn_haiku", "premium_turn", "top_beat", "picture",
    "consistent_picture", "key_art", "plan_default", "plan_premium", "plan_top", "chronicle",
)  # fmt: skip


@dataclass(frozen=True)
class Assumptions:
    unit: dict[str, float]
    platforms: dict[str, dict[str, Any]]
    typical: dict[str, dict[str, float]]
    free: dict[str, float]
    funnel: dict[str, dict[str, float]]
    mix: dict[str, float]
    bad: dict[str, float]
    scenarios: list[dict[str, Any]]
    floor_usd: float = 375.0
    gate_keep_share: float = 0.5


@dataclass(frozen=True)
class Measured:
    """A cost taken from the log, and how many things it is the mean of."""

    value: float
    n: int


@dataclass
class Report:
    unit: dict[str, float]
    measured: dict[str, Measured] = field(default_factory=dict)
    plans: list[dict[str, Any]] = field(default_factory=list)
    free: dict[str, Any] = field(default_factory=dict)
    lifetime: list[dict[str, Any]] = field(default_factory=list)
    bad_cases: list[dict[str, Any]] = field(default_factory=list)
    scenarios: list[dict[str, Any]] = field(default_factory=list)
    floor: dict[str, Any] = field(default_factory=dict)
    gate: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "unit_costs": self.unit,
            "measured": {k: {"value": m.value, "n": m.n} for k, m in self.measured.items()},
            "plans": self.plans,
            "free_play": self.free,
            "lifetime_value": self.lifetime,
            "bad_cases": self.bad_cases,
            "scenarios": self.scenarios,
            "floor": self.floor,
            "gate": self.gate,
        }


def load_assumptions(path: Path | None = None, *, scenes_at: str = "ending") -> Assumptions:
    """The assumptions as written down. A scene to step into costs what the scene that
    stories are given costs: their last place to walk in, or, where the maker has set
    them to offer it (``scenes.at``), their last decision."""
    with open(path or ECON_PATH, "rb") as fh:
        raw = tomllib.load(fh)
    unit = {k: float(v) for k, v in raw.get("unit_costs", {}).items()}
    at_decision = unit.pop("walk_at_decision", None)
    if scenes_at == "decision" and at_decision is not None:
        unit["walk"] = at_decision
    return Assumptions(
        unit=unit,
        platforms={k: dict(v) for k, v in raw.get("platforms", {}).items()},
        typical={k: {u: float(n) for u, n in v.items()} for k, v in raw.get("typical", {}).items()},
        free={k: float(v) for k, v in raw.get("free", {}).items()},
        funnel={k: {a: float(b) for a, b in v.items()} for k, v in raw.get("funnel", {}).items()},
        mix={k: float(v) for k, v in raw.get("mix", {}).items()},
        bad={k: float(v) for k, v in raw.get("bad_cases", {}).items()},
        scenarios=[dict(s) for s in raw.get("scenarios", [])],
        floor_usd=float(raw.get("floor_usd", 375.0)),
        gate_keep_share=float(raw.get("gate_keep_share", 0.5)),
    )


# -- the arithmetic ----------------------------------------------------------------------------


def full_use(plan: Plan) -> dict[str, float]:
    """A month in which every allowance on the price list is used."""
    use = {name: float(plan.allowance(name)) for name in USES if name != "everyday_turns"}
    use["everyday_turns"] = float(plan.allowance("turns") - plan.allowance("premium_turns"))
    return use


def cost_of_use(
    use: Mapping[str, float], unit: Mapping[str, float], *, planner: str, consistent: bool
) -> float:
    """What a month's use costs in models and media."""
    picture = unit["consistent_picture"] if consistent else unit["picture"]
    return (
        use.get("everyday_turns", 0) * unit["everyday_turn"]
        + use.get("premium_turns", 0) * unit["premium_turn"]
        + use.get("top_beats", 0) * unit["top_beat"]
        + use.get("pictures", 0) * picture
        + use.get("key_art", 0) * unit["key_art"]
        + use.get("voice", 0) * unit["voice"]
        + use.get("cutscenes", 0) * unit["cutscene"]
        + use.get("walks", 0) * unit["walk"]
        + use.get("builds", 0) * unit[f"plan_{planner}"]
        + use.get("chronicles", 0) * unit["chronicle"]
    )


def received(catalogue: Catalogue, platform: str, spec: Mapping[str, Any], stars: int,
             usd: float) -> float:  # fmt: skip
    """What a price brings in on a platform, after the platform has taken its share."""
    if "share" in spec:
        return usd * float(spec["share"])
    return stars * catalogue.usd_per_star


def kept(receive: float, cost: float) -> float:
    return (receive - cost) / receive if receive > 0 else 0.0


def free_cost_per_newcomer(a: Assumptions, unit: Mapping[str, float], turn: float,
                           months: float = 1.0) -> float:  # fmt: skip
    """What one new free player costs: their first story, and, for those who stay, so
    much of a regular month."""
    regular = a.free["regular_turns"] * turn + a.free["regular_builds"] * unit["plan_default"]
    return a.free["first_story_turns"] * turn + a.free["share_who_return"] * months * regular


def build_report(
    catalogue: Catalogue, a: Assumptions, measured: Mapping[str, Measured] | None = None
) -> Report:
    unit = dict(a.unit)
    taken: dict[str, Measured] = {}
    for name, found in (measured or {}).items():
        enough = MIN_TURNS if name == "everyday_turn" else MIN_SAMPLES
        if name in unit and found.n >= enough:
            unit[name] = found.value
            taken[name] = found
    report = Report(unit=unit, measured=dict(measured or {}))
    plans = sorted(catalogue.plans.values(), key=lambda p: p.rank)
    receipts: dict[str, dict[str, float]] = {}
    typical: dict[str, float] = {}

    for plan in plans:
        costs = {"planner": plan.planner, "consistent": plan.consistent_characters}
        month = cost_of_use(a.typical.get(plan.key, {}), unit, **costs)  # type: ignore[arg-type]
        full = cost_of_use(full_use(plan), unit, **costs)  # type: ignore[arg-type]
        typical[plan.key] = month
        row: dict[str, Any] = {
            "plan": plan.key, "name": plan.name, "on_sale": plan.enabled, "stars": plan.stars,
            "usd": plan.usd, "typical_cost": round(month, 2), "full_cost": round(full, 2),
            "receive": {}, "kept_typical": {}, "kept_full": {},
        }  # fmt: skip
        receipts[plan.key] = {}
        for platform, spec in a.platforms.items():
            got = received(catalogue, platform, spec, plan.stars, plan.usd)
            receipts[plan.key][platform] = got
            row["receive"][platform] = round(got, 2)
            row["kept_typical"][platform] = round(kept(got, month), 3)
            row["kept_full"][platform] = round(kept(got, full), 3)
        report.plans.append(row)

    daypass = catalogue.product(DAYPASS)
    host = catalogue.plan(str(daypass.details.get("plan", ""))) if daypass else None
    if daypass is not None and host is not None:
        use = {
            "premium_turns": float(daypass.details.get("premium_turns", 0)),
            "everyday_turns": float(
                daypass.details.get("turns", 0) - daypass.details.get("premium_turns", 0)
            ),
            **{k: float(daypass.details.get(k, 0)) for k in ("pictures", "cutscenes", "voice")},
        }
        full = cost_of_use(use, unit, planner=host.planner, consistent=host.consistent_characters)
        row = {
            "plan": DAYPASS, "name": daypass.name, "on_sale": daypass.enabled,
            "stars": daypass.stars, "usd": daypass.usd, "typical_cost": None,
            "full_cost": round(full, 2), "receive": {}, "kept_typical": {}, "kept_full": {},
        }  # fmt: skip
        for platform, spec in a.platforms.items():
            got = received(catalogue, platform, spec, daypass.stars, daypass.usd)
            row["receive"][platform] = round(got, 2)
            row["kept_full"][platform] = round(kept(got, full), 3)
        report.plans.append(row)

    # Free play: what a newcomer costs, and what each payer carries of other people's play.
    classes = {"flash": unit["everyday_turn"]}
    if "everyday_turn" not in taken:
        classes["haiku"] = unit["everyday_turn_haiku"]
    per_new = {name: free_cost_per_newcomer(a, unit, turn) for name, turn in classes.items()}
    first_month = {
        name: free_cost_per_newcomer(a, unit, turn, a.free.get("first_month_share", 0.5))
        for name, turn in classes.items()
    }
    report.free = {
        "per_newcomer": {k: round(v, 4) for k, v in per_new.items()},
        "per_payer": {
            platform: {k: round(v / f["pay_share"], 2) for k, v in per_new.items()}
            for platform, f in a.funnel.items()
        },
        "newcomers_per_50_usd": {k: int(50 / v) for k, v in first_month.items()},
    }

    def lifetime(platform: str, plan: str, pay_share: float, churn: float) -> float:
        carried = per_new["flash"] / pay_share
        return (receipts[plan][platform] - typical[plan]) / churn - carried

    for platform, f in a.funnel.items():
        report.lifetime.append(
            {
                "platform": platform,
                "pay_share": f["pay_share"],
                "churn": f["churn"],
                "by_plan": {
                    p.key: round(lifetime(platform, p.key, f["pay_share"], f["churn"]), 2)
                    for p in plans
                },
            }  # fmt: skip
        )
    if "iphone" in a.funnel and "ai_churn_factor" in a.bad:
        f = a.funnel["iphone"]
        churn = f["churn"] * a.bad["ai_churn_factor"]
        report.bad_cases.append(
            {
                "case": "iPhone, with subscribers leaving as fast as AI apps lose them",
                "by_plan": {
                    p.key: round(lifetime("iphone", p.key, f["pay_share"], churn), 2) for p in plans
                },
            }  # fmt: skip
        )
    if "telegram" in a.funnel and "telegram_pay_share" in a.bad:
        share, churn = a.bad["telegram_pay_share"], a.bad["telegram_churn"]
        report.bad_cases.append(
            {
                "case": f"Telegram, with {share:.1%} paying and {churn:.0%} leaving a month",
                "by_plan": {
                    p.key: round(lifetime("telegram", p.key, share, churn), 2) for p in plans
                },
            }
        )
    if "price_shock" in a.bad and plans:
        shocked = {
            k: v * (a.bad["price_shock"] if k in TEXT_OR_IMAGE else 1) for k, v in unit.items()
        }
        top = plans[-1]
        month = cost_of_use(
            a.typical.get(top.key, {}), shocked, planner=top.planner,
            consistent=top.consistent_characters,
        )  # fmt: skip
        report.bad_cases.append(
            {
                "case": f"{top.name}, if text and image prices doubled",
                "kept_typical": {
                    platform: round(kept(receipts[top.key][platform], month), 3)
                    for platform in a.platforms
                },
            }
        )

    # What the mix of plans brings in, and costs, for one payer.
    mix = {k: v for k, v in a.mix.items() if k in receipts}
    average = {
        platform: sum(share * receipts[plan][platform] for plan, share in mix.items())
        for platform in a.platforms
    }
    average_cost = sum(share * typical[plan] for plan, share in mix.items())
    for scenario in a.scenarios:
        payers, income = 0.0, 0.0
        for platform in a.platforms:
            held = float(scenario.get(platform, 0)) * scenario["pay_share"] / scenario["churn"]
            payers += held
            income += held * average[platform]
        report.scenarios.append(
            {
                "name": scenario["name"],
                "new_players": {p: scenario[p] for p in a.platforms if p in scenario},
                "pay_share": scenario["pay_share"],
                "churn": scenario["churn"],
                "payers_held": round(payers),
                "receive": round(income),
            }  # fmt: skip
        )
    report.floor = {
        "usd": a.floor_usd,
        "average_receipt": {k: round(v, 2) for k, v in average.items()},
        "average_cost": round(average_cost, 2),
        "payers_to_receive": {k: math.ceil(a.floor_usd / v - 0.5) for k, v in average.items()},
        "payers_to_keep": {
            k: math.ceil(a.floor_usd / (v - average_cost) - 0.5) for k, v in average.items()
        },
    }

    selling = [row for row in report.plans if row["on_sale"] and row["typical_cost"] is not None]
    worst = min((row["kept_typical"].get("telegram", 0.0) for row in selling), default=0.0)
    turns = (measured or {}).get("everyday_turn")
    report.gate = {
        "keep_share": a.gate_keep_share,
        "worst_typical_on_telegram": round(worst, 3),
        "holds": bool(selling) and worst >= a.gate_keep_share,
        "on_measured_costs": "everyday_turn" in taken,
        "turns_measured": turns.n if turns else 0,
        "turns_needed": MIN_TURNS,
    }
    return report


# -- measuring ---------------------------------------------------------------------------------


def _tiers(role: str, routing: Mapping[str, Any]) -> dict[str, str]:
    """Every way a model is named in the ledger, mapped to the tier it plays for a role."""
    names: dict[str, set[str]] = {}
    for name, spec in (routing.get("models") or {}).items():
        names[name] = {name, str(spec.get("model", "")), str(spec.get("openrouter", ""))} - {""}
    out: dict[str, str] = {}
    for tier, chain in (routing.get("roles", {}).get(role) or {}).items():
        for model in chain:
            for alias in names.get(model, {model}):
                out.setdefault(alias, tier)
    return out


def measure(
    db: MainDB, lines: Sequence[str] = PLAY_LINES, routing: Mapping[str, Any] | None = None
) -> dict[str, Measured]:
    """Mean costs from the cost log, on the budget lines that are play.

    A turn's cost is everything booked to it: the referee's call when the move was typed,
    the narrator's, and any call that failed and was made again. It counts for the tier of
    the model that wrote its scene.
    """
    routing = routing if routing is not None else load_router_config()
    marks = ", ".join("?" for _ in lines)
    narrator, planner = _tiers("narrator", routing), _tiers("planner", routing)
    totals: dict[str, list[float]] = {}

    turns = db.query(
        f"SELECT turn_id, SUM(cost_usd) AS cost, "
        f"MAX(CASE WHEN role = 'narrator' AND ok = 1 THEN model END) AS writer "
        f"FROM usage_ledger WHERE budget IN ({marks}) AND turn_id IS NOT NULL "
        f"AND role IN ('referee', 'narrator') GROUP BY turn_id",
        tuple(lines),
    )
    kinds = {"default": "everyday_turn", "premium": "premium_turn", "top": "top_beat"}
    for row in turns:
        tier = narrator.get(str(row["writer"] or ""))
        if tier in kinds:
            totals.setdefault(kinds[tier], []).append(float(row["cost"]))

    calls = db.query(
        f"SELECT model, cost_usd FROM usage_ledger WHERE budget IN ({marks}) "
        f"AND role = 'planner' AND ok = 1",
        tuple(lines),
    )
    for row in calls:
        tier = planner.get(str(row["model"] or ""))
        if tier is not None:
            # A world of one's own is two planner calls: its opening, then its plan.
            totals.setdefault(f"plan_{tier}", []).append(2 * float(row["cost_usd"]))

    media = db.query(
        f"SELECT kind, role, cost_usd FROM usage_ledger WHERE budget IN ({marks}) "
        f"AND ok = 1 AND kind IN ('image', 'video', 'voice', 'walk')",
        tuple(lines),
    )
    for row in media:
        name = {
            ("image", "consistent"): "consistent_picture", ("image", "key_art"): "key_art",
            ("video", None): "cutscene", ("voice", None): "voice", ("walk", None): "walk",
        }.get((row["kind"], row["role"] if row["kind"] == "image" else None))  # fmt: skip
        if name is None and row["kind"] == "image":
            name = "picture"
        if name is not None:
            totals.setdefault(name, []).append(float(row["cost_usd"]))

    return {name: Measured(sum(costs) / len(costs), len(costs)) for name, costs in totals.items()}


# -- printing ------------------------------------------------------------------------------------


def _pct(value: float | None) -> str:
    return "  —" if value is None else f"{value * 100:3.0f}%"


def _usd(value: float | None) -> str:
    return "     —" if value is None else f"${value:,.2f}"


def render(report: Report, a: Assumptions) -> str:
    out: list[str] = []
    platforms = list(a.platforms)
    names = " / ".join(str(a.platforms[p].get("name", p)) for p in platforms)

    out.append("What one of each costs")
    for name, value in report.unit.items():
        found = report.measured.get(name)
        if found is None:
            source = "assumed"
        elif report.unit[name] == found.value:
            source = f"measured, the mean of {found.n}"
        else:
            source = f"assumed (the log has {found.n}: ${found.value:.5f}, too few to rely on)"
        out.append(f"  {name:<20} ${value:<9.5f} {source}")

    out.extend(["", f"What a plan leaves ({names})"])
    out.append(
        f"  {'plan':<14} {'receive':>15} {'typical':>8} {'kept':>11} {'all used':>9} {'kept':>11}"
    )
    for row in report.plans:
        receive = " / ".join(f"{row['receive'][p]:.2f}" for p in platforms)
        typical = " / ".join(_pct(row["kept_typical"].get(p)) for p in platforms)
        full = " / ".join(_pct(row["kept_full"].get(p)) for p in platforms)
        mark = "" if row["on_sale"] else "  (not on sale)"
        out.append(
            f"  {row['name'][:14]:<14} {receive:>15} {_usd(row['typical_cost']):>8} "
            f"{typical:>11} {_usd(row['full_cost']):>9} {full:>11}{mark}"
        )

    free = report.free
    out.extend(["", "Free play"])
    for model, cost in free["per_newcomer"].items():
        carried = ", ".join(
            f"${free['per_payer'][p][model]:.2f} on {a.platforms[p].get('name', p)}"
            for p in platforms if p in free["per_payer"]
        )  # fmt: skip
        out.append(
            f"  on a {model}-class model a newcomer costs ${cost:.4f}; each payer carries "
            f"{carried}; $50 carries about {free['newcomers_per_50_usd'][model]:,} newcomers "
            "a month"
        )

    out.extend(["", "What a payer is worth over their stay, after the free play they carry"])
    for row in report.lifetime:
        name = a.platforms[row["platform"]].get("name", row["platform"])
        worth = ", ".join(f"{plan} ${value:,.2f}" for plan, value in row["by_plan"].items())
        out.append(
            f"  {name}, {row['pay_share']:.1%} paying, {row['churn']:.1%} leaving a month: {worth}"
        )
    out.extend(["", "If it goes badly"])
    for case in report.bad_cases:
        if "by_plan" in case:
            worth = ", ".join(f"{plan} ${value:,.2f}" for plan, value in case["by_plan"].items())
        else:
            worth = "keeps " + " / ".join(_pct(case["kept_typical"][p]).strip() for p in platforms)
        out.append(f"  {case['case']}: {worth}")

    out.extend(["", "Reach: payers held = new players a month x the share who pay / monthly churn"])
    for row in report.scenarios:
        new = " + ".join(f"{count:,}" for count in row["new_players"].values())
        out.append(
            f"  {row['name']:<42} {new:>10} new, {row['pay_share']:.1%} pay, "
            f"{row['churn']:.1%} leave: {row['payers_held']:>4} payers, ${row['receive']:,} a month"
        )

    floor = report.floor
    need = " or ".join(
        f"{floor['payers_to_receive'][p]} on {a.platforms[p].get('name', p)}" for p in platforms
    )
    keep = " or ".join(
        f"{floor['payers_to_keep'][p]} on {a.platforms[p].get('name', p)}" for p in platforms
    )
    out.extend(
        [
            "",
            f"The floor: to receive ${floor['usd']:,.0f} a month takes about this many "
            f"payers: {need}. To keep it after costs: {keep}.",
        ]
    )

    gate = report.gate
    basis = "measured" if gate["on_measured_costs"] else "assumed"
    verdict = "holds" if gate["holds"] else "DOES NOT HOLD"
    out.extend(
        [
            "",
            f"The gate for taking payments: a typical month must keep {gate['keep_share']:.0%} "
            f"on Telegram. On {basis} costs the plan that keeps least keeps "
            f"{gate['worst_typical_on_telegram']:.0%}: the gate {verdict}.",
        ]
    )
    if not gate["on_measured_costs"]:
        out.append(
            f"  This is not yet a measurement: the log holds {gate['turns_measured']} everyday "
            f"turns of real play, and {gate['turns_needed']} are needed."
        )
    return "\n".join(out)


def record_verdict(db: MainDB, report: Report, now: float) -> bool:
    """Remember that the economics were run on real costs. ``doctor`` looks for this before
    payments may open. Nothing is recorded from a run on assumptions."""
    if not report.gate.get("on_measured_costs"):
        return False
    db.kv_set(MEASURED_KEY, json.dumps({"at": now, **report.gate}, sort_keys=True))
    return True
