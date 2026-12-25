"""A scene at a story's last decision, and the story it belongs to: what binds them, and
what lets a scene go.

All of it comes from an independent read of the day's code (25 December 2026), which
found a dozen ways for the two to come apart: a moment that held its player's scene for a
week after the story had been answered, a tap played into another story at the same
table, a question that ended a scene its player had paid for. Nothing here reaches the
vendor or a real writer."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.game.models import load_state
from paracosm.llm.base import LLMError
from paracosm.media.config import DIRECTED, KEYS, WORLD
from paracosm.media.prompts import (
    clip_prompt,
    names_said,
    picture_prompt,
    spoken_of,
    without_names,
)
from paracosm.media.walk import (
    CREDIT,
    DONE,
    EXPIRED,
    LIVE,
    READY,
    WalkRefused,
    Walks,
    _hash,
    decision,
    matches,
    put_of,
)
from paracosm.media.walk_scene import SceneInvalid, moment_from
from paracosm.store.tables import TableStore
from test_media import ALICE
from test_walk import SITE
from test_walk_decision import CAN, CHOICES, LOOKS, SET, STAGING, Finale, answer, services

ASKS = "What does the harbourman want from me?"
ASIDE = (
    "This moment belongs to a story you have put aside. Open that story again, and step "
    "inside from there."
)
ANSWERED = "This moment has been answered in the game. The story has gone on from it."
NO_LONGER = (
    "That moment is no longer set: the story has moved since. Where it still waits on its "
    "decision, step inside from under it."
)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    made = services(tmp_path, home, clock)
    yield made
    made.close()


@pytest.fixture
def stage(svc: Services, tmp_path: Path) -> Finale:
    made = Finale(svc, tmp_path)
    made.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    made.plan(ALICE, "architect")
    return made


def stories(stage: Finale) -> dict[str, Any]:
    """The stories at the player's table: which is being told, and each one's state."""
    with TableStore(stage.svc.config.home, stage.table_id(), stage.svc.clock) as store:
        return {
            "told": store.active_campaign_id(),
            "all": {row.id: load_state(row.state) for row in store.campaigns() if row.state},
        }


def written(stage: Finale) -> int:
    """How many times the writer was asked for a moment."""
    return len([asked for asked in stage.asked if asked.schema_name == "walk_moment"])


# -- the same decision, put again ---------------------------------------------------------------


def test_a_question_asked_in_the_chat_leaves_the_open_scene_to_its_decision(stage: Finale) -> None:
    """It ended the scene, in silence, with the player's scene spent; and the button
    under the decision put again then refused: "You have stepped inside"."""
    stage.to_the_decision()
    put = stage.choices()
    page = stage.waiting()
    assert stage.left(ALICE, "walks") == 1  # paid for when its picture came
    stage.bench.say(ALICE, ALICE, ASKS)
    state = stage.bench.state(ALICE)
    assert decision(state) and state.pending_seq != stage.walk().seq
    again = stage.bench.scenes(ALICE)[-1]
    stage.pass_time(6, page=page)
    # The scene is still open, and follows the decision as it was put again.
    assert stage.walk(LIVE).seq == state.pending_seq
    # The button under the decision put again leads to it.
    assert any("inside" in label for label in stage.labels(again))
    assert stage.staged() == "Your scene from The Drowned Light is open now, in your browser."
    # And the act tapped in it answers the story.
    told, last = len(stage.bench.scenes(ALICE)), len(put) - 1
    assert stage.walks.act(page, last)["deed"] == last
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told + 1
    with TableStore(stage.svc.config.home, stage.table_id(), stage.svc.clock) as store:
        journal = store.journal_tail(stage.walk().campaign_id, limit=3)
    assert put[last].lower() in str(journal[-1]["intent"]).lower()
    assert stage.left(ALICE, "walks") == 1  # one scene, spent once


def test_a_moment_whose_decision_is_put_again_is_the_same_moment(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    first = stage.walk(READY)
    stage.bench.say(ALICE, ALICE, ASKS)
    state = stage.bench.state(ALICE)
    assert decision(state) and state.pending_seq != first.seq
    assert matches(first, state) and json.loads(first.put or "") == put_of(state)
    # Asked for again, it is there: nothing is staged a second time.
    assert stage.staged().startswith(SET)
    assert stage.walk(READY).id == first.id and written(stage) == 1
    # Opened, it follows the decision to the turn that put it again, with its own words
    # and its own picture.
    page = stage.walks.open(stage.secret())["token"]
    stage.walks.enter(page, CAN)
    assert stage.walk().seq == state.pending_seq
    stage.walks.beat(page, live=True, at="picture")
    told = len(stage.bench.scenes(ALICE))
    assert stage.walks.act(page, 0)["deed"] == 0
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told + 1


def test_something_typed_while_the_moment_is_being_staged_does_not_end_the_staging(
    stage: Finale,
) -> None:
    """Staging takes about a minute, and the player is in a chat: whatever they typed in
    that minute, the moment was dropped without a word, and they waited for nothing."""
    stage.to_the_decision()
    assert stage.staged(jobs=False).startswith(STAGING)
    stage.bench.say(ALICE, ALICE, ASKS)
    stage.bench.pump()
    assert stage.walk(READY).tries == 0 and written(stage) == 1
    assert any(text.startswith(SET) for text in stage.texts())


def test_a_moment_staged_for_another_decision_is_staged_again_as_it_stands(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    first = stage.walk(READY)
    with stage.svc.db.tx() as conn:  # as if what was put then had been another decision
        conn.execute("UPDATE walks SET put = ? WHERE id = ?", ('[["1", "another"]]', first.id))
    stage.bench.say(ALICE, ALICE, ASKS)
    state = stage.bench.state(ALICE)
    assert decision(state) and not matches(stage.walk(), state)
    again = stage.bench.scenes(ALICE)[-1]
    assert any("inside" in label for label in stage.labels(again))
    assert stage.staged().startswith(SET)
    second = stage.walk(READY)
    assert second.id != first.id and second.seq == state.pending_seq
    assert stage.walks.get(first.id).status == EXPIRED
    assert stage.kept()["seq"] == state.pending_seq and stage.kept()["walk"] == second.id
    assert written(stage) == 2  # written again for the decision as it now stands


def test_choices_that_settle_nothing_the_story_tracks_are_told_apart_only_by_their_turn(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    walk, state = stage.walk(READY), stage.bench.state(ALICE)
    assert matches(walk, state)
    state.pending_seq += 1
    assert matches(walk, state)  # the same choices, one of which the story tracks
    for choice in state.pending:
        choice.sets_flag = None
    plain = type(walk)(**{**vars(walk), "put": json.dumps(put_of(state))})
    assert not matches(plain, state)
    unread = type(walk)(**{**vars(walk), "put": "not what the game wrote"})
    assert not matches(unread, state)
    state.pending_seq = walk.seq
    assert matches(plain, state) and matches(unread, state)
    # And nothing is the decision of a story that is waiting on none.
    state.notes.pop("finale")
    assert not decision(state) and not matches(plain, state)


# -- a moment its story has gone on from --------------------------------------------------------


def test_a_moment_answered_in_the_chat_no_longer_holds_its_players_scene(
    svc: Services, tmp_path: Path
) -> None:
    """Nothing let it go but a tap on its dead card: it stayed "ready" for a week, and
    kept its player from stepping into their next story's decision."""
    table = Finale(svc, tmp_path)
    table.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    table.give_credit(ALICE)
    table.svc.switches.set("oneoffs_on_inspired", True)
    player = table.player()
    table.to_the_decision()
    assert table.staged().startswith(SET)
    first = table.walk(READY)
    for _ in range(60):  # answered where the story is told, and played out there
        if table.bench.state_or_none(ALICE) is None:
            break
        table.move()
    assert table.svc.allowances.unused(player, CREDIT) == 1  # nothing was spent
    # A second story of theirs comes to its last decision: the scene is theirs to spend.
    scene = table.to_the_decision()
    assert any("inside" in label for label in table.labels(scene))
    assert table.walks.get(first.id).status == EXPIRED
    assert table.walks._means(player, table.bench.state(ALICE)) == "credit"


def test_the_hourly_sweep_lets_go_of_a_moment_whose_story_has_gone_on(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    assert stage.walks.sweep() == 0  # the story still waits: the moment is kept
    stage.move()
    assert stage.walks.sweep() == 1
    assert stage.walk(EXPIRED).ended_reason == "its moment passed"
    assert stage.walks.sweep() == 0


# -- another story at the same table ------------------------------------------------------------


def test_a_moment_of_a_story_put_aside_is_not_stepped_into(stage: Finale) -> None:
    """It was: opened, paid for when its picture came, and its tap played nothing, because
    a tap is played in the story its table is telling."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    walk = stage.walk(READY)
    card = stage.bench.last(ALICE)
    page = stage.walks.open(stage.secret())["token"]
    # With the moment waiting, the player begins another story at the same table.
    stage.bench.say(ALICE, ALICE, "/new")
    stage.bench.tap(ALICE, ALICE, 0)
    stage.bench.answer_who(ALICE, ALICE)
    now = stories(stage)
    assert now["told"] != walk.campaign_id
    assert now["all"][walk.campaign_id].pending_seq == walk.seq  # kept, still at its decision
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page, CAN)
    assert (refused.value.code, refused.value.status) == ("answered", 410)
    assert refused.value.words == ASIDE
    assert stage.walks.get(walk.id).status == EXPIRED
    assert stage.left(ALICE, "walks") == 2 and stage.video.sessions == {}
    # Its card, tapped afterwards, says where a moment is to be had.
    data = next(b["callback_data"] for b in card.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, card.message_id, data)
    stage.bench.pump()
    assert stage.said() == NO_LONGER


def test_a_scene_open_when_its_story_is_put_aside_is_ended_and_takes_no_tap(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    session = stage.walk().session_id
    stage.bench.say(ALICE, ALICE, "/new")
    stage.bench.tap(ALICE, ALICE, 0)
    stage.bench.answer_who(ALICE, ALICE)
    other = stories(stage)
    told = len(stage.bench.scenes(ALICE))
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status, refused.value.words) == (
        "answered",
        409,
        ASIDE,
    )
    stage.pass_time(3, page=page)
    assert stage.walk(DONE).deed is None
    assert stage.video.sessions[session]["state"] == "CLOSED"
    after = stories(stage)
    assert after["told"] == other["told"] and len(stage.bench.scenes(ALICE)) == told
    assert after["all"][after["told"]].pending_seq == other["all"][other["told"]].pending_seq
    # Its page is told why, in the game's own words.
    assert stage.walks.beat(page) == {"status": "over", "left": 0, "said": ASIDE}


def test_a_branch_of_a_story_does_not_take_the_tap_of_the_storys_own_scene(stage: Finale) -> None:
    """A branch is a copy, at the same turn, with the same choices: the tap of the
    original's scene was played in the copy, and the original went on waiting."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    walk = stage.walk(READY)
    page = stage.walks.open(stage.secret())["token"]
    stage.bench.say(ALICE, ALICE, "/saves")
    stage.bench.tap_label(ALICE, ALICE, "1. ")
    stage.bench.tap_label(ALICE, ALICE, "Branch it")
    now = stories(stage)
    copy = now["all"][now["told"]]
    assert now["told"] != walk.campaign_id and copy.pending_seq == walk.seq
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(page, CAN)
    assert (refused.value.status, refused.value.words) == (410, ASIDE)
    after = stories(stage)
    assert after["all"][after["told"]].pending_seq == walk.seq  # the copy was played nothing
    assert not stage.walks._stepped_into(walk.table_id, walk.campaign_id)


# -- a move made where the story is told comes first ---------------------------------------------


def test_once_a_chat_taps_dice_are_cast_the_scene_takes_no_tap_for_another_choice(
    stage: Finale,
) -> None:
    """The telling of a chat tap failed after its dice were cast ("Try again"). The story
    had not moved, so the scene took a tap for another choice and showed that act, and
    the story then told the first."""
    scene = stage.to_the_decision()
    put = stage.choices()
    seq = stage.bench.state(ALICE).pending_seq
    page = stage.waiting()
    session = stage.walk().session_id
    models = stage.bench.engine.models
    call = models.call
    down = {"on": True}

    def flaky(role: str, request: Any, **more: Any) -> Any:
        if down["on"] and role == "narrator":
            raise LLMError("server", "overloaded")
        return call(role, request, **more)

    models.call = flaky  # type: ignore[method-assign]
    data = next(b["callback_data"] for b in scene.buttons() if b["text"].startswith("1"))
    stage.bench.tg.user_taps(ALICE, ALICE, scene.message_id, data)
    stage.bench.pump(jobs=False)
    assert "Try again" in stage.said() and stage.bench.state(ALICE).pending_seq == seq
    down["on"] = False
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, len(put) - 1)
    assert (refused.value.code, refused.value.status) == ("answered", 409)
    assert refused.value.words == ANSWERED
    # The scene is ended: there is nothing left to tap for.
    stage.pass_time(3, page=page)
    assert stage.walk(DONE).deed is None and stage.video.sessions[session]["state"] == "CLOSED"
    assert stage.walks.beat(page) == {"status": "over", "left": 0, "said": ANSWERED}


def test_a_page_is_not_told_a_moment_was_answered_when_it_was_only_left_alone(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    stage.pass_time(47, page=page)
    assert stage.walk(DONE).deed is None
    assert stage.walks.beat(page) == {"status": "over", "left": 0}  # still the player's to answer


# -- nothing is left running, and nothing is left off the books ---------------------------------


def run_out(stage: Finale, looks: int = 40) -> None:
    """Time goes by with nobody at the page: the watcher looks, and looks again."""
    for _ in range(looks):
        stage.clock.advance(5)
        stage.walks.tick()
    stage.bench.pump()


def test_a_scene_whose_story_is_deleted_under_it_is_ended_and_booked(stage: Finale) -> None:
    """A tap that arrived before the watcher's next look marked it as gone, with its run
    at the vendor still held: nothing looked at it again, nothing ended it and nothing
    booked it."""
    stage.to_the_decision()
    page = stage.waiting()
    walk = stage.walk()
    session = walk.session_id

    def delete() -> None:  # as deleting the story from its card does, on the table's own line
        with TableStore(stage.svc.config.home, walk.table_id, stage.svc.clock) as store:
            store.delete_campaign(walk.campaign_id)

    stage.svc.queues.submit(walk.table_id, delete).result(timeout=10)
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("gone", 404)
    held = stage.walks.get(walk.id)
    assert held is not None and held.status == LIVE and held.session_id == session
    run_out(stage, looks=2)
    assert stage.video.sessions[session]["state"] == "CLOSED"
    assert stage.walks.get(walk.id).session_id is None and len(stage.booked()) == 1


def test_a_scene_started_in_the_instant_it_was_being_let_go_is_ended_and_booked(
    stage: Finale,
) -> None:
    """A moment made for another decision is let go when the player asks again. A start
    that landed between the look and the letting go left it marked as gone and running."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    first = stage.walk(READY)
    page = stage.walks.open(stage.secret())["token"]
    with stage.svc.db.tx() as conn:  # as if what was put then had been another decision
        conn.execute("UPDATE walks SET put = ? WHERE id = ?", ('[["1", "another"]]', first.id))
    first = stage.walk(READY)
    stage.bench.say(ALICE, ALICE, ASKS)
    look = stage.walks._open_for
    landed: list[str] = []

    def stale_look(table_id: str, campaign_id: str) -> Any:
        held = look(table_id, campaign_id)
        if held is not None and held.id == first.id and not landed:
            landed.append(stage.walks._start(held, _hash(page))["session"])  # it lands now
        return held

    stage.walks._open_for = stale_look  # type: ignore[method-assign]
    try:
        assert stage.staged(jobs=False).startswith(STAGING)
    finally:
        stage.walks._open_for = look  # type: ignore[method-assign]
    started = stage.walks.get(first.id)
    assert started is not None and started.session_id == landed[0] and started.status != EXPIRED
    run_out(stage, looks=3)
    assert stage.video.sessions[landed[0]]["state"] == "CLOSED"
    over = stage.walks.get(first.id)
    assert over is not None and over.session_id is None and over.status == EXPIRED
    assert len(stage.booked()) == 1


def test_a_scene_is_booked_though_its_storys_table_cannot_be_read(stage: Finale) -> None:
    """What is said of a scene that is over is chosen by a look at its story. A look that
    failed came before the booking, and kept the scene off the books at every try."""
    stage.to_the_decision()
    page = stage.waiting()
    waiting = stage.walks._waiting

    def unreadable(walk: Any) -> Any:
        raise OSError("the table's file cannot be opened")

    stage.pass_time(40, page=page)
    stage.walks._waiting = unreadable  # type: ignore[method-assign]
    try:
        stage.pass_time(8, page=page)
        assert stage.walks.beat(page) == {"status": "over", "left": 0}
    finally:
        stage.walks._waiting = waiting  # type: ignore[method-assign]
    assert stage.walk(DONE).session_id is None and len(stage.booked()) == 1
    # With the look unmade, nothing was claimed either way: not that the moment is still
    # the player's, and not, to its page, that it was answered.
    assert not any("nothing was chosen" in text for text in stage.texts())


def test_a_scene_that_never_played_for_a_story_since_answered_holds_nothing(stage: Finale) -> None:
    """It was put back as "ready", for a moment nobody could step into any more."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    page = stage.walks.open(stage.secret())["token"]
    go = stage.walks.enter(page, CAN)
    stage.move()  # answered where the story is told, before the picture came
    said = stage.said()
    run_out(stage, looks=2)
    gone = stage.walk(EXPIRED)
    assert gone.session_id is None and stage.video.sessions[go["session"]]["state"] == "CLOSED"
    assert stage.said() == said and stage.left(ALICE, "walks") == 2
    assert stage.walks._open_of(stage.player()) == []


def test_a_last_try_that_ends_because_the_story_was_answered_says_nothing(stage: Finale) -> None:
    """It said the scene "would not start, three times over"."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    with stage.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET tries = ?", (stage.walks.studio.config.act.tries - 1,))
    page = stage.walks.open(stage.secret())["token"]
    stage.walks.enter(page, CAN)
    stage.move()
    said = stage.said()
    run_out(stage, looks=2)
    assert stage.walk(EXPIRED).tries == stage.walks.studio.config.act.tries
    assert stage.said() == said and "three times" not in " ".join(stage.texts())


def test_a_moment_being_staged_when_the_game_stopped_is_staged_once_it_is_back(
    stage: Finale,
) -> None:
    """Its row is written inside the turn that asks for it, and its job is left for when
    the turn is done. A game that stopped between the two told the turn again, found the
    row, and said the moment was on its way: with no job, for an hour, at every tap."""

    class Stopped(BaseException):
        """The process dies here."""

    stage.to_the_decision()
    engine = stage.bench.engine
    checkpoint = engine.checkpoint

    def die(step: str) -> None:
        if step == "played":
            raise Stopped(step)

    engine.checkpoint = die  # type: ignore[method-assign]
    scene = stage.bench.scenes(ALICE)[-1]
    data = next(b["callback_data"] for b in scene.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, scene.message_id, data)
    stage.bench.poller.poll_once(timeout=0)
    assert stage.svc.queues.join(timeout=20)
    assert stage.walk("building").seq is not None  # written down before it stopped
    assert not stage.svc.db.query("SELECT id FROM jobs WHERE kind = 'walk'")
    engine.checkpoint = checkpoint  # type: ignore[method-assign]
    engine.recover()
    stage.bench.pump()
    assert stage.walk(READY).tries == 0 and written(stage) == 1
    assert any(text.startswith(SET) for text in stage.texts())
    # Asked for twice while it is being staged, it is still staged once.
    (job,) = stage.svc.db.query("SELECT id FROM jobs WHERE kind = 'walk'")
    assert job["id"] == f"walk:{stage.walk().id}"


def test_a_tap_taken_as_its_scene_closed_is_still_played(stage: Finale) -> None:
    """A tap in a scene's last second can be written down in the instant before the scene
    is closed. It was then answered as "over": kept, never played, and never spoken of."""
    stage.to_the_decision()
    page = stage.waiting()
    told = len(stage.bench.scenes(ALICE))
    by_page = stage.walks._by_page
    calls = {"n": 0}

    def closing(token: str) -> Any:
        calls["n"] += 1
        found = by_page(token)
        if calls["n"] == 2 and found.deed is not None:
            # Between the writing down and the look that follows it, the scene is closed.
            with stage.svc.db.tx() as conn:
                conn.execute("UPDATE walks SET status = ? WHERE id = ?", (DONE, found.id))
            return by_page(token)
        return found

    stage.walks._by_page = closing  # type: ignore[method-assign]
    try:
        assert stage.walks.act(page, 0) == {"status": "live", "deed": 0, "left": 0}
    finally:
        stage.walks._by_page = by_page  # type: ignore[method-assign]
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told + 1  # the story got its answer


# -- a hero whose name holds an ordinary word ----------------------------------------------------


@pytest.mark.parametrize(
    ("name", "look"),
    [
        ("Brenna the Bold", "a broad young woman with a dented shield"),
        ("Jack of the North", "a lean man in a fur-collared coat"),
        ("The Wanderer", "a gaunt man in a travel-worn cloak"),
        ("Old Marta", "a wiry old woman in an oilskin cape with forearms like rope"),
    ],
)
def test_a_hero_whose_name_holds_an_ordinary_word_can_have_a_moment(
    stage: Finale, name: str, look: str
) -> None:
    """Every word of a name over two letters was taken for the name, wherever it stood and
    however it was written. A hero is always told as "the ...", so one with "the" in
    their name was refused every moment that could be written for them, and "Old Marta"
    whenever the writer said she was old: at two calls to the top writer a try."""
    stage.to_the_decision()
    state = stage.bench.state(ALICE)
    hero = next(seat for seat in state.seats if seat.name)
    hero.name, hero.look = name, look
    plain = {
        "Brenna the Bold": ("the bold woman with the shield", "a bold young woman with a shield"),
        "Jack of the North": ("the man from the north", "a lean man in a fur-collared coat"),
        "The Wanderer": ("the wanderer in the cloak", "a gaunt wanderer in a worn cloak"),
        "Old Marta": ("the old woman in the oilskin cape", "a wiry old woman in an oilskin cape"),
    }[name]
    subject, who = plain
    told = [
        {"does": f"{subject.capitalize()} strikes a match and lights the great lamp."},
        {"does": f"{subject.capitalize()} takes the sealed ledger from the tall woman."},
    ]
    moment = moment_from(answer(subject=subject, who=who, acts=told), state, CHOICES, LOOKS)
    assert moment.subject == subject and moment.who == who
    # Written as a name is, it is still a name, and still refused.
    called = name.split()[-1] if name != "The Wanderer" else "The Wanderer"
    with pytest.raises(SceneInvalid, match="told by name"):
        moment_from(answer(subject=subject, who=f"{who}, whom they call {called}", acts=told),
                    state, CHOICES, LOOKS)  # fmt: skip


def test_an_ordinary_word_in_a_name_is_not_taken_for_the_person_in_a_pictures_words() -> None:
    """The same fault, wider: this is what every picture and every clip is asked for by.
    For a hero called "Brenna the Bold", each "the" and each "bold" in a picture's
    sentence was replaced by how she looks."""
    look = "a wiry old woman in an oilskin cape"
    scene = "She crosses the old stone bridge to the bold red door, heading north for a while."
    for name in (
        "Brenna the Bold",
        "Old Marta",
        "The Wanderer",
        "Jack of the North",
        "Ann for Short",
    ):
        assert without_names(scene, {name: look}) == (scene, []), name
    # Each is still found by their name and by a part of it, written as a name is. The
    # small words in a name are written either way.
    said = "Brenna nods. The Bold one waits; Brenna The Bold is here, brenna the bold."
    assert set(names_said(said, {"Brenna the Bold": look})) == {"Brenna The Bold", "Brenna", "Bold"}
    wanderer = {"The Wanderer": look}
    told = "The wanderer waits. So does the Wanderer, the wanderer."
    assert set(names_said(told, wanderer)) == {"the Wanderer", "Wanderer"}
    assert names_said("The wanderer waits, the wanderer.", wanderer) == []
    told, used = without_names("Marta knocks, and Old Marta's lamp gutters.", {"Old Marta": look})
    assert told == f"the wiry old woman knocks, and {look}'s lamp gutters." and used == [look]
    # The small words in a name are written either way; one of them alone is nobody, and a
    # name that is nothing but a small word is a name only with its capital.
    assert names_said("Brenna the Bold is here.", {"Brenna the Bold": look})[0] == "Brenna the Bold"
    assert names_said("A van waits by the wall. Van steps out.", {"Van": look}) == ["Van"]
    # With its capital a word of a name is the name, and a sentence that opens on one is
    # read that way: what is given up, for a name being found wherever it is written.
    assert names_said("Old stones line the old road.", {"Old Marta": look}) == ["Old"]
    # Someone of one name is that name with its capital, and a word without it.
    ash = {"Ash": "a grey-eyed girl in a patched coat"}
    assert names_said("Ash kneels and sweeps the ash from the hearth.", ash) == ["Ash"]
    assert names_said("ash drifts past ASH and Ash's door", {"ash": ""}) == ["ASH", "Ash's"]


def test_a_name_is_found_as_the_story_itself_writes_it() -> None:
    """Read by capitals, a name with a small word of its own was not found as the story
    holds it: "al-Hakim" stayed in a picture's words and passed the scenes' own check,
    and "Maria della Torre" was described twice over (an independent reader's second
    pass, 25 December 2026). A name never reaches whoever draws the picture."""
    grave, tall = "a grave man in a white robe", "a tall woman in a red cloak"
    yusuf = {"Yusuf al-Hakim": grave}
    scene = "Yusuf al-Hakim lifts the lamp above the well."
    assert without_names(scene, yusuf) == (f"{grave} lifts the lamp above the well.", [grave])
    assert "Hakim" not in picture_prompt("ink and wash", scene, yusuf)
    assert "Hakim" not in clip_prompt(scene, yusuf, then="you follow al-Hakim down the stair")
    # By the part alone, as the name writes it and with its capital.
    assert names_said("Later al-Hakim leaves, and Al-Hakim's son.", yusuf) == [
        "al-Hakim", "Al-Hakim's",
    ]  # fmt: skip
    assert without_names("d'Aubrac draws.", {"d'Aubrac": "a lean man"})[0] == "a lean man draws."
    odile = {"Odile d'Aubrac": "a young woman in armour"}
    assert without_names("Odile d'Aubrac rides.", odile)[0] == "a young woman in armour rides."
    assert names_said("Then d'Aubrac turns.", odile) == ["d'Aubrac"]
    # A word the name itself writes small is written either way inside it, and is nobody
    # alone: she is described once.
    for name in ("Maria della Torre", "Gwen ap Rhys"):
        told = f"{name} lifts the lamp."
        assert without_names(told, {name: tall}) == (f"{tall} lifts the lamp.", [tall]), name
    torre = {"Maria della Torre": tall}
    assert set(names_said("Maria Della Torre, and Della alone.", torre)) == {
        "Maria Della Torre", "Maria", "Torre",
    }  # fmt: skip
    # A name written without a capital anywhere says nothing of which of its words are small.
    assert set(names_said("Brenna nods; the Bold one waits.", {"brenna the bold": tall})) == {
        "Brenna", "Bold",
    }  # fmt: skip
    # A small word of family names is somebody only where it opens a name, with its capital.
    late = "A van waits; Van is late. Del is later."
    assert names_said(late, {"Van Ostrand": tall, "Del Harlan": grave}) == ["Van", "Del"]
    assert names_said(late, {"Jan Van Dorn": tall, "Maria del Mar": grave}) == []
    assert names_said(late, {"van Ostrand": tall}) == []
    # A word in a script without capitals is not written small.
    assert names_said("철수야 waits.", {"Kim 철수야": tall}) == ["철수야"]
    # What their look says does not come into it. He is Red for his red hair, and Tom
    # Black wears a black coat: each was nobody by that name.
    red = {"Red": "a wiry man with red hair", "Tom Black": "a lean man in a black coat"}
    told, used = without_names("Red grins under a red sky, and Black nods.", red)
    assert told == f"{red['Red']} grins under a red sky, and {red['Tom Black']} nods."
    assert names_said("Rose smiles.", {"Rose Hale": "a girl with a rose tattoo"}) == ["Rose"]


def test_what_a_name_says_someone_is_stands_for_them_however_it_is_written() -> None:
    """Read by capitals alone, a name's rank went the way of its ordinary words. But a
    narrator writes "a broad-shouldered corporal" of Corporal Hask, and each such sentence
    was then a picture of some corporal or other: 26 of the 876 picture sentences of 38
    stories played on real models, measured the day the capitals came in."""
    look = "a broad woman in a mud-grey greatcoat"
    cast = {"Corporal Hask": look, "Old Marta": "a wiry old woman in an oilskin cape"}
    scene = "A broad-shouldered corporal blocks the old bridge road."
    assert without_names(scene, cast, ranks=True) == (
        f"A broad-shouldered {look} blocks the old bridge road.", [look],
    )  # fmt: skip
    assert spoken_of(scene, cast) == {"Corporal Hask"}
    hers = "The corporal's lantern gutters."
    assert without_names(hers, cast, ranks=True)[0] == f"The {look}'s lantern gutters."
    assert f"A broad-shouldered {look} blocks the old bridge road" in picture_prompt(
        "ink and wash", scene, cast
    )
    assert look in clip_prompt("Rain on the bridge road.", cast, then="The corporal turns away.")
    # In a writer's own words for a scene to step into, it is how someone is told there.
    assert without_names(scene, cast) == (scene, [])
    # It is not a name: a moment may say it of her, and so may a button.
    assert names_said(scene, cast) == []
    # Of two corporals it is neither, and more than one of them is not her.
    two = {**cast, "Corporal Venn": "a thin man with a scarred lip"}
    assert without_names(scene, two, ranks=True) == (scene, [])
    assert spoken_of(scene, two) == set()
    assert spoken_of("Two corporals wait at the gate.", cast) == set()
    pell = {"Deacon Pell": "a narrow man in a black cassock"}
    assert spoken_of("The archdeacon nods to the deacon.", pell) == {"Deacon Pell"}
    assert spoken_of("The archdeacon nods.", pell) == set()
    # It stands before the name proper, wherever, or after the name's "the".
    others = {
        "Tam the Ferryman": "a stooped man in oilskins",
        "Old Pilot Brandt": "a bearded man in a pea coat",
    }
    assert spoken_of("The ferryman poles on past a bearded old pilot.", others) == set(others)
    # A name's last word is the name itself: Anna Marshal is not a marshal. A name that
    # is nothing else is what its person is.
    assert spoken_of("The marshal rides in.", {"Anna Marshal": "a tall woman in grey"}) == set()
    assert spoken_of("The matron counts the beds.", {"Matron": "a stout woman in white"}) == {
        "Matron"
    }
    # A name that is also a word is not what anybody is.
    assert spoken_of("A rose lies on the sill.", {"Rose Hale": "a girl in a red coat"}) == set()
    # A word their own look says of them is not them by itself, here as anywhere: put in
    # its place, the look would be found again inside itself.
    rune = {"Captain Rune": "a weathered captain in a salt-stiff coat"}
    told = "The captain grips the rail."
    assert without_names(told, rune, ranks=True) == (told, []) and spoken_of(told, rune) == set()
    # And an ordinary word standing in the same place in a name is still nobody.
    assert spoken_of("An old soldier crosses the old bridge.", cast) == set()


# -- what is said, and what is offered ----------------------------------------------------------


def test_a_moment_that_would_not_start_is_not_said_to_have_passed(stage: Finale) -> None:
    """Its card said the story had gone on from it, with the story still waiting."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    card = stage.bench.last(ALICE)
    with stage.svc.db.tx() as conn:  # as when it would not start, three times over
        conn.execute("UPDATE walks SET status = 'failed'")
    data = next(b["callback_data"] for b in card.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, card.message_id, data)
    stage.bench.pump()
    assert stage.said() == (
        "The moment could not be set this time. Nothing was taken for it. The choices above "
        "are as they were: answer here."
    )
    assert decision(stage.bench.state(ALICE))


def test_what_is_sold_at_a_decision_is_the_moment_and_not_a_place_to_walk_in(
    svc: Services, tmp_path: Path
) -> None:
    """It was offered as "the last place of the story: about 60 seconds to walk around"."""
    table = Finale(svc, tmp_path)
    table.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    table.walks._on_sale = lambda *a, **k: True  # type: ignore[method-assign]
    scene = table.to_the_decision()
    assert any("inside" in label for label in table.labels(scene))  # nothing to spend: for sale
    offered = table.staged(jobs=False)
    assert offered.startswith(
        "Step into this moment and do it yourself: the act you tap there is your answer."
    )
    assert "Stars, once." in offered and "walk around" not in offered
    assert table.walks._where("1 = 1") == []  # nothing was staged


def test_the_button_is_shown_under_a_decision_only_while_it_leads_to_that_decisions_moment(
    svc: Services, tmp_path: Path
) -> None:
    table = Finale(svc, tmp_path)
    table.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    table.give_credit(ALICE)  # one scene to spend
    table.svc.switches.set("oneoffs_on_inspired", True)
    table.to_the_decision()
    assert table.staged().startswith(SET)
    first = table.walk(READY)
    player, seat = table.player(), table.svc.identities.get_table(table.table_id())

    def shown(state: Any) -> bool:
        return table.walks.at_hand(player, "telegram", state, seat, first.campaign_id)

    state = table.bench.state(ALICE)
    assert shown(state)  # it leads to the moment that is waiting
    # The story puts another decision. The moment made for the first holds the player's
    # one scene until it is let go, which it is when the button is tapped: so the button
    # is shown, though by the books there is nothing left to spend.
    other = table.bench.state(ALICE)
    other.pending_seq += 1
    other.pending[-1].sets_flag = "another_choice"
    assert not matches(first, other) and table.walks._means(player, other) == ""
    assert shown(other)
    # With the scene open, the one scene has been spent on it: the button under its own
    # decision still leads to it, and under another decision there is nothing to lead to.
    page = table.walks.open(table.secret())["token"]
    table.walks.enter(page, CAN)
    table.walks.beat(page, live=True, at="picture")
    assert table.walk(LIVE).deed is None and table.svc.allowances.unused(player, CREDIT) == 0
    assert shown(state) and not shown(other)
    # Once an act has been tapped the story has had its scene, playing or played.
    with table.svc.db.tx() as conn:
        conn.execute("UPDATE walks SET deed = 0 WHERE id = ?", (first.id,))
    assert not shown(state) and not shown(other)


def test_a_story_that_has_had_its_scene_is_not_staged_a_second_one(stage: Finale) -> None:
    scene = stage.to_the_decision()
    page = stage.waiting()
    stage.pass_time(47, page=page)
    assert stage.walk(DONE).deed is None and decision(stage.bench.state(ALICE))
    # The button under the decision is from before: tapped now, it stages nothing.
    data = next(b["callback_data"] for b in scene.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, scene.message_id, data)
    stage.bench.pump()
    assert stage.said() == "You have stepped inside The Drowned Light. The story is as you left it."
    assert len(stage.walks._where("1 = 1")) == 1 and written(stage) == 1


def test_a_moment_being_staged_for_another_decision_is_let_go_and_staged_as_it_stands(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged(jobs=False).startswith(STAGING)
    first = stage.walk("building")
    with stage.svc.db.tx() as conn:  # as if what was put then had been another decision
        conn.execute("UPDATE walks SET put = ? WHERE id = ?", ('[["1", "another"]]', first.id))
    stage.bench.tg.user_says(ALICE, ALICE, ASKS)
    stage.bench.pump(jobs=False)
    assert stage.staged(jobs=False).startswith(STAGING)  # staged afresh, and not "on its way"
    second = stage.walk("building")
    assert second.id != first.id and stage.walks.get(first.id).status == EXPIRED
    stage.bench.pump()
    assert stage.walk(READY).id == second.id and written(stage) == 1


def test_asked_for_while_a_scene_of_the_story_is_open_nothing_more_is_staged(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    with stage.svc.db.tx() as conn:  # the scene that is open was made for another decision
        conn.execute("UPDATE walks SET put = ?", ('[["1", "another"]]',))
    stage.bench.tg.user_says(ALICE, ALICE, ASKS)
    stage.bench.pump(jobs=False)
    again = stage.bench.scenes(ALICE)[-1]
    data = next(b["callback_data"] for b in again.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, again.message_id, data)
    stage.bench.pump(jobs=False)
    assert stage.said() == "Your scene from The Drowned Light is open now, in your browser."
    assert len(stage.walks._where("1 = 1")) == 1
    assert stage.walks.beat(page)["status"] == "live"


def test_a_tap_held_from_before_a_stop_goes_to_the_decision_as_it_was_put_again(
    stage: Finale,
) -> None:
    """The tap was written down, the game stopped, and before it was back the player had
    asked something in the chat: the decision is the same one, on a later turn."""
    stage.to_the_decision()
    page = stage.waiting()
    engine = stage.walks.e
    hand_over = engine.submit
    engine.submit = lambda *a, **k: None  # type: ignore[method-assign, assignment]
    try:  # the game stops with the tap written down and not yet handed over
        assert stage.walks.act(page, 0)["deed"] == 0
    finally:
        engine.submit = hand_over  # type: ignore[method-assign]
    was = stage.walk(LIVE).seq
    stage.bench.say(ALICE, ALICE, ASKS)
    state = stage.bench.state(ALICE)
    assert decision(state) and state.pending_seq != was
    told = len(stage.bench.scenes(ALICE))
    Walks(stage.studio, stage.reactor, site=SITE).tick()
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told + 1  # played, and not refused as an old button
    answered = stage.bench.state_or_none(ALICE)
    assert answered is None or answered.pending_seq != state.pending_seq


def test_a_scene_that_never_began_is_kept_when_its_story_cannot_be_looked_at(
    stage: Finale,
) -> None:
    """With the look unmade, nothing is known of the story: nothing is said either way,
    and the moment is not let go."""
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    page = stage.walks.open(stage.secret())["token"]
    go = stage.walks.enter(page, CAN)
    said = stage.said()
    waiting = stage.walks._waiting

    def unreadable(walk: Any) -> Any:
        raise OSError("the table's file cannot be opened")

    stage.walks._waiting = unreadable  # type: ignore[method-assign]
    try:
        stage.video.close(go["session"], "ERROR", "the machine went away")
        stage.walks.tick()
        stage.bench.pump()
    finally:
        stage.walks._waiting = waiting  # type: ignore[method-assign]
    assert stage.walk(READY).session_id is None and len(stage.booked()) == 1
    assert stage.said() == said


def test_a_scene_that_is_over_takes_no_tap_whatever_has_become_of_its_story(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    stage.pass_time(47, page=page)
    walk = stage.walk(DONE)

    def delete() -> None:
        with TableStore(stage.svc.config.home, walk.table_id, stage.svc.clock) as store:
            store.delete_campaign(walk.campaign_id)

    stage.svc.queues.submit(walk.table_id, delete).result(timeout=10)
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("over", 410)


def test_a_page_is_told_nothing_more_of_a_scene_in_which_an_act_was_tapped(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    assert stage.walks.act(page, 0)["deed"] == 0
    stage.bench.pump()
    stage.pass_time(22, page=page)
    assert stage.walk(DONE).deed == 0
    # Its story has gone on, by that tap: the page has said what was chosen, and is not
    # told that the moment was answered somewhere else.
    assert stage.walks.beat(page) == {"status": "over", "left": 0}
