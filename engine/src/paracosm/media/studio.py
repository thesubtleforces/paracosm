"""The studio: which scenes get a picture, a clip or a voice, and how each reaches the table.

Media is a chaser. The scene and its choices are always on screen first; whatever is made
for it arrives a moment later as a message of its own, and a scene that the story has
already left gets nothing. Nothing here can slow a turn or fail one: every way of going
wrong ends with the game as it was, in words.

Two halves:

- ``after_scene`` runs inside a turn. It makes no network call. It decides, from the
  player's plan and their own settings, whether this scene is due something, and leaves a
  job in the turn's outbox if it is.
- The jobs run in the background. Each one makes its piece once, books what it cost once,
  counts it against the plan once, and sends it once, through the table's own queue so it
  never lands in the middle of a scene.

The row in ``media`` is what makes "once" true when a job runs twice.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from paracosm.app import Services
from paracosm.core.actions import Action
from paracosm.core.deadline import Deadline
from paracosm.core.jobs import MAX_ATTEMPTS, PICTURE, Job, RetryLater
from paracosm.core.stories import TASTE_PICTURES
from paracosm.game.models import CampaignState, Character, load_state
from paracosm.game.narrator import planned
from paracosm.game.spine import Spine
from paracosm.llm.costs import BudgetExceeded
from paracosm.media import faces, maps, styles
from paracosm.media.config import MediaConfig, Piece, load_media
from paracosm.media.fal import Fal, MediaError, MediaRefused
from paracosm.media.prompts import (
    COVER,
    clip_prompt,
    closing_words,
    described,
    map_prompt,
    picture_prompt,
    portrait_prompt,
    spoken_of,
)
from paracosm.media.sequence import MAX_TOLD, ShotList, shot_list_from, shot_list_request
from paracosm.media.walk_scene import SceneInvalid
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, fetch_bytes
from paracosm.paths import WORLDS_DIR
from paracosm.safety.classifier import classify
from paracosm.store import mediastore
from paracosm.store.tables import TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

PICTURE_JOB, CLIP_JOB, VOICE_JOB, FACE_JOB, MAP_JOB = PICTURE, "clip", "voice", "face", "map"
STEERING = "steering"  # a clip's row while the longer kind is being made at the video vendor
# Pictures go out ahead of clips and voices: they are quick, and they are what is missed.
# A face is looked for on another page, later: it waits behind a scene's own picture. So
# does a story's map.
OWN_FACE_JOB = "own_face"  # the face of a hero a player made of a sentence
OWN_FACE = "own_face"  # and what such a picture is called in the record of what was made
# A hero's own face goes before the pictures of the story it may be the model for.
PRIORITY = {OWN_FACE_JOB: 2, PICTURE_JOB: 3, FACE_JOB: 5, MAP_JOB: 5, VOICE_JOB: 6, CLIP_JOB: 7}
OPENING_FILE = "opening.jpg"
PORTRAIT_FRESH_SECONDS = 20 * 3600.0  # a portrait is drawn again before the vendor drops it
NORMAL_GAP, FEWER_BEATS = 3, ("opening", "chapter", "ending")
MAX_VOICE_CHARS = 900
SHOT_LIST_SECONDS = 40.0  # how long a longer clip's writer is given
LAST, COUNT = "art_last", "art_count"
KEPT_BEATS = ("opening", "ending")  # the pictures of a story that are kept with it
# Where a scene is shown by one piece and never two. In a chat a picture and a clip are a
# message each, and the clip begins on the picture: the same scene twice over. So there a
# clip stands in for its picture, which is shown only if the clip does not come. On a
# screen that draws a scene under its picture, the picture is part of the page.
ONE_PIECE = ("telegram",)
# How many faces one picture is drawn from: its hero's and two more. Three people in one
# picture were each kept apart by the picture model; more were not tried.
MAX_FACES_IN_FRAME = 3
HELD = "held"  # a picture made and not shown: its clip is to be shown in its place
PORTRAIT_KEY = "portrait:"  # a table's note of the portrait kept for a story

# What a deliverer does with a finished piece: (chat, kind, source, caption, story, of=...).
# It returns the platform's own name for what it sent (a Telegram file id), "" if it sent
# it but has no name for it, or None if it could not be sent. ``story`` is the story the
# piece belongs to, for a platform that keeps what it shows beside that story. ``of`` is
# the scene it was made for, by that scene's place in the table's order, for a platform
# that sets a picture over its scene; 0 for a piece that is of no one scene.
Show = Callable[..., str | None]


class MovedOn(Exception):
    """The scene a piece was made for is no longer the one on screen."""


@dataclass(frozen=True)
class Made:
    url: str
    cost: float
    piece: str
    # The words whoever made it was given. They are written beside a scene's picture and
    # a clip, so that a maker looking at one that went wrong can see what was asked for.
    asked: str = ""


class Studio:
    def __init__(
        self,
        engine: Engine,
        fal: Fal | None,
        config: MediaConfig | None = None,
        *,
        worlds_dir: Path = WORLDS_DIR,
    ) -> None:
        self.engine = engine
        self.svc: Services = engine.svc
        self.fal = fal
        self.config = config or load_media()
        self.worlds_dir = worlds_dir
        # How each platform shows a piece: set by the front end that can.
        self.shows: dict[str, Show] = {}
        # How a platform addresses a picture the game keeps for it: given the story and
        # the kept file's name, the address its front end shows. A platform that keeps
        # what it is sent (Telegram) has none, and is handed the vendor's own link.
        self.keeps: dict[str, Callable[[str, str], str]] = {}
        # The frame a platform stands a scene's picture in, by the frame's name
        # (``prompts.SEATED``), where it has one: the picture is then drawn at that
        # frame's shape and told how to sit in it. A chat shows a picture whole.
        self.frames: dict[str, str] = {}
        self.fetch = fetch_bytes  # how a made file is fetched, to be kept
        # The longer cutscene, made at the video vendor (media/steered.py), where there is
        # a key for it. Tried first where it fits; the short kind is made if it fails.
        self.steered: Any = None

    def install(self) -> Studio:
        self.engine.media = self.after_scene
        self.engine.faces = self.after_meeting
        self.engine.own_faces = self.after_hero
        self.engine.maps = self.after_places
        self.engine.extra_jobs.update(
            {PICTURE_JOB: self.picture_job, CLIP_JOB: self.clip_job, VOICE_JOB: self.voice_job,
             FACE_JOB: self.face_job, MAP_JOB: self.map_job, OWN_FACE_JOB: self.own_face_job}
        )  # fmt: skip
        return self

    # -- inside a turn: is this scene due anything? ------------------------------------------------

    def _payer(self, action: Action) -> str:
        """Whose plan a table's media counts against: the host's, at a table of several."""
        table = self.svc.identities.get_table(action.table_id)
        if table is not None and table.kind == "group" and table.host_player_id:
            return table.host_player_id
        return action.player_id

    def starter_art(self, world_id: str) -> Path | None:
        """The opening picture a starter world ships with, if it has one."""
        if not world_id or "/" in world_id or world_id.startswith("."):
            return None
        path = self.worlds_dir / world_id / OPENING_FILE
        return path if path.is_file() else None

    def after_scene(
        self,
        action: Action,
        state: CampaignState,
        campaign_id: str,
        seq: int,
        beat: str,
        picture: str,
        narration: str = "",
        looks: Mapping[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Jobs to leave behind a scene. ``beat`` is "opening", "scene", "chapter" (one
        has just closed) or "ending". Remembers in the story's own notes when it last
        asked for a picture, so the pace holds across restarts. ``looks`` is how those
        the story has met look, by name: a picture of one is then of who their face is."""
        if self.svc.switches.get("media_paused"):
            return []
        table = self.svc.identities.get_table(action.table_id)
        if table is None or table.platform not in self.shows:
            return []  # a terminal, say: nothing made there could be shown
        payer = self._payer(action)
        common = {"campaign": campaign_id, "seq": seq, "player": payer, "beat": beat}
        items: list[dict[str, Any]] = []
        # "No pictures" means no pictures: it says nothing about being read to.
        wanted = state.settings.pictures != "off"
        kind = self._picture_kind(state, payer, beat, picture) if wanted else None
        if kind is not None:
            state.notes[LAST] = state.turn
            state.notes[COUNT] = int(state.notes.get(COUNT, 0)) + 1
            payload = {**common, "kind": kind, "scene": picture, "world": state.world_id}
            if looks and kind != "starter":
                payload["looks"] = dict(looks)
            if kind != "starter" and self._left(payer, "cutscenes") > 0:
                if beat == "ending":
                    payload["then_clip"] = True
                elif beat == "chapter" and self._chapter_clips(payer):
                    # A chapter's clip is still worth showing a few moves into the next
                    # chapter, which is where it arrives for anyone who plays on.
                    payload.update(then_clip=True, lingers=state.chapter)
                if payload.get("then_clip"):
                    # How the scene ends, for a clip of a few seconds; and the scene as it
                    # was read, for a longer one, whose shot list is written from it.
                    payload["then"] = closing_words(narration)
                    payload["told"] = " ".join(narration.split())[:MAX_TOLD]
            items.append(self._job(PICTURE_JOB, payload))
        if (
            narration
            and self.fal is not None
            and getattr(state.settings, "voice", "off") == "on"
            and self._left(payer, "voice") > 0
        ):
            words = narration[:MAX_VOICE_CHARS]
            items.append(self._job(VOICE_JOB, {**common, "kind": "voice", "words": words}))
        return items

    def after_meeting(
        self,
        action: Action,
        state: CampaignState,
        campaign_id: str,
        spine: Spine | None,
        names: Sequence[str],
    ) -> list[dict[str, Any]]:
        """Jobs to leave behind a scene that introduced someone: their face, where it is
        this story's to draw. That is for a player whose plan keeps characters
        recognisable, of someone the plan gives a look, when no face of them was drawn
        on this machine already. It counts as one of the plan's pictures."""
        if not names or self.fal is None or self.svc.switches.get("media_paused"):
            return []
        if self.svc.config.people_faces == faces.OFF or state.settings.pictures == "off":
            return []
        table = self.svc.identities.get_table(action.table_id)
        if table is None or table.platform not in self.shows:
            return []
        payer = self._payer(action)
        player = self.svc.identities.get_player(payer)
        standing = self.svc.entitlements.standing(player)
        if standing.plan is None or not standing.plan.consistent_characters:
            return []
        left = standing.left("pictures")
        spines_dir = self.svc.config.home / "worlds"
        items: list[dict[str, Any]] = []
        for name in names:
            person = planned(name, spine)
            if person is None or not person.look.strip():
                continue  # someone the narrator brought in: nothing says how they look
            file = faces.face_name(state.style, person.look)
            if faces.find(spines_dir, state.world_id, file) is not None:
                continue  # drawn here when the plan was written
            if left <= len(items):
                break
            items.append(
                self._job(FACE_JOB, {
                    "campaign": campaign_id, "player": payer, "kind": "face",
                    "look": person.look, "style": state.style, "file": file,
                })
            )  # fmt: skip
        return items

    def after_hero(self, action: Action, made_at: float) -> list[dict[str, Any]]:
        """The job to leave behind for the face of a hero someone made of a sentence:
        drawn once and used in every story after. That is for a player whose plan keeps
        characters recognisable, it counts as one of the plan's pictures, and it is not for
        anyone who has said they want no pictures. Anyone else's hero stands in the plain
        arch. The job is told whose hero and made when, and no more: who they are is read
        when it is drawn, and is not written anywhere else."""
        if self.fal is None or self.svc.switches.get("media_paused"):
            return []
        table = self.svc.identities.get_table(action.table_id)
        if table is None or table.platform not in self.shows:
            return []  # nowhere here could show it
        if self.svc.flags.get(action.player_id, TASTE_PICTURES) == "off":
            return []
        standing = self.svc.entitlements.standing(self.svc.identities.get_player(action.player_id))
        plan = standing.plan
        if plan is None or not plan.consistent_characters or standing.left("pictures") < 1:
            return []
        return [
            self._job(OWN_FACE_JOB, {
                "player": action.player_id, "kind": OWN_FACE, "made_at": made_at,
            })
        ]  # fmt: skip

    def after_places(
        self,
        action: Action,
        state: CampaignState,
        campaign_id: str,
        spine: Spine | None,
    ) -> list[dict[str, Any]]:
        """The job to leave behind a scene whose story has places and no map: the map,
        where it is this story's to draw. That is for a player whose plan gives pictures,
        when no map of these places was drawn on this machine already (a starter story's
        is, when its plan is written). It is asked for once in a story, which the story's
        own notes remember, and it counts as one of the plan's pictures."""
        if spine is None or state.notes.get(maps.ASKED) or not maps.mappable(spine.places):
            return []
        if self.fal is None or self.svc.switches.get("media_paused"):
            return []
        if not self.svc.config.maps_drawn or state.settings.pictures == "off":
            return []
        table = self.svc.identities.get_table(action.table_id)
        if table is None or table.platform not in self.shows:
            return []
        file = maps.map_name(state.style, spine.places)
        if maps.find(self.svc.config.home / "worlds", state.world_id, file) is not None:
            return []  # drawn here when the plan was written
        payer = self._payer(action)
        standing = self.svc.entitlements.standing(self.svc.identities.get_player(payer))
        if standing.left("pictures") <= 0:
            return []  # a Visitor has none to spend, and a plan's may be spent for the month
        state.notes[maps.ASKED] = 1
        return [
            self._job(MAP_JOB, {
                "campaign": campaign_id, "player": payer, "kind": "map", "style": state.style,
                "places": [[place.at, place.look] for place in spine.places],
            })
        ]  # fmt: skip

    def _job(self, job: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"kind": "job", "job": job, "payload": payload, "priority": PRIORITY[job]}

    def _left(self, player_id: str, what: str) -> int:
        player = self.svc.identities.get_player(player_id)
        return self.svc.entitlements.standing(player).left(what) if player else 0

    def _chapter_clips(self, player_id: str) -> bool:
        """Whether this player's plan follows a chapter's picture with a clip."""
        player = self.svc.identities.get_player(player_id)
        plan = self.svc.entitlements.standing(player).plan if player else None
        return bool(plan is not None and plan.chapter_cutscenes)

    def _picture_kind(
        self, state: CampaignState, payer: str, beat: str, picture: str
    ) -> str | None:
        """Which kind of picture this scene gets, or None for none."""
        if beat == "opening" and self.starter_art(state.world_id) is not None:
            return "starter"  # made once, long ago: free to show to anyone
        if self.fal is None or not picture.strip():
            return None
        player = self.svc.identities.get_player(payer)
        standing = self.svc.entitlements.standing(player)
        if standing.plan is None:
            # A Visitor's own world gets its title picture, and that is all.
            return "picture" if beat == "opening" else None
        if standing.left("pictures") <= 0:
            return None
        level = state.settings.pictures
        since = state.turn - int(state.notes.get(LAST, -99))
        due = (
            beat in FEWER_BEATS
            or (level == "more" and since >= 1)
            or (level == "normal" and since >= NORMAL_GAP)
        )
        if level == "fewer":
            due = beat in FEWER_BEATS
        if not due:
            return None
        # A story's own picture is the best that can be drawn. An ending's is too, unless
        # the plan keeps its people recognisable: then it is drawn from their faces, as
        # every scene was. Drawn without them, the last picture of a story showed its
        # hero as a different woman (the owner's own story, 24 December 2026).
        keeps_faces = standing.plan.consistent_characters
        if standing.left("key_art") > 0 and (
            beat == "opening" or (beat == "ending" and not keeps_faces)
        ):
            return "key_art"
        return "consistent" if keeps_faces else "picture"

    # -- the row that makes "once" true ------------------------------------------------------------

    def _row(self, job_id: str) -> dict[str, Any] | None:
        row = self.svc.db.query_one("SELECT * FROM media WHERE id = ?", (job_id,))
        return dict(row) if row else None

    def _write(self, job: Job, kind: str, status: str, **fields: Any) -> None:
        now = self.svc.clock.now()
        payload = job.payload
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT INTO media (id, table_id, campaign_id, seq, kind, status, url, handle, "
                "cost_usd, detail, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET status = excluded.status, "
                "url = COALESCE(excluded.url, media.url), "
                "handle = COALESCE(excluded.handle, media.handle), "
                "cost_usd = media.cost_usd + excluded.cost_usd, "
                "detail = COALESCE(excluded.detail, media.detail), "
                "updated_at = excluded.updated_at",
                (
                    job.id, job.table_id, payload.get("campaign"), payload.get("seq"), kind,
                    status, fields.get("url"), fields.get("handle"),
                    float(fields.get("cost", 0.0)), fields.get("detail"), now, now,
                ),
            )  # fmt: skip

    # -- what a job needs to know about its table --------------------------------------------------

    def _still_current(self, job: Job) -> CampaignState | None:
        """The story's state if this job's scene is still the one on screen, else None."""
        table_id, campaign_id = job.table_id, str(job.payload.get("campaign") or "")
        if not table_id or not TableStore.exists(self.svc.config.home, table_id):
            return None
        with TableStore(self.svc.config.home, table_id, self.svc.clock) as store:
            campaign = store.campaign(campaign_id)
            if campaign is None or store.active_campaign_id() != campaign_id:
                return None
            state = load_state(campaign.state)
        if state.pending_seq == int(job.payload.get("seq", -1)):
            return state
        lingers = job.payload.get("lingers")
        if job.kind == CLIP_JOB and lingers is not None and not state.ended:
            # A chapter's clip, made while the player played on: shown for as long as the
            # story is still in the chapter that opened as that one closed.
            return state if state.chapter == int(lingers) else None
        return None

    def _show(self, job: Job, kind: str, source: str | Path, caption: str = "") -> str | None:
        """Send a piece through the table's own queue, behind whatever it is doing.

        Returns the platform's name for it, or None if it could not be sent. Raises
        ``MovedOn`` if the scene it was made for is no longer the one on screen.
        """
        table = self.svc.identities.get_table(job.table_id or "")
        show = self.shows.get(table.platform) if table is not None else None
        if table is None or show is None:
            return None
        external = table.external_id

        def send() -> str | None:
            if self._still_current(job) is None:
                raise MovedOn()
            return show(
                external, kind, source, caption, str(job.payload.get("campaign") or ""),
                of=int(job.payload.get("seq") or 0),
            )  # fmt: skip

        return self.svc.queues.submit(table.id, send).result(timeout=90)

    # -- pictures that are kept ----------------------------------------------------------------

    def _copy(self, job: Job, url: str, note: str = "") -> str | None:
        """Copy a made picture into its table's own folder, beside its story. Returns the
        name it is kept under, or None when it could not be copied. ``note`` is a key
        under which the table writes that name down, to find the picture again."""
        table_id, campaign = job.table_id or "", str(job.payload.get("campaign") or "")
        if not table_id or not campaign or not self.config.from_vendor(url):
            return None
        try:
            data, kind = self.fetch(url, max_bytes=mediastore.MAX_BYTES, timeout=20.0)
        except (HttpError, HttpTimeout, HttpUnreachable):
            return None
        home, clock = self.svc.config.home, self.svc.clock

        def keep() -> str | None:
            # Behind whatever the table is doing: a story deleted meanwhile keeps nothing.
            if not TableStore.exists(home, table_id):
                return None
            with TableStore(home, table_id, clock) as store:
                row = store.campaign(campaign)
                if row is None or row.status == "deleted":
                    return None
                name = mediastore.keep(home, table_id, campaign, data, kind)
                if name and note:
                    store.meta_set(note, name)
            return name

        try:
            return self.svc.queues.submit(table_id, keep).result(timeout=30)
        except Exception:  # a picture not kept is shown from the vendor, for a day
            return None

    def kept(self, job: Job, url: str) -> str:
        """Where to show a picture that is one to keep. On a platform that does not keep
        what it is sent, that is a copy in the table's own folder. Anywhere else, and
        whenever a copy cannot be made, it is the vendor's link, which lasts a day."""
        table = self.svc.identities.get_table(job.table_id or "")
        place = self.keeps.get(table.platform) if table is not None else None
        if place is None:
            return url
        name = self._copy(job, url)
        return place(str(job.payload.get("campaign") or ""), name) if name else url

    # -- making things -------------------------------------------------------------------------

    def _line(self, player_id: str) -> str:
        return self.engine.line_for(self.svc.identities.get_player(player_id))

    def _spend(self, job: Job, piece: Piece, role: str, cost: float, ms: int, ok: bool) -> None:
        payer = str(job.payload.get("player") or "")
        kind = "video" if role == "cutscene" else ("voice" if role == "narration" else "image")
        self.svc.ledger.record(
            budget=self._line(payer), kind=kind, cost_usd=cost if ok else 0.0,
            player_id=payer or None, table_id=job.table_id, role=role, model=piece.endpoint,
            units=1.0, latency_ms=ms, ok=ok, idem=f"media:{job.id}:{role}",
        )  # fmt: skip

    def _make(
        self,
        job: Job,
        role: str,
        payload: dict[str, Any],
        *,
        chars: int = 0,
        low_priority: bool = False,
    ) -> Made:
        """Ask the vendor for one piece, and book it. Raises MediaError or BudgetExceeded."""
        piece = self.config.piece(role)
        if self.fal is None or piece is None:
            raise MediaRefused(f"nothing here makes a {role}")
        cost = piece.cost(chars)
        payer = str(job.payload.get("player") or "")
        self.svc.ledger.check(self._line(payer), cost)
        today = self.spent_today()
        if today + cost > self.config.daily_usd:
            raise BudgetExceeded("media today", today, self.config.daily_usd)
        began = self.svc.clock.monotonic()
        try:
            result = self.fal.run(
                piece.endpoint, payload, wait_seconds=piece.wait_seconds,
                expire_seconds=self.config.expire_seconds, low_priority=low_priority,
            )  # fmt: skip
        except MediaError:
            self._spend(job, piece, role, cost, self._ms(began), ok=False)
            raise
        ms = self._ms(began)
        if any(result.get("has_nsfw_concepts") or []):
            # The vendor made it and its own checker flagged it. It is paid for and
            # never shown.
            self._spend(job, piece, role, cost, ms, ok=True)
            raise MediaRefused("the vendor's safety checker flagged it")
        url = _url_of(result)
        if not url:
            self._spend(job, piece, role, cost, ms, ok=False)
            raise MediaRefused("the vendor's answer held no file")
        self._spend(job, piece, role, cost, ms, ok=True)
        return Made(url, cost, role, str(payload.get("prompt") or ""))

    def _ms(self, began: float) -> int:
        return int((self.svc.clock.monotonic() - began) * 1000)

    def spent_today(self) -> float:
        since = self.svc.clock.now() - 86_400.0
        value = self.svc.db.scalar(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM usage_ledger "
            "WHERE kind IN ('image', 'video', 'voice') AND ts >= ?",
            (since,),
        )
        return float(value or 0.0)

    def _image_payload(
        self, piece: Piece, prompt: str, reference: str | Sequence[str] = "", frame: str = ""
    ) -> dict[str, Any]:
        """What the vendor is sent for one picture. ``frame`` names the frame it will
        stand in: where the price list gives that frame a size, the picture is drawn at
        it. ``reference`` is the picture, or the pictures, its people are drawn from."""
        payload: dict[str, Any] = {
            "prompt": prompt,
            "enable_prompt_expansion": False,  # the prompt is the style: it is not rewritten
            "enable_safety_checker": self.config.safety,
            "output_format": "jpeg",
            "num_images": 1,
        }
        payload.update(piece.shape(frame))
        drawn_from = [reference] if isinstance(reference, str) else list(reference)
        if any(drawn_from):
            payload["image_urls"] = [held for held in drawn_from if held]
        return payload

    def _portrait(self, job: Job, state: CampaignState) -> str:
        """A picture of the hero to draw their scenes from: the newest still fresh, or a
        new one. "" if there is nobody to draw or it cannot be made."""
        hero = next((seat for seat in state.players() if seat.look), None)
        campaign = str(job.payload.get("campaign") or "")
        if hero is None:
            return ""
        # A hero of the player's own has a face already, drawn when they were made: every
        # story they are in is drawn from that one, so that they are one person in all.
        own = self.engine.heroes.portrait_of(hero)
        if own is not None:
            return _held(*own)
        if self.engine.heroes.is_own(hero) and self.engine.heroes.coming(hero.player_id):
            # Their face is on its way. This one picture is drawn from their look alone:
            # a portrait made for the story meanwhile would be a second face for them.
            return ""
        # One of a story's ready heroes has a face already too: the one the player was
        # shown where they chose who to play. Their scenes are drawn from that face. A
        # portrait used to be drawn for the story instead, from the same words, and never
        # shown: so the hero in every picture was somebody else than the face beside
        # their name (the owner's first play-through: "the characters don't match").
        shown = self._ready_face(state, hero)
        if shown:
            return shown
        fresh = self.svc.clock.now() - PORTRAIT_FRESH_SECONDS
        row = self.svc.db.query_one(
            "SELECT url FROM media WHERE campaign_id = ? AND kind = 'portrait' AND url IS NOT NULL "
            "AND created_at >= ? ORDER BY created_at DESC LIMIT 1",
            (campaign, fresh),
        )
        if row is not None:
            return str(row["url"])
        # The vendor has let the last one go. If a copy was kept, the hero is drawn from
        # that same portrait, handed over whole: a face that was drawn again every day
        # would not stay the same face.
        kept = self._kept_portrait(job)
        if kept:
            return kept
        piece = self.config.piece("portrait")
        if piece is None:
            return ""
        try:
            made = self._make(
                _named(job, "portrait"), "portrait",
                self._image_payload(piece, portrait_prompt(state.style, hero.look)),
            )  # fmt: skip
        except (MediaError, BudgetExceeded):
            return ""
        self._write(_named(job, "portrait"), "portrait", "made", url=made.url, cost=made.cost)
        self._copy(job, made.url, note=PORTRAIT_KEY + campaign)
        return made.url

    def _hero_in(
        self, job: Job, state: CampaignState, scene: str, looks: Mapping[str, str]
    ) -> list[tuple[str, str]]:
        """The hero's face with how they look, where the hero is in the picture; nothing
        where they are not. The hero is in a picture whose sentence names them, and in one
        that names nobody at all (a narrator that says "a sergeant" for the hero). A
        picture that names others and not the hero is one the hero is looking at: handed
        the hero's face all the same, the picture model put it on somebody in it."""
        hero = next((seat for seat in state.players() if seat.look), None)
        if hero is None:
            return []
        # Each asked alone: of two corporals, "a corporal" is somebody, whichever it is.
        named = [
            name
            for name, look in looks.items()
            if spoken_of(scene, {name: look}) or (look and described(scene, look))
        ]
        if named and hero.name not in named:
            return []
        held = self._portrait(job, state)
        return [(held, hero.look)] if held else []

    def _ready_face(self, state: CampaignState, hero: Character) -> str:
        """The face a story's ready hero ships with, as an address that holds the picture
        itself, or "" where the hero is not one of them or has none."""
        world = self.engine.worlds.get(state.world_id)
        for n, ready in enumerate(world.cast if world is not None else []):
            if ready.name == hero.name and ready.look == hero.look:
                assert world is not None
                found = mediastore.whole(self.worlds_dir / world.id / faces.hero_file(n))
                return _held(*found) if found is not None else ""
        return ""

    def _faces_in(self, job: Job, state: CampaignState, scene: str) -> list[tuple[str, str]]:
        """The faces of the people a scene's picture shows, where the player has been
        shown one: each as an address that holds the picture itself, with how its person
        looks. A scene was drawn from its hero's portrait and from words for everyone
        else, and the people in it were then not the people whose faces stand on the
        story's page. Drawn from all their faces, three people in a picture were each the
        one in their own face (three scenes, 24 December 2026)."""
        met = job.payload.get("looks")
        if not isinstance(met, dict) or self.svc.config.people_faces == faces.OFF:
            return []
        home, table_id = self.svc.config.home, job.table_id or ""
        campaign = str(job.payload.get("campaign") or "")
        found: list[tuple[str, str]] = []
        said = spoken_of(scene, {str(name): str(look) for name, look in met.items()})
        for name, look in met.items():
            if len(found) >= MAX_FACES_IN_FRAME - 1:
                break
            if not look or not (str(name) in said or described(scene, str(look))):
                continue  # nobody the picture's own sentence names, or plainly describes
            file = faces.face_name(state.style, str(look))
            # Drawn on this machine when the story's plan was written, or drawn when they
            # were met and kept beside this story alone.
            face = mediastore.whole(faces.find(home / "worlds", state.world_id, file))
            if face is None and table_id and campaign and TableStore.exists(home, table_id):
                with TableStore(home, table_id, self.svc.clock) as store:  # it only reads
                    kept = store.meta_get(f"{faces.KEPT_KEY}{campaign}:{file}")
                face = mediastore.read(home, table_id, campaign, str(kept)) if kept else None
            if face is not None:
                found.append((_held(*face), str(look)))
        return found

    def _kept_portrait(self, job: Job) -> str:
        """The portrait kept beside a story, as an address that holds the picture itself,
        or "" when none was kept."""
        table_id, campaign = job.table_id or "", str(job.payload.get("campaign") or "")
        home = self.svc.config.home
        if not table_id or not campaign or not TableStore.exists(home, table_id):
            return ""
        with TableStore(home, table_id, self.svc.clock) as store:  # a look: it only reads
            name = store.meta_get(PORTRAIT_KEY + campaign)
        found = mediastore.read(home, table_id, campaign, name) if name else None
        return _held(*found) if found is not None else ""

    # -- the jobs ------------------------------------------------------------------------------

    def picture_job(self, job: Job) -> None:
        kind = str(job.payload.get("kind") or "picture")
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "skipped", "failed"):
            return
        if kind == "starter":
            self._starter(job)
            return
        state = self._still_current(job)
        if state is None:
            self._write(job, kind, "skipped", detail="the story had moved on")
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            made = self._picture(job, state, kind)
            if made is None:
                return
            url = made.url
            self._write(job, kind, "made", url=url, cost=made.cost, detail=made.asked)
            payer = str(job.payload.get("player") or "")
            self.engine.record_use(payer, "key_art" if kind == "key_art" else "pictures", 1,
                                   f"media:{job.id}")  # fmt: skip
        shown = self.kept(job, url) if job.payload.get("beat") in KEPT_BEATS else url
        clip = (
            {**job.payload, "kind": "clip", "still": url} if job.payload.get("then_clip") else None
        )
        table = self.svc.identities.get_table(job.table_id or "")
        if clip is not None and table is not None and table.platform in ONE_PIECE:
            # The picture waits with the clip's job, which shows it if the clip does not come.
            clip["instead"] = shown
            self._write(job, kind, HELD, detail="its clip is shown in its place")
        else:
            self._deliver(job, kind, "photo", shown)
        if clip is not None:
            self.engine.jobs.add(
                CLIP_JOB, table_id=job.table_id, priority=PRIORITY[CLIP_JOB],
                payload=clip, job_id=f"clip:{job.id}",
            )  # fmt: skip

    def face_job(self, job: Job) -> None:
        """The face of someone a story has just introduced: drawn once, counted once, and
        kept beside the story. Nothing is sent anywhere: it is there for the page that
        gathers the people of the story, the next time that page is opened."""
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "skipped", "failed"):
            return
        payload = job.payload
        campaign, file = str(payload.get("campaign") or ""), str(payload.get("file") or "")
        look, style = str(payload.get("look") or ""), str(payload.get("style") or "")
        piece = self.config.piece("portrait")
        if not campaign or not faces.NAME_RE.fullmatch(file) or not look or piece is None:
            self._write(job, "face", "skipped", detail="nothing to draw")
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            prompt = portrait_prompt(style, look, hero=False)
            if classify(prompt, "world_prompt") is not None:
                self._write(job, "face", "failed", detail="the look was not one to draw")
                self.svc.events.log("media.refused", table_id=job.table_id, kind="face",
                                    why="prompt")  # fmt: skip
                return
            try:
                made = self._make(job, "portrait", self._image_payload(piece, prompt))
            except (MediaError, BudgetExceeded) as exc:
                self._gave_up(job, "face", exc)
                return
            url = made.url
            self._write(job, "face", "made", url=url, cost=made.cost)
        kept = self._copy(job, url, note=f"{faces.KEPT_KEY}{campaign}:{file}")
        if kept is None:
            self._write(job, "face", "failed", detail="it could not be kept")
            return
        # One of their pictures, now that there is a face to show for it.
        self.engine.record_use(str(payload.get("player") or ""), "pictures", 1, f"media:{job.id}")
        self._write(job, "face", "sent")

    def own_face_job(self, job: Job) -> None:
        """The face of a hero a player made: drawn once, counted once it is theirs, and
        kept for as long as they keep the hero. In a chat it is sent, as a picture is; a
        screen that shows faces is given its address with the hero."""
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "failed"):
            return  # run again after a stop: nothing is sent or asked for a second time
        heroes, (player, made_at) = self.engine.heroes, _whose(job)
        hero = heroes.own(player) if heroes.still_theirs(player, made_at) else None
        piece = self.config.piece("portrait")
        if hero is not None and heroes.face(player):
            # Stopped after their face was written down, and run again: it is done.
            self.engine.record_use(player, "pictures", 1, f"media:{job.id}")
            self._write(job, OWN_FACE, "sent", url="")
            return
        if hero is None or piece is None or self._left(player, "pictures") < 1:
            # Nobody to draw it for (they described someone else, or let this one go,
            # before it was begun), or none of their pictures left to draw it with.
            heroes.unfaced(player, made_at)
            self._write(job, OWN_FACE, "skipped", detail="nobody to draw for, or no pictures left")
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            # No story's style is theirs: they are drawn in the plainest of the five.
            prompt = portrait_prompt(styles.styled(styles.DEFAULT, ""), hero.look)
            if classify(prompt, "world_prompt") is not None:
                heroes.unfaced(player, made_at)
                self._write(job, OWN_FACE, "failed", detail="the look was not one to draw")
                self.svc.events.log("media.refused", table_id=job.table_id, kind=OWN_FACE,
                                    why="prompt")  # fmt: skip
                return
            try:
                made = self._make(job, "portrait", self._image_payload(piece, prompt))
            except (MediaError, BudgetExceeded) as exc:
                heroes.unfaced(player, made_at)
                self._gave_up(job, OWN_FACE, exc)
                return
            url = made.url
            self._write(job, OWN_FACE, "made", url=url, cost=made.cost)
        name = self._keep_face(url, f"{player}:{made_at!r}:")
        if name is None:
            heroes.unfaced(player, made_at)
            self._write(job, OWN_FACE, "failed", detail="it could not be kept", url="")
            return
        if not heroes.faced(player, made_at, name):
            # They described someone else, or let this one go, while it was drawn: it is
            # nobody's, and not one of their pictures spent.
            mediastore.drop_face(self.svc.config.home, name)
            self._write(job, OWN_FACE, "skipped", detail="made, but they have someone else now",
                        url="")  # fmt: skip
            return
        # Theirs to count, now that they have a face to show for it. And where the vendor
        # had it is of no more use: it is not kept with the record.
        self.engine.record_use(player, "pictures", 1, f"media:{job.id}")
        self._write(job, OWN_FACE, "sent", url="")
        self._show_own(job, name, hero.name)

    def _keep_face(self, url: str, whose: str) -> str | None:
        """Copy a made face from the vendor into the game's own keeping."""
        if not self.config.from_vendor(url):
            return None
        try:
            data, kind = self.fetch(url, max_bytes=mediastore.MAX_BYTES, timeout=20.0)
        except (HttpError, HttpTimeout, HttpUnreachable):
            return None
        return mediastore.keep_face(self.svc.config.home, data, kind, whose)

    def _show_own(self, job: Job, name: str, caption: str) -> None:
        """Where a platform keeps what it is sent (a chat), send them their hero's face,
        behind whatever the table is doing. A platform that asks for kept pictures by
        their address shows it with the hero, and is sent nothing."""
        table = self.svc.identities.get_table(job.table_id or "")
        show = self.shows.get(table.platform) if table is not None else None
        path = mediastore.find_face(self.svc.config.home, name)
        if table is None or show is None or path is None or table.platform in self.keeps:
            return
        external, heroes, (player, made_at) = table.external_id, self.engine.heroes, _whose(job)

        def send() -> None:
            # Behind whatever the table is doing: if that was describing someone else, the
            # face of the hero before them is not sent after the new one's card.
            if heroes.still_theirs(player, made_at):
                show(external, "photo", path, caption)

        try:
            self.svc.queues.submit(table.id, send).result(timeout=90)
        except Exception:  # not shown in the chat, it is still theirs and still drawn from
            return

    def map_job(self, job: Job) -> None:
        """The map of a story a player described: drawn once from its plan's places,
        counted once, and kept beside the story. Nothing is sent anywhere: it is there
        for the page that shows the story's map, the next time that page is opened."""
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "skipped", "failed"):
            return
        payload = job.payload
        campaign, style = str(payload.get("campaign") or ""), str(payload.get("style") or "")
        told = payload.get("places")
        laid = [
            (maps.WHERE[str(at)], str(look))
            for at, look in (told if isinstance(told, list) else [])
            if str(at) in maps.WHERE and str(look).strip()
        ]
        piece = self.config.piece("map")
        if not campaign or len(laid) < maps.MIN_MAP_PLACES or piece is None:
            self._write(job, "map", "skipped", detail="nothing to draw")
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            prompt = map_prompt(style, laid)
            if classify(prompt, "world_prompt") is not None:
                self._write(job, "map", "failed", detail="the places were not ones to draw")
                self.svc.events.log("media.refused", table_id=job.table_id, kind="map",
                                    why="prompt")  # fmt: skip
                return
            try:
                made = self._make(job, "map", self._image_payload(piece, prompt))
            except (MediaError, BudgetExceeded) as exc:
                self._gave_up(job, "map", exc)
                return
            url = made.url
            self._write(job, "map", "made", url=url, cost=made.cost)
        kept = self._copy(job, url, note=f"{maps.KEPT_KEY}{campaign}")
        if kept is None:
            self._write(job, "map", "failed", detail="it could not be kept")
            return
        # One of their pictures, now that there is a map to show for it.
        self.engine.record_use(str(payload.get("player") or ""), "pictures", 1, f"media:{job.id}")
        self._write(job, "map", "sent")

    def _looks(self, job: Job, state: CampaignState) -> dict[str, str]:
        """How everyone a picture or a clip may name looks, by name: those the story has
        met as their faces show them, and its heroes, whose own look wins. Someone met
        whom the plan gives no look is here with none, so that their name is taken out
        of what is sent all the same: no name reaches a picture model, which makes
        nothing of one, or makes somebody real of it."""
        met = job.payload.get("looks")
        looks = {str(k): str(v) for k, v in met.items() if v} if isinstance(met, dict) else {}
        looks.update({seat.name: seat.look for seat in state.seats if seat.look})
        for name in state.people:
            looks.setdefault(name, "")
        return looks

    def _picture(self, job: Job, state: CampaignState, kind: str) -> Made | None:
        scene = str(job.payload.get("scene") or "")
        looks = self._looks(job, state)
        # A scene's picture is drawn for the frame it will stand in, where the platform
        # has one. A picture to keep (a story's own, an ending's) is a story's cover, and
        # is shown in more frames than one.
        table = self.svc.identities.get_table(job.table_id or "")
        # (An ending drawn from its people's faces is a cover all the same.)
        kept = kind == "key_art" or job.payload.get("beat") == "ending"
        frame = COVER if kept else self.frames.get(table.platform if table else "", "")
        role = kind
        faces_of: list[tuple[str, str]] = []
        if kind == "consistent":
            # The hero's face, then the faces of whoever else the picture shows.
            faces_of = [
                *self._hero_in(job, state, scene, looks),
                *self._faces_in(job, state, scene),
            ]
            role = "consistent" if faces_of else "picture"
        prompt = picture_prompt(
            state.style, scene, looks, rating=state.settings.rating, frame=frame,
            faces=[look for _, look in faces_of],
        )  # fmt: skip
        if classify(prompt, "world_prompt") is not None:
            self._write(job, kind, "failed", detail="the prompt was not one to draw")
            self.svc.events.log("media.refused", table_id=job.table_id, kind=kind, why="prompt")
            return None
        piece = self.config.piece(role)
        assert piece is not None
        drawn_from = [held for held, _ in faces_of]
        try:
            return self._make(job, role, self._image_payload(piece, prompt, drawn_from, frame))
        except (MediaError, BudgetExceeded) as exc:
            self._gave_up(job, kind, exc)
            return None

    def _gave_up(self, job: Job, kind: str, exc: Exception) -> None:
        """A piece that could not be made. The scene stands as it is, in words."""
        self._write(job, kind, "failed", detail=f"{type(exc).__name__}: {str(exc)[:160]}")
        self.svc.events.log(
            "media.failed", table_id=job.table_id, kind=kind, error=type(exc).__name__,
            idem=f"media:{job.id}",
        )  # fmt: skip

    def _deliver(self, job: Job, kind: str, as_what: str, source: str | Path) -> None:
        # A clip that may arrive after its scene says what it is of.
        late = job.kind == CLIP_JOB and job.payload.get("lingers") is not None
        caption = self.svc.strings.t("media.chapter_clip") if late else ""
        try:
            handle = self._show(job, as_what, source, caption)
        except MovedOn:
            self._write(job, kind, "skipped", detail="made, but the story had moved on")
            return
        except Exception as exc:  # a send whose fate is unknown is never tried again
            self._write(job, kind, "failed", detail=f"send: {type(exc).__name__}")
            return
        if handle is None:
            self._write(job, kind, "failed", detail="it could not be sent")
            return
        self._write(job, kind, "sent", handle=handle or None)
        self.svc.events.log("media.shown", table_id=job.table_id, kind=kind, idem=f"shown:{job.id}")

    def _starter(self, job: Job) -> None:
        """A starter world's own opening picture. The platform is handed the file the
        first time and its own name for it ever after."""
        world_id = str(job.payload.get("world") or "")
        path = self.starter_art(world_id)
        if path is None or self._still_current(job) is None:
            self._write(job, "starter", "skipped", detail="nothing to show, or too late")
            return
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        key = f"media:starter:{world_id}:{digest}"
        known = self.svc.db.kv_get(key)
        handle = self._show_safely(job, "photo", known or path)
        if handle is None and known:
            # A name the platform no longer knows (a new bot, say): hand over the file.
            handle = self._show_safely(job, "photo", path)
        if handle is None:
            self._write(job, "starter", "skipped", detail="not shown")
            return
        if handle:
            self.svc.db.kv_set(key, handle)
        self._write(job, "starter", "sent", handle=handle or None)
        self.svc.events.log(
            "media.shown", table_id=job.table_id, kind="starter", idem=f"shown:{job.id}"
        )

    def _show_safely(self, job: Job, as_what: str, source: str | Path) -> str | None:
        try:
            return self._show(job, as_what, source)
        except Exception:
            return None

    def clip_job(self, job: Job) -> None:
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "skipped", "failed"):
            return
        state = self._still_current(job)
        if state is None:
            self._write(job, "clip", "skipped", detail="the story had moved on")
            return
        payer = str(job.payload.get("player") or "")
        looks = self._looks(job, state)
        steered = self.steered if job.table_id else None
        if steered is not None and steered.waiting(job).is_file():
            # Made before the game last stopped, and not yet sent: it is sent now.
            self._send_steered(job, payer)
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            piece = self.config.piece("cutscene")
            if piece is None or self._left(payer, "cutscenes") <= 0:
                self._write(job, "clip", "skipped", detail="no cutscenes left")
                self._picture_instead(job)
                return
            # The longer kind is tried once for a clip. A job picked up again after the
            # game stopped in the middle of one goes straight to the short kind: what the
            # vendor ran the first time is booked by the watcher of its runs.
            tried = row is not None and row["status"] == STEERING
            if steered is not None and not tried and self._steer(job, state, looks):
                self._send_steered(job, payer)
                return
            self.engine.jobs.touch(job.id)  # still at work: the short kind takes a while too
            # What the still shows, and how the scene ended in its own words: a clip is
            # the scene happening. Words the game would not have drawn are left out, and
            # the clip is made from what its picture was made from.
            scene, then = str(job.payload.get("scene") or ""), str(job.payload.get("then") or "")
            prompt = clip_prompt(scene, looks, then)
            if then and classify(prompt, "world_prompt") is not None:
                prompt = clip_prompt(scene, looks)
            payload = {
                "prompt": prompt,
                "image_url": str(job.payload.get("still") or ""),
                "duration": int(piece.options.get("seconds", 5)),
                "resolution": str(piece.options.get("resolution", "768P")),
                "prompt_expansion_mode": "disabled",
                "enable_safety_checker": self.config.safety,
            }
            try:
                made = self._make(job, "cutscene", payload, low_priority=True)
            except (MediaError, BudgetExceeded) as exc:
                self._gave_up(job, "clip", exc)
                self._picture_instead(job)
                return
            url = made.url
            self._write(job, "clip", "made", url=url, cost=made.cost, detail=made.asked)
            self.engine.record_use(payer, "cutscenes", 1, f"media:{job.id}")
        self._deliver(job, "clip", "video", url)

    def _picture_instead(self, job: Job) -> None:
        """A clip that was to stand in for its picture, and did not come, gives the place
        back: the picture is shown, late but once. Nothing is said if that cannot be done."""
        held = str(job.payload.get("instead") or "")
        if held:
            self._show_safely(job, "photo", held)

    def _steer(self, job: Job, state: CampaignState, looks: dict[str, str]) -> bool:
        """Try the longer kind of clip. True if one was made and is waiting to be sent.
        Whatever goes wrong, the short kind is still to be made: nothing here may cost
        a player their cutscene."""
        table = self.svc.identities.get_table(job.table_id or "")
        still = str(job.payload.get("still") or "")
        if (
            table is None
            or not self.steered.fits(table.platform)
            or not self.config.from_vendor(still)
        ):
            return False
        try:
            # What happens in it, one thing at a time, written from the scene as it was
            # read: a clip told only what its picture shows is a picture that breathes.
            told = self._shot_list(job, state, looks).steps(state.style)
            data, kind = self.fetch(still, max_bytes=mediastore.MAX_BYTES, timeout=20.0)
            self._write(job, "clip", STEERING)
            made = self.steered.make(job, data, kind, told)
        except Exception as failed:
            self.svc.events.log("media.failed", table_id=job.table_id, kind="steered",
                                why=str(failed)[:80] or type(failed).__name__)  # fmt: skip
            return False
        asked = "\n".join([f"steered, {made.seconds:g} s", *told])
        self._write(job, "clip", "made", cost=made.cost, detail=asked)
        return True

    def _shot_list(self, job: Job, state: CampaignState, looks: dict[str, str]) -> ShotList:
        """Have a writer say what happens in a longer clip, from the sentence its picture
        was drawn from and the scene as its reader read it. Raises ``SceneInvalid``."""
        payer = str(job.payload.get("player") or "")
        hero = next((seat for seat in state.players() if seat.look), None)
        deadline = Deadline(self.svc.clock, SHOT_LIST_SECONDS)
        request = shot_list_request(
            str(job.payload.get("scene") or ""),
            str(job.payload.get("told") or ""),
            looks,
            hero=f"{hero.name}, {hero.look}" if hero is not None else "",
            rating=state.settings.rating,
            budget=self._line(payer),
            timeout_s=deadline.allow(SHOT_LIST_SECONDS, reserve=1.0),
            meta={"player_id": payer or None, "table_id": job.table_id, "turn_id": job.id},
        )
        last: Exception = SceneInvalid("no answer")
        for skip in (0, 1):
            result = self.engine.models.call("planner", request, tier="premium",
                                             deadline=deadline, skip=skip)  # fmt: skip
            if result.refused:
                raise SceneInvalid("the writer declined")
            try:
                return shot_list_from(result.data, looks)
            except SceneInvalid as bad:
                last = bad
                self.svc.events.log("turn.invalid_output", role="clip", why=str(bad)[:200])
        raise last

    def _send_steered(self, job: Job, payer: str) -> None:
        """Send a clip that was made as a file, count it, and let the file go."""
        self.engine.record_use(payer, "cutscenes", 1, f"media:{job.id}")
        self._deliver(job, "clip", "video", self.steered.waiting(job))
        self.steered.sent(job)

    def voice_job(self, job: Job) -> None:
        row = self._row(job.id)
        if row is not None and row["status"] in ("sent", "skipped", "failed"):
            return
        if self._still_current(job) is None:
            self._write(job, "voice", "skipped", detail="the story had moved on")
            return
        url = str(row["url"]) if row and row.get("url") else ""
        if not url:
            piece = self.config.piece("narration")
            payer = str(job.payload.get("player") or "")
            words = str(job.payload.get("words") or "").strip()
            if piece is None or not words or self._left(payer, "voice") <= 0:
                self._write(job, "voice", "skipped", detail="no voice left")
                return
            payload = {
                "text": words,
                "voice": str(piece.options.get("voice", "ara")),
                "language": str(piece.options.get("language", "en")),
            }
            try:
                made = self._make(job, "narration", payload, chars=len(words))
            except (MediaError, BudgetExceeded) as exc:
                self._gave_up(job, "voice", exc)
                return
            url = made.url
            self._write(job, "voice", "made", url=url, cost=made.cost)
            self.engine.record_use(payer, "voice", 1, f"media:{job.id}")
        self._deliver(job, "voice", "voice", url)


def _whose(job: Job) -> tuple[str, float]:
    """Whose hero a job for a face is about, and made when: all that it is told."""
    return str(job.payload.get("player") or ""), float(job.payload.get("made_at") or 0)


def _held(data: bytes, kind: str) -> str:
    """A picture as an address that holds the picture itself, to hand over whole."""
    return f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"


def _named(job: Job, suffix: str) -> Job:
    """The same job under another name, for a second piece made on its behalf."""
    return Job(
        id=f"{job.id}:{suffix}", kind=job.kind, table_id=job.table_id, payload=job.payload,
        priority=job.priority, attempts=job.attempts,
    )  # fmt: skip


def _url_of(result: dict[str, Any]) -> str:
    """Where the piece is, whichever kind it was."""
    images = result.get("images")
    if isinstance(images, list) and images and isinstance(images[0], dict):
        return str(images[0].get("url") or "")
    for key in ("video", "audio", "image"):
        found = result.get(key)
        if isinstance(found, dict) and found.get("url"):
            return str(found["url"])
    return ""


__all__ = ["CLIP_JOB", "MAX_ATTEMPTS", "PICTURE_JOB", "VOICE_JOB", "RetryLater", "Studio"]
