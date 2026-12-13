"""The illustrated chronicle: asked for once, made carefully, and paid for only when it arrives."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.game.chronicle import RetellingInvalid, chapters_from
from paracosm.llm.base import FakeLLM, LLMError, LLMRequest
from paracosm.llm.fakes import (
    fake_narrator,
    fake_opening,
    fake_plan,
    fake_planner,
    fake_referee,
    fake_retelling,
)
from paracosm.media.fal import MediaUnavailable
from paracosm.media.keepsake import CREDIT, Illustrator
from test_media import ALICE, Table

IDEA = "a lighthouse keeper who hears the sea talking"


class Desk(Table):
    """A table with a studio and the chronicler on it."""

    def __init__(self, svc: Services, tmp_path: Path, **kw: Any) -> None:
        super().__init__(svc, tmp_path, **kw)
        Illustrator(self.studio).install()

    def move(self, user: int = ALICE) -> None:
        told = self.bench.scenes(user)[-1]
        data = next(b["callback_data"] for b in told.buttons() if b["text"][:1].isdigit())
        self.bench.tg.user_taps(user, user, told.message_id, data)
        self.bench.pump(jobs=False)

    def finish(self, user: int = ALICE) -> None:
        self.begin(user)
        self.bench.say(user, user, "ooc: pictures off")  # so that only the chronicle draws
        for _ in range(60):
            if self.bench.state_or_none(user) is None:
                break
            self.move(user)
        assert self.bench.state_or_none(user) is None
        self.bench.run_jobs()

    def ask(self, user: int = ALICE, *, jobs: bool = True) -> str:
        """Ask for the chronicle of the newest finished story. Returns what was said."""
        self.bench.say(user, user, "/saves")
        self.bench.tap_label(user, user, "1. ")
        card = self.bench.last(user)
        if not any("illustrated" in b["text"] for b in card.buttons()):
            return "no button"
        data = next(b["callback_data"] for b in card.buttons() if "illustrated" in b["text"])
        self.bench.tg.user_taps(user, user, card.message_id, data)
        self.bench.pump(jobs=jobs)
        return next(m.text for m in reversed(self.bench.tg.bot_messages(user)) if not m.media)

    def ending_card(self, user: int = ALICE) -> Any:
        """The message a story ended on, with its buttons."""
        return next(
            m
            for m in reversed(self.bench.tg.bot_messages(user))
            if any(b["text"].endswith("Tell another story") for b in m.buttons())
        )

    def chapters(self, user: int = ALICE) -> list[Any]:
        return [m for m in self.bench.tg.bot_messages(user) if (m.media or "").startswith("photo")
                and " of 3 · " in m.text]  # fmt: skip

    def credit(self, user: int = ALICE) -> None:
        player = self.svc.identities.player_for("telegram", user)
        held = len(self.svc.allowances.credits(player.id, CREDIT))
        assert self.svc.allowances.add_credit(f"charge-{user}-{held}", player.id, CREDIT)

    def credits_left(self, user: int = ALICE) -> int:
        player = self.svc.identities.player_for("telegram", user)
        return self.svc.allowances.unused(player.id, CREDIT)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def desk(svc: Services, tmp_path: Path) -> Desk:
    return Desk(svc, tmp_path)


# -- the retelling -------------------------------------------------------------------------------


def test_a_retelling_is_three_chapters_trimmed_to_fit_under_a_picture() -> None:
    long = " ".join(["The keeper climbed the stair and lit the lamp again."] * 40)
    raw = {"chapters": [{"title": f"Part {n}", "text": long, "picture": "A lamp at dusk."}
                        for n in range(1, 5)]}  # fmt: skip
    chapters = chapters_from(raw)
    assert len(chapters) == 3 and all(len(c.text.split()) <= 110 for c in chapters)
    assert chapters[0].text.endswith(".")  # cut at the end of a sentence
    for bad in (
        {"chapters": raw["chapters"][:2]},
        {"chapters": [{"title": "", "text": long, "picture": "x"}] * 3},
        {"chapters": [{"title": "T", "text": "Too short.", "picture": "x"}] * 3},
        {"chapters": [{"title": "T", "text": long, "picture": ""}] * 3},
        {"chapters": "nothing"},
        None,
    ):
        with pytest.raises(RetellingInvalid):
            chapters_from(bad)


# -- with a plan ---------------------------------------------------------------------------------


def test_a_plan_makes_the_chronicle_of_a_finished_story_in_three_pictured_chapters(
    desk: Desk,
) -> None:
    desk.plan(ALICE, "worldbuilder")
    desk.finish()
    before, spent = desk.left(ALICE, "chronicles"), desk.spent("image")
    said = desk.ask()
    assert said.startswith("The chronicler is at work on The Drowned Light")
    chapters = desk.chapters()
    assert [c.text.split("\n\n")[0] for c in chapters[1:]] == [
        "2 of 3 · How It Turned", "3 of 3 · How It Ended",
    ]  # fmt: skip
    assert chapters[0].text.startswith("THE DROWNED LIGHT\n\n1 of 3 · How It Began\n\nMira Voss")
    assert "THE END: " in chapters[2].text and " turns." in chapters[2].text
    assert all(len(c.text) <= 1024 for c in chapters)  # a caption's limit
    # Each chapter is drawn by the best picture model, with no name in what it is told.
    drawn = desk.vendor.asked_for()[-3:]
    assert all(endpoint.endswith("flux-3/text-to-image") for endpoint in drawn)
    assert all("Mira" not in prompt for prompt in desk.vendor.prompts()[-3:])
    assert desk.spent("image") == round(spent + 3 * 0.048, 4)
    assert desk.left(ALICE, "chronicles") == before - 1
    # The writer was the top one, asked once.
    model = desk.bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    asked = [c for c in model.calls if c.meta["context"].get("kind") == "chronicle"]
    assert len(asked) == 1 and "<<<RECORD" in asked[0].user and "RECORD>>>" in asked[0].user
    # Asking again makes nothing more.
    assert desk.ask().startswith("The illustrated chronicle of The Drowned Light is already")
    assert len(desk.chapters()) == 3 and desk.left(ALICE, "chronicles") == before - 1
    # The game wrote down, once, that it had spoken unasked: a front end whose players are
    # not looking at it (the app, with notifications on) tells their phone from this.
    said = desk.svc.db.query("SELECT payload FROM jobs WHERE kind = 'said_unasked'")
    assert [json.loads(row["payload"])["what"] for row in said] == ["chronicle"]


def test_a_story_still_being_told_has_no_chronicle_button(desk: Desk) -> None:
    desk.plan(ALICE, "worldbuilder")
    desk.begin()
    desk.move()
    assert desk.ask() == "no button"


def test_without_pictures_there_is_no_button_and_nothing_is_taken(
    svc: Services,
    tmp_path: Path,
) -> None:
    desk = Desk(svc, tmp_path, key=False)
    desk.plan(ALICE, "worldbuilder")
    desk.finish()
    assert not any("illustrated" in b["text"] for b in desk.ending_card().buttons())
    before = desk.left(ALICE, "chronicles")
    assert desk.ask() == (
        "Pictures are not switched on here, so an illustrated chronicle cannot be made."
    )
    assert desk.left(ALICE, "chronicles") == before and desk.chapters() == []


# -- bought on its own ---------------------------------------------------------------------------


def test_a_visitor_is_told_it_is_not_open_until_it_is_on_sale(desk: Desk) -> None:
    desk.finish()
    assert desk.ask() == "Illustrated chronicles are not open yet."
    assert desk.chapters() == []


def test_a_credit_bought_on_its_own_is_spent_when_the_first_chapter_arrives(desk: Desk) -> None:
    desk.finish()
    desk.credit()
    assert desk.ask().startswith("The chronicler is at work")
    assert len(desk.chapters()) == 3 and desk.credits_left() == 0
    # One credit, one story: the credit is named after the story it was used for.
    player = desk.svc.identities.player_for("telegram", ALICE)
    (credit,) = desk.svc.allowances.credits(player.id, CREDIT)
    assert str(credit.used_for).startswith("chronicle:")


def test_when_it_is_on_sale_a_visitor_is_shown_the_price_and_one_button(desk: Desk) -> None:
    svc = desk.svc
    svc.switches.set("payments_enabled", True)
    svc.switches.set("offers_enabled", True)
    product = svc.catalogue.products[CREDIT]
    svc.catalogue.products[CREDIT] = type(product)(**{**product.__dict__, "enabled": True})
    desk.finish()
    said = desk.ask()
    assert said.startswith("An illustrated chronicle of The Drowned Light: the story retold")
    assert "100 Stars, once." in said
    offer = desk.bench.last(ALICE)
    assert [b["text"] for b in offer.buttons()] == ["⭐ Illustrated chronicle · 100 Stars"]


def test_the_ending_offers_the_chronicle_only_when_asking_would_lead_somewhere(
    svc: Services, tmp_path: Path
) -> None:
    def offered(desk: Desk) -> bool:
        return any("illustrated" in b["text"] for b in desk.ending_card().buttons())

    # A Visitor, and it is not on sale: a button that leads nowhere is not shown.
    desk = Desk(svc, tmp_path)
    desk.finish()
    assert not offered(desk)
    # On sale: the story they have just finished is offered where it ended.
    svc.switches.set("payments_enabled", True)
    svc.switches.set("offers_enabled", True)
    product = svc.catalogue.products[CREDIT]
    svc.catalogue.products[CREDIT] = type(product)(**{**product.__dict__, "enabled": True})
    desk.finish()
    card = desk.ending_card()
    assert offered(desk)
    data = next(b["callback_data"] for b in card.buttons() if "illustrated" in b["text"])
    desk.bench.tg.user_taps(ALICE, ALICE, card.message_id, data)
    desk.bench.pump()
    assert "100 Stars, once." in desk.bench.last(ALICE).text
    assert desk.chapters() == []  # nothing is made until it is paid for
    # With a credit in hand, the same button makes it.
    desk.credit()
    desk.bench.tg.user_taps(ALICE, ALICE, card.message_id, data)
    desk.bench.pump()
    assert len(desk.chapters()) == 3 and desk.credits_left() == 0


def test_a_plan_that_includes_one_is_offered_it_at_the_ending(desk: Desk) -> None:
    desk.plan(ALICE, "worldbuilder")
    desk.finish()
    assert any("illustrated" in b["text"] for b in desk.ending_card().buttons())


def test_nothing_is_sold_one_at_a_time_on_a_story_built_on_someone_elses_world(
    svc: Services,
    tmp_path: Path,
) -> None:
    desk = Desk(svc, tmp_path)

    def planner(request: LLMRequest) -> dict[str, Any]:
        kind = request.meta["context"].get("kind")
        if kind == "chronicle":
            return fake_retelling(request)
        if kind != "opening":
            return fake_plan(request)
        return {**fake_opening(request), "inspired_by": "Moonbase Zebra"}

    model = FakeLLM({"referee": fake_referee, "narrator": fake_narrator, "planner": planner})
    desk.bench.engine.models.models["fake"] = model
    desk.bench.say(ALICE, ALICE, "/start")
    desk.bench.say(ALICE, ALICE, f"/build something like Moonbase Zebra, {IDEA}")
    if desk.bench.state_or_none(ALICE) is None:
        desk.bench.tap(ALICE, ALICE, 0)
    desk.bench.say(ALICE, ALICE, "ooc: pictures off")
    for _ in range(60):
        if desk.bench.state_or_none(ALICE) is None:
            break
        desk.move()
    desk.bench.run_jobs()
    desk.credit()
    assert desk.ask().startswith("An illustrated chronicle is not sold on a story built on")
    assert desk.credits_left() == 1 and desk.chapters() == []
    # A plan's own allowance is not a sale, and makes it.
    desk.plan(ALICE, "worldbuilder")
    assert desk.ask().startswith("The chronicler is at work")
    assert len(desk.chapters()) == 3 and desk.credits_left() == 1


# -- when it goes wrong --------------------------------------------------------------------------


def test_a_writer_who_cannot_be_reached_takes_nothing_and_it_can_be_asked_for_again(
    svc: Services,
    tmp_path: Path,
) -> None:
    desk = Desk(svc, tmp_path)
    down = {"yes": True}

    def planner(request: LLMRequest) -> dict[str, Any]:
        if request.meta["context"].get("kind") == "chronicle" and down["yes"]:
            raise LLMError("server", "overloaded")
        return fake_planner(request)

    model = FakeLLM({"referee": fake_referee, "narrator": fake_narrator, "planner": planner})
    desk.bench.engine.models.models["fake"] = model
    desk.plan(ALICE, "worldbuilder")
    desk.finish()
    before = desk.left(ALICE, "chronicles")
    desk.ask()
    desk.bench.pump()
    assert desk.bench.last(ALICE).text.startswith("The chronicle could not be made this time.")
    assert desk.chapters() == [] and desk.left(ALICE, "chronicles") == before
    down["yes"] = False
    assert desk.ask().startswith("The chronicler is at work")
    assert len(desk.chapters()) == 3 and desk.left(ALICE, "chronicles") == before - 1


def test_a_chronicle_that_stops_half_way_carries_on_without_being_paid_for_twice(
    desk: Desk, clock: FakeClock
) -> None:
    desk.finish()
    desk.credit()
    desk.credit()
    real = desk.vendor.__call__
    calls = {"posts": 0}

    def flaky(method: str, url: str, **kw: Any) -> Any:
        if method == "POST":
            calls["posts"] += 1
            if calls["posts"] == 2:
                raise MediaUnavailable("the vendor is down")
        return real(method, url, **kw)

    desk.studio.fal.http = flaky  # type: ignore[union-attr]
    desk.ask()
    desk.bench.pump()
    assert len(desk.chapters()) == 1 and desk.credits_left() == 1  # the first arrived: paid
    assert "The rest of the chronicle could not be made this time." in desk.bench.last(ALICE).text
    words = [c.text for c in desk.chapters()]
    assert desk.ask().startswith("The chronicler is at work")
    chapters = desk.chapters()
    assert len(chapters) == 3 and chapters[0].text == words[0]  # chapter one was not sent again
    assert desk.credits_left() == 1, "the second asking took a second credit"
    # The same words were illustrated: the writer was not asked again.
    model = desk.bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    assert len([c for c in model.calls if c.meta["context"].get("kind") == "chronicle"]) == 1
