"""A scene at a story's last decision: the moment is staged from what the player read and
the choices that were put, and the act tapped in it is the player's answer.

A directed scene's own workings are in test_walk_act.py. Nothing here reaches the vendor or
a real writer: none of this has been seen to play."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import ConfigError, load_config
from paracosm.media.config import ACT_MODEL, DIRECTED, KEYS, WORLD
from paracosm.media.walk import DONE, EXPIRED, LIVE, READY, WalkRefused, Walks, decision
from paracosm.media.walk_scene import Moment, SceneInvalid, moment_from, place_from_json
from paracosm.store.tables import TableStore
from test_media import ALICE, BOB
from test_walk import SECRET_IN_THE_PLAN, SITE
from test_walk_world import LANE, Travels

CAN = ["world", "directed"]
STAGING = "The moment is being set for you to step into"
SET = "🌄 The moment is set."


class Finale(Travels):
    """A table whose stories offer their scene at the last decision."""

    def to_the_decision(self, user: int = ALICE) -> Any:
        """Play a story to its last decision. Returns the scene that puts it."""
        self.begin(user)
        self.bench.say(user, user, "ooc: pictures off")
        for _ in range(60):
            state = self.bench.state_or_none(user)
            assert state is not None, "the story ended before its last decision was put"
            if state.notes.get("finale"):
                return self.bench.scenes(user)[-1]
            self.move(user)
        raise AssertionError("no last decision was put")

    def labels(self, message: Any) -> list[str]:
        return [button["text"] for button in message.buttons()]

    def choices(self, user: int = ALICE) -> list[str]:
        """The words of the choices the story is waiting on, in order."""
        return [choice.label for choice in self.bench.state(user).pending]

    def staged(self, user: int = ALICE, *, jobs: bool = True) -> str:
        """Tap "Step inside" under the last decision. Returns what was said."""
        scene = self.bench.scenes(user)[-1]
        data = next(b["callback_data"] for b in scene.buttons() if b["text"].endswith("inside"))
        self.bench.tg.user_taps(user, user, scene.message_id, data)
        self.bench.pump(jobs=jobs)
        return self.said(user)

    def waiting(self, user: int = ALICE) -> str:
        """A staged moment, opened, with its picture on the page. Returns its page's token."""
        assert self.staged(user).startswith(SET)
        page = self.walks.open(self.secret(user))["token"]
        self.walks.enter(page, CAN)
        self.walks.beat(page, live=True, at="picture")
        self.walk(LIVE)
        return page

    def texts(self, user: int = ALICE) -> list[str]:
        """Everything said in the player's chat, in order."""
        return [message.text for message in self.bench.tg.bot_messages(user)]

    def kept(self, user: int = ALICE) -> dict[str, Any]:
        walk = self.walk()
        with TableStore(self.svc.config.home, walk.table_id, self.svc.clock) as store:
            found: dict[str, Any] = json.loads(store.meta_get(f"act:{walk.campaign_id}") or "{}")
        return found


def services(tmp_path: Path, home: Path, clock: FakeClock, at: str = "decision") -> Services:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = 999\n[scenes]\nat = "{at}"\n')
    return build_services(load_config(path, home=home), clock)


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


# -- the setting -----------------------------------------------------------------------------------


def test_the_maker_says_where_a_story_offers_its_scene(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    from paracosm.admin import settings

    assert "scenes.at" in settings.known()
    path = tmp_path / "plain.toml"
    path.write_text('[access]\nmode = "open"\n')
    assert load_config(path, home=home).scenes_at == "ending"
    path.write_text('[access]\nmode = "open"\n[scenes]\nat = "decision"\n')
    assert load_config(path, home=home).scenes_at == "decision"
    path.write_text('[access]\nmode = "open"\n[scenes]\nat = "the middle"\n')
    with pytest.raises(ConfigError, match='scenes.at must be "ending"'):
        load_config(path, home=home)


# -- the offer -------------------------------------------------------------------------------------


def test_a_storys_last_decision_offers_the_scene_under_its_own_choices(stage: Finale) -> None:
    stage.begin(ALICE)
    assert not any("inside" in label for label in stage.labels(stage.bench.scenes(ALICE)[-1]))
    opening = stage.bench.state(ALICE)
    assert decision(opening) == []  # no last decision has been put yet
    seat = stage.svc.identities.get_table(stage.table_id())
    assert not stage.walks.at_hand(stage.player(), "telegram", opening, seat, "any")
    scene = stage.to_the_decision()
    labels = stage.labels(scene)
    put = stage.choices()
    assert 2 <= len(put) <= 4
    # Its own choices first, as they were, and the scene after them.
    assert all(want in label for want, label in zip(put, labels, strict=False))
    assert labels[len(put)] == "🌄 Step inside"
    state = stage.bench.state(ALICE)
    assert decision(state) == [(choice.key, choice.label) for choice in state.pending]
    # A decision of one choice is no decision, and one of five has more than a scene has
    # buttons for: neither is staged.
    whole = list(state.pending)
    state.pending = whole[:1]
    assert decision(state) == []
    state.pending = [*whole, *whole][:5]
    assert decision(state) == []


def test_the_scene_is_offered_only_where_it_leads_somewhere(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    def offered(change: Any, at: str = "decision", plan: str = "architect") -> bool:
        made = services(tmp_path, home / change.__name__, clock, at)
        table = Finale(made, tmp_path / change.__name__)
        table.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
        if plan:
            table.plan(ALICE, plan)
        change(table)
        shown = any("inside" in label for label in table.labels(table.to_the_decision()))
        made.close()
        return shown

    def as_it_is(table: Finale) -> None:
        pass

    def old_pages(table: Finale) -> None:
        table.walks.shows = frozenset((KEYS, WORLD))

    def closed(table: Finale) -> None:
        table.svc.switches.set("walks", False)

    def paused(table: Finale) -> None:
        table.svc.switches.set("media_paused", True)

    def at_the_ending(table: Finale) -> None:
        pass

    def nothing_to_pay_with(table: Finale) -> None:
        pass

    assert offered(as_it_is)
    assert not offered(old_pages)  # its pages could not show the scene
    assert not offered(closed) and not offered(paused)
    assert not offered(at_the_ending, at="ending")  # stories offer their last place instead
    assert not offered(nothing_to_pay_with, plan="")  # no plan with scenes, and none on sale


def test_a_story_that_has_ended_offers_no_place_to_walk_in_when_scenes_are_at_the_decision(
    stage: Finale,
) -> None:
    stage.finish(ALICE)
    assert stage.step_inside() == "no button"
    assert not stage.walks.can_make("telegram") and stage.walks.can_stage("telegram")


# -- staging ---------------------------------------------------------------------------------------


def test_stepping_inside_stages_the_moment_from_what_was_told_and_its_choices(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    put = stage.choices()
    seq = stage.bench.state(ALICE).pending_seq
    stage.asked.clear()
    assert stage.staged(jobs=False).startswith(STAGING)
    walk = stage.walk("building")
    assert (walk.model, walk.seq, walk.cap_seconds, walk.means) == (ACT_MODEL, seq, 65, "plan")
    # The story goes on waiting for its answer: its choices are as they were.
    assert stage.bench.state(ALICE).pending_seq == seq and stage.choices() == put
    stage.bench.pump()
    assert stage.said().startswith(SET)
    asked = next(request for request in stage.asked if request.schema_name == "walk_moment")
    told = asked.user
    # The writer is handed the moment as it was told and the choices that were put, in order.
    assert "The moment, as it was told:" in told
    assert stage.bench.state(ALICE).scene.last_narration in told
    listed = told.split("The choices put to the hero, in order:")[1].strip().splitlines()
    assert listed == [f"{at}. {label}" for at, label in enumerate(put, 1)]
    # It is told how those the story has met look, so that it tells each by their look.
    met = [name for name in stage.bench.state(ALICE).people if f"- {name}: " in told]
    assert met and "How those the hero has met look:" in told
    # And nothing of the plan behind the story, at the writer or at the painter.
    assert SECRET_IN_THE_PLAN not in told and SECRET_IN_THE_PLAN not in asked.system[0].text
    assert SECRET_IN_THE_PLAN not in json.dumps(stage.vendor.sent, default=str)
    kept = stage.kept()
    moment = place_from_json(kept["scene"])
    assert isinstance(moment, Moment) and kept["seq"] == seq and kept["still"]
    assert [deed.label for deed in moment.deeds] == put
    assert [deed.key for deed in moment.deeds] == [
        choice.key for choice in stage.bench.state(ALICE).pending
    ]
    assert stage.walk(READY).tries == 0


def test_the_page_is_handed_the_storys_own_choices_as_its_acts(stage: Finale) -> None:
    stage.to_the_decision()
    put = stage.choices()
    assert stage.staged().startswith(SET)
    opened = stage.walks.open(stage.secret())
    assert opened["kind"] == "directed" and opened["model"] == ACT_MODEL
    assert opened["title"] == stage.bench.state(ALICE).title
    tap = opened["tap"]
    assert tap["story"] is True and tap["asks"].endswith("?")
    assert [deed["label"] for deed in tap["deeds"]] == put
    assert all(sorted(deed) == ["does", "label"] for deed in tap["deeds"])
    # Every act says who acts, by the words the opening shot gave them.
    assert all("the lone traveller" in deed["does"].lower() for deed in tap["deeds"])
    go = stage.walks.enter(opened["token"], CAN)
    data = stage.started()["commands"][0]["data"]
    assert (
        go["kind"] == "directed" and "From 0 to 180 seconds, the lone traveller" in data["prompt"]
    )
    assert stage.video.files[data["first_frame_image"]["upload_id"]]["data"] == LANE


def test_the_moments_picture_is_drawn_from_the_storys_faces_where_the_plan_keeps_them(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    stage.vendor.sent.clear()
    assert stage.staged().startswith(SET)
    drawn = [s for s in stage.vendor.sent if s["method"] == "POST" and "klein/edit" in s["url"]]
    # (The hero's portrait may be drawn first, where the story has not had one yet. The
    # moment itself is not drawn by the model that draws from words alone.)
    assert len(drawn) == 1
    assert not [s for s in stage.vendor.sent if s["url"].endswith("flux-3/text-to-image")]
    body = drawn[0]["body"]
    # The hero's face first: they are always in it. At the shape a scene opens on.
    assert body["image_size"] == {"width": 1360, "height": 768} and body["image_urls"]
    assert "every figure is seen full length, head to feet" in body["prompt"]


def test_without_faces_the_moments_picture_is_drawn_from_its_words(
    svc: Services, tmp_path: Path
) -> None:
    table = Finale(svc, tmp_path)
    table.walks.shows = frozenset((KEYS, WORLD, DIRECTED))
    table.give_credit(ALICE)  # a scene bought on its own, on a plan that keeps no faces
    table.svc.switches.set("oneoffs_on_inspired", True)
    table.to_the_decision()
    table.vendor.sent.clear()
    assert table.staged().startswith(SET)
    drawn = [s for s in table.vendor.sent if s["method"] == "POST" and "/flux-3/" in s["url"]]
    assert [s["url"].rsplit("/", 1)[-1] for s in drawn] == ["text-to-image"]
    assert drawn[0]["body"]["aspect_ratio"] == "16:9" and "image_urls" not in drawn[0]["body"]


def test_a_picture_the_scene_cannot_open_on_fails_the_staging_and_takes_nothing(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    stage.studio.fetch = lambda url, **kwargs: (b"\xff\xd8\xff\xe0 not a picture", "image/jpeg")
    said = stage.staged()
    assert said.startswith("The moment could not be set this time. Nothing was taken for it.")
    assert stage.walk("failed").tries == 0 and not stage.video.sessions
    assert stage.left(ALICE, "walks") == 2


# -- the tap is the answer -------------------------------------------------------------------------


def test_an_act_tapped_in_the_scene_is_the_answer_and_the_story_goes_on_where_it_is_told(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    put = stage.choices()
    before = stage.bench.state(ALICE)
    told_before = len(stage.bench.scenes(ALICE))
    page = stage.waiting()
    assert stage.left(ALICE, "walks") == 1  # it is paid for when its picture arrives
    at = len(put) - 1  # the last choice put: the one that settles the matter
    assert stage.walks.act(page, at) == {"status": "live", "deed": at, "left": 20}
    stage.bench.pump()
    # The story has been answered: by that choice, once, where it is told.
    after = stage.bench.state_or_none(ALICE)
    assert after is None or after.turn == before.turn + 1
    assert len(stage.bench.scenes(ALICE)) == told_before + 1
    table = stage.table_id()
    with TableStore(stage.svc.config.home, table, stage.svc.clock) as store:
        journal = store.journal_tail(stage.walk().campaign_id, limit=5)
    assert put[at].lower() in str(journal[-1]["intent"]).lower()
    # Told a second time, nothing more is played.
    assert stage.walks.act(page, 0)["deed"] == at
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told_before + 1
    # The scene is left to show the act, though its story has gone on: it is not ended
    # as one whose story was answered somewhere else.
    said = stage.said()
    stage.pass_time(10, page=page)
    assert stage.walk(LIVE).deed == at
    # When the act has played the scene ends, and nothing is said of it: the story has
    # said what came of the choice.
    stage.pass_time(12, page=page)
    assert stage.walk(DONE).deed == at
    assert stage.said() == said and "You are back" not in said
    assert stage.left(ALICE, "walks") == 1


def test_answered_where_the_story_is_told_the_scene_has_nothing_left_to_answer(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    secret = stage.secret()
    opened = stage.walks.open(secret)
    stage.move()  # the player answers in the chat instead
    with pytest.raises(WalkRefused) as refused:
        stage.walks.enter(opened["token"], CAN)
    assert (refused.value.code, refused.value.status) == ("answered", 410)
    assert "has been answered in the game" in refused.value.words
    assert stage.walk(EXPIRED).tries == 0 and not stage.video.sessions
    assert stage.left(ALICE, "walks") == 2


def test_a_tap_that_comes_after_the_story_was_answered_plays_nothing(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    stage.move()  # answered where the story is told, with the scene open
    told = len(stage.bench.scenes(ALICE))
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("answered", 409)
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told and stage.walk().deed is None


def test_a_tap_in_a_scene_whose_decision_was_put_again_since_plays_nothing(stage: Finale) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    # With the scene open, the player asks something where the story is told: it is
    # answered there and the decision is put again, as a new turn with the same choices.
    stage.bench.say(ALICE, ALICE, "What does the harbourman want from me?")
    state = stage.bench.state(ALICE)
    assert decision(state) and state.pending_seq != stage.walk().seq
    told = len(stage.bench.scenes(ALICE))
    with pytest.raises(WalkRefused) as refused:
        stage.walks.act(page, 0)
    assert (refused.value.code, refused.value.status) == ("answered", 409)
    stage.bench.pump()
    assert len(stage.bench.scenes(ALICE)) == told and stage.walk().deed is None


def test_a_tap_taken_as_the_game_stopped_still_answers_the_story(stage: Finale) -> None:
    """A tap is written down and then handed to the story's table, whose line is kept in
    memory. A game that stops between the two has shown the act and lost the answer."""
    stage.to_the_decision()
    page = stage.waiting()
    told = len(stage.bench.scenes(ALICE))
    engine = stage.walks.e
    handed: list[Any] = []
    hand_over = engine.submit
    engine.submit = handed.append  # type: ignore[method-assign, assignment]
    try:  # the game stops with the tap written down and not yet handed over
        assert stage.walks.act(page, 0)["deed"] == 0
    finally:
        engine.submit = hand_over  # type: ignore[method-assign]
    stage.bench.pump()
    assert len(handed) == 1 and len(stage.bench.scenes(ALICE)) == told
    assert stage.walk(LIVE).deed == 0  # the scene is showing the act

    def counting(action: Any, on_done: Any = None) -> Any:
        handed.append(action)
        return hand_over(action, on_done)

    def taps() -> list[Any]:
        """The taps handed to the story's table (it hands itself other things too)."""
        return [one for one in handed if one.kind == "tap"]

    # It starts again. At its first look it hands the story the tap it holds, and only
    # at its first: a story that is slow to take it is not handed it over and over.
    engine.submit = counting  # type: ignore[method-assign]
    try:
        again = Walks(stage.studio, stage.reactor, site=SITE)
        again.tick()
        again.tick()
        assert [one.id for one in taps()] == [handed[0].id] * 2
        stage.bench.pump()
        assert len(stage.bench.scenes(ALICE)) == told + 1
        answered = stage.bench.state_or_none(ALICE)
        assert answered is None or answered.pending_seq != stage.walk().seq
        # A start that finds the story has its answer hands nothing over.
        said = stage.said()
        Walks(stage.studio, stage.reactor, site=SITE).tick()
        stage.bench.pump()
        assert len(taps()) == 2 and stage.said() == said
    finally:
        engine.submit = hand_over  # type: ignore[method-assign]


def test_a_start_hands_a_story_nothing_for_a_scene_nobody_has_tapped_in(stage: Finale) -> None:
    stage.to_the_decision()
    stage.waiting()
    told = len(stage.bench.scenes(ALICE))
    handed: list[Any] = []
    engine = stage.walks.e
    hand_over = engine.submit
    engine.submit = handed.append  # type: ignore[method-assign, assignment]
    try:
        Walks(stage.studio, stage.reactor, site=SITE).tick()
    finally:
        engine.submit = hand_over  # type: ignore[method-assign]
    stage.bench.pump()
    assert handed == [] and len(stage.bench.scenes(ALICE)) == told
    assert stage.walk(LIVE).deed is None and decision(stage.bench.state(ALICE))


def test_a_scene_over_before_its_story_has_taken_the_tap_is_not_called_unanswered(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    told = len(stage.bench.scenes(ALICE))
    assert stage.walks.act(page, 0)["deed"] == 0
    # The story's table is busy with something else: the act plays and the scene closes
    # before the story has taken the tap. (Here the table's line is run when time has passed.)
    stage.pass_time(22, page=page)
    assert stage.walk(DONE).deed == 0
    # The tap is played when its turn comes, and the scene never says nothing was chosen.
    assert len(stage.bench.scenes(ALICE)) == told + 1
    assert not any("nothing was chosen" in text for text in stage.texts())


def test_a_scene_left_open_while_its_story_is_answered_is_ended_and_says_nothing(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    page = stage.waiting()
    session = stage.walk().session_id
    stage.pass_time(6, page=page)
    assert stage.walk().status == LIVE
    stage.move()  # answered where the story is told, with the scene still open
    said = stage.said()
    stage.pass_time(3, page=page)
    # It is ended at once, and not left to its wait: every second of it is billed.
    # (A moment waits 45 seconds for its answer: this one was let go well before.)
    done = stage.walk(DONE)
    assert done.deed is None and done.seconds < 30
    ended = stage.video.sessions[session]
    assert ended["state"] == "CLOSED" and ended["ended"]["message"] == "its story was answered"
    # And nothing is said of a moment still being the player's: the story has gone on.
    assert stage.said() == said and "nothing was chosen" not in said


def test_a_scene_that_never_began_for_a_story_since_answered_says_nothing(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    page = stage.walks.open(stage.secret())["token"]
    go = stage.walks.enter(page, CAN)
    stage.move()
    said = stage.said()
    stage.video.close(go["session"], "ERROR", "the machine went away")
    stage.walks.tick()
    stage.bench.pump()
    assert stage.said() == said and "did not start" not in said


def test_a_ready_moment_the_story_has_moved_on_from_is_said_to_have_passed(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    ready = stage.bench.last(ALICE)
    stage.move()
    data = next(b["callback_data"] for b in ready.buttons() if b["text"].endswith("inside"))
    stage.bench.tg.user_taps(ALICE, ALICE, ready.message_id, data)
    stage.bench.pump()
    assert stage.said() == "That moment has passed: the story has gone on from it."
    assert stage.walk(EXPIRED).tries == 0


def test_a_moment_nobody_taps_leaves_the_decision_waiting_where_it_is_told(stage: Finale) -> None:
    stage.to_the_decision()
    put = stage.choices()
    seq = stage.bench.state(ALICE).pending_seq
    page = stage.waiting()
    stage.pass_time(47, page=page)
    assert stage.walk(DONE).deed is None
    assert stage.said() == (
        "You are back, and nothing was chosen. The moment is still yours: answer above."
    )
    state = stage.bench.state(ALICE)
    assert state.pending_seq == seq and stage.choices() == put
    # A story has one such scene: it is not offered a second time.
    assert not stage.walks.at_hand(
        stage.player(),
        "telegram",
        state,
        stage.svc.identities.get_table(stage.table_id()),
        stage.walk().campaign_id,
    )
    stage.move()
    assert stage.bench.state_or_none(ALICE) is None or stage.bench.state(ALICE).pending_seq != seq


def test_a_scene_that_never_began_says_where_else_to_answer(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    page = stage.walks.open(stage.secret())["token"]
    go = stage.walks.enter(page, CAN)
    stage.video.close(go["session"], "ERROR", "the machine went away")
    stage.walks.tick()
    stage.bench.pump()
    assert stage.said() == (
        "The scene did not start. Nothing was taken for it: open it again from here, or "
        "answer above."
    )
    assert stage.walk(READY).tries == 1 and stage.left(ALICE, "walks") == 2


def test_a_moment_staged_before_the_story_moved_is_staged_again_as_it_stands(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged().startswith(SET)
    first = stage.walk(READY)
    # The player asks something at the decision: it is answered, and the decision put again.
    stage.bench.say(ALICE, ALICE, "What does the harbourman want from me?")
    state = stage.bench.state(ALICE)
    assert state.pending_seq != first.seq and decision(state)
    again = stage.bench.scenes(ALICE)[-1]
    assert any("inside" in label for label in stage.labels(again))
    assert stage.staged().startswith(SET)
    second = stage.walk(READY)
    assert second.id != first.id and second.seq == state.pending_seq
    assert stage.walks.get(first.id).status == EXPIRED
    assert stage.kept()["seq"] == state.pending_seq
    # Its words are written again for the decision as it now stands, and not kept over.
    assert len([r for r in stage.asked if r.schema_name == "walk_moment"]) == 2


def test_asked_for_twice_it_is_staged_once(stage: Finale) -> None:
    stage.to_the_decision()
    assert stage.staged(jobs=False).startswith(STAGING)
    assert stage.staged(jobs=False).startswith("The scene from")  # it is on its way
    stage.bench.pump()
    assert stage.staged().startswith(SET)
    assert len(stage.walks._where("seq IS NOT NULL")) == 1


def test_a_story_answered_while_its_moment_was_being_staged_is_told_nothing_of_it(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    assert stage.staged(jobs=False).startswith(STAGING)
    stage.move()  # answered before the writer and the painter had begun
    said = stage.said()
    stage.bench.pump()
    assert stage.walk(EXPIRED).ended_reason == "its moment passed"
    assert stage.said() == said
    assert not [request for request in stage.asked if request.schema_name == "walk_moment"]


def test_nobody_steps_into_a_decision_at_a_table_of_several(stage: Finale) -> None:
    state = stage.to_the_decision() and stage.bench.state(ALICE)
    table = stage.svc.identities.get_table(stage.table_id())
    campaign = stage.bench.state(ALICE).world_id
    assert stage.walks.at_hand(stage.player(), "telegram", state, table, campaign)
    assert not stage.walks.at_hand(stage.player(), "telegram", state, None, campaign)
    assert not stage.walks.at_hand(stage.player(BOB), "telegram", state, table, campaign)


# -- the writer's answer, checked ------------------------------------------------------------------


def answer(**changed: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "subject": "the keeper in the oilskin",
        "who": "a broad lighthouse keeper with cropped grey hair in a tarred oilskin and sea boots",
        "stands": "stands in the lamp room with one hand on the brass lamp housing",
        "around": (
            "The great lamp stands dark at the centre of the room, and a tall woman in a "
            "pilot's coat waits by the gallery door with a sealed ledger in her hands."
        ),
        "waits": "Rain runs down the lamp room's glass and the storm lantern on its hook sways.",
        "light": "Storm dusk, grey sea light through wet glass, brass and oilskin black.",
        "asks": "The lamp is dark and the ledger is waiting. Do you light it, or take the book?",
        "acts": [
            {"does": "The keeper in the oilskin strikes a match and lights the great lamp: "
                     "its beam swings out through the wet glass."},
            {"does": "The keeper in the oilskin crosses to the gallery door and takes the "
                     "sealed ledger from the woman in the pilot's coat."},
        ],
    }  # fmt: skip
    base.update(changed)
    return base


CHOICES = [("1", "Light the lamp"), ("2", "Take the ledger from Tamsin Carrow")]
LOOKS = {"Tamsin Carrow": "a tall woman with a silver braid in a pilot's coat"}


def test_a_writers_answer_becomes_a_moment_with_the_storys_own_words_on_its_buttons(
    stage: Finale,
) -> None:
    stage.to_the_decision()
    state = stage.bench.state(ALICE)
    state.people["Tamsin Carrow"] = "the harbour pilot"
    moment = moment_from(answer(), state, CHOICES, LOOKS)
    assert moment.subject == "the keeper in the oilskin" and moment.who.startswith("a broad")
    assert [(deed.label, deed.key) for deed in moment.deeds] == [
        ("Light the lamp", "1"), ("Take the ledger from Tamsin Carrow", "2"),
    ]  # fmt: skip
    assert moment.asks.endswith("take the book?") and moment.style.endswith(".")
    assert "From 0 to 180 seconds, the keeper in the oilskin stays in place" in moment.prompt()
    # A name the writer left in is given that person's look, where the scene will read it.
    named = moment_from(
        answer(around="The great lamp stands dark, and Tamsin Carrow waits by the gallery door."),
        state, CHOICES, LOOKS,
    )  # fmt: skip
    assert "Tamsin" not in named.around and "a tall woman with a silver braid" in named.around
    # A button reads the story's own words, cut to what a button holds.
    long = [("1", "Light the lamp"), ("2", "Take " + "the long way round " * 6)]
    assert len(moment_from(answer(), state, long, LOOKS).deeds[1].label) <= 60


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({"subject": "the old sailor"}, "does not say who acts"),
        ({"subject": "Keeper Brine"}, "not spoken of as 'the ...'"),
        ({"subject": "a keeper in an oilskin"}, "not spoken of as 'the ...'"),
        ({"who": "the keeper of the light, grey and broad, in a tarred oilskin and boots"},
         "not told as 'a ...'"),
        ({"acts": []}, "not an act for each choice"),
        ({"acts": [{"does": "The keeper in the oilskin lights the great lamp at once."}]},
         "not an act for each choice"),
        ({"acts": "light it"}, "not an act for each choice"),
        ({"stands": ""}, "is missing"),
        ({"asks": ""}, "is missing"),
        ({"waits": "The camera pans slowly across the lamp room as the rain falls."},
         "speaks of the machinery"),
    ],
)  # fmt: skip
def test_a_writers_answer_that_would_not_play_is_turned_away(
    stage: Finale, changed: dict[str, Any], why: str
) -> None:
    stage.to_the_decision()
    state = stage.bench.state(ALICE)
    with pytest.raises(SceneInvalid, match=why):
        moment_from(answer(**changed), state, CHOICES, LOOKS)


def test_a_moment_is_staged_only_of_a_decision_with_two_to_four_choices(stage: Finale) -> None:
    stage.to_the_decision()
    state = stage.bench.state(ALICE)
    five = [(str(n), f"Choice {n}") for n in range(1, 6)]
    for wrong in (CHOICES[:1], five, []):
        with pytest.raises(SceneInvalid, match="not a decision that can be staged"):
            moment_from(answer(), state, wrong, LOOKS)
    with pytest.raises(SceneInvalid, match="not an answer"):
        moment_from("a moment", state, CHOICES, LOOKS)
    hero = next(seat.name for seat in state.seats if seat.name)
    with pytest.raises(SceneInvalid, match="told by name"):
        moment_from(answer(who=f"a keeper called {hero} in an oilskin and boots"), state,
                    CHOICES, LOOKS)  # fmt: skip
    first = hero.split()[0].lower()
    with pytest.raises(SceneInvalid, match="spoken of by name"):
        moment_from(answer(subject=f"the keeper {first}"), state, CHOICES, LOOKS)
