"""What the game does about a hard line: a fixed answer, a log entry, and no model call.

The classifier says what a message is. This says what happens next. The answers are
written by a person and kept in the text catalogue; none of them is generated.
"""

from __future__ import annotations

from paracosm.app import Services
from paracosm.core.actions import Action, Reply
from paracosm.core.jobs import Jobs
from paracosm.game.verbs import is_ooc
from paracosm.safety.classifier import Finding, classify, names_minor

STRIKES_BEFORE_RESTRICTION = 3
QUIET_DAYS = 7  # after a crisis message, no offers and no nudges for this long
# An account stopped because its holder is under 18 is deleted this long after, unless the
# maker has lifted it as a mistake by then. The game keeps nothing it knows is a child's.
MINOR_KEPT_DAYS = 14
FORGET_JOB = "forget"  # the same job a player's own /deletemydata queues (core/counter.py)
BUILD_COMMANDS = ("build", "emulate")

QUIET_UNTIL = "quiet_until"
STRIKES = "hardline_strikes"
RESTRICTED_FOR = "restricted_for"


class Guard:
    def __init__(self, services: Services) -> None:
        self.svc = services

    def screen(
        self,
        action: Action,
        *,
        in_story: bool,
        as_self: bool = False,
        of_a_hero: bool = False,
        hero_preys: bool = False,
    ) -> Finding | None:
        """Read whatever words an action carries, before a model can.

        ``as_self`` says the player has been asked to speak for themselves (a note to the
        maker), so their words are not their character's. ``of_a_hero`` says they are
        describing someone to play: "I'm sixteen" may then be the hero's age, as it may be
        in a move of a story, and the game asks which (``core/heroes.py``). Said to be
        real, it is theirs wherever it is said.
        """
        text = action.text.strip()
        if not text or action.data.get("unsupported"):
            return None
        if action.kind == "typed":
            if as_self or is_ooc(text) is not None:
                context = "ooc"
            elif of_a_hero:
                context = "action"
            else:
                # With no story open, a typed line is the player describing a world.
                context = "action" if in_story else "world_prompt"
        elif action.kind == "command":
            name = str(action.data.get("name", "")).lower()
            context = "world_prompt" if name in BUILD_COMMANDS else "ooc"
            if of_a_hero:
                context = "action"
        else:
            return None
        found = classify(text, context)
        if found is None and hero_preys and context == "action":
            # A hero who preys on people is played at R, in private, and nobody under 18
            # is ever in their way: a move of theirs that names one is not played.
            named = names_minor(text)
            if named:
                return Finding("minor_target", named)
        return found

    def answer(self, action: Action, finding: Finding, *, where: str = "play") -> Reply:
        """Log the finding, do what it calls for, and return the words the player sees."""
        svc, player_id = self.svc, action.player_id
        log = {"player_id": player_id, "table_id": action.table_id, "where": where}
        if finding.category == "crisis":
            until = svc.clock.now() + QUIET_DAYS * 86_400
            svc.flags.set(player_id, QUIET_UNTIL, f"{until:.0f}")
            svc.events.log("safety.crisis", **log)
            return Reply(kind="notice", text=svc.strings.t("safety.crisis"))
        if finding.category == "minor_player":
            self._restrict(player_id, "minor", log)
            svc.events.log("safety.minor", **log)
            return Reply(kind="notice", text=svc.strings.t("safety.minor"))
        if finding.category == "minor_sexual":
            strikes = int(svc.flags.get(player_id, STRIKES) or 0) + 1
            svc.flags.set(player_id, STRIKES, str(strikes))
            svc.events.log("safety.hardline", category=finding.category, strikes=strikes, **log)
            if strikes >= STRIKES_BEFORE_RESTRICTION:
                self._restrict(player_id, "hardline", log)
                return Reply(kind="notice", text=svc.strings.t("safety.restricted"))
            return Reply(kind="notice", text=svc.strings.t("safety.hardline"))
        svc.events.log("safety.hardline", category=finding.category, **log)
        if finding.category == "minor_target":
            return Reply(kind="notice", text=svc.strings.t("safety.not_children"))
        return Reply(kind="notice", text=svc.strings.t("safety.howto"))

    def minor(self, player_id: str, table_id: str, *, where: str) -> str:
        """Something other than the player's own words says they are under 18 (the store's
        age signal). The account stops playing, as it does when they say so themselves.
        Returns the words they are shown."""
        log = {"player_id": player_id, "table_id": table_id, "where": where}
        self._restrict(player_id, "minor", log)
        self.svc.events.log("safety.minor", **log)
        return self.svc.strings.t("safety.minor_store")

    def _restrict(self, player_id: str, why: str, log: dict[str, str]) -> None:
        self.svc.identities.set_status(player_id, "restricted")
        self.svc.flags.set(player_id, RESTRICTED_FOR, why)
        self.svc.events.log("safety.restricted", reason=why, **log)
        if why == "minor":
            # Deleted later, not now: a person who was misread has time to say so, and the
            # maker to lift it. The job looks again before it deletes anything.
            Jobs(self.svc.db, self.svc.clock).add(
                FORGET_JOB, payload={"player_id": player_id, "only_if": "minor"},
                job_id=f"minor:{player_id}", delay=MINOR_KEPT_DAYS * 86_400.0, priority=8,
            )  # fmt: skip

    def quiet(self, player_id: str) -> bool:
        """Whether offers and nudges are muted for this player just now."""
        until = self.svc.flags.get(player_id, QUIET_UNTIL)
        try:
            return until is not None and float(until) > self.svc.clock.now()
        except ValueError:
            return False

    def crisis_text(self, text: str) -> str | None:
        """The crisis message, if these words call for it. For a player the gate has
        turned away, who must still be answered as a person."""
        found = classify(text, "ooc") if text.strip() else None
        if found is None or found.category != "crisis":
            return None
        return self.svc.strings.t("safety.crisis")
