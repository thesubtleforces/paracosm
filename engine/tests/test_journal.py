"""The service's log: a turn that fails is written where the maker looks first."""

from __future__ import annotations

import argparse
import io
import logging
from typing import Any

import pytest

from helpers import make_bench
from paracosm import journal
from paracosm.admin import cli
from paracosm.app import Services
from paracosm.llm.base import FakeLLM, LLMError, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_referee

ALICE = 111


def _models(narrator: Any, name: str = "primary") -> FakeLLM:
    return FakeLLM({"narrator": narrator, "referee": fake_referee}, name=name)


def _begin(services: Services, narrator: Any) -> Any:
    primary, backup = _models(narrator), _models(narrator, name="backup")
    bench = make_bench(
        services, allow=[ALICE], models={"primary": primary, "backup": backup},
        chain=["primary", "backup"],
    )  # fmt: skip
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)
    return bench


@pytest.fixture
def written() -> Any:
    """The log as the running service writes it, kept for reading."""
    out = io.StringIO()
    handler = journal.start(out, marked=False)
    yield out
    journal.LOG.removeHandler(handler)


def test_a_line_says_the_event_what_it_means_and_what_came_with_it() -> None:
    line = journal.line(
        "turn.over_budget", {"why": "narrator: plumbing"}, table_id="tb_1", player_id="pl_2"
    )
    assert line == (
        "turn.over_budget: a turn could not be told, and its player was asked to try again"
        " · why=narrator: plumbing · table=tb_1 · player=pl_2"
    )
    sent_back = journal.line(
        "turn.invalid_output",
        {"model": "some/model", "why": "plumbing", "role": "narrator", "detail": "the\nengine"},
    )
    assert sent_back == (
        "turn.invalid_output: a model's answer was sent back"
        " · role=narrator · why=plumbing · detail=the engine · model=some/model"
    )
    long = journal.line("turn.failed", {"detail": "x" * 2000, "error": "ValueError"})
    assert len(long) < 400 and "error=ValueError" in long


def test_a_turn_asked_to_try_again_is_in_the_log_with_its_reason(
    services: Services, written: io.StringIO
) -> None:
    """From the maker's own play: a turn failed on every try, and `journalctl -u paracosm`
    had nothing to say about it. The reason was in the game's own store and nowhere else."""

    def down(request: LLMRequest) -> dict[str, Any]:
        raise LLMError("timeout", "no answer in time")

    bench = _begin(services, down)
    bench.tap(ALICE, ALICE, 0)
    assert "Tap to try again" in bench.last(ALICE).text
    lines = written.getvalue().splitlines()
    asked = [line for line in lines if line.startswith("turn.over_budget: ")]
    assert len(asked) == 1
    assert "its player was asked to try again" in asked[0]
    assert "why=narrator: " in asked[0] and "no answer in time" in asked[0]
    assert "table=" in asked[0] and "player=" in asked[0]
    fell = [line for line in lines if line.startswith("turn.fallback: ")]
    assert fell and "role=narrator" in fell[0] and "why=timeout" in fell[0]


def test_a_scene_sent_back_is_in_the_log_with_what_was_wrong_in_it(
    services: Services, written: io.StringIO
) -> None:
    def leaky(request: LLMRequest) -> dict[str, Any]:
        scene = fake_narrator(request)
        scene["narration"] += " The engine rolled the dice, and that is that."
        return scene

    bench = _begin(services, leaky)
    bench.tap(ALICE, ALICE, 0)
    sent_back = [
        line for line in written.getvalue().splitlines() if line.startswith("turn.invalid_output")
    ]
    assert len(sent_back) == 1
    assert "role=narrator · why=plumbing · detail=The engine rolled the dice" in sent_back[0]
    assert "model=primary" in sent_back[0]
    # None of the story is in the log: only which words were the fault.
    assert "that is that" not in written.getvalue()


def test_a_turn_that_breaks_is_in_the_log_with_where_it_broke(
    services: Services, written: io.StringIO
) -> None:
    def broken(request: LLMRequest) -> dict[str, Any]:
        raise RuntimeError("the floor gave way")

    bench = _begin(services, broken)
    bench.tap(ALICE, ALICE, 0)
    text = written.getvalue()
    failed = [line for line in text.splitlines() if line.startswith("turn.failed: ")]
    assert len(failed) == 1
    assert "a turn failed · error=RuntimeError · detail=the floor gave way" in failed[0]
    assert "Traceback (most recent call last)" in text
    assert "RuntimeError: the floor gave way" in text
    assert 'raise RuntimeError("the floor gave way")' in text  # the line that broke
    assert services.events.count("turn.failed") == 1  # and in the game's own store, as before


def test_no_key_no_token_and_no_chats_number_reaches_the_log(
    services: Services, written: io.StringIO
) -> None:
    """A service's own error words can carry what must not be written down. They are struck
    out of the log as they are out of the report: from the line, and from what follows it."""
    token = "7000001:AAEa_journal_test_token_that_is_long_enough_01"
    key = "sk-or-v1-0123456789abcdef0123456789abcdef"

    def broken(request: LLMRequest) -> dict[str, Any]:
        raise RuntimeError(f"chat 424242001 not found for @ada_plays using {token} and {key}")

    bench = _begin(services, broken)
    bench.tap(ALICE, ALICE, 0)
    text = written.getvalue()
    assert "turn.failed: a turn failed · error=RuntimeError" in text
    assert "detail=chat [id] not found for @[name] using [token] and [key]" in text
    for secret in (token, key, "424242001", "ada_plays"):
        assert secret not in text, secret
    assert "table=tb_" in text and "player=pl_" in text  # the game's own ids are kept


def test_ordinary_play_writes_nothing_to_the_log(services: Services, written: io.StringIO) -> None:
    bench = _begin(services, fake_narrator)
    for _ in range(3):
        bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 3
    assert written.getvalue() == ""


def test_nothing_is_written_unless_the_service_asked_for_it(
    services: Services, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """A command run by hand, the drill and a test do not run as the service: their failures
    go to the game's store, and their own output stays as it was."""

    def down(request: LLMRequest) -> dict[str, Any]:
        raise LLMError("timeout", "no answer in time")

    assert not [h for h in journal.LOG.handlers if not isinstance(h, logging.NullHandler)]
    with caplog.at_level(logging.INFO, logger="paracosm"):
        bench = _begin(services, down)
        bench.tap(ALICE, ALICE, 0)
    captured = capsys.readouterr()
    assert captured.err == "" and captured.out == ""
    # The records are there for whoever listens, as they were for this test.
    assert any(r.getMessage().startswith("turn.over_budget: ") for r in caplog.records)


def test_under_systemd_every_line_carries_its_weight(services: Services) -> None:
    """So that `journalctl -u paracosm -p warning` shows what went wrong and nothing else."""

    def broken(request: LLMRequest) -> dict[str, Any]:
        raise RuntimeError("the floor gave way")

    out = io.StringIO()
    handler = journal.start(out, marked=True)
    try:
        bench = _begin(services, broken)
        bench.tap(ALICE, ALICE, 0)
        journal.LOG.warning("a warning")
        journal.LOG.info("a note")
    finally:
        journal.LOG.removeHandler(handler)
    lines = out.getvalue().splitlines()
    assert lines[0].startswith("<3>turn.failed: a turn failed")
    assert all(line.startswith("<3>") for line in lines[:-2]) and len(lines) > 4  # the traceback
    assert lines[-2:] == ["<4>a warning", "<6>a note"]


def test_started_twice_the_log_is_written_once() -> None:
    first, second = io.StringIO(), io.StringIO()
    journal.start(first, marked=False)
    handler = journal.start(second, marked=False)
    try:
        journal.note("alarm.raised", {"alarm": "spend_day"})
    finally:
        journal.LOG.removeHandler(handler)
    assert first.getvalue() == ""
    assert second.getvalue() == "alarm.raised: an alarm was raised · alarm=spend_day\n"
    assert not [h for h in journal.LOG.handlers if not isinstance(h, logging.NullHandler)]


def test_the_service_turns_its_log_on_and_no_other_command_does(
    services: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    def real() -> list[logging.Handler]:
        return [h for h in journal.LOG.handlers if not isinstance(h, logging.NullHandler)]

    assert not real()
    assert cli.cmd_report(argparse.Namespace(offline=True), services) == 0
    assert not real()  # a command run by hand says only what it was asked for
    try:
        # With no token the service stops at once, which is all this needs of it.
        assert cli.cmd_run(argparse.Namespace(fake_llm=True), services) == 2
        assert len(real()) == 1
        capsys.readouterr()
        services.events.log("turn.over_budget", why="narrator: timeout")
        said = capsys.readouterr()
        assert said.err.startswith("turn.over_budget: ") and said.out == ""  # stderr: the journal
    finally:
        for handler in real():
            journal.LOG.removeHandler(handler)
