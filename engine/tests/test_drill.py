"""The drill itself: it passes when the engine is sound, and fails when isolation is broken."""

from __future__ import annotations

import time

import pytest

from paracosm.admin.cli import main
from paracosm.tools.drill import ScaledClock, run_drill


def test_time_run_fast_keeps_its_proportions() -> None:
    clock = ScaledClock(speed=200)
    before, real = clock.now(), time.monotonic()
    clock.sleep(20)
    assert time.monotonic() - real < 1.0  # twenty seconds of game time, a tenth of one of ours
    assert 19 <= clock.now() - before < 60


def test_a_sound_engine_passes_the_drill_with_faults_and_crashes() -> None:
    report = run_drill(chats=6, turns=5, faults=True, speed=200, seed=3)
    assert report.ok, report.render()
    assert report.chats == 6 and report.groups == 1
    assert report.scenes > 20 and report.turns > report.scenes
    assert report.crashes >= 1 and report.restarts >= 2 and report.telegram_faults >= 1
    assert 0 < report.latency_p50 <= report.latency_p95
    assert "PASSED" in report.render()


def test_a_reply_sent_to_the_wrong_chat_fails_the_drill() -> None:
    report = run_drill(chats=6, turns=5, speed=200, seed=3, breakage="delivery")
    assert not report.ok
    text = report.render()
    assert "FAILED" in text and "was shown in chat" in text
    assert "a scene was written and never shown" in text


def test_two_tables_sharing_a_folder_fails_the_drill() -> None:
    report = run_drill(chats=6, turns=5, speed=200, seed=3, breakage="storage")
    assert not report.ok
    text = report.render()
    assert "were never answered" in text and "RuntimeError" in text


def test_the_drill_from_the_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["drill", "--chats", "5", "--turns", "3", "--speed", "200"]) == 0
    assert "PASSED" in capsys.readouterr().out
    code = main(["drill", "--chats", "5", "--turns", "4", "--speed", "200", "--break", "delivery"])
    assert code == 1 and "isolation broken on purpose" in capsys.readouterr().out
    with pytest.raises(ValueError):
        run_drill(chats=1, turns=1, breakage="nonsense")
