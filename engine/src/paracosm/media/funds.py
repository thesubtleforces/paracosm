"""The video vendor's account has run out of credit.

The owner's first scene to step into ended a few seconds early (24 December 2026). The
vendor had ended it itself, with the reason "CREDIT_EXHAUSTION": the game's account there
ran dry while the scene played. From then on the vendor refused to start anything. The
game went on offering scenes, each of which "could not be started just now", and went on
trying the longer clip at every ending. Nobody was told.

Now the first sign of it closes scenes, and the maker is told once, with the one thing to
do. The longer clip is not tried while the account is dry: a clip is made the short way.
"""

from __future__ import annotations

from paracosm.app import Services
from paracosm.media.reactor import VendorRefused

KEY = "vendor:no_funds"
WALKS = "walks"  # the switch that opens scenes to step into (``media.walk.SWITCH``)
RAN_DRY = "CREDIT_EXHAUSTION"  # the vendor's own word for a run it ended for want of credit
WHERE = {
    "start": "The video vendor refused to start a scene",
    "scene": "The video vendor ended a scene while it was playing",
    "clip": "The video vendor refused to make a longer clip",
}


def refused_for_funds(failed: BaseException) -> bool:
    """Whether the vendor said no because the account has nothing in it."""
    return isinstance(failed, VendorRefused) and failed.status == 402


def ran_dry(svc: Services, where: str) -> None:
    """Write down, once, that the vendor's account is dry, and close scenes: nothing more
    can be started there. ``where`` is what found it out: "start", "scene" or "clip"."""
    if svc.db.kv_get(KEY):
        return
    svc.db.kv_set(KEY, where)
    svc.events.log("alarm.raised", alarm="vendor_funds", where=where)
    # (Scenes that were not open stay as they were: a switch notes only a change.)
    svc.switches.set(WALKS, False, by="vendor", reason="the video vendor's account has no credit")


def dry(svc: Services) -> bool:
    """Whether the vendor's account is known to be dry."""
    return bool(svc.db.kv_get(KEY))


def tell(svc: Services) -> str | None:
    """The words for the maker, the first time this is asked after the account ran dry:
    what happened, what the game has done about it, and the one thing to do."""
    where = svc.db.kv_get(KEY) or ""
    if where not in WHERE:
        return None
    svc.db.kv_set(KEY, f"told {where}")
    return (
        f"{WHERE[where]}: the game's account there has no credit left. Scenes to step into "
        "are closed, and a clip is made the short way, until there is credit again. Add "
        "credit at the vendor, then `paracosm walks on` opens scenes again."
    )


def back(svc: Services) -> bool:
    """The maker says there is credit again. True if the account had been found dry: it
    is forgotten, so that the next time is told anew."""
    if not dry(svc):
        return False
    svc.db.kv_set(KEY, "")
    return True
