"""The video vendor's API, as the engine speaks it: every call is one of three outcomes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from paracosm.clock import FakeClock
from paracosm.media.reactor import (
    Reactor,
    VendorBusy,
    VendorRefused,
    VendorUnavailable,
    pieces,
    session_from,
)
from paracosm.media.reactor_standin import ACCOUNT, KEY, KEY_ID, Vendor

WALK = "reactor/lingbot-world-2"
STILL = b"\xff\xd8\xff\xe0 a wide still of the story's last place"


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def vendor(clock: FakeClock) -> Vendor:
    return Vendor(clock)


@pytest.fixture
def reactor(vendor: Vendor, clock: FakeClock) -> Reactor:
    return Reactor(KEY, http=vendor.http, raw=vendor.raw, clock=clock)


def test_the_key_names_its_account_its_places_and_the_vendors_prices(
    reactor: Reactor, vendor: Vendor
) -> None:
    assert reactor.me() == {"account": ACCOUNT, "roles": ["developer"]}
    assert reactor.places() == 5
    assert reactor.price(WALK) == pytest.approx(0.007)
    assert reactor.price("reactor/nothing-of-the-kind") is None
    # The price list is public: the key is not sent to ask for it.
    vendor.refuse_key = True
    assert reactor.price("reactor/helios") == pytest.approx(0.0017)


def test_a_bad_key_is_a_refusal_and_a_vendor_that_is_away_is_not(
    reactor: Reactor, vendor: Vendor
) -> None:
    vendor.refuse_key = True
    with pytest.raises(VendorRefused) as refused:
        reactor.me()
    assert refused.value.status == 401
    vendor.refuse_key, vendor.down = False, True
    with pytest.raises(VendorUnavailable):
        reactor.me()
    with pytest.raises(ValueError):
        Reactor("")


def test_a_file_is_handed_over_whole_and_a_scene_starts_with_it_in_place(
    reactor: Reactor, vendor: Vendor
) -> None:
    file_id = reactor.create_file("still.jpg", STILL, "image/jpeg")
    assert vendor.files[file_id]["data"] == STILL
    # The storage is not the vendor's API: the key is not sent to it.
    assert ("PUT", f"https://storage.vendor.test/{file_id}") in vendor.calls
    made = reactor.create_session(
        WALK, files=[file_id], state={"prompt": "a square at dusk"},
        commands=[{"command": "set_image", "data": {"image": {"upload_id": file_id}}}],
    )  # fmt: skip
    kept = vendor.sessions[made.id]
    assert kept["files"] == [file_id]
    assert kept["starting"] == {
        "state": {"prompt": "a square at dusk"},
        "commands": [{"command": "set_image", "data": {"image": {"upload_id": file_id}}}],
    }
    assert not made.closed and made.created_at > 0
    with pytest.raises(VendorRefused):
        reactor.create_file("empty.jpg", b"", "image/jpeg")


def test_a_token_reaches_its_one_scene_and_the_vendor_ends_that_scene_by_itself(
    reactor: Reactor, vendor: Vendor, clock: FakeClock
) -> None:
    token = reactor.mint_token(WALK, lasts=900, session_seconds=135)
    assert token.expires_at == pytest.approx(clock.now() + 900)
    made = reactor.create_session(WALK, token=token)
    assert vendor.sessions[made.id]["by"] == token.jwt
    # Its one scene is made: the same token starts no second.
    with pytest.raises(VendorRefused) as refused:
        reactor.create_session(WALK, token=token)
    assert refused.value.status == 403
    # And it can start nothing on another model.
    other = reactor.mint_token(WALK, lasts=900, session_seconds=60)
    with pytest.raises(VendorRefused):
        reactor.create_session("reactor/helios", token=other)
    clock.advance(134)
    assert reactor.session(made.id).running
    clock.advance(2)
    over = reactor.session(made.id)
    assert over.closed and over.ended_reason == "MAX_DURATION_EXCEEDED"
    assert over.seconds == pytest.approx(136)


def test_no_place_free_is_a_wait_and_no_funds_is_a_refusal(
    reactor: Reactor, vendor: Vendor
) -> None:
    vendor.busy = 1
    with pytest.raises(VendorBusy) as busy:
        reactor.create_session(WALK)
    assert busy.value.retry_after == 6.0
    vendor.funds = False
    with pytest.raises(VendorRefused) as refused:
        reactor.create_session(WALK)
    assert refused.value.status == 402 and refused.value.code == "credits_depleted"


def test_ending_a_scene_ends_it_once_and_says_whose_word_ended_it(
    reactor: Reactor, vendor: Vendor, clock: FakeClock
) -> None:
    made = reactor.create_session(WALK)
    clock.advance(30)
    assert reactor.end(made.id, "its time was up") is True
    over = reactor.session(made.id)
    assert over.closed and over.ended_reason == "USER_REQUEST"
    assert over.ended_message == "its time was up" and over.seconds == pytest.approx(30)
    assert reactor.end("3f2b9c1e-6a1d-4c7e-9b2a-0d5e8f1a2b3c") is False  # nobody's session
    assert reactor.end("not a session") is False
    with pytest.raises(VendorRefused):
        reactor.session("../accounts")


def test_a_recording_is_not_there_until_the_scene_has_played(
    reactor: Reactor, vendor: Vendor
) -> None:
    made = reactor.create_session(WALK)
    assert reactor.playlist(made.id) == ("", 4.0)
    vendor.play(made.id, 9.0)
    listed, wait = reactor.playlist(made.id)
    first, rest = pieces(listed)
    assert wait == 0.0 and first.endswith("init.mp4?signature=a") and len(rest) == 2
    vendor.records = False
    silent = reactor.create_session(WALK)
    with pytest.raises(VendorRefused):
        reactor.playlist(silent.id)


def test_a_recordings_list_with_nothing_in_it_is_not_yet_and_names_a_wait(
    reactor: Reactor, vendor: Vendor
) -> None:
    """Whoever waits for a recording asks again after the wait it is told. An empty
    answer with no wait would be asked for again at once, without end."""
    made = reactor.create_session(WALK)
    vendor.play(made.id, 9.0)
    vendor.blank = True
    assert reactor.playlist(made.id) == ("", 5.0)


def test_a_piece_the_vendor_could_not_record_is_left_out() -> None:
    listed = "\n".join([
        "#EXTM3U", '#EXT-X-MAP:URI="https://s.test/init.mp4?x=1"',
        "#EXTINF:4.000,", "https://s.test/0.m4s?x=1",
        "#EXT-X-GAP", "#EXTINF:4.000,", "gap-1.m4s",
        "#EXTINF:4.000,", "https://s.test/2.m4s?x=1", "#EXT-X-ENDLIST",
    ])  # fmt: skip
    assert pieces(listed) == (
        "https://s.test/init.mp4?x=1", ["https://s.test/0.m4s?x=1", "https://s.test/2.m4s?x=1"],
    )  # fmt: skip
    assert pieces("") == ("", [])


def test_a_days_sessions_are_read_one_by_one_with_the_key_that_started_each(
    reactor: Reactor, vendor: Vendor, clock: FakeClock
) -> None:
    day = datetime.fromtimestamp(clock.now(), tz=UTC).date()
    first = reactor.create_session(WALK)
    clock.advance(90)
    reactor.end(first.id)
    clip = reactor.create_session("reactor/helios")
    clock.advance(20)
    reactor.end(clip.id)
    # Something else used the account that day too: once with another key, once with none.
    vendor.elsewhere(WALK, 300, key="0f0f0f0f-0000-4000-8000-00000000000b")
    played = vendor.elsewhere("reactor/happy-oyster-adventure", 120)
    ran = {one.id: one for one in reactor.day_sessions(day)}
    assert len(ran) == 4
    assert (ran[first.id].model, ran[first.id].seconds, ran[first.id].closed) == (WALK, 90, True)
    assert ran[clip.id].model == "reactor/helios" and ran[clip.id].seconds == 20
    # Each says which key started it, and the game's own are its own key's.
    assert ran[first.id].key == ran[clip.id].key == KEY_ID
    assert ran[played].key == "" and ran[played].seconds == 120
    assert sorted(one.key for one in ran.values() if one.key != KEY_ID) == [
        "", "0f0f0f0f-0000-4000-8000-00000000000b",
    ]  # fmt: skip
    # The day before had none, and a day's list is read to its end however long it is.
    assert reactor.day_sessions(day - timedelta(days=1)) == []
    for _ in range(450):
        vendor.elsewhere(WALK, 1)
    assert len(reactor.day_sessions(day)) == 454
    assert vendor.calls.count(("GET", f"/accounts/{ACCOUNT}/sessions")) >= 5


def test_a_session_is_read_as_the_vendor_writes_it() -> None:
    # The shape of a real answer, 14 December 2026.
    read = session_from({
        "session_id": "166a4bb5-31ec-4cee-bb69-992a59c6aae8", "state": "CLOSED", "closed": True,
        "model": {"name": WALK, "version": "1.2.0"}, "created_at": "2026-12-14T16:34:10.100Z",
        "updated_at": "2026-12-14T16:34:13Z",
        "ended": {"at": "2026-12-14T16:34:13.5Z", "reason": "STOPPED",
                  "message": "Session ended: the requested steps are complete."},
    })  # fmt: skip
    assert read.closed and not read.running and read.model == WALK
    assert read.seconds == pytest.approx(2.9) and read.ended_reason == "STOPPED"
    assert session_from({"session_id": "x", "state": "ACTIVE"}).running
    assert session_from({"state": "INACTIVE"}).left
