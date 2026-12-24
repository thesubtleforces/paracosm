"""A hero of the player's own: made from one sentence, kept, and played in any story.

A first story still begins in one tap, as one of the story's own people. Whoever wants
someone of their own says so (``/hero`` in a chat, a line under the faces in the app),
writes a sentence, and is asked who they will be from then on.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Mapping
from dataclasses import asdict, replace
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import Action, Choice, Reply
from paracosm.core.deadline import Deadline
from paracosm.core.outcome import TurnOutcome
from paracosm.game.heroes import (
    MAX_SENTENCE,
    MIN_WORDS,
    HeroInvalid,
    HeroTooYoung,
    borrowed,
    hero_from,
    hero_request,
    preys,
)
from paracosm.game.models import CampaignState, Character
from paracosm.game.text import clean_prose, count_words
from paracosm.game.verbs import best_at
from paracosm.llm.base import LLMError
from paracosm.llm.costs import BudgetExceeded
from paracosm.safety.classifier import Finding, classify
from paracosm.store import mediastore
from paracosm.store.tables import TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

# In a start button: the player's own hero, in place of one of the story's.
OWN = 99
AWAITING = "hero"  # the next thing typed, with no story open, is who they would play
MADE_A_DAY = 5  # how many times a day one player may ask a writer for a hero
PENDING_AS = "pending_as"  # who a world being described is for, and which description
PENDING_HERO = "pending_hero"  # the sentence of someone who has yet to say they may play
BEGIN = "begin:hero"  # the tap that says so, under the card that asks for it
WHICH = "own.which"  # asked of "I'm sixteen, a squire": is that you, or the hero?
AGE_HERO, AGE_ME = "age:hero", "age:me"  # the two answers to it
PAGE = "hero"  # what is said about a hero of their own is marked as this
COMING = "coming"  # their face, while it is being drawn: written with when it was asked for
FACE_WAIT_SECONDS = 120.0  # how long a face that was asked for is waited for
FORGET = ("forget", "none", "nobody", "off")


def _asked(face: str) -> float:
    """When a face that is on its way was asked for. 0 for anything else."""
    marker, _, when = face.partition(":")
    try:
        return float(when) if marker == COMING else 0.0
    except ValueError:
        return 0.0


def _name(face: str) -> str:
    """The name of a kept picture, or "" for none: a face on its way is not one yet."""
    return "" if face.partition(":")[0] == COMING else face


# The rating a story plays at when its hero is one who preys on people, and stays at.
# The maker's choice (Review 11, 24 December 2026): such a hero is for private play with
# R turned on, and never for the default rating or a table. A table offers nobody's own
# hero, and a hero is made in a chat of one's own, so what is left to hold is the rating:
# a story begun as them is begun at R, by a button that says so, and is kept there.
PREYS_AT = "R"

# A hero made before there was such a mark carries none. Who they are, in the writer's own
# phrase, is read for it: someone who is one of these, and is not after one.
_IS_ONE = re.compile(
    r"\b(?:predator|serial\s+killer|murderer|stalker|kidnapper|strangler|poisoner|preys\s+on)\b",
    re.IGNORECASE,
)
_AFTER_ONE = re.compile(
    r"\b(?:hunt|track|catch|chas|stop|pursu|investigat|surviv|escap|haunt)\w*", re.IGNORECASE
)


def marked(kept: Mapping[str, Any]) -> bool:
    """Whether a kept hero is one who preys on people: as their writer said, or, for one
    made before writers were asked, as their own phrase says."""
    said = kept.get("preys")
    if said is not None:
        return said is True
    concept = str(kept.get("concept") or "")
    return bool(_IS_ONE.search(concept)) and not _AFTER_ONE.search(concept)


# What a made hero is announced under when the sentence was somebody's, and the sentence
# that says so.
MADE_OF = {"real": "own.made_real", "story": "own.made_story"}
NOT_THEIRS = {"own.made_real": "own.not_real", "own.made_story": "own.not_borrowed"}


class Heroes:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.svc = engine.svc

    def _t(self, key: str, /, **values: Any) -> str:
        return self.svc.strings.t(key, **values)

    # -- the record ----------------------------------------------------------------------------

    def own(self, player_id: str | None) -> Character | None:
        """A player's own hero, new each time: whoever plays them writes on their own copy."""
        if not player_id:
            return None
        row = self.svc.db.query_one("SELECT hero FROM heroes WHERE player_id = ?", (player_id,))
        kept = json.loads(row["hero"]) if row is not None else None
        if not kept:
            return None  # nobody, or somebody they have since asked to be forgotten
        return Character(
            seat="a", name=kept["name"], concept=kept["concept"], look=kept["look"],
            stats=dict(kept["stats"]), inventory=list(kept["inventory"]),
            hp=kept["hp_max"], hp_max=kept["hp_max"], preys=marked(kept),
        )  # fmt: skip

    # -- their face ----------------------------------------------------------------------------

    def face_state(self, player_id: str | None) -> tuple[str, bool]:
        """Their hero's face, from one look at the record: the name of the picture kept
        for it ("" for none), and whether one is being drawn. A face asked for is waited
        for only so long: after that it is one they do not have."""
        row = str(self.svc.db.scalar("SELECT face FROM heroes WHERE player_id = ?", (player_id,))
                  or "")  # fmt: skip
        return _name(row), _asked(row) > self.svc.clock.now() - FACE_WAIT_SECONDS

    def face(self, player_id: str | None) -> str:
        return self.face_state(player_id)[0]

    def coming(self, player_id: str | None) -> bool:
        return self.face_state(player_id)[1]

    def portrait_of(self, seat: Character) -> tuple[bytes, str] | None:
        """The kept face of a hero seated in a story, where they are their player's own:
        every story they are in is drawn from that one face."""
        if not self.is_own(seat):
            return None
        return mediastore.read_face(self.svc.config.home, self.face(seat.player_id))

    def is_own(self, seat: Character) -> bool:
        """Whether a hero seated in a story is the one their player made of a sentence."""
        own = self.own(seat.player_id)
        return own is not None and (own.name, own.look) == (seat.name, seat.look)

    def face_wanted(self, action: Action, hero: Character | None) -> list[dict[str, Any]]:
        """The job to leave behind for the face of the hero they have, where their plan
        draws faces and they have none: asked for as they are made, and again when a story
        is begun as them without one (made on a day pictures were away, or before their
        plan drew faces, or in a game put back from a backup)."""
        player, home = action.player_id, self.svc.config.home
        name, coming = self.face_state(player)
        if hero is None or coming or mediastore.find_face(home, name) is not None:
            return []
        made_at = self._made_at(player)
        jobs = self.engine.own_faces(action, made_at)
        if jobs:
            self._mark(player, made_at, f"{COMING}:{self.svc.clock.now()!r}")
        return jobs

    def face_for(self, action: Action, state: CampaignState) -> list[dict[str, Any]]:
        """As a story begins: the job for its hero's face, where they are their player's
        own and have none."""
        seat = next((s for s in state.seats if s.player_id == action.player_id), None)
        return self.face_wanted(action, seat if seat is not None and self.is_own(seat) else None)

    def joined(self, left: list[str]) -> None:
        """Two accounts are one now, and one hero was kept. The face of the other, if it
        had one, is nobody's: it goes."""
        for name in left:
            mediastore.drop_face(self.svc.config.home, name)

    def _made_at(self, player_id: str) -> float:
        """When the hero they have now was made: what tells one hero of theirs from the next."""
        made = self.svc.db.scalar("SELECT made_at FROM heroes WHERE player_id = ?", (player_id,))
        return float(made or 0.0)

    def _mark(self, player_id: str, made_at: float, face: str, only: str = "") -> bool:
        """Write down the face of the hero made at ``made_at``, and of no other: a face
        drawn for someone they have since replaced, or let go, is nobody's."""
        with self.svc.db.tx() as conn:
            done = conn.execute(
                "UPDATE heroes SET face = ? WHERE player_id = ? AND made_at = ? "
                f"AND hero != 'null' {only}",
                (face, player_id, made_at),
            )
            return bool(done.rowcount == 1)

    def still_theirs(self, player_id: str, made_at: float) -> bool:
        """Whether the hero made at ``made_at`` is the one they have now."""
        return self.own(player_id) is not None and self._made_at(player_id) == made_at

    def faced(self, player_id: str, made_at: float, name: str) -> bool:
        """Their face is drawn and kept. False if they have someone else by now."""
        return self._mark(player_id, made_at, name)

    def unfaced(self, player_id: str, made_at: float) -> None:
        """Their face could not be drawn: nothing is waited for. A face they were given
        already is left as it is."""
        self._mark(player_id, made_at, "", only=f"AND face LIKE '{COMING}%'")

    def _letting_go(self, conn: Any, player_id: str) -> str:
        """The face they have, read as part of the change that lets its hero go: a face
        that arrives at that moment is written down before the change or finds nobody
        after it, and is never left lying between the two."""
        row = conn.execute("SELECT face FROM heroes WHERE player_id = ?", (player_id,)).fetchone()
        return str(row["face"]) if row is not None else ""

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.svc.clock.now()))

    def _keep(self, player_id: str, hero: Character, sentence: str) -> None:
        whole = asdict(hero)
        kept = {
            key: whole[key]
            for key in ("name", "concept", "look", "stats", "inventory", "hp_max", "preys")
        }
        with self.svc.db.tx() as conn:
            old = self._letting_go(conn, player_id)
            conn.execute(
                "UPDATE heroes SET hero = ?, sentence = ?, made_at = ?, face = '' "
                "WHERE player_id = ?",
                (json.dumps(kept), sentence, self.svc.clock.now(), player_id),
            )
        # Another in their place: the old face is nobody's now.
        mediastore.drop_face(self.svc.config.home, old)

    def _take(self, player_id: str) -> bool:
        """Take one of today's tries, if there is one left. Counted before a writer is
        asked, so that a try that is turned away, or comes back unusable, is a try all the
        same. Looked up and written down in one transaction: two requests that arrive
        together cannot both take the last one. Whoever they have already is not touched."""
        today = self._today()
        with self.svc.db.tx() as conn:
            row = conn.execute(
                "SELECT day, made_today FROM heroes WHERE player_id = ?", (player_id,)
            ).fetchone()
            made = int(row["made_today"]) if row is not None and row["day"] == today else 0
            if made >= MADE_A_DAY:
                return False
            conn.execute(
                "INSERT INTO heroes (player_id, hero, sentence, made_at, day, made_today) "
                "VALUES (?, 'null', '', ?, ?, ?) ON CONFLICT(player_id) DO UPDATE SET "
                "day = excluded.day, made_today = excluded.made_today",
                (player_id, self.svc.clock.now(), today, made + 1),
            )
        return True

    def _give_back(self, player_id: str) -> None:
        """A try that never reached a writer was no try."""
        with self.svc.db.tx() as conn:
            conn.execute(
                "UPDATE heroes SET made_today = made_today - 1 WHERE player_id = ?", (player_id,)
            )

    def drop(self, player_id: str) -> None:
        """A player's own hero goes because they asked: the hero and the sentence they were
        made from. How many were made today is kept, so that a limit is still a limit."""
        with self.svc.db.tx() as conn:
            old = self._letting_go(conn, player_id)
            conn.execute(
                "UPDATE heroes SET hero = 'null', sentence = '', face = '' WHERE player_id = ?",
                (player_id,),
            )
        mediastore.drop_face(self.svc.config.home, old)

    def forget(self, player_id: str) -> None:
        """A deleted account leaves nothing here."""
        with self.svc.db.tx() as conn:
            old = self._letting_go(conn, player_id)
            conn.execute("DELETE FROM heroes WHERE player_id = ?", (player_id,))
        mediastore.drop_face(self.svc.config.home, old)

    # -- making one ----------------------------------------------------------------------------

    def describe(self, action: Action, sentence: str) -> tuple[Character | None, str]:
        """Make a hero of a sentence and keep them. Returns the hero, or nobody and the
        key of what to say about why not."""
        sentence = clean_prose(sentence)[:MAX_SENTENCE]
        if count_words(sentence) < MIN_WORDS:
            return None, "own.too_short"
        # The checks a described world gets: the lines nothing crosses, and the works whose
        # owners have asked not to be built on.
        found = classify(sentence, "world_prompt")
        if found is not None and found.category == "minor_player":
            # "I'm sixteen, a squire": an age under 18, said as "I am". Theirs, or the
            # hero's? They are asked which. Nobody is made of it either way.
            return None, WHICH
        if found is not None or self.engine.check_world_prompt(sentence) is not None:
            self.svc.events.log("turn.refused", player_id=action.player_id, where="hero")
            return None, "own.refused"
        if not self._take(action.player_id):
            return None, "own.limit"
        player = self.svc.identities.get_player(action.player_id)
        seconds = self.engine.stories.opening_seconds
        deadline = Deadline(self.svc.clock, seconds)
        request = hero_request(
            sentence, rating=player.rating_pref if player else "PG-13",
            budget=self.engine.line_for(player), timeout_s=deadline.allow(seconds, reserve=1.0),
            meta={"player_id": action.player_id, "table_id": action.table_id,
                  "turn_id": f"hero:{action.id}"},
        )  # fmt: skip
        hero, whose = None, ""
        for skip in (0, 1):
            try:
                # The everyday plan writer, whatever the player's plan: it is one small call.
                result = self.engine.models.call(
                    "planner", request, tier="default", deadline=deadline, skip=skip
                )
            except BudgetExceeded:
                # The line this would be paid from is spent: no writer was asked. The
                # turn says the table is resting, as any turn does, and the try is theirs.
                self._give_back(action.player_id)
                raise
            except LLMError:
                return None, "own.failed"
            if result.refused:
                return None, "own.refused"
            try:
                hero = hero_from(result.data)
                whose = borrowed(result.data)
                hero.preys = preys(result.data)
                break
            except HeroTooYoung:
                return None, "own.grown"
            except HeroInvalid as bad:
                self.svc.events.log("turn.invalid_output", role="hero", why=str(bad)[:200])
        if hero is None:
            return None, "own.failed"
        told = " ".join([hero.name, hero.concept, hero.look, *hero.inventory])
        if classify(told, "world_prompt") or self.engine.check_world_prompt(told):
            return None, "own.refused"
        self._keep(action.player_id, hero, sentence)
        if whose:
            # Counted, without the sentence or the name: how often it is asked is worth
            # knowing, and whose it was is nobody's business but the player's.
            self.svc.events.log("hero.borrowed", player_id=action.player_id, whose=whose)
        if hero.preys:
            self.svc.events.log("hero.preys", player_id=action.player_id)
        return hero, MADE_OF.get(whose, "own.made")

    def rated(self, hero: Character) -> str:
        """What is said of a hero who preys on people wherever they are shown or offered:
        where they may be played, and how their story is told. "" for anyone else."""
        return self._t("own.preys", name=hero.name.split()[0]) if hero.preys else ""

    def card(self, hero: Character, key: str = "own.yours") -> str:
        """A hero of the player's own, in the Game Master's words."""
        stat, what = best_at(self.svc.strings, hero.stats)
        return self._t(
            key, name=hero.name, concept=hero.concept, look=hero.look.rstrip("."),
            stat=stat, what=what, items=", ".join(hero.inventory),
        )  # fmt: skip

    # -- in a world the player describes ---------------------------------------------------------

    @staticmethod
    def _about(prompt: str) -> str:
        return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]

    def answered(self, store: TableStore, prompt: str) -> str:
        """Who the player said they would be in the world they are describing: "own",
        "world", or nothing yet. An answer given about another description is no answer."""
        answer, _, about = (store.meta_get(PENDING_AS) or "").partition(":")
        return answer if about == self._about(prompt) else ""

    def answer(self, store: TableStore, prompt: str, who: str) -> None:
        store.meta_set(PENDING_AS, f"{who}:{self._about(prompt)}")

    @staticmethod
    def given(hero: Character) -> str:
        """What the opening writer is told when the hero is the player's own."""
        return (
            f"THE HERO IS GIVEN. They are the player's own: {hero.name}, {hero.concept}. "
            f"{hero.look.rstrip('.')}. They carry: {', '.join(hero.inventory)}. Answer with "
            "this name, this concept and this look for the hero, and write the opening for "
            "them as they are: the world is the player's description, the hero is this one."
        )

    # -- in a chat -----------------------------------------------------------------------------

    def _says(self, text: str, **extra: Any) -> TurnOutcome:
        """Something said about a hero of their own. It is no part of a story: a screen
        that keeps a table's story as a page leaves it out (``NOT_THE_STORY`` in the API)."""
        return TurnOutcome(Reply(kind="notice", text=text, extra={"page": PAGE, **extra}))

    def command(self, store: TableStore, action: Action, name: str) -> TurnOutcome | None:
        if name != "hero":
            return None
        words = action.text.strip()
        if action.data.get("agree"):
            # Sent from under the line that says who may play (the app's own button for
            # it says so): tapping it is their word that they are 18 or over.
            self.engine._confirm(action)
        if not self.engine._confirmed(action):
            # Nobody is made for someone who has not said they may play. What they wrote
            # is kept, and they are asked for the one tap first.
            store.meta_set(PENDING_HERO, words or None)
            return self.engine._confirm_card(BEGIN, lead=self._t("own.first"))
        if words.lower().strip(" .!") in FORGET:
            had = self.own(action.player_id)
            self.drop(action.player_id)
            key = "own.forgotten" if had is not None else "own.nobody"
            return self._says(self._t(key, name=had.name if had else ""))
        if words:
            return self.typed(store, action, words)
        hero = self.own(action.player_id)
        if hero is not None or self.engine.story_open(store):
            # Whoever has one is shown them and told how to have another: the next thing
            # they type is not taken for a new hero in place of this one. And what is
            # typed while a story is open is a move in it. Either way nothing is waited
            # for: they are told how to say it in one message.
            text = self.card(hero) if hero is not None else self._t("own.ask")
            rated = self.rated(hero) if hero is not None else ""
            return self._says(
                "\n\n".join(part for part in (text, rated, self._t("own.how")) if part)
            )
        store.meta_set("awaiting", AWAITING)
        return self._says(
            self._t("own.ask"), force_reply=True, placeholder=self._t("own.placeholder")
        )

    def begin(self, store: TableStore, action: Action) -> TurnOutcome:
        """The tap that says they may play, from someone who asked for a hero before
        saying so: what they asked is done now."""
        kept = store.meta_get(PENDING_HERO) or ""
        store.meta_set(PENDING_HERO, None)
        asked = replace(action, kind="command", text=kept, data={"name": "hero"})
        made = self.command(store, asked, "hero")
        assert made is not None
        return made

    def describing(self, store: TableStore, action: Action) -> bool:
        """Whether an action's words describe someone to play: /hero and a sentence, or
        the answer to "Who would you play?"."""
        if action.kind == "command":
            return str(action.data.get("name", "")).lower() == "hero"
        return action.kind == "typed" and store.meta_get("awaiting") == AWAITING

    def _wait(self, store: TableStore, action: Action) -> None:
        """They have been asked for another sentence: in a chat, the next thing typed is
        it. Not where a story is open, whose moves are typed; not over something else
        that is being waited for; and not for a form, which asks again by itself."""
        waited = store.meta_get("awaiting")
        if action.data.get("form") or self.engine.story_open(store):
            return
        if waited in (None, AWAITING):
            store.meta_set("awaiting", AWAITING)

    def _which(self) -> TurnOutcome:
        """You, or the hero? Asked when a sentence gives an age under 18 as "I am"."""
        choices = (
            Choice(key=AGE_HERO, label=self._t("own.which_hero"), emoji="🎭"),
            Choice(key=AGE_ME, label=self._t("own.which_me"), emoji="🙋"),
        )
        said = Reply(kind="card", text=self._t("own.which"), choices=choices, extra={"page": PAGE})
        return TurnOutcome(said)

    def menu(self, store: TableStore, action: Action, key: str) -> TurnOutcome | None:
        if key == AGE_HERO:
            # The hero's age, then, and a hero is an adult. Said as any hero under 18 is.
            self._wait(store, action)
            return self._says(self._t("own.grown"))
        if key == AGE_ME:
            # Theirs: the account stops, in the fixed words it stops in anywhere.
            said = Finding("minor_player", "said by the button under the question")
            return TurnOutcome(self.engine.guard.answer(action, said, where="hero"))
        return None

    def moved_on(self, store: TableStore, action: Action) -> None:
        """Asked who they would play, they did something else: the question is dropped.
        Only the very next thing typed is taken for an answer, never a line written
        after a button or another command."""
        if action.kind != "typed" and store.meta_get("awaiting") == AWAITING:
            store.meta_set("awaiting", None)

    def typed(self, store: TableStore, action: Action, text: str) -> TurnOutcome:
        """Who they would play, in their own words."""
        if not self.engine._confirmed(action):
            # Asked before the terms changed, answered after: the one tap comes first.
            asked = self.command(store, action, "hero")
            assert asked is not None
            return asked
        hero, key = self.describe(action, text)
        if hero is None:
            if key == "own.limit":
                if store.meta_get("awaiting") == AWAITING:
                    store.meta_set("awaiting", None)  # done for the day: nothing more is waited for
            else:
                self._wait(store, action)  # every other answer asks for another sentence
            return self._which() if key == WHICH else self._says(self._t(key))
        if store.meta_get("awaiting") == AWAITING:
            store.meta_set("awaiting", None)
        words = [self.card(hero, "own.made")]
        if key in NOT_THEIRS:
            # Said in a sentence, as the content policy promises: the hero is the game's own.
            words.insert(0, self._t(NOT_THEIRS[key]))
        if hero.preys:
            words.append(self.rated(hero))
        open_story = self.engine._open_story(store)
        if open_story is not None and open_story[1].seats:
            # A story keeps the hero it began with. Told "yours now, in any story", a
            # player with a story open looked for their hero in it, was never asked who
            # they would be, and found out from the sheet that they were someone else.
            words.append(self._t("own.story_keeps", hero=open_story[1].seats[0].name,
                                 name=hero.name.split()[0]))  # fmt: skip
        told = self._says("\n\n".join(words), made=True)
        # Where their plan draws faces, theirs is drawn now, once, behind this answer.
        told.outbox.extend(self.face_wanted(action, hero))
        return told
