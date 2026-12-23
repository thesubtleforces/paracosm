"""A hero of the player's own: made from one sentence, kept, and played in any story.

A first story still begins in one tap, as one of the story's own people. Whoever wants
someone of their own says so (``/hero`` in a chat, a line under the faces in the app),
writes a sentence, and is asked who they will be from then on.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from paracosm.core.actions import Action, Reply
from paracosm.core.deadline import Deadline
from paracosm.core.outcome import TurnOutcome
from paracosm.game.heroes import (
    MAX_SENTENCE,
    MIN_WORDS,
    HeroInvalid,
    HeroTooYoung,
    hero_from,
    hero_request,
)
from paracosm.game.models import Character
from paracosm.game.text import clean_prose, count_words
from paracosm.game.verbs import best_at
from paracosm.llm.base import LLMError
from paracosm.safety.classifier import classify
from paracosm.store.tables import TableStore

if TYPE_CHECKING:
    from paracosm.core.engine import Engine

# In a start button: the player's own hero, in place of one of the story's.
OWN = 99
AWAITING = "hero"  # the next thing typed, with no story open, is who they would play
MADE_A_DAY = 5  # how many heroes one player may have made in a day
PENDING_AS = "pending_as"  # who a world being described is for, and which description
FORGET = ("forget", "none", "nobody", "off")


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
            hp=kept["hp_max"], hp_max=kept["hp_max"],
        )  # fmt: skip

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.svc.clock.now()))

    def _made_today(self, player_id: str) -> int:
        row = self.svc.db.query_one(
            "SELECT day, made_today FROM heroes WHERE player_id = ?", (player_id,)
        )
        return int(row["made_today"]) if row is not None and row["day"] == self._today() else 0

    def _keep(self, player_id: str, hero: Character, sentence: str) -> None:
        whole = asdict(hero)
        kept = {
            key: whole[key] for key in ("name", "concept", "look", "stats", "inventory", "hp_max")
        }
        made = self._made_today(player_id) + 1
        with self.svc.db.tx() as conn:
            conn.execute(
                "INSERT INTO heroes (player_id, hero, sentence, made_at, day, made_today) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(player_id) DO UPDATE SET "
                "hero = excluded.hero, sentence = excluded.sentence, made_at = excluded.made_at, "
                "day = excluded.day, made_today = excluded.made_today",
                (player_id, json.dumps(kept), sentence, self.svc.clock.now(), self._today(), made),
            )

    def drop(self, player_id: str) -> None:
        """A player's own hero goes because they asked: the hero and the sentence they were
        made from. How many were made today is kept, so that a limit is still a limit."""
        with self.svc.db.tx() as conn:
            conn.execute(
                "UPDATE heroes SET hero = 'null', sentence = '' WHERE player_id = ?", (player_id,)
            )

    def forget(self, player_id: str) -> None:
        """A deleted account leaves nothing here."""
        with self.svc.db.tx() as conn:
            conn.execute("DELETE FROM heroes WHERE player_id = ?", (player_id,))

    # -- making one ----------------------------------------------------------------------------

    def describe(self, action: Action, sentence: str) -> tuple[Character | None, str]:
        """Make a hero of a sentence and keep them. Returns the hero, or nobody and the
        key of what to say about why not."""
        sentence = clean_prose(sentence)[:MAX_SENTENCE]
        if count_words(sentence) < MIN_WORDS:
            return None, "own.too_short"
        # The checks a described world gets: the lines nothing crosses, and the works whose
        # owners have asked not to be built on.
        blocked = classify(sentence, "world_prompt") or self.engine.check_world_prompt(sentence)
        if blocked is not None:
            self.svc.events.log("turn.refused", player_id=action.player_id, where="hero")
            return None, "own.refused"
        if self._made_today(action.player_id) >= MADE_A_DAY:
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
        hero = None
        for skip in (0, 1):
            try:
                # The everyday plan writer, whatever the player's plan: it is one small call.
                result = self.engine.models.call(
                    "planner", request, tier="default", deadline=deadline, skip=skip
                )
            except LLMError:
                return None, "own.failed"
            if result.refused:
                return None, "own.refused"
            try:
                hero = hero_from(result.data)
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
        return hero, "own.made"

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

    def command(self, store: TableStore, action: Action, name: str) -> TurnOutcome | None:
        if name != "hero":
            return None
        words = action.text.strip()
        if words.lower().strip(" .!") in FORGET:
            had = self.own(action.player_id)
            self.drop(action.player_id)
            key = "own.forgotten" if had is not None else "own.nobody"
            return TurnOutcome(
                Reply(kind="notice", text=self._t(key, name=had.name if had else ""))
            )
        if words:
            return self.typed(store, action, words)
        hero = self.own(action.player_id)
        text = self.card(hero) if hero is not None else self._t("own.ask")
        if self.engine.story_open(store):
            # What is typed while a story is open is a move in it, so there is nothing to
            # wait for: they are told how to say it in one message.
            return TurnOutcome(Reply(kind="notice", text=f"{text}\n\n{self._t('own.how')}"))
        store.meta_set("awaiting", AWAITING)
        extra = {"force_reply": True, "placeholder": self._t("own.placeholder")}
        return TurnOutcome(Reply(kind="notice", text=text, extra=extra))

    def typed(self, store: TableStore, action: Action, text: str) -> TurnOutcome:
        """Who they would play, in their own words."""
        hero, key = self.describe(action, text)
        if hero is None:
            if key == "own.limit" and store.meta_get("awaiting") == AWAITING:
                store.meta_set("awaiting", None)  # done for the day: nothing more is waited for
            return TurnOutcome(Reply(kind="notice", text=self._t(key)))
        if store.meta_get("awaiting") == AWAITING:
            store.meta_set("awaiting", None)
        return TurnOutcome(Reply(kind="notice", text=self.card(hero, "own.made")))
