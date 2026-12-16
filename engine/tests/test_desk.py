"""The desk: what players tell the maker, and how the maker's answers get back to them."""

from __future__ import annotations

import pytest

from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.community.desk import Desk
from paracosm.ids import new_id


@pytest.fixture
def desk(services: Services) -> Desk:
    return services.desk


def test_an_item_keeps_its_words_its_context_and_who_sent_it(desk: Desk) -> None:
    player, table = new_id("pl"), new_id("tb")
    context = {"world": "silent-bell", "turns": 8}
    item = desk.open(
        "feedback", player_id=player, table_id=table, text="  The ending came too fast.  ",
        context=context,
    )  # fmt: skip
    assert item.id.startswith("dk_") and item.status == "open" and item.kind == "feedback"
    assert item.text == "The ending came too fast." and item.context == {
        "world": "silent-bell",
        "turns": 8,
    }
    assert item.due_at is None  # feedback has no deadline
    assert desk.get(item.id) == item and desk.find(item.id[3:9]) == item
    assert desk.find("nothing-like-this") is None
    with pytest.raises(ValueError, match="unknown desk item kind"):
        desk.open("complaint", player_id=player, table_id=table)
    long = desk.open("feedback", player_id=player, table_id=table, text="x" * 5000)
    assert len(long.text) == 2000


def test_payment_and_safety_items_carry_a_deadline_and_come_first(
    desk: Desk, clock: FakeClock
) -> None:
    player, table = new_id("pl"), new_id("tb")
    note = desk.open("feedback", player_id=player, table_id=table, text="nice")
    clock.advance(60)
    money = desk.open("payment", player_id=player, table_id=table, text="charged twice")
    clock.advance(60)
    safety = desk.open("safety", player_id=player, table_id=table, text="account paused")
    assert money.due_at == pytest.approx(money.created_at + 48 * 3600)
    assert safety.due_at == pytest.approx(safety.created_at + 24 * 3600)
    assert [i.id for i in desk.items()] == [safety.id, money.id, note.id]  # soonest deadline first
    assert desk.overdue() == []
    clock.advance(30 * 3600)
    assert [i.id for i in desk.overdue()] == [safety.id]
    clock.advance(30 * 3600)
    assert [i.id for i in desk.overdue()] == [safety.id, money.id]
    desk.reply(safety.id, "Looked at it: lifted.")
    assert [i.id for i in desk.overdue()] == [money.id]  # an answered item is no longer overdue


def test_an_answer_waits_until_the_player_has_been_shown_it_once(desk: Desk) -> None:
    table = new_id("tb")
    item = desk.open("support", player_id=new_id("pl"), table_id=table, text="How do I save?")
    assert desk.undelivered() == []
    reply_id = desk.reply(item.id, "  Stories save themselves after every scene.  ")
    assert desk.get(item.id).status == "answered"  # type: ignore[union-attr]
    (waiting,) = desk.undelivered(table)
    assert waiting.id == reply_id and waiting.text == "Stories save themselves after every scene."
    assert waiting.item.id == item.id and desk.undelivered(new_id("tb")) == []
    desk.mark_delivered(reply_id)
    desk.mark_delivered(reply_id)  # telling it twice changes nothing
    assert desk.undelivered() == []
    with pytest.raises(ValueError, match="needs words"):
        desk.reply(item.id, "   ")
    # A player who writes again reopens the item, and their words join the thread.
    desk.add_note(item.id, "Thanks! And how do I delete one?")
    assert desk.get(item.id).status == "open"  # type: ignore[union-attr]
    assert desk.thread(item.id) == [
        ("maker", "Stories save themselves after every scene."),
        ("player", "Thanks! And how do I delete one?"),
    ]
    assert desk.undelivered() == []  # a player's own words are not "delivered" back to them


def test_an_item_can_be_found_by_where_the_maker_saw_it_tagged_and_closed(desk: Desk) -> None:
    item = desk.open("report", player_id=new_id("pl"), table_id=new_id("tb"), text="odd scene")
    desk.set_ref(item.id, "telegram:9001:4242")
    assert desk.by_ref("telegram:9001:4242").id == item.id  # type: ignore[union-attr]
    assert desk.by_ref("telegram:9001:1") is None
    desk.tag(item.id, "Pacing!")
    desk.tag(item.id, "pacing")
    desk.tag(item.id, "bug")
    assert desk.get(item.id).tags == "pacing,bug"  # type: ignore[union-attr]
    desk.close(item.id)
    assert desk.items() == [] and [i.id for i in desk.items(status=None)] == [item.id]


def test_deleting_a_player_deletes_what_they_told_the_desk(desk: Desk) -> None:
    gone, stays = new_id("pl"), new_id("pl")
    a = desk.open("feedback", player_id=gone, table_id=new_id("tb"), text="my real name is in here")
    desk.reply(a.id, "Thank you.")
    b = desk.open("feedback", player_id=stays, table_id=new_id("tb"), text="keep me")
    assert desk.forget_player(gone) == 1
    assert desk.get(a.id) is None and desk.thread(a.id) == [] and desk.undelivered() == []
    assert desk.get(b.id) is not None


def test_old_conversations_are_dropped_after_a_year_of_silence(
    desk: Desk, clock: FakeClock
) -> None:
    old = desk.open("feedback", player_id=new_id("pl"), table_id=new_id("tb"), text="long ago")
    clock.advance(200 * 86_400)
    live = desk.open("feedback", player_id=new_id("pl"), table_id=new_id("tb"), text="recent")
    desk.add_note(old.id, "still thinking about this")  # a new word keeps it alive
    clock.advance(200 * 86_400)
    assert desk.purge_old() == 0
    clock.advance(200 * 86_400)
    assert desk.purge_old() == 2 and desk.get(old.id) is None and desk.get(live.id) is None
