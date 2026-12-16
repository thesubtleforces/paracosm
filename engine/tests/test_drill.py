"""The drill itself: it passes when the engine is sound, and fails when isolation is broken."""

from __future__ import annotations

import time
from pathlib import Path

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


def test_the_drills_players_end_a_story_and_begin_another_as_someone_they_chose() -> None:
    """From a second story on a chat asks who will be played. A player who did not answer
    would never begin again, and the drill would be quietly playing first stories only."""
    report = run_drill(chats=3, turns=20, faults=False, speed=200, seed=1)
    # Three private chats may never be shown a typed word back (that takes a recap after
    # one, and is chance at this size): the drills with a table of several check that.
    wrong = [said for said in report.violations if "own words were ever shown" not in said]
    assert not wrong, report.render()
    assert report.stories_ended >= 1 and report.chosen >= 1
    assert f"{report.chosen} more begun by someone asked who they would be" in report.render()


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


def test_phones_play_beside_the_chats_and_the_books_say_what_the_store_says() -> None:
    """Installs of the app through the API, with turns dying half-way, plans bought and
    refunded, notices that come twice, late, never or forged, and a second phone that
    finds its account and sits down at the first one's table."""
    report = run_drill(chats=6, turns=6, apps=6, faults=True, speed=200, seed=3)
    assert report.ok, report.render()
    assert report.phones == 6 and report.joined >= 1
    assert report.purchases >= 2 and report.forged >= 1
    assert report.crashes >= 1 and report.restarts >= 2
    text = report.render()
    assert "6 phones through the app" in text and "On the phones too" in text


def test_one_phone_answered_from_another_phones_table_fails_the_drill() -> None:
    report = run_drill(chats=5, turns=6, apps=6, speed=200, seed=3, breakage="feed")
    assert not report.ok
    text = report.render()
    assert "a scene from another phone's table was shown on phone" in text
    assert "a scene was written and never shown" in text
    with pytest.raises(ValueError):
        run_drill(chats=2, turns=1, apps=1, breakage="feed")


def test_scenes_are_stepped_into_beside_the_chats_and_the_books_say_what_the_vendor_says() -> None:
    """Pages that open, wait, play, leave and vanish; passes made up, shown twice and
    raced; a vendor that is busy or away; the engine killed in the middle."""
    report = run_drill(chats=6, turns=6, scenes=16, faults=True, speed=200, seed=3)
    assert report.ok, report.render()
    assert report.scene_pages >= 16 and report.scene_runs >= 8
    assert report.scenes_played >= 3 and report.scene_refusals >= 1
    assert report.scene_seconds > 100 and report.restarts >= 2
    text = report.render()
    assert "No link to a scene opened twice" in text
    assert "real model calls" not in text  # a stand-in vendor's seconds cost nothing


def test_a_pass_honoured_twice_fails_the_drill() -> None:
    report = run_drill(chats=6, turns=6, scenes=8, speed=200, seed=3, breakage="pass")
    assert not report.ok
    assert "one pass opened a scene 2 times" in report.render()
    with pytest.raises(ValueError):
        run_drill(chats=2, turns=1, scenes=1, breakage="pass")


def test_the_drill_from_the_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["drill", "--chats", "5", "--turns", "3", "--speed", "200"]) == 0
    assert "PASSED" in capsys.readouterr().out
    assert main(["drill", "--chats", "5", "--turns", "4", "--apps", "4", "--speed", "200"]) == 0
    said = capsys.readouterr().out
    assert "4 phones through the app" in said and "PASSED" in said
    code = main(["drill", "--chats", "5", "--turns", "4", "--speed", "200", "--break", "delivery"])
    assert code == 1 and "isolation broken on purpose" in capsys.readouterr().out
    with pytest.raises(ValueError):
        run_drill(chats=1, turns=1, breakage="nonsense")


def test_a_drill_run_where_there_is_a_game_is_written_down_for_the_gates(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from paracosm.admin.gates import ISOLATION_KEY
    from paracosm.app import build_services
    from paracosm.config import load_config

    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')
    where = ["--config", str(path), "--home", str(home)]
    small = ["drill", "--chats", "5", "--turns", "4", "--apps", "4", "--speed", "200"]
    whole = ["drill", "--chats", "6", "--turns", "6", "--apps", "6", "--faults", "--speed", "200"]

    def kept() -> dict[str, object] | None:
        svc = build_services(load_config(path, home=home))
        try:
            found = json.loads(svc.db.kv_get(ISOLATION_KEY) or "null")
            return found if isinstance(found, dict) else None
        finally:
            svc.close()

    # Where there is no game yet, the drill leaves nothing behind: not even a data folder.
    assert main([*where, *small]) == 0 and not home.exists()
    assert kept() is None  # looking made the game's folder; the drill is run again below
    # A drill broken on purpose answers a different question, and is not written down.
    assert main([*where, *small, "--break", "feed"]) == 1 and kept() is None
    assert main([*where, *whole]) == 0
    found = kept()
    assert found is not None and found["ok"] is True
    assert (found["chats"], found["phones"], found["faults"]) == (6, 6, True)
    capsys.readouterr()
