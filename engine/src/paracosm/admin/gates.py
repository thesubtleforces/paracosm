"""The launch, one step at a time: what must be true before each switch is turned.

The steps and their gates are in ``config/launch.toml``. A gate is something the game can
look at by itself (a check), a number from its own log (a measure), or something only the
maker can know (a word, given with ``paracosm gates say``). ``judge`` says which hold.

Nothing here changes the game. It reads, and it remembers what the maker said.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from paracosm.admin import stats
from paracosm.admin.doctor import FAIL, Check, looks_encrypted, mount_of
from paracosm.admin.econ import MEASURED_KEY
from paracosm.api.server import site_for
from paracosm.api.site import SiteError
from paracosm.app import Services
from paracosm.billing.appstore import HEARD_KEY, REFUSED_KEY, AppStore
from paracosm.media.reactor import KEY_ENV as VIDEO_KEY_ENV
from paracosm.media.walk import AUDIT_KEY as WALK_AUDIT_KEY
from paracosm.paths import CONFIG_DIR

LAUNCH_PATH = CONFIG_DIR / "launch.toml"
WORD = "gate:word:"  # what the maker said about a gate only they can judge
DRILL_KEY = "backup:drill"  # the last restore drill: when, and whether it passed
ISOLATION_KEY = "drill:isolation"  # the last many-at-once drill: when, how big, how it went
PAYTEST_STATE = "paytest:state"
DAY = 86_400.0
YES, NO, UNSAID, TOO_FEW = "yes", "no", "unsaid", "too few"
MARK = {YES: "✓", NO: "✗", UNSAID: "?", TOO_FEW: "…"}


class LaunchFileError(ValueError):
    pass


@dataclass(frozen=True)
class Gate:
    id: str
    say: str
    kind: str  # check | measure | word
    what: str = ""  # which check, or which number
    at_least: float | None = None
    at_most: float | None = None
    needs: int = 0  # how many cases before a number means anything
    days: int = 0
    how: str = ""  # the command that makes it true


@dataclass(frozen=True)
class Step:
    id: str
    name: str
    turn: str
    window_days: int
    gates: tuple[Gate, ...]


@dataclass(frozen=True)
class Result:
    gate: Gate
    state: str
    detail: str = ""

    @property
    def holds(self) -> bool:
        return self.state == YES


@dataclass
class Sight:
    """What judging may look at beyond the database: handed in, so that it can be tested."""

    doctor: Callable[[], Sequence[Check]] | None = None
    plans_missing: Callable[[], Sequence[str]] | None = None
    _doctor_seen: Sequence[Check] | None = field(default=None, repr=False)

    def checks(self) -> Sequence[Check] | None:
        if self.doctor is None:
            return None
        if self._doctor_seen is None:
            self._doctor_seen = self.doctor()
        return self._doctor_seen


def load(path: Path | None = None, overrides: Mapping[str, Any] | None = None) -> list[Step]:
    """The launch steps. ``overrides`` are the maker's own numbers (``[gates]`` in the
    settings), by gate id."""
    with open(path or LAUNCH_PATH, "rb") as fh:
        raw = tomllib.load(fh)
    overrides = overrides or {}
    steps: list[Step] = []
    for entry in raw.get("step", []):
        gates = []
        for item in entry.get("gate", []):
            gid = str(item.get("id") or "")
            kind = "word" if item.get("word") else ("measure" if "measure" in item else "check")
            what = str(item.get("measure") or item.get("check") or "")
            if not gid or not item.get("say") or (kind != "word" and not what):
                raise LaunchFileError(f"a gate of step {entry.get('id')!r} is missing a part")
            low, high = item.get("at_least"), item.get("at_most")
            mine = overrides.get(gid)
            if kind == "measure" and isinstance(mine, int | float) and not isinstance(mine, bool):
                low, high = (float(mine), None) if low is not None else (None, float(mine))
            if kind == "measure" and (low is None) == (high is None):
                raise LaunchFileError(f"gate {gid!r} needs one of at_least and at_most")
            gates.append(Gate(
                id=gid, say=str(item["say"]), kind=kind, what=what,
                at_least=None if low is None else float(low),
                at_most=None if high is None else float(high),
                needs=int(item.get("needs", 0)), days=int(item.get("days", 0)),
                how=str(item.get("how") or ""),
            ))  # fmt: skip
        if not entry.get("id") or not gates:
            raise LaunchFileError("every step needs an id and at least one gate")
        steps.append(Step(
            id=str(entry["id"]), name=str(entry.get("name") or entry["id"]),
            turn=str(entry.get("turn") or ""), window_days=int(entry.get("window_days", 28)),
            gates=tuple(gates),
        ))  # fmt: skip
    if not steps:
        raise LaunchFileError("the launch file has no steps")
    return steps


def steps_for(svc: Services) -> list[Step]:
    return load(overrides=svc.config.section("gates"))


# -- what the maker said --------------------------------------------------------------------


def word_gates(steps: Sequence[Step]) -> dict[str, Gate]:
    return {gate.id: gate for step in steps for gate in step.gates if gate.kind == "word"}


def say(svc: Services, gate_id: str, value: bool, note: str = "") -> None:
    svc.db.kv_set(
        WORD + gate_id,
        json.dumps({"value": bool(value), "at": svc.clock.now(), "note": note[:300]}),
    )


def said(svc: Services, gate_id: str) -> dict[str, Any] | None:
    try:
        found = json.loads(svc.db.kv_get(WORD + gate_id) or "null")
    except ValueError:
        return None
    return found if isinstance(found, dict) and "value" in found else None


def record_drill(svc: Services, ok: bool) -> None:
    """Write down that a backup was unpacked and compared, and how it went."""
    svc.db.kv_set(DRILL_KEY, json.dumps({"at": svc.clock.now(), "ok": bool(ok)}))


def record_isolation(svc: Services, ok: bool, *, chats: int, phones: int, faults: bool) -> None:
    """Write down that the many-at-once drill was run on this machine, and how it went."""
    told = {"at": svc.clock.now(), "ok": bool(ok), "chats": int(chats), "phones": int(phones),
            "faults": bool(faults)}  # fmt: skip
    svc.db.kv_set(ISOLATION_KEY, json.dumps(told))


# -- the numbers ------------------------------------------------------------------------------


def numbers(svc: Services, days: int) -> dict[str, tuple[float | None, int]]:
    """Each number a gate can ask for, with how many cases it rests on."""
    found = stats.gather(svc, float(days))
    people, stories, speed = found["players"], found["stories"], found["speed"]
    money, spend = found["money"], found["spend"]
    since = svc.clock.now() - days * DAY
    replies = int(speed["reply"].get("n", 0))
    chronicles = int(svc.db.scalar(
        "SELECT (SELECT COUNT(*) FROM allowance_use WHERE what = 'chronicles' AND at >= ?) + "
        "(SELECT COUNT(*) FROM credits WHERE what = 'chronicle' AND used_at >= ?)",
        (since, since),
    ) or 0)  # fmt: skip
    finished = int(stories["finished"])
    payments = int(money["payments"])
    return {
        "ending_rate": (stories["ending_rate"], int(stories["started"])),
        "returned_rate": (
            people["new_back_on_3_days"] / people["new"] if people["new"] else None,
            int(people["new"]),
        ),
        "reply_half_within_s": (speed["reply"].get("half_within_s"), replies),
        "spend_per_player_usd": (spend["per_active_player_usd"], int(people["active"])),
        "turns_failed_share": (
            speed["turns_failed"] / replies if replies else None,
            replies,
        ),  # fmt: skip
        "plans_running": (float(money["plans_running"]), int(money["plans_running"])),
        "chronicle_rate": (chronicles / finished if finished else None, finished),
        "refund_rate": (money["refunds"] / payments if payments else None, payments),
    }


def _shown(value: float, gate: Gate) -> str:
    limit = gate.at_least if gate.at_least is not None else gate.at_most
    if gate.what.endswith(("_rate", "_share")):
        return f"{value * 100:.0f}%"
    if gate.what.endswith("_usd"):
        return f"${value:.2f}"
    if gate.what.endswith("_s"):
        return f"{value:.1f} seconds"
    return f"{value:.0f}" if limit is not None and float(limit).is_integer() else f"{value:.2f}"


# -- the checks -------------------------------------------------------------------------------


def _check(svc: Services, gate: Gate, sight: Sight) -> Result:
    cfg, now = svc.config, svc.clock.now()

    def yes(detail: str = "") -> Result:
        return Result(gate, YES, detail)

    def no(detail: str) -> Result:
        return Result(gate, NO, detail)

    what = gate.what
    if what == "doctor":
        checks = sight.checks()
        if checks is None:
            return Result(gate, UNSAID, "not looked at here: paracosm doctor")
        failed = [c for c in checks if c.status == FAIL]
        return no(f"{failed[0].name}: {failed[0].detail}"[:200]) if failed else yes()
    if what == "real_telegram":
        seen = svc.db.kv_get("verified:telegram")
        return yes() if seen else no("the bot has not run here with a real token yet")
    if what == "starter_plans":
        if sight.plans_missing is None:
            return Result(gate, UNSAID, "not looked at here: paracosm worlds")
        missing = list(sight.plans_missing())
        return no(f"{len(missing)} still to write: paracosm worlds build") if missing else yes()
    if what == "backup_drill":
        try:
            last = json.loads(svc.db.kv_get(DRILL_KEY) or "null")
        except ValueError:
            last = None
        if not isinstance(last, dict):
            return no("never run here")
        age = (now - float(last.get("at", 0))) / DAY
        if not last.get("ok"):
            return no("the last one failed")
        if gate.days and age > gate.days:
            return no(f"the last one was {age:.0f} days ago")
        return yes(f"{age:.0f} days ago")
    if what == "terms":
        if cfg.terms_version.startswith("draft"):
            return no(f'the version is still "{cfg.terms_version}"')
        return yes(f"version {cfg.terms_version}")
    if what == "maker":
        name = str(cfg.section("maker").get("name") or "").strip()
        return yes(name) if name else no("no name is set")
    if what == "contact":
        address = str(cfg.section("legal").get("contact") or "").strip()
        return yes(address) if address else no("no address is set")
    if what == "seller":
        name = str(cfg.section("legal").get("seller") or "").strip()
        return yes(name) if name else no("no seller is set")
    if what == "encrypted":
        if looks_encrypted(mount_of(Path(cfg.home))) or cfg.section("storage").get("encrypted"):
            return yes()
        return no(f"{cfg.home} does not look like an encrypted volume")
    if what == "backups_leave":
        section = cfg.section("backup")
        missing = [name for name in ("age_recipient", "ship") if not section.get(name)]
        if missing:
            return no("not set: " + " and ".join(f"backup.{name}" for name in missing))
        return yes()
    if what == "econ":
        try:
            verdict = json.loads(svc.db.kv_get(MEASURED_KEY) or "null")
        except ValueError:
            verdict = None
        if not isinstance(verdict, dict):
            return no("not yet run on measured costs")
        kept = verdict.get("worst_typical_on_telegram")
        shown = f"the plan that keeps least keeps {float(kept) * 100:.0f}%" if kept else ""
        return yes(shown) if verdict.get("holds") else no(shown or "the gate does not hold")
    if what == "paytest":
        try:
            state = json.loads(svc.db.kv_get(PAYTEST_STATE) or "{}")
        except ValueError:
            state = {}
        done = isinstance(state, dict) and state.get("done")
        return yes() if done else no("the five steps of /paytest have not been finished here")
    if what == "drill_phones":
        try:
            last = json.loads(svc.db.kv_get(ISOLATION_KEY) or "null")
        except ValueError:
            last = None
        if not isinstance(last, dict):
            return no("never run here")
        age = (now - float(last.get("at", 0))) / DAY
        if not last.get("ok"):
            return no("the last one failed")
        if not last.get("phones") or not last.get("faults"):
            return no("the last one had no phones in it, or nothing going wrong")
        if gate.days and age > gate.days:
            return no(f"the last one was {age:.0f} days ago")
        return yes(f"{last.get('chats')} chats and {last.get('phones')} phones, {age:.0f} days ago")
    if what == "purchases":
        store = AppStore(svc)
        if not store.configured:
            return no("the game has no key to ask the purchase provider with")
        if not store.app_key():
            return no("the app has no key of its own to open the store with")
        try:
            heard = json.loads(svc.db.kv_get(HEARD_KEY) or "null")
            refused = json.loads(svc.db.kv_get(REFUSED_KEY) or "null")
        except ValueError:
            heard = refused = None
        if not isinstance(heard, dict):
            return no("no notice from the provider has been heard yet")
        if isinstance(refused, dict) and float(refused.get("at", 0)) > float(heard.get("at", 0)):
            return no("the last notice was turned away: paracosm purchases")
        return yes()
    if what == "walk_key":
        if not os.environ.get(VIDEO_KEY_ENV):
            return no("the game has no key for the video vendor: paracosm walks on")
        if not cfg.section("api").get("site"):
            return no("the site has no address, so a scene's page cannot be reached")
        return yes()
    if what == "walk_played":
        played = svc.db.scalar("SELECT COUNT(*) FROM usage_ledger WHERE kind = 'walk' AND ok = 1")
        return yes() if int(played or 0) > 0 else no("no scene has played from here yet")
    if what == "walk_count":
        try:
            audit = json.loads(svc.db.kv_get(WALK_AUDIT_KEY) or "null")
        except ValueError:
            audit = None
        if not isinstance(audit, dict):
            return no("the vendor's count has not been set beside the game's yet")
        if audit.get("drift"):
            return no(f"on {audit.get('day')} the vendor counted more than the game did")
        return yes(f"they agreed for {audit.get('day')}")
    if what == "sandbox_counts":
        if cfg.section("apple").get("accept_sandbox", True) is False:
            return no("apple.accept_sandbox is false, and Apple's reviewers buy that way")
        return yes()
    if what == "app_door":
        section = cfg.section("api")
        missing = [name for name in ("port", "site") if not section.get(name)]
        if missing:
            return no("not set: " + ", ".join(f"api.{n}" for n in missing))
        try:
            pages = site_for(dict(section))
        except SiteError as wrong:
            return no(str(wrong))
        if pages is None and not section.get("origins"):
            return no("the app's pages are not served from here, and api.origins is not set")
        return yes()
    raise LaunchFileError(f"the launch file asks for a check nobody wrote: {what!r}")


def judge(svc: Services, step: Step, sight: Sight | None = None) -> list[Result]:
    sight = sight or Sight()
    measured: dict[str, tuple[float | None, int]] | None = None
    results: list[Result] = []
    for gate in step.gates:
        if gate.kind == "word":
            word = said(svc, gate.id)
            if word is None:
                results.append(
                    Result(gate, UNSAID, f"yours to say: paracosm gates say {gate.id} yes")
                )
            else:
                day = datetime.fromtimestamp(float(word.get("at", 0)), tz=UTC).strftime("%d %b")
                note = f": {word['note']}" if word.get("note") else ""
                state = YES if word["value"] else NO
                results.append(Result(gate, state, f"you said so on {day}{note}"))
        elif gate.kind == "measure":
            if measured is None:
                measured = numbers(svc, step.window_days)
            if gate.what not in measured:
                raise LaunchFileError(
                    f"the launch file asks for a number nobody counts: {gate.what!r}"
                )
            value, cases = measured[gate.what]
            if value is None or cases < gate.needs:
                seen = "nothing yet" if value is None else f"{_shown(value, gate)} so far"
                need = f", from {cases} of the {gate.needs} it takes to tell" if gate.needs else ""
                results.append(Result(gate, TOO_FEW, seen + need))
                continue
            ok = (
                value >= gate.at_least
                if gate.at_least is not None
                else value <= (gate.at_most or 0)
            )
            results.append(Result(gate, YES if ok else NO, f"{_shown(value, gate)} now"))
        else:
            results.append(_check(svc, gate, sight))
    return results


# -- saying it --------------------------------------------------------------------------------


def render(step: Step, results: Sequence[Result]) -> str:
    lines = [step.name, ""]
    for result in results:
        detail = f"  ({result.detail})" if result.detail else ""
        lines.append(f"  {MARK[result.state]} {result.gate.say}{detail}")
        if not result.holds and result.gate.how:
            lines.append(f"      to do it: {result.gate.how}")
    held = sum(1 for r in results if r.holds)
    lines.append("")
    if held == len(results):
        lines.append(f"All {held} hold. When you are ready:  {step.turn}")
    else:
        lines.append(f"{held} of {len(results)} hold. Not yet.")
        lines.append(f"When they all hold:  {step.turn}")
    return "\n".join(lines)


def overview(svc: Services, steps: Sequence[Step], sight: Sight | None = None) -> str:
    sight = sight or Sight()
    lines = [
        "The launch, step by step. ✓ holds, ✗ does not, ? is yours to say, … too few to tell.",
        "",
    ]
    here_marked = False
    for step in steps:
        results = judge(svc, step, sight)
        held = sum(1 for r in results if r.holds)
        ready = held == len(results)
        here = ""
        if not ready and not here_marked:
            here, here_marked = "   <- you are here", True
        lines.append(f"  {step.id:<9} {held} of {len(results)}   {step.name}{here}")
    lines.extend(
        ["", "One step in full:  paracosm gates <step>      for example: paracosm gates pilot"]
    )
    return "\n".join(lines)
