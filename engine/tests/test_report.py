"""``paracosm report``: what happened on a real server, in a form that is safe to paste."""

from __future__ import annotations

from typing import Any

import pytest

from helpers import make_bench
from paracosm.admin.report import build_report, scrub
from paracosm.app import Services

ADA = 424_242_001
TOKEN = "7000001:AAEa_report_test_token_that_is_long_enough_0123"
KEY = "sk-or-v1-0123456789abcdef0123456789abcdef"
WORDS = "I whisper the name Zephyrine Quillfeather to the gull"


def played(services: Services) -> Any:
    bench = make_bench(services, allow=[ADA])
    bench.tg.add_user(ADA, "Ada Lovelace", username="ada_plays")
    bench.say(ADA, ADA, "/start")
    bench.tap(ADA, ADA, 0)
    bench.tap(ADA, ADA, 0)
    bench.say(ADA, ADA, WORDS)
    return bench


def test_a_report_says_what_happened_and_how_fast(services: Services) -> None:
    bench = played(services)

    report = build_report(services, bot_call=lambda method, params: bench.tg.call(method, params))

    assert "Paracosm report" in report
    assert "story.started" in report and "turn.delivered" in report
    assert "replies: half within" in report
    assert "can_read_all_group_messages=False" in report
    assert "webhook none" in report
    assert "checks pass" in report
    assert "Spending" in report and "Models (ever)" in report


def test_a_report_holds_no_key_no_id_no_name_and_none_of_anyones_words(
    services: Services,
) -> None:
    bench = played(services)
    # Things that should never reach a report, put where a careless one would find them.
    services.events.log(
        "turn.failed", step="narrate", error="NarratorError", detail=f"player said: {WORDS}"
    )
    services.events.log(
        "turn.failed", step="deliver", error="TelegramError",
        detail=f"Bad Request: chat {ADA} not found for @ada_plays using {TOKEN}",
    )  # fmt: skip
    services.events.log("turn.fallback", role="narrator", why=f"timeout {KEY}", model="some/model")

    report = build_report(services, bot_call=lambda method, params: bench.tg.call(method, params))

    for secret in (TOKEN, KEY, str(ADA), "ada_plays", "Ada", "Lovelace", "Zephyrine", WORDS[:20]):
        assert secret not in report, secret
    assert bench.tg.me["username"] not in report  # not even the bot's own name
    assert "turn failed at narrate: NarratorError" in report  # what failed is still said
    assert "Telegram said: Bad Request: chat [id] not found for @[name] using [token]" in report


def test_a_report_says_which_words_sent_a_scene_back(services: Services) -> None:
    """The reason alone ("plumbing") sent whoever read the report to the code to find out
    which word. The word is one of the game's own list, never the story's, so it is safe
    to paste."""
    services.events.log(
        "turn.invalid_output", role="narrator", why="plumbing", detail="the game engine",
        model="some/model",
    )  # fmt: skip
    services.events.log("turn.invalid_output", role="narrator", why="leak", model="some/model")
    services.events.log("turn.over_budget", why="narrator: plumbing")

    report = build_report(services)

    assert "narrator output rejected (plumbing: the game engine) some/model x1" in report
    assert "narrator output rejected (leak) some/model x1" in report
    assert "asked to try again (narrator: plumbing) x1" in report


def test_a_report_says_what_became_of_the_last_scenes_and_names_nobody(
    services: Services,
) -> None:
    assert "Scenes (newest first)" not in build_report(services)  # there have been none
    now = services.clock.now()
    with services.db.tx() as conn:
        conn.execute(
            "INSERT INTO walks (id, player_id, table_id, campaign_id, means, status, "
            "cap_seconds, tries, session_made, seconds, cost_usd, page_step, page_why, "
            "vendor_state, created_at, updated_at) VALUES ('w_secretwalk', 'p_secretplayer', "
            "'t_secrettable', 'c_secretstory', 'plan', 'ready', 90, 1, ?, 40, 0.28, 'ready', "
            "'no_image', 'ACTIVE', ?, ?)",
            (now, now, now),
        )
    services.db.kv_set(
        "walk.audit", '{"day": "2027-01-14", "drift": ["reactor/x"], "models": {}, "seen": true}'
    )

    report = build_report(services)

    assert "Scenes (newest first)" in report
    assert ("a player's scene: did not play. Its page joined the scene, and the model never "
            "said it had its picture and words (no_image). 1 start, 40 seconds at the vendor, "
            "$0.28") in " ".join(report.split())  # fmt: skip
    assert "for 2027-01-14: the vendor counted more (reactor/x), and the maker has looked" in report
    for secret in ("w_secretwalk", "p_secretplayer", "t_secrettable", "c_secretstory"):
        assert secret not in report


def test_a_report_says_which_version_of_the_code_it_is(
    services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    """So that a report pasted back says which pushed version was played."""
    monkeypatch.setattr("paracosm.admin.report.code_version", lambda: "0123abc" + "d" * 33)
    assert "\ncode 0123abc\n" in build_report(services)

    monkeypatch.setattr("paracosm.admin.report.code_version", lambda: "")
    assert "code version not written down (a working copy)" in build_report(services)


def test_a_report_without_a_bot_token_still_reports(services: Services) -> None:
    report = build_report(services)
    assert "not asked (no bot token here)" in report
    assert "none yet" in report  # no replies to time


def test_a_report_survives_a_telegram_that_does_not_answer(services: Services) -> None:
    def down(method: str, params: Any) -> Any:
        raise OSError("no route to host")

    report = build_report(services, bot_call=down)
    assert "could not be asked: OSError" in report


def test_scrubbing_strikes_out_what_identifies_and_keeps_what_measures() -> None:
    assert scrub(f"token {TOKEN} end") == "token [token] end"
    assert scrub(f"key {KEY}.") == "key [key]."
    assert scrub("ask @BotFather about chat -1001234567890") == "ask @[name] about chat [id]"
    assert scrub("/home/sean/paracosm/data is not encrypted") == (
        "/home/[user]/paracosm/data is not encrypted"
    )
    kept = "4 replies: half within 4.6s, $0.0049 of $8.00, 8795 ms, deepseek-v4.1-flash-1017"
    assert scrub(kept) == kept
    assert scrub("12 Dec 2026 15:31 UTC, python 3.11.18, 59.1 GB") == (
        "12 Dec 2026 15:31 UTC, python 3.11.18, 59.1 GB"
    )
