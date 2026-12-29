"""Stepping inside: the last place of a finished story, to walk around in for a minute.

A scene is the most expensive thing the game makes, and the only one a vendor bills by
the second whether or not anyone is looking. So every part of its life is the engine's
to decide, and nothing is left to the page that shows it:

- It is *built* from the story's own record, by the top writer and the picture service,
  and nothing is taken for the building.
- It is *opened* by a pass. There is no standing link: a tap by the signed-in buyer
  makes a pass that is good for two minutes and for one opening. The page trades the
  pass for a token of its own, and only the hashes of either are ever written down.
- It is *started* by the engine, at the vendor, with its picture and its description
  already in place and a length after which the vendor ends it by itself. The page is
  handed a token that reaches that one scene and nothing else. The vendor's key stays
  here.
- It is *paid for* only when it is seen to play. Where the vendor records a scene, its
  own recording is what is believed. A world (HappyOyster) is not recorded, and the
  vendor tells a server nothing of what one is doing, so there the page's word that a
  picture of real size arrived is what there is. A scene that never plays costs its
  player nothing, and can be opened again.
- It is *ended* by the engine: at its time, when its page goes quiet, when its player
  leaves. The vendor's own limit is behind that, for a day the engine is down.
- It is *booked* at the seconds the vendor reports times the vendor's listed price, and
  each day the vendor's count is set beside the game's.

A scene never changes a story. Nothing seen in one is written anywhere.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from paracosm import RULES_VERSION
from paracosm.clock import Clock
from paracosm.core.actions import WALK_EMOJI, Action, Choice, Reply, make_callback
from paracosm.core.commons import SAY, WALK
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import Job
from paracosm.core.outcome import HELD_ROLL, TurnOutcome
from paracosm.game.models import CampaignState, load_state
from paracosm.game.pacing import finale_open
from paracosm.ids import WALK as WALK_ID
from paracosm.ids import is_id, new_id
from paracosm.llm.base import LLMError
from paracosm.llm.costs import BudgetExceeded
from paracosm.media import act_clip, retired
from paracosm.media.config import BUILT, DIRECTED, WalkConfig, kind_of, load_media
from paracosm.media.fal import KEY_ENV as FAL_KEY_ENV
from paracosm.media.fal import MediaError
from paracosm.media.funds import RAN_DRY, ran_dry, refused_for_funds
from paracosm.media.keepsake import ONEOFFS_ON_INSPIRED
from paracosm.media.prompts import COVER, picture_prompt
from paracosm.media.reactor import KEY_ENV as REACTOR_KEY_ENV
from paracosm.media.reactor import (
    Ran,
    Reactor,
    Session,
    VendorBusy,
    VendorError,
    VendorRefused,
    pieces,
)
from paracosm.media.shape import opening_trouble
from paracosm.media.studio import Studio, _named
from paracosm.media.walk_scene import (
    KEYS,
    MAX_DEEDS,
    MIN_DEEDS,
    WORLD,
    Act,
    Deed,
    Moment,
    Place,
    Scene,
    SceneInvalid,
    World,
    moment_from,
    moment_request,
    place_from_json,
    scene_from,
    scene_request,
    still_prompt,
)
from paracosm.paths import SITE_DIR, WORLDS_DIR
from paracosm.store import mediastore
from paracosm.store.db import MainDB
from paracosm.store.identities import TableRef
from paracosm.store.tables import CampaignRow, TableStore

if TYPE_CHECKING:
    from paracosm.app import Services
    from paracosm.core.engine import Engine

WALK_JOB = "walk"  # builds a scene
ALLOWANCE = "walks"  # what a plan gives
CREDIT = "walk"  # what is bought on its own
SWITCH = "walks"
MODELS_SEEN_KEY = "walk:models_seen"  # when the vendor's list of models was last read
BUILDING, READY, ENTERED, LIVE = "building", "ready", "entered", "live"
DONE, FAILED, EXPIRED = "done", "failed", "expired"
OPEN = (BUILDING, READY, ENTERED, LIVE)  # not yet over
RUNNING = (ENTERED, LIVE)  # a scene is held at the vendor
WRITER_SECONDS = 75.0
PRICE_KEY, PLACES_KEY, AUDIT_KEY = "walk.price", "walk.places", "walk.audit"
# How the vendor names the game's own key in its lists. The game is never told this: it
# learns it from the first scene of its own that the vendor lists with a key beside it.
KEY_KEY = "walk.key"
# When this machine first held the vendor's key, and for which account: "<time>|<account>".
SINCE_KEY = "walk.since"
FRESH_SECONDS = 6 * 3600.0  # how long the vendor's word on price and places is kept
LINE_FRESH = 12.0  # a page that has not asked for this long has left the line
TRY_SECONDS = 600  # how long the maker's own test pass is good for
MODERATED = "MODERATED"
# What a pass that opens nothing is told: one that was used, one a newer pass replaced,
# and one that was made up are all the same to whoever holds them, and the way on is too.
USED = ("this link has been used, or a newer one has taken its place. In the game, tap "
        "“Step inside” for a fresh one")  # fmt: skip
# The vendor's count may run this far past the game's before an alarm is raised.
DRIFT_SECONDS, DRIFT_SHARE = 60, 0.10
# A day is not checked until this long after it is over: its last scenes are still closing.
AUDIT_AFTER = 1800.0
# How far a scene's page says it has got, in the order it gets there: it is joining the
# scene at the vendor; it has joined; the model has its picture and its words (a picture
# kept moving by its words), or its world is being built and then is built (a world); the
# model has begun; a picture of real size is on the page. A page may say one of these and
# nothing else of itself: what it says is written down as it is, so it is never free text.
PAGE_STEPS = ("join", "ready", "armed", "building", "built", "started", "picture")
# The vendor's own short code for what stopped a page ("UNAUTHORIZED", "no_image").
WHY_RE = re.compile(r"[A-Za-z0-9_.:-]{1,40}")
# What a page may say its buttons did, and nothing freer: what its world listed, in the
# world's own spelling ("~" if it never said, "-" if it listed nothing, "?" for anything
# that was not a word); what was pressed, as it was sent, and how often; and the vendor's
# short code for each press the model would not take. A world's picture goes from its
# maker straight to the phone, so this is all that is ever known here of a button that
# did nothing: "dash,jump,crouch,attack|Attack=3,Jump=1|10010001=3".
#
# Last, where its page says them, come two things it noted of the scene itself: how its
# sound stood (SOUNDS, below), and the seconds of its own picture in which a directed scene
# showed the act it was told, in the model's own word ("?" when it named none):
# "~|||sound=on,shown=12-16".
_VERB = r"[A-Za-z][A-Za-z_ ]{1,31}"
_CODE = r"[A-Za-z0-9_.:-]{1,40}"
DID_RE = re.compile(
    rf"(?:~|-|(?:{_VERB}|\?)(?:,(?:{_VERB}|\?)){{0,11}})"
    rf"\|(?:{_VERB}=\d{{1,3}}(?:,{_VERB}=\d{{1,3}}){{0,7}})?"
    rf"\|(?:{_CODE}=\d{{1,3}}(?:,{_CODE}=\d{{1,3}}){{0,3}})?"
)
# What a page may note, in the order it notes them, each in its own few forms: how the
# sound stood; when a directed scene showed its act; and what became of the model's own
# pause, where the scene's moment was to be held by it (HELDS, below).
NOTES = {
    "sound": re.compile(r"none|came|on|off"),
    "shown": re.compile(r"\?|\d{1,3}-\d{1,3}"),
    # The model's own word for how the sentence it was told stands ("executed"). Its maker
    # lists no such words for a directed scene, so it is carried as it came, in small
    # letters, and said to the game's maker as the model's word and nothing more.
    "mark": re.compile(r"[a-z_]{1,16}"),
    "held": re.compile(r"pause|no|stuck"),
}
# How a scene's sound stood, as its page could know it. The sound is played by the
# vendor's own code and never by the page, which can tell only whether a sound track came,
# and whether its page was touched after that: a browser may keep a page silent until it is.
SOUNDS = {
    "none": " No sound reached its page.",
    "came": (
        " A sound track reached its page, and nobody touched the page after that: some"
        " browsers keep a scene silent until its page is touched."
    ),
    "on": " It had sound.",
    "off": " It had sound, and its player turned it off.",
}
# A place the vendor built is kept there, and is opened again by the name the vendor gave
# it. The scene's page is the only one that hears that name, so it hands it on. It is
# taken only as a name can look, and is kept under what the place was built from.
PLACE_RE = re.compile(r"[A-Za-z0-9_+/=.:~-]{8,512}")
PLACE_KV = "walk:place:"
_KEPT_PLACE = " It opened the place the vendor had kept from an earlier try, with no building."
_KEPT_GONE = (
    " The place the vendor had kept from an earlier try could not be opened, and its page"
    " built it again."
)
# What became of the clip a scene's page recorded of its act: sent to the chat of whoever
# played it, recorded with no chat to send it to, or not a clip at all. What it was (its
# length and size) is written after the word, for the two that were one.
CLIP_SENT, CLIP_UNSENT, CLIP_BAD = "sent", "unsent", "bad"
CLIP_WITHIN = 600.0  # how long after a scene is over its page may still hand its clip over
# What became of the model's own pause, where a moment was to be held by it.
HELDS = {
    "pause": " The moment was held by the model's own pause.",
    "no": " The model would not pause: the moment was held by its words alone.",
    "stuck": " The model paused and would not go on, so the act was not shown.",
}
# Where a page may say it was opened, when not in a browser of the phone's own.
PAGE_INS = {
    "telegram": "It was opened in the browser inside Telegram.",
    "app": "It was opened in a browser inside another app.",
}
# How often the watcher looks for a run at the vendor that nothing here holds, and how old
# a cutscene's run must be before it is taken for one: its maker may still be at work.
ORPHAN_EVERY, CLIP_ORPHAN_AFTER = 20.0, 1800.0
# Why a scene at a decision was ended with nothing tapped, by how its story stood.
ENDED_FOR = {
    "answered": "its story was answered",
    "aside": "its story was put aside",
    "moved": "its story moved on",
}
HAND_LOOKS = 5  # looks after a start in which a tap held from before it is handed on
HAND_WITHIN = 7 * 86_400.0  # and how old such a tap may be
# A rehearsal (the maker's own command, run beside the game) has no scene either. It is
# taken for a run nothing holds only when it is older than a rehearsal can be: then the
# command that began it has died, and what it left running is ended and booked here.
REHEARSAL_ORPHAN_AFTER = 180.0


class WalkRefused(Exception):
    """What a page asked for cannot be done. ``code`` is for the page, the words for a
    person."""

    def __init__(self, code: str, words: str, status: int = 403) -> None:
        super().__init__(words)
        self.code, self.words, self.status = code, words, status


@dataclass(frozen=True)
class Walk:
    id: str
    player_id: str
    table_id: str
    campaign_id: str
    means: str
    status: str
    cap_seconds: int
    tries: int
    pass_expires: float | None
    page_seen: float | None
    page_live: float | None
    waiting_since: float | None
    session_id: str | None
    session_made: float | None
    token: str | None
    live_at: float | None
    ends_at: float | None
    seconds: float
    cost_usd: float
    ended_reason: str | None
    created_at: float
    page_step: str | None = None
    page_why: str | None = None
    vendor_state: str | None = None
    page_in: str | None = None
    page_did: str | None = None
    model: str | None = None  # the model it was made for, when not the game's own
    deed: int | None = None  # a directed scene: which of its acts was tapped
    deed_at: float | None = None
    seq: int | None = None  # a scene at a story's last decision: the turn that put it
    put: str | None = None  # ... and what that turn put: each choice's key and its flag
    clip: str | None = None  # what became of the clip its page recorded of the act
    place_key: str | None = None  # what its built place is known by here, once it is started
    place_kept: bool = False  # this start opened a place kept from an earlier one


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _walk(row: Any) -> Walk:
    return Walk(
        id=row["id"], player_id=row["player_id"], table_id=row["table_id"],
        campaign_id=row["campaign_id"], means=row["means"], status=row["status"],
        cap_seconds=int(row["cap_seconds"]), tries=int(row["tries"]),
        pass_expires=row["pass_expires"], page_seen=row["page_seen"],
        page_live=row["page_live"], waiting_since=row["waiting_since"],
        session_id=row["session_id"], session_made=row["session_made"], token=row["token"],
        live_at=row["live_at"], ends_at=row["ends_at"], seconds=float(row["seconds"]),
        cost_usd=float(row["cost_usd"]), ended_reason=row["ended_reason"],
        created_at=float(row["created_at"]), page_step=row["page_step"],
        page_why=row["page_why"], vendor_state=row["vendor_state"], page_in=row["page_in"],
        page_did=row["page_did"], model=row["model"], deed=row["deed"], deed_at=row["deed_at"],
        seq=row["seq"], put=row["put"], clip=row["clip"],
        place_key=row["place_key"], place_kept=bool(row["place_kept"]),
    )  # fmt: skip


def _kept_under(walk: Walk) -> str:
    """Where a scene's words and its picture are kept beside its story: a place to walk
    in under one name, a staged decision under another."""
    return f"{'act' if walk.seq is not None else 'walk'}:{walk.campaign_id}"


def decision(state: CampaignState) -> list[tuple[str, str]]:
    """The choices of a story's last decision as it stands, each one's key and its words.
    None where there is no decision a scene can be made of: the story's finale has not
    been put or has been answered, or it put fewer choices than two, or more than a
    scene has buttons for."""
    if state.ended or state.form == "daily" or not finale_open(state):
        return []
    put = [(choice.key, choice.label) for choice in state.pending]
    return put if MIN_DEEDS <= len(put) <= MAX_DEEDS else []


def _job(
    walk_id: str, campaign: str, player: str, looks: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The job that builds a scene, as a turn leaves it to be done. It has a name of its
    own, so that it is queued once however many turns ask for it."""
    payload: dict[str, Any] = {"walk": walk_id, "campaign": campaign, "player": player}
    if looks is not None:
        payload["looks"] = dict(looks)
    return {"kind": "job", "job": WALK_JOB, "id": f"{WALK_JOB}:{walk_id}", "priority": 6,
            "payload": payload}  # fmt: skip


def put_of(state: CampaignState) -> list[list[str]]:
    """What a story's waiting choices are, in order: each one's key, the tracked choice it
    settles (or nothing), and its words. It is what tells a decision put again from
    another one, and one of its choices from another."""
    return [[choice.key, choice.sets_flag or "", choice.label] for choice in state.pending]


def _words(label: str) -> str:
    return " ".join(label.lower().split())


def _told_apart(put: list[list[str]]) -> tuple[list[str], list[str]] | None:
    """What tells a decision's choices apart: what each settles that the story tracks,
    and for the rest, their words. Nothing, where that is not written down (a moment
    staged before the words were kept) or where two choices settle the same thing."""
    if any(len(row) < 3 for row in put):
        return None
    flags = sorted(row[1] for row in put if row[1])
    if len(set(flags)) != len(flags):
        return None
    return flags, sorted(_words(row[2]) for row in put if not row[1])


def same_decision(was: list[list[str]], now: list[list[str]]) -> bool:
    """Whether a decision put again is the one a moment was staged for. A narrator writes
    a decision's choices afresh each time it puts them. The ones the story tracks are
    known by what they settle. One other choice beside them is the way of refusing,
    however it is worded; several others are known only by their words, so they must
    come back word for word. (Told by keys and tracked choices alone, a decision put
    again with its other choices in another order kept its scene, whose buttons then
    played whatever stood at their old places: an independent reader's second pass,
    25 December 2026.)"""
    before, after = _told_apart(was), _told_apart(now)
    if before is None or after is None or before[0] != after[0]:
        return False
    if len(before[1]) != len(after[1]):
        return False
    return len(before[1]) <= 1 or before[1] == after[1]


def stands_for(was: list[list[str]], now: list[list[str]], key: str) -> str | None:
    """The key, in a decision as it is put now, of the choice a key stood for when its
    moment was staged: the choice that settles the same thing, the one other choice, or
    the one with the same words. None where there is no such choice. It is asked of a
    decision that still ``matches``."""
    if was == now or not was or _told_apart(was) is None:
        # Put to the letter as it was; or nothing was kept to tell its choices apart by,
        # and then only the turn that put it matches. Either way, key for key.
        return key if any(row[0] == key for row in now) else None
    row = next((row for row in was if row[0] == key), None)
    if row is None or not same_decision(was, now):
        return None
    if row[1]:
        found = [other for other in now if other[1] == row[1]]
    else:
        plain = [other for other in now if not other[1]]
        found = plain if len(plain) == 1 else [o for o in plain if _words(o[2]) == _words(row[2])]
    return found[0][0] if len(found) == 1 else None


def _put_down(walk: Walk) -> list[list[str]]:
    """What a scene's decision put when its moment was staged, as it was written down."""
    try:
        was = json.loads(walk.put or "[]")
    except ValueError:
        return []
    good = isinstance(was, list) and all(
        isinstance(row, list) and len(row) >= 2 and all(isinstance(part, str) for part in row)
        for row in was
    )
    return was if good else []


def matches(walk: Walk, state: CampaignState) -> bool:
    """Whether the decision a story is waiting on is the one a scene was staged for: put
    by the same turn, or put again since as a new turn (``same_decision``). A question
    asked at a decision is answered and the decision is put again: the moment staged for
    it is still the moment. (It used to be let go, in silence, when its player typed
    anything at all in the minute its staging takes; and a scene that was open, and paid
    for, was ended by a question. An independent read, 25 December 2026.)"""
    if not decision(state):
        return False
    if state.pending_seq == walk.seq:
        return True
    return same_decision(_put_down(walk), put_of(state))


def page_says(at: Any, why: Any) -> dict[str, str]:
    """What a page may say of how far it has got: a step from the list, and a short code.
    Anything else it sends is dropped, so nothing a browser makes up is written down."""
    if not isinstance(at, str) or at not in PAGE_STEPS:
        return {}
    code = why if isinstance(why, str) and WHY_RE.fullmatch(why) else ""
    return {"page_step": at, "page_why": code}


def did_parts(did: Any) -> tuple[str, str, str, dict[str, str]] | None:
    """A page's count, taken apart: what its world listed, what was pressed, what the model
    refused, and what the page noted of the scene itself. None, for anything that is not
    in the one form: the count, and then at most one note of each kind, in their order."""
    if not isinstance(did, str):
        return None
    count, noted = did.rsplit("|", 1) if did.count("|") == 3 else (did, None)
    if not DID_RE.fullmatch(count):
        return None
    notes: dict[str, str] = {}
    last = -1
    for one in noted.split(",") if noted is not None else ():
        key, _, value = one.partition("=")
        at = list(NOTES).index(key) if key in NOTES else -1
        if at <= last or not NOTES[key].fullmatch(value):
            return None
        notes[key], last = value, at
    listed, pressed, refused = count.split("|")
    return listed, pressed, refused, notes


def place_key(model: str, asked: Mapping[str, Any], still: bytes) -> str:
    """What a built place is known by here: the model it was built on, and the words, the
    settings and the picture it was built from. Any of them changed is another place."""
    told = json.dumps({"model": model, "asked": asked}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(told.encode("utf-8") + hashlib.sha256(still).digest()).hexdigest()[:32]


def page_place(place: Any) -> str:
    """The vendor's name for a built place, as a page hands it on: as a name can look, or
    nothing."""
    return place if isinstance(place, str) and PLACE_RE.fullmatch(place) else ""


def page_did(did: Any) -> dict[str, str]:
    """What a page may say its buttons did: the count in its one form, or nothing."""
    return {"page_did": did} if did_parts(did) is not None else {}


# A scene with no story behind it, for the maker's own test: a starter world's opening
# picture, and words written by hand to go with it.
TRY_WORLD = "silent-bell"
TRY_SCENE = Scene(
    subject="the great bronze bell",
    base=(
        "A great bronze bell hung in an open timber bell tower above a snowy mountain "
        "village in clear winter light. The world contains EXACTLY ONE great bronze bell "
        "straight ahead at a fixed position AND EXACTLY ONE snowy village in the valley "
        "below at a fixed position. Soft painted illustration."
    ),
    idle="Meltwater gathers along the bell's rim and falls in slow bright drops.",
    travel="The timbers pass on either side as the way leads on around the bell.",
    acts=(
        Act(
            "Ring the bell",
            "The great bronze bell swings once on its beam and sounds, "
            "shedding its meltwater in a bright spray, and hangs still again.",
        ),
        Act(
            "Let it snow",
            "Snow begins to fall past the timbers and over the village "
            "below, thickening the white on every roof, and thins to a few slow flakes.",
        ),
    ),
    still="A great bronze bell in a timber tower above a snowy village.",
)
# The same, for a world: two pictures of one village lane, each with the paragraph that
# describes it, written the way the model's maker asks. One is in the game's own painted
# look and one is like a photograph, so that the maker can see what the model does with each.
TRY_KEY = "walk.try:"  # which of them a test scene opens on, by the scene's id
_LANE_AROUND = (
    "Timber houses with snow-laden roofs and wooden doors line both sides of the lane, with "
    "stone steps, split-rail fences and stacked firewood along the way, and a timber bell "
    "tower stands at the far end below pine-covered hills."
)
# The one thing to do there, as a story's own scene has one (``walk_scene.World``).
_LANE_TO_DO = {
    "aim": "A bronze bell hangs in the open timber bell tower at the far end of the lane: "
           "when she strikes it, it swings wide and rings out over the roofs, and snow slides "
           "from the tower's eaves.",
    "to_do": "Walk up to the bell tower and ring the bell.",
    "deed": "Ring the bell",
}  # fmt: skip
# And for a directed scene: one moment at the bell of that village, with a decision of two
# acts. Its picture was drawn for it and is the scene's first frame as it stands, so its
# words say what the picture shows and nothing it does not: the model's maker has an act
# play with whatever is in the scene, and with nothing else.
TRY_MOMENT_ART = "moment.jpg"
_RINGER = "The woman in the grey coat"
TRY_MOMENT = Moment(
    subject="the woman in the grey coat",
    who="a young woman with shoulder-length brown hair in a long grey wool coat and brown "
        "leather boots",
    stands="stands on the plank floor of an open timber bell tower with both hands closed "
           "on the thick bell rope, looking up at the bell",
    around="A great bronze bell hangs still in the timber frame above her, meltwater "
           "dripping from its rim. Behind her, through the open sides of the tower, a small "
           "crowd in winter coats stands in the snowy village square looking up, with "
           "timber houses and snow-covered mountains beyond.",
    waits="Smoke rises from the chimneys, drops fall from the bell's rim, the rope sways a "
          "little in her hands, and her breath shows in the cold.",
    light="Clear cold daylight, blue shadows on the snow, warm lamps lit along the square.",
    style="Hand-painted storybook gouache illustration with visible brushwork.",
    asks="The rope is in your hands. Ring the bell, or leave it silent?",
    deeds=(
        Deed(
            "Ring the bell",
            f"{_RINGER} hauls down hard on the rope with both hands: the great bronze bell "
            "swings wide and rings, and the meltwater along its rim flies off in a bright "
            "spray.",
            "ring",
        ),
        Deed(
            "Leave it silent",
            f"{_RINGER} lets go of the rope and walks out of the tower into the snowy "
            "square: the bell hangs still behind her.",
            "leave",
        ),
    ),
)  # fmt: skip
TRY_PLACES: dict[str, tuple[str, World]] = {
    "": (
        "scene.jpg",
        World(
            who="a young woman with shoulder-length brown hair in a long grey wool coat and "
                "brown leather boots",
            stands="walks up a snowy lane in a mountain village, her hands free at her sides",
            around=_LANE_AROUND,
            moves="Golden paper lanterns strung overhead sway and glow, bare twigs stir in "
                  "the snowbanks, and powder snow puffs up from her boots and leaves fresh "
                  "prints with every step.",
            light="Clear cold late-afternoon light, long blue shadows on the snow, warm lantern "
                  "gold against deep alpine blues.",
            style="Hand-painted storybook gouache illustration with visible brushwork.",
            **_LANE_TO_DO,
        ),
    ),
    "photo": (
        "scene-photo.jpg",
        World(
            who="a woman with shoulder-length brown hair in a long grey hooded wool coat and "
                "brown leather boots",
            stands="walks up a snowy lane in a mountain village, her hands free at her sides",
            around=_LANE_AROUND,
            moves="Golden paper lanterns strung between the houses sway and glow, icicles drip "
                  "from the eaves, and packed snow crunches under her boots and leaves fresh "
                  "prints with every step.",
            light="Low winter sun late in the afternoon, long cold shadows across the snow, "
                  "weathered dark timber and warm lantern gold.",
            style="Realistic cinematic game visuals.",
            **_LANE_TO_DO,
        ),
    ),
}  # fmt: skip


class Walks:
    def __init__(self, studio: Studio, reactor: Reactor | None, *, site: str = "") -> None:
        self.studio = studio
        self.e: Engine = studio.engine
        self.svc = studio.svc
        self.reactor = reactor
        self.config = studio.config.walk
        configured = str(self.svc.config.section("api").get("site") or "")
        self.site = (site or configured).rstrip("/")
        self.worlds_dir: Path = WORLDS_DIR
        # Which kinds of scene the pages this game serves can show.
        self.shows = pages_show(pages_folder(self.svc.config.section("api")))
        self._admit = threading.Lock()  # one page at a time is shown to a place
        self._looked = 0.0  # when runs that nothing holds were last looked for
        self._hand_looks = HAND_LOOKS  # looks left in which taps from before a start are handed on

    def install(self) -> Walks:
        self.e.walks = self
        self.e.extra_jobs[WALK_JOB] = self.job
        self.e.counter.also_forget.append(self.forget)
        return self

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    def _no_longer(self, why: str) -> TurnOutcome:
        """What a moment's card says once the moment is no longer set: where another is
        to be had. For a story put aside, that is in the story."""
        return self._notice("walk.act_aside" if why == "aside" else "walk.act_gone")

    def _notice(self, key: str, /, **values: Any) -> TurnOutcome:
        return TurnOutcome(Reply(kind="notice", text=self._t(key, **values), extra={"aside": True}))

    def _log(self, name: str, walk: Walk, **props: Any) -> None:
        self.svc.events.log(name, player_id=walk.player_id or None, table_id=walk.table_id or None,
                            walk=walk.id, **props)  # fmt: skip

    # -- the rows ------------------------------------------------------------------------------

    def get(self, walk_id: str) -> Walk | None:
        if not is_id(walk_id, WALK_ID):
            return None
        row = self.svc.db.query_one("SELECT * FROM walks WHERE id = ?", (walk_id,))
        return _walk(row) if row else None

    def _set(self, walk_id: str, **fields: Any) -> None:
        fields["updated_at"] = self.svc.clock.now()
        names = ", ".join(f"{name} = ?" for name in fields)
        with self.svc.db.tx() as conn:
            conn.execute(f"UPDATE walks SET {names} WHERE id = ?", (*fields.values(), walk_id))

    def _set_if(self, walk: Walk, **fields: Any) -> bool:
        """Write to a scene only if it is still held as the caller saw it: the same run at
        the vendor, or none. A look that took a moment must not write over what another
        did meanwhile."""
        fields["updated_at"] = self.svc.clock.now()
        names = ", ".join(f"{name} = ?" for name in fields)
        with self.svc.db.tx() as conn:
            took = conn.execute(
                f"UPDATE walks SET {names} WHERE id = ? AND session_id IS ?",
                (*fields.values(), walk.id, walk.session_id),
            ).rowcount
        return bool(took == 1)

    def _where(self, clause: str, params: tuple[Any, ...] = ()) -> list[Walk]:
        rows = self.svc.db.query(f"SELECT * FROM walks WHERE {clause}", params)
        return [_walk(row) for row in rows]

    def _open_for(self, table_id: str, campaign_id: str) -> Walk | None:
        """The scene of a story that is not yet over, if it has one."""
        marks = ", ".join("?" for _ in OPEN)
        found = self._where(
            f"table_id = ? AND campaign_id = ? AND status IN ({marks}) "
            "ORDER BY created_at DESC LIMIT 1",
            (table_id, campaign_id, *OPEN),
        )
        return found[0] if found else None

    def _open_of(self, player_id: str) -> list[Walk]:
        marks = ", ".join("?" for _ in OPEN)
        return self._where(
            f"player_id = ? AND status IN ({marks}) AND means != 'maker' ORDER BY created_at",
            (player_id, *OPEN),
        )

    def _runs(self, walk: Walk) -> WalkConfig:
        """The settings a scene runs under: the game's own, unless it was made for
        another model (the maker's own try of the other kind of scene)."""
        if not walk.model or walk.model == self.config.model:
            return self.config
        return self.studio.config.walk_on(walk.model)

    # -- may one be made? ----------------------------------------------------------------------

    @property
    def at_decision(self) -> bool:
        """Whether a story offers its scene at its last decision, where the act that is
        tapped is its player's answer, and not once the story has ended (``scenes.at``
        in the maker's settings)."""
        return self.svc.config.scenes_at == "decision"

    def _open(self) -> bool:
        """The switch, the vendor's key, and an address for the page that shows a scene."""
        return bool(self.reactor is not None and self.site and self.svc.switches.get(SWITCH))

    def on(self) -> bool:
        """Whether scenes are open at all: the switch, the vendor's key, an address for
        the page that shows them, and a page that can show the kind of scene the game
        runs. An engine brought up to date ahead of its pages offers nobody a scene that
        the page they would open could not play."""
        return self._open() and self.config.kind in self.shows

    def _painter(self, platform: str) -> bool:
        """Whether a scene's opening picture can be drawn, and shown, for this platform."""
        studio = self.studio
        return (
            studio.fal is not None
            and platform in studio.shows
            and studio.config.piece("walk_still") is not None
            and not self.svc.switches.get("media_paused")
        )

    def can_make(self, platform: str) -> bool:
        """Whether a scene can be made of a story that has ended. A directed scene is
        made at a story's last decision and nowhere else: a game set to run that kind
        throughout, or to offer its scenes there, makes none of an ended story."""
        return (
            self.on()
            and self.config.kind != DIRECTED
            and not self.at_decision
            and self._painter(platform)
            and not retired.gone(self.svc, self.config.model)
        )

    def can_stage(self, platform: str) -> bool:
        """Whether a story's last decision can be staged here: stories are set to offer
        it, scenes are open, and the game's pages can show a directed scene."""
        return (
            self.at_decision
            and self._open()
            and DIRECTED in self.shows
            and self._painter(platform)
            and not retired.gone(self.svc, self.studio.config.act.model)
        )

    def _sold_on(self, state: CampaignState) -> bool:
        """Nothing is sold one at a time on a story built on someone else's property."""
        return not state.notes.get("inspired") or bool(self.svc.switches.get(ONEOFFS_ON_INSPIRED))

    def _means(self, player_id: str, state: CampaignState | None, but: str = "") -> str:
        """How this player would pay for one more scene: "plan", "credit", or "". A scene
        already asked for and not yet over holds its place: nobody builds five scenes on
        the strength of one. ``but`` names a scene that is about to be let go, and holds
        nothing."""
        player = self.svc.identities.get_player(player_id)
        held = [
            walk for walk in self._open_of(player_id) if walk.id != but and not self._gone(walk)
        ]
        from_plan = sum(1 for walk in held if walk.means == "plan")
        from_credit = sum(1 for walk in held if walk.means == "credit")
        if player is not None:
            left = self.svc.entitlements.standing(player).left(ALLOWANCE)
            if left - from_plan > 0:
                return "plan"
        sold = state is None or self._sold_on(state)
        if sold and self.svc.allowances.unused(player_id, CREDIT) - from_credit > 0:
            return "credit"
        return ""

    def _gone(self, walk: Walk) -> bool:
        """Let go of a moment nobody can step into any more: staged, or being staged, for
        a decision its story no longer waits on. It was let go only when its dead card
        was tapped, and until then it held its player's scene: answered where the story
        is told, a moment kept them from stepping into their next story's decision for a
        week (an independent read, 25 December 2026). Returns whether it is gone."""
        if walk.seq is None or self._waiting(walk):
            return False
        return self._drop(walk, "its moment passed")

    def _drop(self, walk: Walk, why: str) -> bool:
        """Mark a scene that was never started as one that never will be. Only one that
        is still not started: a scene begun in the instant between a look and this
        would be left running at the vendor with nothing to end it and nothing to book
        it. (One that has begun is ended by the watcher, and booked.)"""
        with self.svc.db.tx() as conn:
            took = conn.execute(
                "UPDATE walks SET status = ?, ended_reason = ?, updated_at = ? "
                "WHERE id = ? AND status IN (?, ?)",
                (EXPIRED, why, self.svc.clock.now(), walk.id, BUILDING, READY),
            ).rowcount
        return bool(took == 1)

    def _still_good(self, walk: Walk) -> bool:
        """Whether the way a scene was to be paid for is still there, now that it is
        about to be started."""
        if walk.means == "maker":
            return True
        player = self.svc.identities.get_player(walk.player_id)
        if player is None or player.status != "active":
            return False
        if walk.means == "plan":
            return self.svc.entitlements.standing(player).left(ALLOWANCE) > 0
        return self.svc.allowances.unused(walk.player_id, CREDIT) > 0

    def _on_sale(self, player_id: str, platform: str, state: CampaignState) -> bool:
        product = self.svc.catalogue.products.get(CREDIT)
        player = self.svc.identities.get_player(player_id)
        return (
            product is not None
            and product.enabled
            and bool(self.e.shop.open(platform, player))
            and self._sold_on(state)
        )

    def within_reach(
        self, player_id: str, platform: str, state: CampaignState, table: TableRef | None,
        campaign_id: str = "",
    ) -> bool:  # fmt: skip
        """Would asking lead anywhere: to a scene being made, to one that is waiting, or
        to one that can be bought? A button that leads nowhere is not shown."""
        if not state.ended or state.form == "daily" or not self.can_make(platform):
            return False
        if table is None or table.kind == "group":
            return False
        if campaign_id and self._open_for(table.id, campaign_id) is not None:
            return True
        return bool(self._means(player_id, state)) or self._on_sale(player_id, platform, state)

    def at_hand(
        self, player_id: str, platform: str, state: CampaignState, table: TableRef | None,
        campaign_id: str,
    ) -> bool:  # fmt: skip
        """Would "Step inside" under a story's last decision lead anywhere: to the moment
        being staged, to one that is waiting, or to one that can be bought? A story has
        one such scene: once it has been stepped into, the button is not shown again."""
        if not decision(state) or not self.can_stage(platform):
            return False
        if table is None or table.kind == "group":
            return False
        if self._stepped_into(table.id, campaign_id):
            return False
        held = self._open_for(table.id, campaign_id)
        if held is not None and matches(held, state):
            return True  # being staged, or waiting, for this very decision
        if held is not None and held.status in RUNNING:
            # The story's one scene is open, on a moment it has since gone on from. It is
            # about to be ended, and will have been the story's scene: nothing leads on.
            return False
        # One made for another decision of this story is let go when the button is tapped.
        gone = held.id if held is not None else ""
        means = self._means(player_id, state, but=gone)
        return bool(means) or self._on_sale(player_id, platform, state)

    def _stepped_into(self, table_id: str, campaign_id: str) -> bool:
        """Whether this story's last decision has had its scene: one that played, or one
        that is playing the act that was tapped in it."""
        return bool(self._where(
            "table_id = ? AND campaign_id = ? AND seq IS NOT NULL "
            "AND (status = ? OR deed IS NOT NULL) LIMIT 1",
            (table_id, campaign_id, DONE),
        ))  # fmt: skip

    # -- asking for one ------------------------------------------------------------------------

    def stage(
        self, action: Action, row: CampaignRow, state: CampaignState, looks: Mapping[str, str]
    ) -> TurnOutcome:
        """A player has asked to step into their story's last decision. The moment is
        staged behind the story, which goes on waiting for its answer: the choices under
        it stay where they are, and whichever is answered first, there or in the scene,
        is the answer. ``looks`` is how those the story has met look, by name."""
        table = self.e.table_of(action)
        if table is None or table.kind == "group":
            return self._notice("walk.private_only")
        if not decision(state):
            return self._notice("walk.no_decision")
        if not self.can_stage(action.platform):
            return self._notice("walk.not_open")
        if self._stepped_into(table.id, row.id):
            return self._notice("walk.used", title=state.title)
        held = self._open_for(table.id, row.id)
        if held is not None and held.status == BUILDING and matches(held, state):
            # Being staged. Its job is named again with it: a game that stopped between
            # writing the moment down and finishing the turn that asked for it had left a
            # moment nobody was staging, and every tap was told it was on its way.
            return replace(
                self._standing(held, state.title),
                outbox=[_job(held.id, row.id, action.player_id, looks)],
            )
        if held is not None and (held.status in RUNNING or matches(held, state)):
            return self._standing(held, state.title)
        # One made for the decision as it stood before the story moved holds nothing: it
        # is let go here, and the moment is staged as it stands now.
        means = self._means(action.player_id, state)
        if not means:
            return self._offer(action, state, at_decision=True)
        if self.misses_today(action.player_id) >= self.config.misses_a_day:
            return self._notice("walk.not_today")
        runs = self.studio.config.act
        walk_id, now = new_id(WALK_ID), self.svc.clock.now()
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
                "cap_seconds, created_at, updated_at, model, seq, put) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (walk_id, action.player_id, table.id, row.id, means, BUILDING, runs.seconds,
                 now, now, runs.model, state.pending_seq, json.dumps(put_of(state))),
            )  # fmt: skip
        self.svc.events.log("walk.asked", player_id=action.player_id, table_id=table.id,
                            walk=walk_id, means=means, at="decision")  # fmt: skip
        return TurnOutcome(
            Reply(kind="notice", text=self._t("walk.staging"), extra={"aside": True}),
            outbox=[_job(walk_id, row.id, action.player_id, looks)],
        )

    def ask(
        self, store: TableStore, action: Action, row: CampaignRow, state: CampaignState
    ) -> TurnOutcome:
        if not state.ended:
            return self._notice("walk.not_finished")
        table = self.e.table_of(action)
        if table is None or table.kind == "group":
            return self._notice("walk.private_only")
        if not self.can_make(action.platform):
            return self._notice("walk.not_open")
        held = self._open_for(table.id, row.id)
        if held is not None and held.status == BUILDING:
            return replace(
                self._standing(held, state.title),
                outbox=[_job(held.id, row.id, action.player_id)],
            )
        if held is not None:
            return self._standing(held, state.title)
        means = self._means(action.player_id, state)
        if not means:
            waiting = self._open_of(action.player_id)
            if waiting:
                return self._notice("walk.waiting", title=self._title_of(waiting[0]))
            return self._offer(action, state)
        if self.misses_today(action.player_id) >= self.config.misses_a_day:
            return self._notice("walk.not_today")  # nothing is built that would not start
        walk_id = new_id(WALK_ID)
        now = self.svc.clock.now()
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
                "cap_seconds, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (walk_id, action.player_id, table.id, row.id, means, BUILDING,
                 self.config.seconds, now, now),
            )  # fmt: skip
        self.svc.events.log("walk.asked", player_id=action.player_id, table_id=table.id,
                            walk=walk_id, means=means)  # fmt: skip
        return TurnOutcome(
            Reply(kind="notice", text=self._t("walk.started", title=state.title),
                  extra={"aside": True}),
            outbox=[_job(walk_id, row.id, action.player_id)],
        )  # fmt: skip

    def _title_of(self, walk: Walk) -> str:
        state = self._state(walk)
        return state.title if state is not None else ""

    def _standing(self, walk: Walk, title: str) -> TurnOutcome:
        """Where a scene that is not yet over stands, said to its player."""
        if walk.status == BUILDING:
            return self._notice("walk.on_its_way", title=title)
        if walk.status in RUNNING:
            return self._notice("walk.open_now", title=title)
        return self._ready_card(walk, title)

    def _ready_card(self, walk: Walk, title: str) -> TurnOutcome:
        go = Choice(key=f"wk:go:{walk.id}", label=self._t("walk.button"), emoji=WALK_EMOJI)
        text = (
            self._t("walk.act_ready")
            if walk.seq is not None
            else self._t("walk.ready", title=title, seconds=walk.cap_seconds)
        )
        return TurnOutcome(Reply(kind="card", text=text, choices=(go,), extra={"aside": True}))

    def _offer(
        self, action: Action, state: CampaignState, at_decision: bool = False
    ) -> TurnOutcome:
        product = self.svc.catalogue.products.get(CREDIT)
        if product is None or not self._on_sale(action.player_id, action.platform, state):
            key = "walk.not_on_inspired" if not self._sold_on(state) else "walk.not_open"
            return self._notice(key)
        self.svc.events.log("offer.shown", player_id=action.player_id,
                            table_id=action.table_id, where="walk")  # fmt: skip
        text = (
            self._t("walk.act_offer", stars=product.stars)
            if at_decision
            else self._t("walk.offer", title=state.title, stars=product.stars,
                         seconds=self.config.seconds)
        )  # fmt: skip
        if action.platform in self.e.shop.stores:
            # In the app a thing is bought on the Plans screen, with the store's own price.
            return TurnOutcome(Reply(kind="card", text=text.rsplit(". ", 1)[0] + ".",
                                     extra={"aside": True, "open": "plans"}))  # fmt: skip
        label = self._t("plans.buy", name=product.name, stars=product.stars)
        buy = Choice(key=f"buy:{CREDIT}", emoji="⭐", label=label)
        return TurnOutcome(Reply(kind="card", text=text, choices=(buy,), extra={"aside": True}))

    def worth_saying(self, action: Action) -> bool:
        """Whether the scene the game is about to announce is still there to open."""
        walk = self.get(str(action.data.get("walk") or ""))
        return walk is not None and walk.status == READY

    def said(self, action: Action) -> TurnOutcome:
        """The game's own word at a table that a scene is ready."""
        walk = self.get(str(action.data.get("walk") or ""))
        if walk is None or walk.status != READY:
            return TurnOutcome(Reply(kind="none", text=""))
        return self._ready_card(walk, self._title_of(walk))

    def menu(self, action: Action, key: str) -> TurnOutcome | None:
        if not key.startswith("wk:go:"):
            return None
        walk = self.get(key.split(":", 2)[2])
        if walk is None or walk.player_id != action.player_id or walk.table_id != action.table_id:
            return self._notice("walk.gone")
        title = self._title_of(walk)
        if walk.status != READY:
            if walk.status in (BUILDING, *RUNNING):
                return self._standing(walk, title)
            if walk.seq is not None and walk.status == FAILED:
                # It could not be staged, or would not start: its story may well be
                # waiting still, and is not said to have gone on.
                return self._notice("walk.act_failed")
            if walk.seq is not None and walk.status != DONE:
                return self._no_longer(self._stands(walk)[1])
            return self._notice("walk.used" if walk.status == DONE else "walk.gone", title=title)
        waits, why = self._stands(walk) if walk.seq is not None else (None, "")
        if walk.seq is not None and waits is None:
            # The story was answered where it is told, or put aside, before the scene
            # was opened.
            self._drop(walk, "its moment passed")
            return self._no_longer(why)
        if not self.on():
            return self._notice("walk.not_open")
        url = self.pass_for(walk)
        if not url:
            # It began, or went, between the look and the making of the pass.
            now = self.get(walk.id)
            if now is not None and now.status in (BUILDING, *RUNNING):
                return self._standing(now, title)
            return self._notice("walk.gone")
        opens = Choice(key="open", label=self._t("walk.open"), emoji=WALK_EMOJI, url=url)
        text = self._t("walk.pass", minutes=max(1, self.config.pass_seconds // 60))
        return TurnOutcome(Reply(kind="card", text=text, choices=(opens,), extra={"aside": True}))

    # -- building it ---------------------------------------------------------------------------

    def _queue(self, table_id: str, work: Any) -> Any:
        """Do something to a table's own files behind whatever the table is doing."""
        return self.svc.queues.submit(table_id, work).result(timeout=90)

    def _state(self, walk: Walk) -> CampaignState | None:
        home = self.svc.config.home
        if not walk.campaign_id or not TableStore.exists(home, walk.table_id):
            return None
        with TableStore(home, walk.table_id, self.svc.clock) as store:  # a look: it only reads
            row = store.campaign(walk.campaign_id)
        if row is None or not row.state:
            return None
        return load_state(row.state)

    def job(self, job: Job) -> None:
        walk = self.get(str(job.payload.get("walk") or ""))
        if walk is None or walk.status != BUILDING:
            return
        home = self.svc.config.home
        if not TableStore.exists(home, walk.table_id):
            self._set(walk.id, status=EXPIRED, ended_reason="its table is gone")
            return
        with TableStore(home, walk.table_id, self.svc.clock) as store:
            row = store.campaign(walk.campaign_id)
            if row is None or not row.state:
                self._set(walk.id, status=EXPIRED, ended_reason="its story is gone")
                return
            state = load_state(row.state)
            journal = store.journal_tail(row.id, limit=100_000)
            kept = store.meta_get(_kept_under(walk))
        staged = walk.seq is not None
        if staged:
            if self._stands(walk)[0] is None:
                # Answered where the story is told, or put aside there, before its moment
                # was staged: nothing is made, and nothing is said of it.
                self._drop(walk, "its moment passed")
                return
            walk = self.get(walk.id) or walk  # it follows a decision put again meanwhile
        looks = job.payload.get("looks")
        looks = {str(k): str(v) for k, v in looks.items()} if isinstance(looks, dict) else {}
        scene, still = self._kept(walk, kept)
        try:
            if scene is None:
                scene = self._write(job, walk, state, journal, looks)
            if still is None:
                still = self._draw(job, walk, state, scene, looks)
        except (LLMError, SceneInvalid, MediaError, BudgetExceeded) as failed:
            self._set(walk.id, status=FAILED, ended_reason=type(failed).__name__)
            self._log("walk.failed", walk, why=type(failed).__name__, step="build")
            self.e.system_action(
                walk.table_id,
                SAY,
                key=f"say:{job.id}",
                data={"say": "walk.act_failed" if staged else "walk.failed"},
            )
            return
        words = json.dumps(
            {"scene": scene.to_json(), "still": still, "seq": state.pending_seq, "walk": walk.id}
            if staged
            else {"scene": scene.to_json(), "still": still, "seq": None},
            ensure_ascii=False,
        )
        campaign = walk.campaign_id

        def keep() -> bool:
            if not TableStore.exists(home, walk.table_id):
                return False
            with TableStore(home, walk.table_id, self.svc.clock) as table:
                found = table.campaign(campaign)
                if found is None or found.status == "deleted":
                    return False
                if staged and self._read(table, walk)[0] is None:
                    return False  # the story moved on while its moment was being staged
                table.meta_set(_kept_under(walk), words)
            return True

        if not self._queue(walk.table_id, keep):
            self._drop(walk, "its story is gone")
            return
        with self.svc.db.tx() as conn:
            made = conn.execute(
                "UPDATE walks SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
                (READY, self.svc.clock.now(), walk.id, BUILDING),
            ).rowcount
        if made != 1:
            return  # let go while it was being staged: it is not brought back, nor announced
        self._log("walk.ready", walk)
        self.e.system_action(walk.table_id, WALK, key=f"walk:{walk.id}:ready",
                             data={"walk": walk.id, "story": campaign})  # fmt: skip

    def _kept(self, walk: Walk, kept: str | None) -> tuple[Place | None, str | None]:
        """A scene written for this story before, and its still, if both are still here:
        a second scene of the same story is the same place. One written for the other
        kind of model is not used: its words and its picture were made for that model,
        and both are made again."""
        if not kept:
            return None, None
        try:
            raw = json.loads(kept)
            scene = place_from_json(raw["scene"])
        except (ValueError, KeyError, TypeError):
            return None, None
        mine = raw.get("seq") == walk.seq or (walk.seq is not None and raw.get("walk") == walk.id)
        if scene.kind != self._runs(walk).kind or not mine:
            # Written for the other kind of model, or for a decision the story has since
            # moved on from: its words and its picture are made again. (A moment whose
            # decision was put again is the same moment: it is known by its scene.)
            return None, None
        name = str(raw.get("still") or "")
        home = self.svc.config.home
        there = mediastore.find(home, walk.table_id, walk.campaign_id, name) is not None
        return scene, name if there else None

    def _write(
        self, job: Job, walk: Walk, state: CampaignState, journal: list[dict[str, Any]],
        looks: Mapping[str, str],
    ) -> Place:  # fmt: skip
        """Have the top writer turn the story's own record into a scene's parts: a place
        to walk in, or, for a scene at the story's last decision, the moment and an act
        for each of its choices."""
        player = self.svc.identities.get_player(walk.player_id)
        deadline = Deadline(self.svc.clock, WRITER_SECONDS)
        asked: dict[str, Any] = {
            "budget": self.e.line_for(player),
            "timeout_s": deadline.allow(WRITER_SECONDS, reserve=1.0),
            "meta": {"player_id": walk.player_id, "table_id": walk.table_id, "turn_id": job.id},
        }
        choices = decision(state) if walk.seq is not None else []
        if choices:
            request = moment_request(state, journal, choices, looks, **asked)
        else:
            request = scene_request(state, journal, kind=self.config.kind, **asked)
        last: Exception = SceneInvalid("no answer")
        for skip in (0, 1):
            result = self.e.models.call("planner", request, tier="top", deadline=deadline,
                                        skip=skip)  # fmt: skip
            if result.refused:
                raise SceneInvalid("the writer declined")
            try:
                if choices:
                    return moment_from(result.data, state, choices, looks)
                return scene_from(result.data, state, self.config.kind)
            except SceneInvalid as bad:
                last = bad
                self.svc.events.log("turn.invalid_output", role="walk", why=str(bad)[:200])
        raise last

    def _draw(
        self, job: Job, walk: Walk, state: CampaignState, scene: Place,
        looks: Mapping[str, str],
    ) -> str:  # fmt: skip
        """Draw the wide still the scene opens on, and keep it beside its story. Returns
        the name it is kept under. A world's maker takes a picture only of a certain
        shape and size, so one that is not is refused here, where nothing is yet held at
        the vendor.

        A moment is the story itself, with its people in it, and its picture is the
        scene's first frame as it stands. So where the player's plan keeps its people
        recognisable it is drawn from their faces, as every picture of that story was:
        the hero's, and the face of whoever else its words plainly describe."""
        studio = self.studio
        part = _named(Job(id=f"walk:{walk.id}", kind=WALK_JOB, table_id=walk.table_id,
                          payload={"campaign": walk.campaign_id, "player": walk.player_id,
                                   "looks": dict(looks)},
                          priority=job.priority, attempts=job.attempts), "still")  # fmt: skip
        done = studio._row(part.id)
        url = str(done["url"]) if done is not None and done["url"] else ""
        if not url:
            faces_of = self._faces(part, walk, state, scene)
            if faces_of:
                piece, role = studio.config.piece("consistent"), "consistent"
                assert piece is not None
                prompt = picture_prompt(
                    state.style, scene.still, rating=state.settings.rating, frame=COVER,
                    faces=[look for _, look in faces_of],
                )  # fmt: skip
                asked = studio._image_payload(piece, prompt, [held for held, _ in faces_of], COVER)
            else:
                piece, role = studio.config.piece("walk_still"), "walk_still"
                assert piece is not None
                asked = studio._image_payload(piece, still_prompt(state, scene))
            made = studio._make(part, role, asked)
            url = made.url
            studio._write(part, "walk", "made", url=url, cost=made.cost)
        name = studio._copy(part, url)
        if not name:
            raise MediaError("the still could not be kept")
        if scene.kind in BUILT:
            found = mediastore.read(self.svc.config.home, walk.table_id, walk.campaign_id, name)
            trouble = opening_trouble(found[0] if found else b"")
            if trouble:
                raise MediaError(trouble)
        return name

    def _faces(
        self, part: Job, walk: Walk, state: CampaignState, scene: Place
    ) -> list[tuple[str, str]]:
        """The faces a moment's picture is drawn from, each with how its person looks:
        the hero's, who is always in it, and those of whoever else it shows. None for a
        place to walk in, or where the player's plan does not keep faces."""
        if not isinstance(scene, Moment):
            return []
        player = self.svc.identities.get_player(walk.player_id)
        plan = self.svc.entitlements.standing(player).plan if player is not None else None
        if plan is None or not plan.consistent_characters:
            return []
        hero = next((seat for seat in state.players() if seat.look), None)
        held = self.studio._portrait(part, state) if hero is not None else ""
        if not held or hero is None:
            return []
        return [(held, hero.look), *self.studio._faces_in(part, state, scene.still)]

    def _stands(self, walk: Walk) -> tuple[CampaignState | None, str]:
        """The story's state, while the decision a scene was staged for still waits there
        for its answer; otherwise nothing. And a word on how it stands:

        - "aside": the story has been put aside for another at its table, or a branch of
          it is being told. A tap is played in the story a table is telling, so a scene
          waits only on that one.
        - "moved": the story waits on another decision, or on this one put again in other
          words.
        - "answered": it has gone on from its last decision, or has ended, or is gone.
        - "busy": the decision waits, and a move made where the story is told is waiting
          for its scene ("Try again"). Whatever is tapped next there finishes that move
          and is not played as itself, so a scene's tap is not taken until it is told.
          The move may be the answer or may be a question: the scene is kept either way.
          (It was taken for an answer, and a question whose telling failed, or words the
          referee never got to rule on, ended a scene that was open and paid for. An
          independent reader's second pass, 25 December 2026.)

        Where the same decision has been put again as a new turn, the scene follows it."""
        home = self.svc.config.home
        if walk.seq is None or not walk.campaign_id or not TableStore.exists(home, walk.table_id):
            return None, "answered"
        with TableStore(home, walk.table_id, self.svc.clock) as store:  # a look: it only reads
            state, why = self._read(store, walk)
        if state is not None and state.pending_seq != walk.seq:
            with self.svc.db.tx() as conn:
                conn.execute(
                    "UPDATE walks SET seq = ?, updated_at = ? WHERE id = ? AND seq = ?",
                    (state.pending_seq, self.svc.clock.now(), walk.id, walk.seq),
                )
        return state, why

    def _read(self, store: TableStore, walk: Walk) -> tuple[CampaignState | None, str]:
        """How a scene's story stands (``_stands``), read through a table that is open."""
        row = store.campaign(walk.campaign_id)
        if row is None or not row.state:
            return None, "answered"
        if store.active_campaign_id() != walk.campaign_id:
            return None, "aside"
        state = load_state(row.state)
        if not matches(walk, state):
            return None, "moved" if decision(state) else "answered"
        # The table's held move is its open story's, which this one is.
        held = store.meta_get(HELD_ROLL)
        turn = store.turn_by_seq(int(held)) if held and held.isdigit() else None
        # (A mark is left even where nothing was rolled, and may be an old one: a move
        # waits only where its dice were cast against the decision as it now stands.)
        waits = turn is not None and turn.work.get("pending_seq") == state.pending_seq
        return state, "busy" if waits else ""

    def _waiting(self, walk: Walk) -> CampaignState | None:
        """The story's state while the decision a scene was staged for still waits."""
        return self._stands(walk)[0]

    def _passed(self, walk: Walk, why: str | None = None) -> str:
        """What a page is told of a moment that can no longer be stepped into."""
        why = self._stands(walk)[1] if why is None else why
        # (One let go while its story still waits, as when the story was put aside and
        # has been come back to, is no longer set: there is a way in under the decision.)
        said = {"aside": "walk.act_aside", "moved": "walk.act_gone", "": "walk.act_gone",
                "busy": "walk.act_gone"}  # fmt: skip
        return self._t(said.get(why, "walk.answered"))

    # -- the pass ------------------------------------------------------------------------------

    def pass_for(self, walk: Walk, lasts: int = 0) -> str:
        """A way in, for whoever is handed it, once, soon. Making a new one ends the last,
        and signs out any page that held the scene before it began. A scene that has
        begun is its page's: no pass is made for it, and "" comes back."""
        secret = secrets.token_urlsafe(24)
        now = self.svc.clock.now()
        with self.svc.db.tx() as conn:
            made = conn.execute(
                "UPDATE walks SET pass_hash = ?, page_hash = NULL, waiting_since = NULL, "
                "pass_expires = ?, updated_at = ? WHERE id = ? AND status = ?",
                (_hash(secret), now + (lasts or self.config.pass_seconds), now, walk.id, READY),
            ).rowcount
        return f"{self.site}/walk#{secret}" if made == 1 else ""

    def _by_page(self, token: str) -> Walk:
        found = self._where("page_hash = ?", (_hash(token),)) if token else []
        if not found:
            raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
        return found[0]

    def _material(self, walk: Walk) -> tuple[Place, bytes, str, str]:
        """A scene's words, its still, the still's kind, and the title to show."""
        home = self.svc.config.home
        if walk.means == "maker" and not walk.campaign_id:
            place, art = try_place(self.svc.db, self._runs(walk), walk.id, self.worlds_dir)
            if not art.is_file():
                raise WalkRefused("gone", "the test scene's picture is not here", 404)
            return place, art.read_bytes(), "image/jpeg", "A test scene"
        if TableStore.exists(home, walk.table_id):
            with TableStore(home, walk.table_id, self.svc.clock) as store:  # only reads
                kept = store.meta_get(_kept_under(walk))
                row = store.campaign(walk.campaign_id)
            scene, name = self._kept(walk, kept)
            found = mediastore.read(home, walk.table_id, walk.campaign_id, name) if name else None
            if scene is not None and found is not None and row is not None and row.state:
                return scene, found[0], found[1], load_state(row.state).title
        # One that is running is left to the watcher, which ends it and books it: marked
        # as gone here, it ran on at the vendor with nothing to end it.
        self._drop(walk, "its story is gone")
        raise WalkRefused("gone", "that scene is no longer here", 404)

    def open(self, secret: str) -> dict[str, Any]:
        """Trade a pass for a page's own token, once. What comes back is what the page
        needs to show the scene: its words, and how long it runs."""
        if not self.on():
            raise WalkRefused("not_open", "scenes are not open just now", 404)
        now = self.svc.clock.now()
        found = self._where("pass_hash = ?", (_hash(secret),)) if secret else []
        walk = found[0] if found else None
        if walk is None or walk.status != READY:
            self.svc.events.log("walk.refused", why="pass")
            raise WalkRefused("pass_used", USED)
        if walk.pass_expires is None or walk.pass_expires < now:
            self._set(walk.id, pass_hash=None, pass_expires=None)
            self._log("walk.refused", walk, why="stale")
            raise WalkRefused("pass_stale", "this link has run out: ask for the scene again")
        scene, _, _, title = self._material(walk)
        token = secrets.token_urlsafe(32)
        with self.svc.db.tx() as conn:
            # Only one of two pages that show the same pass in the same instant gets in.
            took = conn.execute(
                "UPDATE walks SET pass_hash = NULL, pass_expires = NULL, page_hash = ?, "
                "page_seen = ?, page_live = NULL, updated_at = ? WHERE id = ? AND pass_hash = ? "
                "AND status = ?",
                (_hash(token), now, now, walk.id, _hash(secret), READY),
            ).rowcount
        if took != 1:
            self._log("walk.refused", walk, why="raced")
            raise WalkRefused("pass_used", USED)
        self._log("walk.opened", walk)
        runs = self._runs(walk)
        opened = {"token": token, "title": title, "seconds": walk.cap_seconds,
                  "model": runs.model, "kind": scene.kind,
                  "scene": asked_of(scene, runs)}  # fmt: skip
        if isinstance(scene, Moment):
            # What it asks, and the acts to tap. How long it waits is said as it plays.
            # ``story`` says a tap there is an answer to a story, which then goes on.
            # ``hold`` says the page is to hold the moment with the model's own pause.
            # ``clip`` says the page is to record the act, for the game to send on.
            held = {"hold": "pause"} if self.svc.config.scenes_hold == "pause" else {}
            kept = {"clip": True} if self._clip_wanted(walk) else {}
            tap = {**scene.to_tap(), "story": walk.seq is not None, **held, **kept}
            return {**opened, "tap": tap}
        # What there is to do there, where the scene has such a thing: the page says so
        # before the place opens and while it is walked in.
        to_do = scene.to_do_there() if isinstance(scene, World) else None
        return {**opened, "aim": to_do} if to_do else opened

    def still(self, token: str) -> tuple[bytes, str]:
        """The picture a scene opens on, for the page that holds the scene. A world is
        normally built by the engine's own word to the vendor, with the picture already
        there. This is for the one case in which the vendor did not take that word, and
        the page has to hand the picture over itself."""
        walk = self._by_page(token)
        if walk.status not in (READY, *RUNNING):
            raise WalkRefused("over", "this scene is over", 410)
        _, still, kind, _ = self._material(walk)
        return still, kind

    # -- a place, and the scene started at the vendor ------------------------------------------

    def places(self) -> int:
        return places_held(self.svc.db, self.config)

    def price(self) -> float:
        return price_booked(self.svc.db, self.config)

    def refresh(self, force: bool = False) -> None:
        """Read the vendor's own word on price and places, a few times a day: the price
        of the model scenes run on, and of the directed scene's, which is dearer."""
        reactor = self.reactor
        if reactor is None:
            return
        now = self.svc.clock.now()
        models = dict.fromkeys((self.config.model, self.studio.config.act.model))
        seen = self.svc.db.kv_get(MODELS_SEEN_KEY)
        if force or not seen or now - float(seen) >= FRESH_SECONDS:
            # Whether the vendor still serves each of them: it retires a model with notice.
            retired.look(self.svc, reactor, tuple(models))
            self.svc.db.kv_set(MODELS_SEEN_KEY, f"{now:.0f}")
        for key, model in (*((price_key(model), model) for model in models), (PLACES_KEY, "")):
            known = self.svc.db.kv_get(key)
            try:
                read_at = float(known.split("|")[1]) if known else 0.0
            except (ValueError, IndexError):
                read_at = 0.0
            if not force and now - read_at < FRESH_SECONDS:
                continue
            try:
                value = reactor.price(model) if model else reactor.places()
            except VendorError:
                continue
            if value:
                self.svc.db.kv_set(key, f"{value}|{now:.0f}")

    def spent_today(self) -> float:
        since = self.svc.clock.now() - 86_400.0
        value = self.svc.db.scalar(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger WHERE kind = 'walk' AND ts >= ?",
            (since,),
        )
        return float(value or 0.0)

    def _line(self, walk: Walk) -> str:
        if walk.means == "maker":
            return "media_tests" if self.svc.config.env != "prod" else self.e.spend_line
        return self.e.line_for(self.svc.identities.get_player(walk.player_id))

    def misses_today(self, player_id: str) -> int:
        """How many scenes this player started in the last day that never played. Each is
        a place held at the vendor, paid for by the game and not by the player: on a
        connection that cannot carry the picture they would come to nothing without end."""
        since = self.svc.clock.now() - 86_400.0
        return int(self.svc.db.scalar(
            "SELECT COUNT(*) FROM usage_ledger WHERE kind = 'walk' AND ok = 0 AND player_id = ? "
            "AND ts >= ?", (player_id, since)) or 0)  # fmt: skip

    def enter(self, token: str, can: Any = (), inside: Any = "") -> dict[str, Any]:
        """A page asks for its scene to begin. It is told to go, with a token that
        reaches that one scene, or to wait, with how many are ahead of it.

        ``can`` is what the page says it knows how to show. A browser keeps a page it
        has loaded before, so after the game is brought up to date a page from before
        may still ask: one that cannot show the kind of scene the game now runs is
        turned away here, before anything is started at the vendor or counted against
        anyone.

        ``inside`` is where the page says it was opened, when that is a browser inside
        another app: one of two words, and anything else is not written down. It is kept
        beside the scene for its maker to read, and decides nothing."""
        where = inside if isinstance(inside, str) and inside in PAGE_INS else None
        walk = self._by_page(token)
        if not self.on():
            raise WalkRefused("not_open", "scenes are not open just now", 404)
        shows = can if isinstance(can, list | tuple) else ()
        kind = self._runs(walk).kind
        if kind != KEYS and kind not in shows:
            self._log("walk.refused", walk, why="old_page")
            raise WalkRefused(
                "old_page",
                "this page is from before the game was last brought up to date. Close it, and "
                "open your scene again from the game",
                409,
            )
        running = walk.status in RUNNING and walk.session_id and walk.token
        if running and self._set_if(walk, page_seen=self.svc.clock.now()):
            return self._go(walk)  # the same page asking twice (a reload): the same scene
        page = _hash(token)
        with self._admit:
            # Read again, now that no other page is being let in. A page that asks twice
            # at once (a second tap, a reload while the first ask is still at the vendor)
            # finds here the scene its first ask began, and starts no other: a second
            # would run at the vendor with nothing to end it and nothing to book it.
            walk = self._by_page(token)
            now = self.svc.clock.now()
            if walk.status in RUNNING and walk.session_id and walk.token:
                self._set_if(walk, page_seen=now)
                return self._go(walk)
            if walk.status != READY:
                # A moment that was let go says why, in the game's own words.
                let_go = walk.seq is not None and walk.deed is None and walk.status == EXPIRED
                raise WalkRefused(
                    "over", self._passed(walk) if let_go else "this scene is over", 410
                )
            waits, why = self._stands(walk) if walk.seq is not None else (None, "")
            if walk.seq is not None and waits is None:
                # Answered where the story is told, or put aside there: there is no moment
                # left to step into.
                self._drop(walk, "its moment passed")
                self._log("walk.refused", walk, why=why)
                raise WalkRefused("answered", self._passed(walk, why), 410)
            if why == "busy":
                # A move made where the story is told is waiting for its scene. Begun
                # now, this one would take no tap until that is told, at so much a second.
                self._log("walk.refused", walk, why=why)
                raise WalkRefused("busy", self._t("walk.act_busy"), 409)
            if not self._still_good(walk):
                raise WalkRefused("no_means", "there is nothing left to open this scene with")
            missed = 0 if walk.means == "maker" else self.misses_today(walk.player_id)
            if missed >= self.config.misses_a_day:
                self._log("walk.refused", walk, why="misses")
                raise WalkRefused("not_today", self._t("walk.not_today"), 429)
            since = walk.waiting_since or now
            with self.svc.db.tx() as conn:
                here = conn.execute(
                    "UPDATE walks SET page_seen = ?, waiting_since = ?, updated_at = ? "
                    "WHERE id = ? AND status = ? AND page_hash = ?",
                    (now, since, now, walk.id, READY, page),
                ).rowcount
            if here != 1:
                raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
            marks = ", ".join("?" for _ in RUNNING)
            held = int(self.svc.db.scalar(
                f"SELECT COUNT(*) FROM walks WHERE status IN ({marks})", RUNNING) or 0)  # fmt: skip
            ahead = int(self.svc.db.scalar(
                "SELECT COUNT(*) FROM walks WHERE status = ? AND id != ? AND waiting_since IS NOT "
                "NULL AND waiting_since <= ? AND page_seen >= ?",
                (READY, walk.id, since, now - LINE_FRESH)) or 0)  # fmt: skip
            free = self.places() - held
            if free <= ahead:
                return {"status": "wait", "ahead": ahead, "again_in": 4}
            return self._start(walk, page, where)

    def _start(self, walk: Walk, page: str, where: str | None = None) -> dict[str, Any]:
        """Start the scene at the vendor, with its picture and its words in place.
        ``page`` is the hash of the token of the page it is started for, and ``where``
        is what that page said of the browser it was opened in."""
        assert self.reactor is not None
        config, now = self._runs(walk), self.svc.clock.now()
        scene, still, kind, _ = self._material(walk)
        line = self._line(walk)
        worst = config.longest * self._price_of(config.model)
        try:
            self.svc.ledger.check(line, worst)
            if self.spent_today() + worst > config.daily_usd:
                raise BudgetExceeded("scenes today", self.spent_today(), config.daily_usd)
        except BudgetExceeded:
            self._log("walk.refused", walk, why="budget")
            raise WalkRefused("resting", self._t("walk.resting"), 503) from None
        if scene.kind in BUILT and opening_trouble(still):
            # Never so for a picture the game drew or ships: those are checked when made.
            self._log("walk.failed", walk, why="still", step="start")
            raise WalkRefused(
                "gone", "this scene's picture cannot be opened on. Nothing was taken", 409
            )
        # A place the vendor built for this scene before, and kept, is opened again by
        # its name: nothing is built, and no picture is handed over.
        key = place_key(config.model, asked_of(scene, config), still) if scene.kind in BUILT else ""
        keeps = bool(key) and self.svc.config.scenes_keep_places
        kept = (self.svc.db.kv_get(PLACE_KV + key) or "") if keeps else ""
        try:
            file_id = "" if kept else self.reactor.create_file("still.jpg", still, kind)
            token = self.reactor.mint_token(
                config.model, lasts=config.longest + 300, session_seconds=config.longest
            )
            session = self.reactor.create_session(
                config.model, token=token, files=[file_id] if file_id else [],
                **starting(scene, file_id, config, kept),
            )  # fmt: skip
        except VendorBusy as busy:
            return {"status": "wait", "ahead": 0, "again_in": int(busy.retry_after or 6)}
        except VendorError as failed:
            self._log("walk.failed", walk, why=str(failed)[:80], step="start")
            if refused_for_funds(failed):
                ran_dry(self.svc, "start")  # nothing more can be started: the maker is told
            if retired.refused_as_gone(failed):
                # The vendor has retired this scene's model: its kind is offered no more.
                retired.is_gone(self.svc, config.model)
            raise WalkRefused(
                "vendor_away", "the scene could not be started just now. Nothing was taken", 503
            ) from None
        if config.model in self.reactor.warned:
            retired.is_going(self.svc, config.model)  # it started, and with a notice
        with self.svc.db.tx() as conn:
            # The run is written down and the scene is given it in one step, so that a run
            # written down is never without a scene for longer than it takes to end it.
            conn.execute(
                "INSERT OR IGNORE INTO vendor_runs (session_id, model, what, walk_id, made_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (session.id, config.model, "test" if walk.means == "maker" else "walk", walk.id,
                 now),
            )  # fmt: skip
            taken = conn.execute(
                "UPDATE walks SET status = ?, tries = ?, session_id = ?, session_made = ?, "
                "token = ?, waiting_since = NULL, live_at = NULL, page_live = NULL, "
                "page_step = NULL, page_why = NULL, page_did = NULL, vendor_state = NULL, "
                "deed = NULL, deed_at = NULL, page_in = ?, place_key = ?, place_kept = ?, "
                "page_seen = ?, ends_at = ?, updated_at = ? "
                "WHERE id = ? AND status = ? AND page_hash = ?",
                (ENTERED, walk.tries + 1, session.id, now, token.jwt, where,
                 key if keeps else None, 1 if kept else None, now,
                 now + config.attach_seconds + walk.cap_seconds, now, walk.id, READY, page),
            ).rowcount  # fmt: skip
        if taken != 1:
            # While it was being started the scene was taken from this page: a newer link
            # was made, or its account went. What was started is ended now, and booked to
            # the game.
            self._log("walk.refused", walk, why="taken")
            self.orphans(only=session.id)
            raise WalkRefused("signed_out", "this page no longer holds a scene", 401)
        self._log("walk.entered", walk, attempt=walk.tries + 1)
        fresh = self.get(walk.id)
        assert fresh is not None
        return self._go(fresh)

    def _go(self, walk: Walk) -> dict[str, Any]:
        now, runs = self.svc.clock.now(), self._runs(walk)
        go = {"status": "go", "jwt": walk.token, "session": walk.session_id,
              "model": runs.model, "kind": runs.kind,
              "seconds": walk.cap_seconds,
              "left": max(0, int((walk.ends_at or now) - now))}  # fmt: skip
        if getattr(self.reactor, "standin", False):
            # A game run on stand-ins has no vendor to send a picture: the page is told, and
            # draws one itself. A game with the vendor's key never says this.
            go["standin"] = True
        return go

    def beat(
        self, token: str, live: bool = False, at: Any = "", why: Any = "", did: Any = "",
        place: Any = "",
    ) -> dict[str, Any]:  # fmt: skip
        """The page says it is still there, whether its picture is moving, how far it has
        got and what its buttons have done, and hands on the vendor's name for the place
        the scene built. It is told how long the scene has left, or that it is over."""
        walk = self._by_page(token)
        now = self.svc.clock.now()
        if walk.status not in RUNNING:
            return self._over(walk)
        self._keep_place(walk, place)
        fields: dict[str, Any] = {"page_seen": now, **page_says(at, why), **page_did(did)}
        ends = walk.ends_at or now
        first = live and walk.page_live is None
        runs = self._runs(walk)
        if first:
            # The scene's time is counted from when its player saw it move, and never from
            # later than the engine itself would have allowed. A directed scene's moment
            # waits for an act to be tapped, and no longer than it is set to.
            waits = runs.wait_seconds if runs.kind == DIRECTED else walk.cap_seconds
            ends = min(ends, now + waits)
            fields.update(page_live=now, ends_at=ends)
        if not self._set_if(walk, **fields):
            # It was closed, or begun again, while this was being answered: say how it
            # stands now, and write nothing over it.
            walk = self._by_page(token)
            if walk.status not in RUNNING:
                return self._over(walk)
            ends = walk.ends_at or now
        elif first and runs.built:
            # A world is playing on its page's word, which is all there is to go by. So
            # it is marked as playing, and paid for, now, and not when the watcher next
            # comes round: a player who leaves in the seconds between has still stepped
            # inside, and the scene they saw is not one that "never began".
            self._watch(walk)
        return {"status": "live", "left": max(0, int(ends - now))}

    def _over(self, walk: Walk) -> dict[str, Any]:
        """What a page is told of a scene that is not running. One at a decision that
        ended with nothing tapped, because its story was answered where it is told, is
        told so in the game's own words: left to itself, the page said that nothing had
        been chosen and that the moment was still the player's to answer."""
        over: dict[str, Any] = {"status": "over" if walk.status != READY else "ready", "left": 0}
        unanswered = walk.seq is not None and walk.deed is None
        try:
            if unanswered and self._waiting(walk) is None:
                over["said"] = self._passed(walk)
        except Exception:
            pass  # a look that cannot be made: the page is told the scene is over, and no more
        return over

    def act(self, token: str, deed: Any) -> dict[str, Any]:
        """A directed scene's player has tapped one of its acts. The first one told is the
        one that stands. It is written down, and the scene is given as long as an act
        takes to play, and no longer.

        The page tells the scene itself what to show: the picture goes from its maker
        straight to the page, and nothing here can reach it. So which act was tapped is
        all the game goes by, and never what the picture showed. A page is asked to tell
        the game first and the scene after, so that nothing is shown that was not taken.
        """
        walk = self._by_page(token)
        runs = self._runs(walk)
        if runs.kind != DIRECTED:
            raise WalkRefused("no_acts", "this scene has no acts to tap", 409)
        if walk.status not in RUNNING:
            raise WalkRefused("over", "this scene is not playing", 410)
        scene = self._material(walk)[0]
        deeds = scene.deeds if isinstance(scene, Moment) else ()
        if isinstance(deed, bool) or not isinstance(deed, int) or not 0 <= deed < len(deeds):
            raise WalkRefused("no_such_act", "that is not one of this scene's acts", 400)
        state: CampaignState | None = None
        key: str | None = None
        if walk.seq is not None and walk.deed is None:
            state, why = self._put(walk)
            if state is not None:
                key = stands_for(_put_down(walk), put_of(state), deeds[deed].key)
            if state is None or key is None:
                # The story was answered where it is told, a moment before this tap, or
                # has moved since: nothing is taken, and the scene is not begun for it.
                self._log("walk.refused", walk, why=why or "moved")
                raise WalkRefused("answered", self._passed(walk, why or "moved"), 409)
            if why == "busy":
                # A move made there is waiting for its scene: this tap would finish that
                # one and not be played as itself. The acts are put back to be tapped.
                self._log("walk.refused", walk, why=why)
                raise WalkRefused("busy", "the story is still telling its last move", 503)
        if walk.page_live is None:
            # Its buttons are shown only once its picture is, so a tap is the page's word
            # that the picture is there. The word itself is sent once, and can be lost or
            # late: a tap that came before it was refused, the page left, and a scene its
            # player was looking at was closed as one that never began. (What the page
            # last said of how far it had got is left as it said it.)
            self.beat(token, live=True)
            walk = self._by_page(token)
        now = self.svc.clock.now()
        marks = ", ".join("?" for _ in RUNNING)
        with self.svc.db.tx() as conn:
            took = conn.execute(
                f"UPDATE walks SET deed = ?, deed_at = ?, ends_at = ?, page_seen = ?, "
                f"updated_at = ? WHERE id = ? AND session_id = ? AND deed IS NULL "
                f"AND status IN ({marks})",
                (deed, now, now + runs.act_seconds, now, now, walk.id, walk.session_id, *RUNNING),
            ).rowcount
        # Read again, as it stands now: closed meanwhile, or told of an act before this one.
        fresh = self._by_page(token)
        if took == 1:
            # Taken: it is played whatever has become of the scene since. (One that closed
            # in the instant after its last-second tap kept the tap and never played it.)
            waited = round(now - (walk.page_live or now), 1)
            self._log("walk.acted", fresh, deed=deed, waited=waited)
            if state is not None and key:
                self._play(fresh, state.pending_seq, key)
        elif fresh.deed is None or fresh.status not in RUNNING:
            raise WalkRefused("over", "this scene is not playing", 410)
        # Told a second time (a second tap, an answer lost on the way): the first stands.
        left = max(0, int((fresh.ends_at or now) - now)) if fresh.status in RUNNING else 0
        return {"status": "live", "deed": fresh.deed, "left": left}

    def _put(self, walk: Walk) -> tuple[CampaignState | None, str]:
        """How a scene's story stands (``_stands``), asked behind whatever the story's
        table is doing: a move made there a moment ago is seen."""
        state, why = self._queue(walk.table_id, lambda: self._stands(walk))
        return state, str(why)

    def _hand_on(self, walk: Walk) -> bool:
        """A tap taken before the game stopped, for a story that never got it. A tap is
        written down first and handed to the story's table second, and a table's line is
        kept in memory: a game stopped between the two had shown the act in the scene and
        left the story waiting for an answer it had been given. So at its first looks
        after a start, the game hands on every tap it holds for a decision that still
        waits, whether or not its scene is still open. The tap is one action with one
        name, and a table plays it once however often it is handed over. Returns whether
        there is nothing more to do for this one."""
        state, why = self._stands(walk)
        if walk.deed is None or state is None:
            return True
        if why == "busy":
            return False  # a move made there is still to be told: looked at again
        deeds = getattr(self._material(walk)[0], "deeds", ())
        key = stands_for(_put_down(walk), put_of(state), deeds[walk.deed].key)
        if key is not None:
            self._play(walk, state.pending_seq, key)
        return True

    def _play(self, walk: Walk, seq: int, key: str) -> None:
        """Play a tapped act as the choice it stands for: through the story's own table,
        by the same steps as a tap under the scene where the story is told. What the
        story then says is said there, as ever. ``seq`` and ``key`` are the decision's
        turn and the choice's key as they stand now, which a decision put again changes."""
        table = self.svc.identities.get_table(walk.table_id)
        if table is None or table.platform not in self.e.deliverers:
            return
        self.e.submit(Action(
            id=f"walk:{walk.id}:{walk.tries}:act",
            platform=table.platform,
            player_id=walk.player_id,
            table_id=table.id,
            kind="tap",
            data={"data": make_callback(RULES_VERSION, seq, key)},
            received_at=self.svc.clock.now(),
            origin=dict(self.e.deliverers[table.platform].origin(table.external_id)),
        ))  # fmt: skip

    # -- a clip of the act, recorded where it played -----------------------------------------------

    def _chat_of(self, walk: Walk) -> tuple[Any, str] | None:
        """Where a scene's player reads the game, if that is a chat a clip can be sent to:
        the deliverer and the chat. The maker's test scene is the maker's own chat."""
        if walk.means == "maker":
            owner = self.svc.config.owner_telegram_id
            return (self.e.deliverers.get("telegram"), str(owner)) if owner is not None else None
        table = self.svc.identities.get_table(walk.table_id)
        if table is None or table.platform != "telegram":
            return None
        return self.e.deliverers[table.platform], str(table.external_id)

    def _clip_wanted(self, walk: Walk) -> bool:
        """Whether a scene's page is asked to record its act. The maker's test scene is,
        chat or none: what was recorded is said either way. A player's is where there is
        a chat to send it to."""
        if not self.svc.config.scenes_keep_clips:
            return False
        return walk.means == "maker" or self._chat_of(walk) is not None

    def clip(self, token: str, data: bytes) -> dict[str, Any]:
        """The scene's page hands over what its browser recorded of the act. It is made
        into an ordinary video file and sent to the chat of whoever played it, once, and
        nothing of it is kept here. The answer says whether it was sent."""
        walk = self._by_page(token)
        now = self.svc.clock.now()
        played = walk.live_at is not None and walk.deed is not None
        if not self._clip_wanted(walk) or self._runs(walk).kind != DIRECTED or not played:
            raise WalkRefused("no_clip", "no clip is kept of this scene", 409)
        if walk.status in RUNNING or now - (walk.deed_at or now) > CLIP_WITHIN:
            raise WalkRefused("no_clip", "a clip is handed over as its scene ends", 409)
        with self.svc.db.tx() as conn:
            # One clip for one scene: whichever hand-over is first is the one that counts.
            took = conn.execute(
                "UPDATE walks SET clip = ? WHERE id = ? AND clip IS NULL", (CLIP_BAD, walk.id)
            ).rowcount
        if took != 1:
            raise WalkRefused("no_clip", "a clip of this scene was handed over already", 409)
        try:
            made = act_clip.read(data)
        except act_clip.NotAClip as wrong:
            self._log("walk.clip", walk, kept="bad", why=str(wrong)[:80])
            raise WalkRefused("not_a_clip", "that is not a clip of a scene", 422) from None
        sent = self._send_clip(walk, made)
        became = CLIP_SENT if sent else CLIP_UNSENT
        self._set(walk.id, clip=f"{became}: {made.words}")
        self._log("walk.clip", walk, kept=became, seconds=round(made.seconds, 1))
        return {"kept": sent}

    def _send_clip(self, walk: Walk, made: act_clip.ActClip) -> bool:
        """Send a clip to the chat of whoever played its scene, behind whatever the game
        is telling them there. False when there is no such chat, or it could not be sent."""
        where = self._chat_of(walk)
        if where is None:
            return False
        sender, chat = where
        words = self._t("walk.clip_tried" if walk.means == "maker" else "walk.clip")

        def send() -> bool:
            sent: bool = sender.film(chat, "your-act.mp4", made.data, words)
            return sent

        try:
            if walk.means == "maker":
                return send()
            # A player's story is going on to its ending in the same chat: the clip takes
            # its turn behind that, and never lands in the middle of it.
            return bool(self._queue(walk.table_id, send))
        except Exception:
            return False  # a clip that may not have arrived is not sent twice

    def _keep_place(self, walk: Walk, place: Any) -> None:
        """Write down the vendor's name for the place a running scene has built, as its
        page hands it on, under what the place was built from: a later start of the same
        scene opens it by that name."""
        name = page_place(place)
        if name and walk.place_key and self.svc.db.kv_get(PLACE_KV + walk.place_key) != name:
            self.svc.db.kv_set(PLACE_KV + walk.place_key, name)

    def leave(
        self, token: str, at: Any = "", why: Any = "", did: Any = "", place: Any = ""
    ) -> dict[str, Any]:
        """The player has left, or the page has given up: the scene is ended now. A page
        that gives up says where it had got to, which is how a scene that never played
        can be placed afterwards; one that played says what its buttons did."""
        walk = self._by_page(token)
        if walk.status in RUNNING:
            self._keep_place(walk, place)
            said = {**page_says(at, why), **page_did(did)}
            if said:
                self._set_if(walk, **said)
            self._end(walk, "its player left")
            self._watch(walk)
        return {"ok": True}

    # -- watching, ending, booking ---------------------------------------------------------------

    def _end(self, walk: Walk, why: str) -> None:
        if self.reactor is None or not walk.session_id:
            return
        try:
            self.reactor.end(walk.session_id, why)
        except VendorError:
            pass  # asked again at the next look; the vendor's own limit is behind this

    def _playing(self, walk: Walk) -> bool:
        """Whether the vendor's own recording shows the scene playing. Where the vendor
        keeps no recording, the page's word is what there is: so it is for every world,
        whose picture goes from its maker straight to the page and never through the
        vendor."""
        assert self.reactor is not None and walk.session_id
        if self._runs(walk).built:
            return walk.page_live is not None
        try:
            listed, _ = self.reactor.playlist(walk.session_id)
        except VendorRefused:
            return walk.page_live is not None
        except VendorError:
            return False
        return bool(listed and pieces(listed)[1])

    def _watch(self, walk: Walk) -> None:
        """One look at one scene held at the vendor."""
        fresh = self.get(walk.id)
        if fresh is None or fresh.status not in RUNNING or not fresh.session_id:
            return
        walk = fresh
        assert self.reactor is not None
        config, now = self._runs(walk), self.svc.clock.now()
        made = walk.session_made or now
        try:
            session = self.reactor.session(walk.session_id or "")
        except VendorRefused:
            # The vendor no longer knows it: it is over, and its length is ours to say.
            self._close(walk, None)
            return
        except VendorError:
            if now > made + config.longest + 120:
                self._close(walk, None)  # the vendor's own limit has ended it by now
            return
        if session.closed:
            self._close(walk, session)
            return
        if walk.live_at is None and self._playing(walk):
            # Marked as playing and paid for in one step, and only if it is still the run
            # this look began with. Asking the vendor took a moment: the page may have left
            # in it and the scene been closed as one that never played, and a mark made
            # now would leave it "playing" with nothing at the vendor, and paid for.
            with self.svc.db.tx() as conn:
                began = conn.execute(
                    "UPDATE walks SET status = ?, live_at = ?, updated_at = ?, "
                    "ends_at = MIN(COALESCE(ends_at, ?), COALESCE(page_live, ?) + cap_seconds) "
                    "WHERE id = ? AND session_id = ? AND live_at IS NULL",
                    (LIVE, now, now, now, now, walk.id, walk.session_id),
                ).rowcount
                if began == 1:
                    self._spend(walk)
            if began != 1:
                return  # another look has moved it on: the next one sees where it stands
            # How long the vendor's recording ran behind the page's own picture: what the
            # wait for it (record_seconds) has to cover. Never measured before a scene
            # was first watched for real.
            behind = round(now - walk.page_live, 1) if walk.page_live is not None else None
            self._log("walk.started", walk, waited=round(now - made, 1), behind=behind)
            walk = self.get(walk.id) or walk
            if walk.status not in RUNNING:
                return
        why = ""
        # A scene its page is showing is given a little longer for the vendor's recording
        # to show it too: the recording runs behind the picture, and ending a scene that
        # someone is watching because its record is late would be the worse mistake.
        # Nothing is taken until the recording shows it, as ever.
        latest = made + config.attach_seconds
        if walk.page_live is not None:
            latest = max(latest, walk.page_live + config.record_seconds)
        if walk.live_at is None and now >= latest:
            why = "it never began"
        elif now >= (walk.ends_at or now):
            why = "its time was up"
        elif now - (walk.page_seen or made) > config.quiet_seconds:
            why = "its page went away"
        elif walk.seq is not None and walk.deed is None:
            # The player answered where the story is told, with its scene still open, or
            # put the story aside there: there is nothing left to tap for, and every
            # second of it is billed.
            waits, how = self._stands(walk)
            if waits is None:
                why = ENDED_FOR.get(how, ENDED_FOR["answered"])
        if why:
            # How the vendor had it at that moment says whether a browser ever reached it.
            self._set_if(walk, vendor_state=session.state[:24])
            self._end(walk, why)
            try:
                over = self.reactor.session(walk.session_id or "")
            except VendorError:
                return  # asked again at the next look
            if over.closed:
                self._close(walk, over)

    def _spend(self, walk: Walk) -> None:
        """The scene is playing: now it is paid for, once."""
        name = f"walk:{walk.id}"
        if walk.means == "credit":
            self.svc.allowances.spend_credit(walk.player_id, CREDIT, used_for=name)
        elif walk.means == "plan":
            self.e.record_use(walk.player_id, ALLOWANCE, 1, name)

    def _give_back(self, walk: Walk) -> None:
        """Undo the paying: the scene was stopped by the vendor's own checker, or cut
        short because the vendor's account ran out of credit."""
        name = f"walk:{walk.id}"
        with self.svc.db.tx() as conn:
            conn.execute("DELETE FROM allowance_use WHERE idem = ?", (name,))
            conn.execute(
                "UPDATE credits SET used_at = NULL, used_for = NULL WHERE used_for = ? "
                "AND revoked_at IS NULL",
                (name,),
            )

    def _close(self, walk: Walk, session: Session | None) -> None:
        """A scene is over at the vendor: book it, and say where that leaves its player.

        A page that leaves and the watcher's own look can both find the same scene over
        in the same moment, and each read it before the other wrote. So it is read again
        here, and read, booked and closed in one step: whichever is first closes it, by
        what is true of it now and not by what its caller saw, and the other finds it
        closed and says no more. The page keeps its token: all it can still be told is
        that the scene is over.
        """
        config, now = self._runs(walk), self.svc.clock.now()
        held = walk.session_id
        if not held:
            return
        # Whether its story still waits on the decision it was staged for: looked at
        # before anything is written, and said to nobody if it does not. It is only for
        # what is said: a look that cannot be made must never keep a scene off the books.
        waits: bool | None = False
        try:
            waits = walk.seq is not None and self._waiting(walk) is not None
        except Exception:
            waits = None  # not known: nothing is said either way, and nothing is let go
        with self.svc.db.tx() as conn:
            row = conn.execute("SELECT * FROM walks WHERE id = ?", (walk.id,)).fetchone()
            if row is None or row["session_id"] != held:
                return
            walk = _walk(row)
            made = walk.session_made or now
            seconds = session.seconds if session is not None and session.seconds > 0 else now - made
            seconds = round(max(0.0, min(seconds, config.longest + 300.0)), 1)
            cost = round(seconds * self._price_of(config.model), 6)
            played = walk.live_at is not None
            reason = (session.ended_reason if session is not None else "") or "unknown"
            self.svc.ledger.record(
                budget=self._line(walk), kind="walk", cost_usd=cost,
                player_id=walk.player_id or None, table_id=walk.table_id or None, role="walk",
                model=config.model, units=seconds, ok=played,
                idem=f"walk:{walk.id}:{walk.tries}",
            )  # fmt: skip
            conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 WHERE session_id = ?",
                (seconds, cost, held),
            )
            fields: dict[str, Any] = {
                "seconds": walk.seconds + seconds, "cost_usd": walk.cost_usd + cost,
                "session_id": None, "token": None, "ended_reason": reason, "waiting_since": None,
                "updated_at": now,
            }  # fmt: skip
            say = ""
            if played and reason == MODERATED:
                fields["status"], say = FAILED, "walk.stopped"
            elif played and reason == RAN_DRY:
                # The vendor's account ran out under it: not the player's doing, or their loss.
                fields["status"], say = FAILED, "walk.cut_short"
            elif played:
                fields["status"], say = DONE, "walk.done"
            elif walk.tries < config.tries:
                fields["status"], say = READY, "walk.never_began"
            else:
                fields["status"], say = FAILED, "walk.out_of_tries"
            if walk.seq is not None and not played and waits is False:
                # Its story has gone on, or been put aside: there is no moment to come
                # back to, and it holds its player's scene no longer.
                fields["status"], say = EXPIRED, ""
            names = ", ".join(f"{name} = ?" for name in fields)
            conn.execute(f"UPDATE walks SET {names} WHERE id = ?", (*fields.values(), walk.id))
            # A kept place that was opened and did not play is not opened again: the next
            # start builds afresh. And a player's scene that has no start left has no use
            # for its place. The maker's own test scene keeps its place from try to try.
            spent = fields["status"] != READY and walk.means != "maker"
            if walk.place_key and (spent or (walk.place_kept and not played)):
                conn.execute("DELETE FROM kv WHERE key = ?", (PLACE_KV + walk.place_key,))
            if played and reason in (MODERATED, RAN_DRY):
                self._give_back(walk)
        if reason == RAN_DRY:
            ran_dry(self.svc, "scene")  # the account ran out under it: nothing more can start
        if played:
            self._log("walk.ended", walk, seconds=seconds, reason=reason, cost=cost)
        else:
            self._log("walk.failed", walk, seconds=seconds, reason=reason, cost=cost,
                      page=walk.page_step or "", why=walk.page_why or "",
                      vendor=walk.vendor_state or "")  # fmt: skip
        if walk.seq is not None:
            # A scene at a decision: when an act was tapped the story itself has gone on,
            # and says so. When none was, the decision still waits where it is told.
            # One whose story was answered where it is told, meanwhile, has nothing
            # left to say either (and one that never played was let go, above).
            say = {
                "walk.done": "walk.unanswered" if waits and walk.deed is None else "",
                "walk.never_began": "walk.act_never_began" if waits else "",
            }.get(say, say)
        if walk.means != "maker" and walk.table_id and say:
            self.e.system_action(walk.table_id, SAY, key=f"walk:{walk.id}:{walk.tries}:over",
                                 data={"say": say})  # fmt: skip

    # -- what the vendor runs that nothing here holds --------------------------------------------

    def _price_of(self, model: str) -> float:
        if model == self.config.model:
            return self.price()
        if model == self.studio.config.act.model:
            return price_booked(self.svc.db, self.studio.config.act)
        steered = self.studio.steered
        if steered is not None and model == steered.config.model:
            return float(steered.price())
        other = self.studio.config.steered
        return other.usd_per_second if model == other.model else self.config.usd_per_second

    def orphans(self, only: str = "") -> int:
        """End, and book, any run at the vendor that nothing here holds: one written down
        as made, not yet closed, and with no scene that names it. Returns how many were
        closed.

        There should be none. This is what stands behind the rest: a run that slips its
        scene (the scene taken away while it was being started, an account deleted in
        that moment, a game that stopped between booking and closing) would otherwise
        play on at the vendor to the vendor's own limit with nothing to end it, and would
        never reach the books, where the day's count beside the vendor's would find it.

        A cutscene's run has no scene to name it, so it is taken for one only when it is
        too old for its maker to be still at work. The same goes for a rehearsal, which
        the maker's own command runs beside the game.
        """
        if self.reactor is None:
            return 0
        now = self.svc.clock.now()
        if only:
            rows = self.svc.db.query(
                "SELECT * FROM vendor_runs WHERE session_id = ? AND closed = 0", (only,)
            )
        else:
            rows = self.svc.db.query(
                "SELECT r.* FROM vendor_runs r WHERE r.closed = 0 "
                "AND (r.what != 'clip' OR r.made_at < ?) "
                "AND (r.what != 'rehearsal' OR r.made_at < ?) "
                "AND NOT EXISTS (SELECT 1 FROM walks w WHERE w.session_id = r.session_id) "
                "ORDER BY r.made_at",
                (now - CLIP_ORPHAN_AFTER, now - REHEARSAL_ORPHAN_AFTER),
            )
        closed = 0
        for row in rows:
            closed += 1 if self._let_go(dict(row)) else 0
        return closed

    def _let_go(self, run: dict[str, Any]) -> bool:
        """End one run that nothing holds, and book what it ran. False when the vendor
        could not be asked, or has not ended it yet: it is looked at again."""
        assert self.reactor is not None
        config, now = self.config, self.svc.clock.now()
        session_id, model, made = str(run["session_id"]), str(run["model"]), float(run["made_at"])
        clip = run["what"] == "clip"
        longest = float(self.studio.config.steered.wait_seconds + 60 if clip else config.longest)
        over: Session | None = None
        try:
            self.reactor.end(session_id, "nothing holds it")
            over = self.reactor.session(session_id)
        except VendorRefused:
            over = None  # the vendor no longer knows it: it is over
        except VendorError:
            if now <= made + longest + 120:
                return False
            over = None  # the vendor's own limit has ended it by now
        if over is not None and not over.closed:
            return False
        if over is not None and over.seconds > 0:
            # The vendor's own word on how long it ran is what it will bill, however long.
            seconds = round(min(over.seconds, 86_400.0), 1)
        else:
            # No word from the vendor: no longer than it lets such a run go on.
            seconds = round(max(0.0, min(now - made, longest)), 1)
        cost = round(seconds * self._price_of(model), 6)
        test = run["what"] in ("test", "rehearsal") and self.svc.config.env != "prod"
        with self.svc.db.tx() as conn:
            took = conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 "
                "WHERE session_id = ? AND closed = 0",
                (seconds, cost, session_id),
            ).rowcount
            if took != 1:
                return False
            # Booked to the game and to no player: it is nobody's start that came to nothing.
            self.svc.ledger.record(
                budget="media_tests" if test else self.e.spend_line,
                kind="video" if clip else "walk", cost_usd=cost,
                role="cutscene" if clip else "walk", model=model, units=seconds, ok=False,
                note="a run nothing held", idem=f"orphan:{session_id}",
            )  # fmt: skip
        self.svc.events.log("walk.orphan", session=session_id, what=str(run["what"]),
                            seconds=seconds, cost=cost)  # fmt: skip
        return True

    def _hand_all(self) -> bool:
        """Hand on every tap held for a decision that still waits (``_hand_on``): those of
        scenes that closed before the game stopped as well as those still open. Returns
        whether any is still to be looked at again: its story's table could not be read
        just then, or was telling a move."""
        since = self.svc.clock.now() - HAND_WITHIN
        again = False
        for walk in self._where("seq IS NOT NULL AND deed IS NOT NULL AND deed_at >= ?", (since,)):
            try:
                again = not self._hand_on(walk) or again
            except Exception as failed:  # looked at again at the next look
                self._log("walk.failed", walk, why=type(failed).__name__, step="hand_on")
                again = True
        return again

    def tick(self) -> int:
        """One look at every scene held at the vendor. Returns how many were looked at."""
        if self.reactor is None:
            return 0
        if self._hand_looks > 0:
            self._hand_looks = self._hand_looks - 1 if self._hand_all() else 0
        marks = ", ".join("?" for _ in RUNNING)
        held = self._where(f"status IN ({marks}) ORDER BY session_made", RUNNING)
        for walk in held:
            try:
                self._watch(walk)
            except Exception as failed:  # one scene's trouble is not the others'
                self._log("walk.failed", walk, why=type(failed).__name__, step="watch")
        now = self.svc.clock.now()
        if not 0 <= now - self._looked < ORPHAN_EVERY:
            self._looked = now
            try:
                self.orphans()
            except Exception as failed:  # looked for again in a moment
                self.svc.events.log("walk.failed", why=type(failed).__name__, step="orphans")
        return len(held)

    def run(self, stop: threading.Event, pause: float = 2.0) -> None:
        """The watcher: its own thread, so that nothing else the game is doing can make
        a scene run on past its time."""
        while not stop.is_set():
            try:
                self.tick()
            except Exception:  # the watcher outlives any one look
                pass
            stop.wait(pause)

    def sweep(self) -> int:
        """Let go of what was never opened: a scene made ready and left for days, and a
        scene still "building" long after its job gave up."""
        now = self.svc.clock.now()
        old = self._where("status = ? AND updated_at < ?",
                          (READY, now - self.config.keep_days * 86_400.0))  # fmt: skip
        old += self._where("status = ? AND updated_at < ?", (BUILDING, now - 3600.0))
        gone = 0
        for walk in old:
            if self._drop(walk, "never opened"):
                self._set(walk.id, pass_hash=None, page_hash=None)
                gone += 1
        # And a moment whose story has gone on from its decision, however new.
        staged = self._where("seq IS NOT NULL AND status IN (?, ?)", (BUILDING, READY))
        return gone + sum(1 for walk in staged if self._gone(walk))

    # -- the day's count, beside the vendor's ----------------------------------------------------

    def daily_check(self) -> dict[str, Any] | None:
        """The day's check, made once for each day: yesterday (UTC) is set beside the
        vendor's count if this machine held the vendor's key for the whole of it. Returns
        what ``audit`` found, or None when there was nothing to check.

        It is asked far more often than once a day (every hour, and whenever the game
        starts), and that must be harmless: a day that has been checked is not checked
        again, so a difference the maker has looked at cannot close scenes a second
        time. And a day that began before the key was here is never judged: whatever the
        account did then was not this game's to count.
        """
        if self.reactor is None:
            return None
        now = self.svc.clock.now()
        since = held_since(self.svc.db, now)
        today = datetime.fromtimestamp(now, tz=UTC).date()
        midnight = datetime(today.year, today.month, today.day, tzinfo=UTC).timestamp()
        day = today - timedelta(days=1)
        if now < midnight + AUDIT_AFTER or since > midnight - 86_400.0:
            return None
        last = last_audit(self.svc.db)
        if last is not None and str(last.get("day") or "") >= day.isoformat():
            return None
        return self.audit(day)

    def _booked(self, sessions: list[str]) -> dict[str, float]:
        """Which of these sessions are in the game's own books, and the seconds booked."""
        found: dict[str, float] = {}
        for at in range(0, len(sessions), 400):
            some = sessions[at : at + 400]
            marks = ", ".join("?" for _ in some)
            rows = self.svc.db.query(
                f"SELECT session_id, seconds FROM vendor_runs WHERE session_id IN ({marks})",
                tuple(some),
            )
            found.update({row["session_id"]: float(row["seconds"] or 0.0) for row in rows})
        return found

    def _own_key(self, theirs: list[Ran], booked: Mapping[str, float]) -> str:
        """How the vendor names the game's own key, or "" while that is not known.

        The game holds its key and is never told the key's name. It reads the name off a
        session of its own, in the vendor's list: one from the day being checked, or,
        when that day had none, the newest run in its books. Until the game has run
        anything there is no name to learn, and nothing a session can be pinned to it by.
        """
        assert self.reactor is not None
        key = self.svc.db.kv_get(KEY_KEY) or ""
        named = next((ran.key for ran in theirs if ran.id in booked and ran.key), "")
        if not named and not key:
            newest = self.svc.db.query_one(
                "SELECT session_id, made_at FROM vendor_runs ORDER BY made_at DESC LIMIT 1"
            )
            if newest is not None:
                when = datetime.fromtimestamp(float(newest["made_at"]), tz=UTC).date()
                try:
                    listed = self.reactor.day_sessions(when)
                except VendorError:
                    listed = []
                named = next(
                    (ran.key for ran in listed if ran.id == newest["session_id"] and ran.key), ""
                )
        if named and named != key:
            key = named
            self.svc.db.kv_set(KEY_KEY, key)
        return key

    def audit(self, day: date | None = None) -> dict[str, Any]:
        """Set the vendor's own list of a day's sessions beside the game's books, session
        by session. The day is yesterday (UTC) unless one is named. Returns what was
        found; ``drift`` names the models where the game's own key ran clearly more at
        the vendor than the game has booked.

        The vendor's list is the whole account's, and an account is rarely the game's
        alone: its owner tries models on the vendor's own site, and tests are run with
        other keys. So every session is one of three things. One in the game's books is
        the game's, and its seconds are compared. One the game's own key started that is
        not in the books is what this check exists to find: a scene the game lost hold
        of, or the key in other hands. Anything else is other use of the account: it is
        counted apart, said, and closes nothing.
        """
        if self.reactor is None:
            return {"day": "", "models": {}, "drift": []}
        now = datetime.fromtimestamp(self.svc.clock.now(), tz=UTC)
        day = day or (now.date() - timedelta(days=1))
        theirs = self.reactor.day_sessions(day)
        booked = self._booked([ran.id for ran in theirs])
        key = self._own_key(theirs, booked)
        found: dict[str, dict[str, Any]] = {}

        def of(model: str) -> dict[str, Any]:
            return found.setdefault(model, {
                "vendor_sessions": 0, "vendor_seconds": 0.0, "sessions": 0, "seconds": 0.0,
                "strays": 0, "other_sessions": 0, "other_seconds": 0.0,
            })  # fmt: skip

        of(self.config.model)
        for ran in theirs:
            row = of(ran.model)
            if ran.id in booked:
                row["vendor_sessions"] += 1
                row["vendor_seconds"] += ran.seconds
                row["sessions"] += 1
                row["seconds"] += booked[ran.id]
            elif key and ran.key == key:
                row["vendor_sessions"] += 1
                row["vendor_seconds"] += ran.seconds
                row["strays"] += 1
            else:
                row["other_sessions"] += 1
                row["other_seconds"] += ran.seconds
        drift = []
        for model, row in sorted(found.items()):
            over = row["vendor_seconds"] - row["seconds"]
            if row["strays"] or over > max(DRIFT_SECONDS, DRIFT_SHARE * row["seconds"]):
                drift.append(model)
            for name in ("vendor_seconds", "seconds", "other_seconds"):
                row[name] = round(row[name])
        # A difference the maker has already answered for this day stays answered, unless
        # another model has since run past the game's count as well.
        last = last_audit(self.svc.db)
        seen = bool(
            drift
            and last is not None
            and last.get("seen")
            and last.get("day") == day.isoformat()
            and set(drift) <= set(last.get("drift") or [])
        )
        self.svc.db.kv_set(AUDIT_KEY, json.dumps({"day": day.isoformat(), "models": found,
                                                  "drift": drift, "seen": seen}))  # fmt: skip
        if drift and not seen:
            self.svc.events.log("alarm.raised", alarm="walk_drift", day=day.isoformat(),
                                models=", ".join(drift))  # fmt: skip
            self.svc.switches.set(SWITCH, False, by="audit",
                                  reason="the vendor's count ran past the game's")  # fmt: skip
        return {"day": day.isoformat(), "models": found, "drift": drift, "seen": seen}

    # -- the maker's own test, and an account that goes ------------------------------------------

    def try_it(self) -> str:
        """A scene with no story behind it, for the maker to open on their own phone:
        returns its link, good for ten minutes."""
        return try_link(self.svc.db, self.svc.clock, self.config, self.site)

    def forget(self, player_id: str) -> None:
        """An account is going: any scene of theirs is ended, and its rows go."""
        marks = ", ".join("?" for _ in RUNNING)
        for walk in self._where(f"player_id = ? AND status IN ({marks})", (player_id, *RUNNING)):
            self._end(walk, "its account was deleted")
            self._close(walk, None)
        with self.svc.db.tx() as conn:
            conn.execute("DELETE FROM walks WHERE player_id = ?", (player_id,))

    def standing(self) -> dict[str, Any]:
        """Where scenes stand, for the maker."""
        found = standing(self.svc.db, self.svc.clock, self.config)
        return {**found, "switch": bool(self.svc.switches.get(SWITCH)),
                "key": self.reactor is not None, "site": self.site}  # fmt: skip


# -- what needs no running game: the maker's commands use these as they are ----------------------


def held_since(db: MainDB, now: float, account: str = "") -> float:
    """When this machine first held the vendor's key. It is noted the first time anyone
    asks, and noted afresh when the key is found to belong to another account: nothing
    that account did before is this game's to answer for."""
    stored = db.kv_get(SINCE_KEY) or ""
    when, _, whose = stored.partition("|")
    try:
        since = float(when)
    except ValueError:
        since = 0.0
    if since <= 0 or (account and whose and whose != account):
        since, whose = now, account
    elif account and not whose:
        whose = account
    else:
        return since
    db.kv_set(SINCE_KEY, f"{since:.0f}|{whose}")
    return since


def last_audit(db: MainDB) -> dict[str, Any] | None:
    """The newest day's count beside the vendor's, as it was written down."""
    try:
        found = json.loads(db.kv_get(AUDIT_KEY) or "null")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def unanswered(db: MainDB) -> dict[str, Any] | None:
    """The day's count, if the vendor ran past the game's and the maker has not yet
    answered it."""
    found = last_audit(db)
    return found if found and found.get("drift") and not found.get("seen") else None


def answer_drift(db: MainDB) -> bool:
    """The maker has looked at the difference and opened scenes again: it is not raised
    a second time. Returns whether there was one to answer."""
    found = unanswered(db)
    if found is None:
        return False
    db.kv_set(AUDIT_KEY, json.dumps({**found, "seen": True}))
    return True


def _day_words(day: str) -> str:
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return day
    return f"{when.day} {when:%B}"


def drift_words(found: Mapping[str, Any]) -> str:
    """What the maker is told when the vendor counted more than the game: the day, both
    counts, and the two ways on. Nothing is left to look up."""
    counts = []
    models = found.get("models")
    for model in found.get("drift") or []:
        row = models.get(model) if isinstance(models, Mapping) else None
        row = row if isinstance(row, Mapping) else {}
        counts.append(
            f"{model}: the vendor counted {row.get('vendor_sessions', 0)} started and "
            f"{row.get('vendor_seconds', 0)} seconds, the game {row.get('sessions', 0)} "
            f"started and {row.get('seconds', 0)} seconds"
        )
    return (
        f"On {_day_words(str(found.get('day') or ''))} the video vendor counted more scene "
        f"time for the game's own key than the game did ({'; '.join(counts)}). Scenes are "
        "closed. What anything else did on the same vendor account is not counted here, so "
        "this was the game's key. If you used that key somewhere else that day, nothing "
        "needs fixing: `paracosm walks on` opens scenes again, and that day is not checked "
        "a second time. If you did not, the key may be in other hands: make a new one at "
        "the vendor and give it to the game with `paracosm walks on --again`."
    )


def places_held(db: MainDB, config: WalkConfig) -> int:
    """How many scenes may be held at once: what the settings say, and never more than
    the vendor's own limit for the account less one."""
    limit = config.places
    known = db.kv_get(PLACES_KEY)
    if known and known.split("|")[0].isdigit() and int(known.split("|")[0]) > 0:
        limit = min(limit, max(1, int(known.split("|")[0]) - 1))
    return limit


def price_key(model: str) -> str:
    """Where the vendor's listed price for a model is kept. Each model has its own: the
    two kinds of scene are priced apart, and a price read for one model is never booked
    against another."""
    return f"{PRICE_KEY}:{model}"


def price_booked(db: MainDB, config: WalkConfig) -> float:
    """What a second of a scene costs: the vendor's own list when it has been read, the
    settings' figure until then."""
    known = db.kv_get(price_key(config.model))
    try:
        listed = float(known.split("|")[0]) if known else 0.0
    except ValueError:
        listed = 0.0
    return listed if listed > 0 else config.usd_per_second


PAGES_CAN = "can.json"  # in the web build: what its pages can do
# What the maker is told when the engine runs a kind of scene its own pages cannot show.
PAGES_BEHIND = (
    "the game's pages on this machine cannot show the kind of scene the game now runs, so "
    "nobody is offered one and none is started: `paracosm update` brings the game and its "
    "pages to the newest version together. If this is still said after that, the page for "
    "this kind of scene has not been released yet"
)


def pages_folder(api: Mapping[str, Any]) -> Path | None:
    """Where the web build this game serves is kept, as ``api.server.site_for`` reads the
    settings: None when the game serves no pages of its own."""
    named = api.get("pages")
    if named is not None and not str(named).strip():
        return None
    return Path(str(named)) if named else SITE_DIR


def pages_show(folder: Path | None) -> frozenset[str]:
    """Which kinds of scene the game's own pages can show.

    The web build says so in a small file of its own, written when it is built. A build
    from before there were two kinds says nothing, and shows the first. Where the game
    serves no pages itself there is nothing to read: its pages are someone else's to
    keep in step, and nothing is held back."""
    if folder is None:
        return frozenset((KEYS, WORLD, DIRECTED))
    try:
        raw = json.loads((folder / PAGES_CAN).read_text(encoding="utf-8")[:4000])
    except (OSError, ValueError):
        return frozenset((KEYS,))
    kinds = raw.get("walk") if isinstance(raw, dict) else None
    every = (KEYS, WORLD, DIRECTED)
    known = [kind for kind in kinds if kind in every] if isinstance(kinds, list) else []
    return frozenset(known) or frozenset((KEYS,))


def asked_of(scene: Place, config: WalkConfig) -> dict[str, Any]:
    """What a scene's model is asked for besides its picture: the place's own words, and
    for a directed scene how the settings have it filmed. The page is handed the same,
    for the one case in which it has to build the place itself."""
    if isinstance(scene, Moment):
        return {**scene.for_page(), "layout": config.layout, "narrative": config.narrative,
                "resolution": config.resolution}  # fmt: skip
    return scene.for_page()


def starting(scene: Place, file_id: str, config: WalkConfig, kept: str = "") -> dict[str, Any]:
    """What a scene is started with at the vendor, before any page has joined it.

    A world is told to build itself, from its paragraph and its picture, and so is a
    directed scene, whose picture is its first frame as it stands. The building is on the
    vendor's clock, so it begins the moment the scene is made and not when its page has
    found its way in. A place the vendor has ``kept`` from an earlier start is opened by
    its name instead, and there is nothing to build. A picture kept moving by its words is
    given both, and waits for its page to tell it to begin."""
    if scene.kind in BUILT and kept:
        return {"commands": [{"command": "attach_world", "data": {"encrypted_world_id": kept}}]}
    if scene.kind in BUILT:
        asked = asked_of(scene, config)
        data = {**asked, "first_frame_image": {"upload_id": file_id}}
        return {"commands": [{"command": "create_world", "data": data}]}
    return {
        "state": {"prompt": scene.prompt()},
        "commands": [{"command": "set_image", "data": {"image": {"upload_id": file_id}}}],
    }


def try_place(
    db: MainDB, config: WalkConfig, walk_id: str, worlds_dir: Path = WORLDS_DIR
) -> tuple[Place, Path]:
    """The maker's test scene: its words, and where its picture is kept."""
    if config.kind == DIRECTED:
        return TRY_MOMENT, worlds_dir / TRY_WORLD / TRY_MOMENT_ART
    if config.kind == WORLD:
        look = db.kv_get(f"{TRY_KEY}{walk_id}") if walk_id else ""
        name, place = TRY_PLACES.get(look or "", TRY_PLACES[""])
        return place, worlds_dir / TRY_WORLD / name
    return TRY_SCENE, worlds_dir / TRY_WORLD / "opening.jpg"


def try_link(db: MainDB, clock: Clock, config: WalkConfig, site: str, look: str = "") -> str:
    """Make a scene with no story behind it, ready to open, and the link that opens it
    once in the next ten minutes. The running game does the rest when the link is opened.
    ``look`` chooses which of the test pictures a world opens on."""
    walk_id, secret, now = new_id(WALK_ID), secrets.token_urlsafe(24), clock.now()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
            "cap_seconds, pass_hash, pass_expires, created_at, updated_at, model) "
            "VALUES (?, '', '', '', 'maker', ?, ?, ?, ?, ?, ?, ?)",
            (walk_id, READY, config.seconds, _hash(secret), now + TRY_SECONDS, now, now,
             config.model),
        )  # fmt: skip
    if look and look in TRY_PLACES:
        db.kv_set(f"{TRY_KEY}{walk_id}", look)
    return f"{site.rstrip('/')}/walk#{secret}"


# -- what became of the last scenes ----------------------------------------------------------

# How far a scene that never played had got, from what its page last said of itself.
_FAR = {
    "": "its page never said it had reached the scene",
    "join": "its page could not join the scene at the vendor",
    "ready": "its page joined the scene, and the model never said it had its picture and words",
    "armed": "its page joined and the model had its picture and words, but the model did not "
             "begin",
    "building": "its page joined, and the world was still being built when it stopped",
    "built": "the world was built, and its picture was never opened",
    "started": "the model began, and no picture reached the page",
    "picture": "its page showed a picture, and the vendor's own recording never showed it "
               "playing",
}  # fmt: skip
# And what the vendor's own state adds when the page said nothing at all.
_VENDOR_SAW = {
    "CREATED": "the vendor had not yet given it a machine",
    "PENDING": "the vendor saw no browser reach it",
    "SUSPENDED": "the vendor had no machine free for it",
    "WAITING": "the vendor saw a browser begin to join",
    "ACTIVE": "the vendor had it running",
    "INACTIVE": "the vendor saw a browser join and go",
}


# What a page says when the model knew of no world as it joined, so that the page had to
# build the world itself. It stays in front of whatever code comes after ("built_by_page:403005").
BUILT_BY_PAGE = "built_by_page"
_BUILT_BY_PAGE = (
    " Its page had to build the world itself: the model had not taken the game's own word to."
)


def _times(count: str) -> str:
    return {"1": "once", "2": "twice"}.get(count, f"{count} times")


def _said(row: Any) -> tuple[str, str, str, dict[str, str]]:
    """A page's count, taken apart: what its world listed, what was pressed, what the model
    refused, and what the page noted of the scene itself. Nothing in each, for a scene
    whose page said nothing in the one form."""
    return did_parts(row["page_did"]) or ("", "", "", {})


def _sound(row: Any) -> str:
    """How a scene's sound stood, as its page noted it. Nothing, where the page did not say."""
    return SOUNDS.get(_said(row)[3].get("sound", ""), "")


def _clip(row: Any) -> str:
    """What became of the clip a scene's page recorded of its act. Nothing, where its page
    handed none over."""
    became, _, what = str(row["clip"] or "").partition(": ")
    whose = "your chat" if row["means"] == "maker" else "its player's chat"
    if became == CLIP_SENT:
        return f" A clip of the act was sent to {whose} ({what})."
    if became == CLIP_UNSENT:
        return f" A clip of the act was recorded ({what}), and was not sent to a chat."
    if became == CLIP_BAD:
        return " Its page handed over a recording that was not a clip the game could send."
    return ""


def _buttons(row: Any) -> str:
    """What a scene's buttons did, as its page counted it: what the world listed in its own
    spelling, what was pressed, and what the model would not take. Nothing, for a scene
    whose page said nothing of it."""
    listed, pressed, refused, _notes = _said(row)
    if not listed:
        return ""
    world = {"~": "Its world never said what it could do", "-": "Its world listed no actions"}
    parts = [world.get(listed) or f"Its world listed {listed.replace(',', ', ')}"]
    presses = [one.split("=") for one in pressed.split(",") if one]
    parts.append(
        "pressed: " + ", ".join(f"{verb} {_times(count)}" for verb, count in presses)
        if presses
        else "no button was pressed"
    )
    refusals = [one.split("=") for one in refused.split(",") if one]
    if refusals:
        parts.append(
            "the model refused "
            + ", ".join(f"{_times(count)} ({code})" for code, count in refusals)
        )
    return " " + "; ".join(parts) + "."


def _tapped(row: Any) -> str:
    """Which of a directed scene's acts was tapped, and how long its moment had waited:
    the act's number and nothing of its words. Nothing, for a scene of another kind."""
    if kind_of(str(row["model"] or "")) != DIRECTED:
        return ""
    # What became of the model's own pause, where the moment was to be held by it.
    held = HELDS.get(_said(row)[3].get("held", ""), "")
    if row["deed"] is None:
        return f" No act was tapped.{held}"
    waited = float(row["deed_at"] or 0.0) - float(row["page_live"] or row["deed_at"] or 0.0)
    told = f" Act {int(row['deed']) + 1} was tapped, {max(0, round(waited))} seconds in."
    # Its page counts one thing: a sentence the scene would not take, by the vendor's own
    # short code for why. And it notes when the scene showed the act, in the model's own
    # word for it: the seconds of the scene's own picture, counted from where it began.
    _listed, _pressed, refused, notes = _said(row)
    if refused:
        codes = ", ".join(one.split("=")[0] for one in refused.split(","))
        told += f" The scene would not take the sentence for it ({codes})."
    shown = notes.get("shown", "")
    if shown == "?":
        told += " The scene took the sentence, and named no time for showing it."
    elif shown:
        start, end = shown.split("-")
        told += f" The scene showed it from {start} to {end} seconds of its own picture."
    if notes.get("mark"):
        told += f' The model\'s last word on that sentence was "{notes["mark"]}".'
    return told + held


def _page_code(row: Any) -> tuple[bool, str]:
    """Whether a scene's page built its world itself, and the vendor's code it gave."""
    why = str(row["page_why"] or "")
    if not why.startswith(BUILT_BY_PAGE):
        return False, why
    return True, why[len(BUILT_BY_PAGE) :].lstrip(":")


def fate(row: Any) -> str:
    """One scene, in a line: how far it got, why it stopped, and what it cost. No name,
    no id, and none of anyone's words: it is safe to paste to whoever builds the game."""
    whose = "your test scene" if row["means"] == "maker" else "a player's scene"
    when = datetime.fromtimestamp(float(row["session_made"] or row["updated_at"]), tz=UTC)
    head = f"{when.day} {when:%b %H:%M} UTC, {whose}"
    seconds, cost = round(float(row["seconds"] or 0)), float(row["cost_usd"] or 0.0)
    spent = f"{seconds} seconds at the vendor, ${cost:.2f}"
    tries = int(row["tries"] or 0)
    status = row["status"]
    if status in RUNNING:
        return f"{head}: running now."
    # What a scene ran and cost is counted over every start made for it.
    if tries > 1:
        spent = f"{tries} starts in all, {spent}"
    by_page, why = _page_code(row)
    own = _BUILT_BY_PAGE if by_page else ""
    if row["place_kept"]:
        # A start that opened a kept place has nothing to build: where its page built the
        # place all the same, the kept one was not there to open.
        own = _KEPT_GONE if by_page else _KEPT_PLACE
    # Where it was opened, when that was not a browser of the phone's own.
    opened_in = PAGE_INS.get(str(row["page_in"] or ""), "")
    if opened_in:
        own = f"{own} {opened_in}"
    # A directed scene has acts and no buttons of a world's kind: one or the other is said.
    did = (_tapped(row) or _buttons(row)) + _sound(row) + _clip(row)
    if status == DONE:
        return f"{head}: played. {spent}.{own}{did}"
    if row["live_at"] is not None:
        return (f"{head}: played, and the vendor's own checker stopped it. {spent}.{own}"
                f"{did}")  # fmt: skip
    if tries == 0:
        return f"{head}: built, and not opened yet."
    if tries == 1:
        spent = f"1 start, {spent}"
    step = str(row["page_step"] or "")
    far = _FAR.get(step, _FAR[""])
    saw = _VENDOR_SAW.get(str(row["vendor_state"] or ""), "") if not step else ""
    code = f" ({why})" if why else ""
    payer = "the game" if row["means"] == "maker" else "the game and not to the player"
    return (f"{head}: did not play. {far[0].upper()}{far[1:]}{code}"
            f"{'; ' + saw if saw else ''}. {spent}, booked to {payer}.{own}")  # fmt: skip


def recent(db: MainDB, limit: int = 5) -> list[str]:
    """The newest scenes that were at least started, newest first, a line each."""
    rows = db.query(
        "SELECT * FROM walks WHERE tries > 0 OR status IN (?, ?) "
        "ORDER BY COALESCE(session_made, updated_at) DESC LIMIT ?",
        (ENTERED, LIVE, int(limit)),
    )
    return [fate(row) for row in rows]


# -- the game's own half, run with nobody watching ----------------------------------------------

REHEARSAL_STEPS = 3  # about three seconds of the model: enough for its record to show it
REHEARSAL_WAIT = 45.0  # how long the run is given to finish
REHEARSAL_RECORD = 30.0  # and how long its recording is then waited for
# A world is not run without a browser: nothing of it could be seen, and its building is
# what costs. It is started, told to build, and held this long to see that the vendor
# does not refuse its picture or its words. Then it is ended.
REHEARSAL_HOLD = 3.0
# A run that ends for one of these never played: the model would not take what it was given.
REHEARSAL_REFUSED = ("START_REFUSED", "MODERATED")


@dataclass(frozen=True)
class Rehearsal:
    """What running the game's half of a scene showed: each step that worked, in order;
    if a step a scene cannot do without failed, which, and what the vendor answered; and
    anything that was not seen in time, which is worth knowing and stops nothing."""

    done: tuple[str, ...]
    failed: str = ""  # the step that did not work, in words
    answer: str = ""  # what the vendor said
    doubts: tuple[str, ...] = ()
    seconds: float = 0.0
    cost_usd: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.failed


def rehearse(
    db: MainDB, clock: Clock, config: WalkConfig, reactor: Reactor, record: Any,
    *, worlds_dir: Path = WORLDS_DIR,
) -> Rehearsal:  # fmt: skip
    """Run everything of a scene that needs no browser, for a few seconds: the still is
    handed to the vendor, a token is made and used as a page's own, a scene is started
    with it and told to begin, and the vendor's record of it is read back. A world is
    started and told to build, held a moment to see that it is not refused, and ended:
    the vendor keeps no record of one to read.

    A scene has two halves. This is the game's, and it could never be run whole from
    where the game was built: there, every credential sent to the vendor was swapped for
    the account's key on the way, so a token was never used as itself. When a scene does
    not play, this says whether to look on this side or in the browser.

    Only what a scene cannot start without counts as failing: the still, the token, the
    start, the token reading its own scene, and a model that refuses what it is given.
    A run that is slow to finish, or a recording that is slow to appear, is said and
    stops nothing: how long the vendor takes over those was never measured, and a wrong
    guess here must not stand between the maker and trying a scene.

    What ran is booked through ``record`` (the ledger's) and written down as a run of
    the game's own, so that the day's count beside the vendor's stays true.
    """
    done: list[str] = []
    doubts: list[str] = []
    world = config.built
    place, art = try_place(db, config, "", worlds_dir)
    if not art.is_file():
        return Rehearsal((), "find the test scene's picture on this machine", art.name)
    still = art.read_bytes()
    if world and opening_trouble(still):
        return Rehearsal((), "open a world on the test scene's picture", opening_trouble(still))
    step = "hand the vendor the still"
    try:
        file_id = reactor.create_file("still.jpg", still, "image/jpeg")
        done.append("the still was handed to the vendor")
        step = "make a page's token"
        token = reactor.mint_token(config.model, lasts=600, session_seconds=60)
        done.append("a token was made")
        step = "start a scene with that token"
        begin = starting(place, file_id, config)
        if not world:
            begin["commands"] = [*begin["commands"], {"command": "start", "data": {}}]
        session = reactor.create_session(
            config.model, token=token, files=[file_id], steps=0 if world else REHEARSAL_STEPS,
            **begin,
        )  # fmt: skip
    except VendorError as wrong:
        return Rehearsal(tuple(done), step, str(wrong)[:80])
    session_id, made = session.id, clock.now()
    with db.tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO vendor_runs (session_id, model, what, made_at) "
            "VALUES (?, ?, 'rehearsal', ?)",
            (session_id, config.model, made),
        )
    done.append("a scene was started with the token")
    failed, answer = "", ""
    over: Session | None = None
    try:
        try:
            reactor.session(session_id, token)
            done.append("the token read its own scene")
        except VendorError as wrong:
            failed = "read the scene back with the token, as a page does"
            answer = str(wrong)[:80]
        if not failed:
            wait = REHEARSAL_HOLD if world else REHEARSAL_WAIT
            try:
                while True:
                    over = reactor.session(session_id)
                    if over.closed or clock.now() >= made + wait:
                        break
                    clock.sleep(1.0)
            except VendorError as wrong:
                doubts.append(
                    f"the vendor could not be asked how the scene stood ({str(wrong)[:60]})"
                )
            if over is not None and over.closed and over.ended_reason in REHEARSAL_REFUSED:
                failed = "have the model take its picture and its words"
                answer = f"{over.ended_reason} {over.ended_message}".strip()[:80]
            elif world and over is not None and over.closed:
                doubts.append(
                    "the vendor ended the scene by itself within a few seconds "
                    f"({over.ended_reason or 'it gave no reason'})"
                )
            elif world and over is not None:
                done.append(
                    "the scene was told to build its world, and the vendor did not refuse its "
                    "picture or its words"
                )
            elif over is not None and over.closed:
                done.append("the model ran its three steps and stopped")
            elif over is not None:
                doubts.append(
                    f"the model had not finished its three steps after {REHEARSAL_WAIT:.0f} "
                    f"seconds (the vendor had the scene as {over.state or 'nothing'}), so it "
                    "was ended"
                )
        if not failed and not world and over is not None and over.closed:
            listed = ""
            until = clock.now() + REHEARSAL_RECORD
            try:
                while True:
                    listed, again = reactor.playlist(session_id)
                    if listed or clock.now() >= until:
                        break
                    clock.sleep(min(again, 4.0))
                if listed and pieces(listed)[1]:
                    done.append("the vendor's recording shows it playing")
                else:
                    doubts.append(
                        f"the vendor's recording had not shown the scene {REHEARSAL_RECORD:.0f} "
                        "seconds after it ended. A scene is counted as played when that "
                        "recording shows it, so say so if one you are watching ends early"
                    )
            except VendorRefused as refused:
                if refused.status == 404:
                    done.append("the model keeps no recording, so the page's word will be taken")
                else:
                    doubts.append(f"the vendor would not show its recording ({str(refused)[:60]})")
            except VendorError as wrong:
                doubts.append(f"the vendor's recording could not be read ({str(wrong)[:60]})")
    finally:
        # Whatever happened, the command being stopped included: nothing is left running,
        # and what ran is booked, once. If the game's own sweep has closed it meanwhile
        # (it does that to a rehearsal whose command has died), it has booked it too.
        try:
            if over is None or not over.closed:
                reactor.end(session_id, "a rehearsal")
                over = reactor.session(session_id)
        except VendorError:
            pass
        ran = over.seconds if over is not None and over.seconds > 0 else clock.now() - made
        seconds = round(max(0.0, min(ran, REHEARSAL_WAIT + REHEARSAL_RECORD)), 1)
        cost = round(seconds * price_booked(db, config), 6)
        with db.tx() as conn:
            took = conn.execute(
                "UPDATE vendor_runs SET seconds = ?, cost_usd = ?, closed = 1 "
                "WHERE session_id = ? AND closed = 0",
                (seconds, cost, session_id),
            ).rowcount
        if took == 1:
            record(kind="walk", cost_usd=cost, role="walk", model=config.model, units=seconds,
                   ok=not failed, note="the game's half of a scene, rehearsed",
                   idem=f"rehearsal:{session_id}")  # fmt: skip
    return Rehearsal(tuple(done), failed, answer, tuple(doubts), seconds, cost)


def standing(db: MainDB, clock: Clock, config: WalkConfig) -> dict[str, Any]:
    """Where scenes stand, from what is written down."""
    now = clock.now()
    marks = ", ".join("?" for _ in RUNNING)
    day = db.query_one(
        "SELECT COUNT(*) AS runs, COALESCE(SUM(seconds), 0) AS seconds, "
        "COALESCE(SUM(cost_usd), 0) AS usd FROM vendor_runs WHERE made_at >= ?",
        (now - 86_400.0,),
    )
    audit = db.kv_get(AUDIT_KEY)
    held = db.scalar(f"SELECT COUNT(*) FROM walks WHERE status IN ({marks})", RUNNING)
    lost = db.scalar(
        "SELECT COUNT(*) FROM usage_ledger WHERE idem LIKE 'orphan:%' AND ts >= ?",
        (now - 86_400.0,),
    )
    return {
        "held": int(held or 0),
        "lost_today": int(lost or 0),
        "places": places_held(db, config),
        "ready": int(db.scalar("SELECT COUNT(*) FROM walks WHERE status = ?", (READY,)) or 0),
        "price": price_booked(db, config),
        "runs_today": int(day["runs"]) if day else 0,
        "seconds_today": round(float(day["seconds"])) if day else 0,
        "usd_today": round(float(day["usd"]), 2) if day else 0.0,
        "audit": json.loads(audit) if audit else None,
    }


def scene_kinds(svc: Services) -> dict[str, tuple[str, str]]:
    """Each model the game's scenes run on: the scene it runs, in the maker's words, and
    the one thing to do when the vendor retires it."""
    media = load_media()
    walked, acted = media.walk.model, media.act.model
    act_stands = not retired.gone(svc, acted)
    kinds = {
        acted: (
            "the story's last act",
            "There is no other model for it in this version: "
            "`paracosm update` brings one when there is.",
        ),  # fmt: skip
    }
    if walked != acted:
        kinds[walked] = (
            "the scene a player walks in",
            (
                "The other kind, the story's last act, runs on a model the vendor still "
                "serves: `paracosm walks try act` shows you one, and `paracosm set scenes.at "
                "decision` gives it to stories."
            )
            if act_stands
            else "`paracosm update` brings another when there is one.",
        )
    return kinds


def model_gone_words(svc: Services, model: str) -> str:
    """One line for the maker: the vendor has retired this scene's model, and what to do."""
    kind, other = scene_kinds(svc).get(model, ("this scene", ""))
    return retired.words(model, retired.GONE, kind, other)


def offered(svc: Services, env: Mapping[str, str]) -> tuple[list[str], list[str]]:
    """Who is offered a scene when a story of theirs ends, and what still stands in the way
    of anyone being offered one. Both in plain words, for the maker.

    The button is shown only where it leads somewhere (``Walks.within_reach``), so "scenes
    are open" and "someone is offered one" are different things: the first is the switch,
    the key and the site's address; the second also needs a still to open on, and a player
    whose plan has scenes or to whom one can be sold.
    """
    config, catalogue = svc.config, svc.catalogue
    who: list[str] = []
    pilot = svc.entitlements.pilot_plan()
    if pilot is not None:
        each = max(pilot.allowance(ALLOWANCE), svc.entitlements.pilot_extras().get(ALLOWANCE, 0))
        if each > 0:
            who.append(f"everyone you have let in while the doors are closed: {each} a month each")
    selling = bool(svc.sales.open_for_business())
    for plan in catalogue.on_sale() if selling else []:
        if plan.allowance(ALLOWANCE) > 0:
            who.append(f"players on {plan.name}: {plan.allowance(ALLOWANCE)} a month each")
    product = catalogue.products.get(CREDIT)
    if selling and product is not None and product.enabled:
        who.append(f"anyone else, for {product.stars} Stars a scene")

    missing: list[str] = []
    # A scene at a story's last decision is a directed one, whatever a walk is run on.
    media = load_media()
    kind = DIRECTED if config.scenes_at == "decision" else media.walk.kind
    if kind not in pages_show(pages_folder(config.section("api"))):
        missing.append(PAGES_BEHIND)
    model = media.act.model if config.scenes_at == "decision" else media.walk.model
    if retired.gone(svc, model):
        missing.append(model_gone_words(svc, model))
    if not svc.switches.get(SWITCH):
        missing.append("scenes are closed: `paracosm walks on` opens them")
    if not env.get(REACTOR_KEY_ENV):
        missing.append("the game has no key for the video vendor: `paracosm walks on` asks for it")
    if not str(config.section("api").get("site") or "").strip():
        missing.append(
            "the site has no address, and a scene opens in a page of it: `paracosm site <address>`"
        )
    if not env.get(FAL_KEY_ENV):
        missing.append(
            "a scene opens on a still the picture service draws, and the game has no key for "
            "it: `paracosm media on` asks for one"
        )
    elif svc.switches.get("media_paused"):
        missing.append("pictures are paused, and a scene opens on one: `paracosm media on`")
    return who, missing


__all__ = [
    "ALLOWANCE", "CREDIT", "PAGES_BEHIND", "SWITCH", "WALK", "WALK_JOB", "Walk", "WalkRefused",
    "Walks", "offered", "pages_folder", "pages_show", "places_held", "price_booked", "standing",
    "try_link",
]  # fmt: skip
