"""The video vendor has retired a model the game's scenes run on, or says it will.

Found on 28 December 2026. The vendor retired the model the walked scene ran on the day
before: a scene on it could no longer be started, and the game went on offering one to
every player whose story ended. It had said so for five days, in three places: its list
of models, a header on every scene it started, and its own pages. The game read none.

Now each is read. A model the vendor is retiring is said to the maker once, while it
still works. A model that is gone is said once too, and its kind of scene is no longer
offered, so that nobody is sent to a scene that cannot open. The other kind of scene
goes on as it was: each runs on a model of its own.
"""

from __future__ import annotations

import json
from typing import Any

from paracosm.app import Services
from paracosm.media.reactor import Reactor, VendorError, VendorRefused

KEY = "vendor:retired"
GOING, GONE = "going", "gone"
# The vendor's words for a model's state in its list, and what each is here.
LISTED = {"deprecated": GOING, "disabled": GONE}
PAGE = "https://docs.reactor.inc/deprecations"  # where the vendor gives the dates


def refused_as_gone(failed: BaseException) -> bool:
    """Whether the vendor would not start a scene because its model has been retired."""
    return isinstance(failed, VendorRefused) and failed.status == 410


def _known(svc: Services) -> dict[str, dict[str, Any]]:
    try:
        found = json.loads(svc.db.kv_get(KEY) or "{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _note(svc: Services, model: str, state: str, where: str) -> None:
    """Write down what was learned of a model, once for each state it has been found in.
    A model that is gone does not go back to going: the vendor moves a date later, never
    earlier, and a retired model stays retired."""
    known = _known(svc)
    before = str(known.get(model, {}).get("state", ""))
    if not model or before in (state, GONE):
        return
    known[model] = {"state": state, "where": where, "told": False}
    svc.db.kv_set(KEY, json.dumps(known, sort_keys=True))
    svc.events.log("alarm.raised", alarm=f"vendor_model_{state}", model=model, where=where)


def is_going(svc: Services, model: str, where: str = "start") -> None:
    """The vendor still runs this model, and has said it will stop."""
    _note(svc, model, GOING, where)


def is_gone(svc: Services, model: str, where: str = "start") -> None:
    """The vendor will not start a scene on this model any more."""
    _note(svc, model, GONE, where)


def gone(svc: Services, model: str) -> bool:
    """Whether a model is known to have been retired: nothing is offered that needs it."""
    return _known(svc).get(model, {}).get("state") == GONE


def state_of(svc: Services, model: str) -> str:
    """What is known of a model: "going", "gone", or "" for one nothing is known against."""
    return str(_known(svc).get(model, {}).get("state", ""))


def look(svc: Services, reactor: Reactor | None, models: tuple[str, ...]) -> None:
    """Read the vendor's own list for the models the game's scenes run on. A vendor that
    cannot be reached, or does not list a model, says nothing either way."""
    if reactor is None:
        return
    for model in dict.fromkeys(models):
        try:
            listed = reactor.standing(model)
        except VendorError:
            continue
        if listed in LISTED:
            _note(svc, model, LISTED[listed], "list")


def words(model: str, state: str, kind: str, other: str = "") -> str:
    """What the maker is told of one model. ``kind`` is the scene it runs ("the walked
    scene", "the story's last act") and ``other`` the one thing to do, if there is one."""
    if state == GONE:
        said = (
            f"The video vendor has retired the model that {kind} runs on ({model}): a scene "
            "of that kind can no longer be started. The game has stopped offering it, so "
            "nobody is sent to a scene that cannot open."
        )
    else:
        said = (
            f"The video vendor says it will retire the model that {kind} runs on ({model}). "
            f"It still works today. The vendor gives the date at {PAGE}."
        )
    return f"{said} {other}".strip()


def tell(svc: Services, kinds: dict[str, tuple[str, str]]) -> list[str]:
    """The words for the maker about every model not yet told of, each said once.
    ``kinds`` maps a model to the scene it runs and the one thing to do about it."""
    known = _known(svc)
    said = []
    for model, entry in sorted(known.items()):
        if entry.get("told") or model not in kinds:
            continue
        kind, other = kinds[model]
        said.append(words(model, str(entry.get("state", "")), kind, other))
        entry["told"] = True
    if said:
        svc.db.kv_set(KEY, json.dumps(known, sort_keys=True))
    return said
