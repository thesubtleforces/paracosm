"""The terms and notices as a player is given them: filled from settings, whole, in the chat."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from helpers import Bench, make_bench
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.community import legal
from paracosm.config import build_config, load_config
from test_party import GROUP, open_table

ALICE = 111
APPROVED = {
    "legal": {
        "terms_version": "2027-01", "seller": "Lantern & Reed LLC",
        "address": "1 Quay Street, Ann Arbor, Michigan", "contact": "hello@lanternreed.example",
        "law": "the State of Michigan", "updated": "5 January 2027",
    }
}  # fmt: skip


def test_the_blanks_are_filled_from_the_settings_and_nothing_is_left_blank() -> None:
    approved = build_config(APPROVED)
    for name in legal.DOCS:
        text = legal.markdown(name, approved)
        assert text is not None, name
        assert "{{" not in text and "VERIFY" not in text, name
        assert not re.search(r"\[[A-Z][A-Z /]+\]", text), name  # no [SELLER NAME] of old
        assert "Draft for the owner" not in text and "This is a draft" not in text, name
        assert text.startswith("# Paracosm ")
    terms = legal.markdown("terms", approved) or ""
    assert "offered by Lantern & Reed LLC" in terms
    assert "Last updated: 5 January 2027. Version: 2027-01." in terms
    assert (
        "governed by the law of the State of Michigan. Contact: hello@lanternreed.example" in terms
    )
    privacy = legal.markdown("privacy", approved) or ""
    assert "Lantern & Reed LLC, 1 Quay Street, Ann Arbor, Michigan. Contact: hello@lanternreed" in (
        privacy
    )  # with no address of its own for privacy, the contact address serves


def test_while_the_terms_are_a_draft_the_text_says_so_and_stands_in_for_what_is_unset() -> None:
    draft = build_config({})
    terms = legal.markdown("terms", draft) or ""
    assert terms.splitlines()[2] == "> This is a draft. It is not yet in force."
    assert "offered by the maker of Paracosm" in terms and "Version: draft-1." in terms
    assert "Contact: /support in the game" in terms
    assert legal.facts(draft)["privacy_contact"] == "/support in the game"
    assert legal.is_draft(draft) and not legal.is_draft(build_config(APPROVED))
    assert legal.markdown("nothing", draft) is None


def test_the_privacy_notice_names_everyone_a_players_words_can_reach() -> None:
    privacy = legal.markdown("privacy", build_config(APPROVED)) or ""
    for company in ("Telegram", "Anthropic", "OpenRouter", "fal", "Apple", "RevenueCat",
                    "Cloudflare"):  # fmt: skip
        assert company in privacy, company
    # What was checked against each company's own pages on 12 Dec 2026 (docs/legal/README.md).
    assert "deletes it within 30 days" in privacy
    assert "does not store the text of requests" in privacy
    assert "keep no copy of the request" in privacy and "after one day" in privacy


def test_the_privacy_notice_names_whoever_stands_in_when_a_model_is_down() -> None:
    """In the owner's approved words, 2 January 2027. They name two companies, so the game
    may ask no third: two more host the same models."""
    from paracosm.llm.registry import load_router_config

    privacy = legal.markdown("privacy", build_config(APPROVED)) or ""
    assert (
        "If one of these models is down, OpenAI or Microsoft Azure may write a scene in its "
        "place. They may keep the text for a time to look for abuse, but do not train on it"
    ) in privacy
    models = load_router_config()["models"]
    stand_ins = {name for name, spec in models.items() if spec["model"].startswith("openai/")}
    assert stand_ins == {"gpt-sol", "gpt-astra"}
    for name in stand_ins:
        assert models[name]["only_hosts"] == ["OpenAI", "Azure"], name


def test_as_a_text_file_it_has_no_markup_and_a_table_reads_as_a_list() -> None:
    text = legal.plain(legal.markdown("privacy", build_config(APPROVED)) or "")
    assert text.startswith("PARACOSM PRIVACY NOTICE\n\nTHE SHORT VERSION\n\n• Paracosm keeps")
    assert not re.search(r"[|`]|\*\*", text)
    assert (
        "• What you type or tap to the game, and the scenes it writes back\n"
        "    Why: To run the story and let you come back to it\n"
        "    Kept for: Until you delete the story or your account\n"
    ) in text
    assert (
        "• Anthropic (Claude models)\n    What it receives: The text of the current scene" in text
    )
    # A paragraph is one line, for the reader's own screen to wrap.
    assert (
        "\nParacosm is for adults. We do not knowingly keep data about anyone under 18. If we"
        in text
    )
    assert legal.file_name("privacy") == "paracosm-privacy.txt"


@pytest.fixture
def bench(tmp_path: Path, home: Path, clock: FakeClock) -> Bench:
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[legal]\nterms_version = "2027-01"\n'
        'seller = "Lantern & Reed LLC"\ncontact = "hello@lanternreed.example"\n'
    )
    services: Services = build_services(load_config(path, home=home), clock)
    made = make_bench(services, confirmed=[ALICE])
    made.tg.add_user(ALICE, "Alice")
    return made


def test_the_whole_text_is_one_tap_away_in_the_chat_as_a_file(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    scene = bench.scenes(ALICE)[-1]
    bench.say(ALICE, ALICE, "/terms")
    card = bench.last(ALICE)
    assert "The terms, in short" in card.text
    assert [b["text"] for b in card.buttons()] == [
        "📄 The terms, in full", "📄 What stories may hold", "📄 Refunds",
    ]  # fmt: skip
    bench.tap_label(ALICE, ALICE, "The terms, in full")
    sent = bench.last(ALICE)
    assert sent.media == "document:upload:paracosm-terms.txt"
    assert sent.text == "Paracosm terms of use. Version 2027-01."
    name, data = bench.tg.documents[sent.message_id]
    words = data.decode("utf-8")
    assert name == "paracosm-terms.txt" and words.startswith("PARACOSM TERMS OF USE\n")
    assert "offered by Lantern & Reed LLC" in words and "hello@lanternreed.example" in words
    assert "12. LAW AND CONTACT" in words

    bench.say(ALICE, ALICE, "/privacy")
    assert [b["text"] for b in bench.last(ALICE).buttons()] == ["📄 The privacy notice, in full"]
    bench.tap_label(ALICE, ALICE, "The privacy notice, in full")
    assert bench.tg.documents[bench.last(ALICE).message_id][0] == "paracosm-privacy.txt"
    bench.say(ALICE, ALICE, "/terms")
    bench.tap_label(ALICE, ALICE, "Refunds")
    refunds = bench.tg.documents[bench.last(ALICE).message_id][1].decode("utf-8")
    assert "/paysupport in the bot, or hello@lanternreed.example." in refunds
    # Reading the small print is beside the story: the scene's own choices still work.
    turn = bench.state(ALICE).turn
    bench.tg.user_taps(ALICE, ALICE, scene.message_id, scene.buttons()[0]["callback_data"])
    bench.pump()
    assert bench.state(ALICE).turn == turn + 1


def test_at_a_table_the_summary_is_given_and_no_file_is_offered(bench: Bench) -> None:
    bench.tg.add_group(GROUP, "The Table")
    open_table(bench, host=ALICE, chat=GROUP)
    bench.say(GROUP, ALICE, "/terms")
    said = bench.last(GROUP)
    assert "The terms, in short" in said.text
    assert not any("in full" in b.get("text", "") for b in said.buttons())
