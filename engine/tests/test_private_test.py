"""``private-test.sh``: the private test on a machine of one's own, one step at a time.

The script looks by default and changes nothing; with ``--apply`` it does what is left by
handing over to ``start.sh``. These tests run the real script, piped in as it arrives from
the network, against a scratch machine: a folder that stands for ``/``, stand-ins for the
system's own commands (``systemctl``, ``id``, ``sudo``), a download built here, and a
stand-in ``start.sh`` that records how it was called and leaves what a real run leaves.

What ``start.sh`` and ``paracosm setup`` really do is tested in ``test_setup.py``.
"""

from __future__ import annotations

import http.server
import io
import os
import shutil
import stat
import subprocess
import tarfile
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from paracosm.game.worlds import PLAN_VERSION

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "private-test.sh"
OLD = "a" * 40
NEW = "b" * 40
NETWORK = "The network: the code, Telegram, the model service"
SERVICE = "The service: started with the machine, restarted if it stops, backed up nightly"
WORLDS = ("glass-ledger", "hawthorn-door", "heron-nights", "karrow-ford", "saffron-gate",
          "silent-bell", "six-lights-below", "wither-hollow")  # fmt: skip

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash here")

# What a run of start.sh leaves on a machine, as far as this script can see it. It ends
# as the real one ends, because the script will not run a start.sh that arrived cut short.
STAND_IN_START = r"""#!/usr/bin/env bash
main() {
  printf '%s\n' "$*" >> "$STATE/start.log"
  [ -f "$STATE/start-fails" ] && { echo "Setup stopped while checking the keys."; exit 1; }
  root=""; base=""; layout=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --root) root="$2"; shift ;;
      --base) base="$2"; shift ;;
      --layout) layout="$2"; shift ;;
    esac
    shift
  done
  if [ "$layout" = "home" ]; then
    app="$base/app"; data="$base/data"; config="$base/paracosm.toml"; keys="$base/keys.env"
    command="$base/paracosm"
  else
    app="$root/opt/paracosm"; data="$root/srv/paracosm"; config="$root/etc/paracosm/paracosm.toml"
    keys="$root/etc/paracosm/env"; command="$root/usr/local/bin/paracosm"
    mkdir -p "$root/etc/systemd/system"
    for unit in paracosm.service paracosm-backup.service paracosm-backup.timer; do
      : > "$root/etc/systemd/system/$unit"
    done
    : > "$STATE/user-paracosm"
    echo enabled > "$STATE/enabled-paracosm"
    echo active > "$STATE/active-paracosm"
    echo active > "$STATE/active-paracosm-backup.timer"
  fi
  mkdir -p "$app/engine/src/paracosm" "$(dirname "$config")" "$(dirname "$command")"
  stories="glass-ledger hawthorn-door heron-nights karrow-ford"
  stories="$stories saffron-gate silent-bell six-lights-below wither-hollow"
  for world in $stories; do
    mkdir -p "$app/engine/worlds/$world" "$data/worlds/$world"
    echo '{}' > "$data/worlds/$world/spine.json"
    echo '{"model": "stand-in", "version": __PLAN__}' > "$data/worlds/$world/plan-meta.json"
  done
  [ -n "${VERSION_FETCHED:-}" ] && echo "$VERSION_FETCHED" > "$app/VERSION"
  printf 'PARACOSM_BOT_TOKEN=%s\n' "a-token-nobody-should-see" > "$keys"
  printf 'OPENROUTER_API_KEY=%s\n' "a-key-nobody-should-see" >> "$keys"
  chmod 600 "$keys"
  printf '[access]\nowner_telegram_id = 424242001\n' > "$config"
  printf '#!/bin/sh\n' > "$command"; chmod 755 "$command"
  echo "Paracosm is running as @my_test_bot."
}

main "$@"
"""

# The system's own commands, as this script uses them. Each reads the scratch machine's
# state from a folder, and anything else it is asked is the real command's to answer.
STAND_INS = {
    "id": r"""#!/bin/sh
if [ "$1" = "-u" ] && [ -n "$2" ]; then
  [ -f "$STATE/user-$2" ] && { echo 999; exit 0; }
  echo "id: '$2': no such user" >&2; exit 1
fi
if [ "$1" = "-u" ] && [ -n "$AS_UID" ]; then echo "$AS_UID"; exit 0; fi
exec /usr/bin/id "$@"
""",
    "systemctl": r"""#!/bin/sh
case "$1" in
  is-enabled) cat "$STATE/enabled-$2" 2>/dev/null || { echo disabled; exit 1; } ;;
  is-active)  cat "$STATE/active-$2" 2>/dev/null || { echo inactive; exit 3; } ;;
  show)       echo "Mon 2026-12-14 18:00:00 UTC" ;;
  *)          echo "systemctl $*" >> "$STATE/systemctl.log" ;;
esac
""",
    "sudo": '#!/bin/sh\necho "sudo $*" >> "$STATE/sudo.log"\nexit 1\n',
    "useradd": "#!/bin/sh\nexit 0\n",
    "runuser": "#!/bin/sh\nexit 0\n",
}


def download(path: Path, version: str = "", files: Mapping[str, str] | None = None) -> Path:
    """A download as GitHub makes one: a folder inside, and the version in its first lines."""
    options: dict[str, Any] = {"format": tarfile.PAX_FORMAT}
    if version:
        options["pax_headers"] = {"comment": version}
    with tarfile.open(path, "w:gz", **options) as archive:
        for name, words in (files or {"engine/src/paracosm/__init__.py": ""}).items():
            raw = words.encode()
            entry = tarfile.TarInfo(f"paracosm-branch/{name}")
            entry.size = len(raw)
            archive.addfile(entry, io.BytesIO(raw))
    return path


class Box:
    """A machine being looked at: its folders, its commands, and what was fetched for it."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.root = tmp / "root"
        self.state = tmp / "state"
        self.scratch = tmp / "scratch"
        self.bin = tmp / "bin"
        for folder in (self.state, self.scratch, self.bin):
            folder.mkdir()
        for name, words in STAND_INS.items():
            self.command(name, words)
        self.start = tmp / "start.sh"
        # The plans it leaves are of today's kind, as a real start.sh's are.
        self.start.write_text(STAND_IN_START.replace("__PLAN__", str(PLAN_VERSION)))
        self.archive = download(tmp / "game.tar.gz", NEW)
        self.env: dict[str, str] = {}
        self.systemd(True)

    def command(self, name: str, words: str = "#!/bin/sh\nexit 0\n") -> None:
        path = self.bin / name
        path.write_text(words)
        path.chmod(0o755)

    def systemd(self, there: bool) -> None:
        folder = self.root / "run" / "systemd" / "system"
        if there:
            folder.mkdir(parents=True, exist_ok=True)
        else:
            shutil.rmtree(self.root / "run", ignore_errors=True)

    def run(self, *args: str, layout: tuple[str, ...] | None = None, **env: str) -> Any:
        """The script, piped in as it arrives from the network, with no checkout around it."""
        where = layout if layout is not None else ("--root", str(self.root))
        clean = {k: v for k, v in os.environ.items() if not k.startswith("PARACOSM_")}
        return subprocess.run(
            ["bash", "-s", "--", *where, "--offline", *args],
            input=SCRIPT.read_text(), capture_output=True, text=True, timeout=120, check=False,
            cwd=self.scratch,
            env={
                **clean,
                "PATH": f"{self.bin}{os.pathsep}{clean.get('PATH', '')}",
                "STATE": str(self.state),
                "TMPDIR": str(self.scratch),
                "PARACOSM_ARCHIVE": f"file://{self.archive}",
                "PARACOSM_START": f"file://{self.start}",
                "VERSION_FETCHED": NEW,
                **self.env,
                **env,
            },
        )  # fmt: skip

    @property
    def started(self) -> list[str]:
        """Each time start.sh was handed over to, and with what."""
        log = self.state / "start.log"
        return log.read_text().splitlines() if log.exists() else []

    def everything(self) -> set[str]:
        """Every file and folder of the machine, to hold a look to its word."""
        return {str(p.relative_to(self.tmp)) for p in self.tmp.rglob("*")}


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def rows(said: str) -> dict[str, str]:
    """Each step's title, and where it stands."""
    found: dict[str, str] = {}
    for line in said.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            for mark in ("ok", "to do", "STOP", "?"):
                if parts[1].startswith(mark):
                    found[parts[1][len(mark) :].strip()] = mark
    return found


# -- looking ------------------------------------------------------------------------------------


def test_a_look_changes_nothing_asks_nothing_and_says_what_is_left(box: Box) -> None:
    before = box.everything()

    done = box.run()

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Looking only: nothing is changed." in done.stdout
    assert f"newest pushed version: {NEW[:7]}" in done.stdout
    stand = rows(done.stdout)
    assert stand["Python 3.11 or newer"] == "ok"
    assert stand["The game's files"] == "to do"
    assert stand["A user of its own for the game"] == "to do"
    assert stand["The two keys: a bot token and an OpenRouter key"] == "to do"
    assert stand["The settings, with you as the owner"] == "to do"
    assert stand["The starter stories' hidden plans"] == "to do"
    # How many there are, and what the top writer costs for that many, said before it is spent.
    assert (
        "--apply writes all 8 (about $1.30 on your OpenRouter key, once; about a minute)."
        in done.stdout
    )
    assert "--apply writes all 8 (about a cent, with --cheap; about a minute)." in (
        box.run("--cheap").stdout
    )
    assert stand["The short command"] == "to do"
    assert f"puts version {NEW[:7]} in {box.root}/opt/paracosm" in done.stdout
    # What to have ready, and the one line that does the rest.
    assert "@BotFather" in done.stdout and "your OpenRouter key" in done.stdout
    assert "private-test.sh | bash -s -- --apply" in done.stdout
    assert "Nothing was changed." in done.stdout
    # And it is so: no file made or touched, nobody asked for a password, nothing run.
    assert box.everything() == before
    assert box.started == []
    assert not (box.state / "sudo.log").exists()
    assert not (box.state / "systemctl.log").exists()


def test_someone_who_is_not_the_administrator_is_asked_for_no_password(box: Box) -> None:
    """With systemd and sudo the game becomes a service, and a look says so without
    asking for anything: the password is --apply's to ask for."""
    done = box.run(AS_UID="1000")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "systemd, an administrator through sudo" in done.stdout
    assert f"{box.root}/opt/paracosm, as a service with a user of its own" in done.stdout
    assert not (box.state / "sudo.log").exists()


def test_without_systemd_or_an_administrator_it_goes_in_a_folder_of_your_own(box: Box) -> None:
    base = box.tmp / "me"

    done = box.run(layout=("--layout", "home", "--base", str(base)))

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{base}, a folder of your own, run in this terminal" in done.stdout
    stand = rows(done.stdout)
    assert "A user of its own for the game" not in stand
    assert stand["The game, running in a terminal"] == "to do"
    assert not base.exists()


def test_on_arch_a_missing_python_is_offered_with_pacman(box: Box) -> None:
    box.command("pacman")

    done = box.run(PARACOSM_PYTHON_CANDIDATES="/nowhere/python3")

    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(done.stdout)["Python 3.11 or newer"] == "to do"
    assert "--apply offers to install it:" in done.stdout
    assert "sudo pacman -S --needed python" in done.stdout
    assert "apt-get" not in done.stdout


def test_a_python_that_was_asked_for_and_is_not_one_stops_the_look(box: Box) -> None:
    done = box.run("--python", "/nowhere/python3")

    assert done.returncode == 1
    assert rows(done.stdout)["Python 3.11 or newer"] == "STOP"
    assert "--apply cannot do that part" in done.stdout


def test_an_administrators_tools_are_found_where_an_ordinary_user_does_not_look(
    box: Box,
) -> None:
    """Debian and Raspberry Pi OS keep useradd in /usr/sbin, which is not in an ordinary
    user's PATH. The look said it was missing and --apply refused to begin, on machines
    where the administrator it asks for would have found it."""
    for name in ("useradd", "runuser"):
        (box.bin / name).unlink()
    kept = box.tmp / "sbin"
    kept.mkdir()
    for name in ("useradd", "runuser"):
        (kept / name).write_text("#!/bin/sh\nexit 0\n")
        (kept / name).chmod(0o755)
    title = "What fetching and installing need"
    # An ordinary user's PATH: the stand-ins, and where everyday commands are kept.
    plain = f"{box.bin}{os.pathsep}/usr/bin{os.pathsep}/bin"
    if shutil.which("useradd", path=plain) or shutil.which("runuser", path=plain):
        pytest.skip("this system keeps the administrator's tools with everyone's")

    nowhere = box.run(PATH=plain, PARACOSM_SBIN=str(box.tmp / "empty"))
    assert rows(nowhere.stdout)[title] == "STOP"
    assert "Missing: useradd runuser." in nowhere.stdout

    found = box.run(PATH=plain, PARACOSM_SBIN=f"{box.tmp / 'empty'} {kept}")
    assert rows(found.stdout)[title] == "ok"
    assert "systemctl, useradd, runuser" in found.stdout


def test_a_missing_tool_is_named(box: Box) -> None:
    """Hidden from the script, not removed: the look itself needs none of these."""
    needed = "for tool in systemctl useradd runuser"
    script = SCRIPT.read_text().replace(f"{needed};", f"{needed} no-such-tool;")
    assert "no-such-tool" in script
    done = subprocess.run(
        ["bash", "-s", "--", "--root", str(box.root), "--offline"],
        input=script, capture_output=True, text=True, timeout=120, check=False, cwd=box.scratch,
        env={**os.environ, "PATH": f"{box.bin}{os.pathsep}{os.environ['PATH']}",
             "STATE": str(box.state), "PARACOSM_ARCHIVE": f"file://{box.archive}"},
    )  # fmt: skip

    assert done.returncode == 1
    assert "Missing: no-such-tool." in done.stdout


# -- doing --------------------------------------------------------------------------------------


def test_apply_does_what_is_left_and_a_second_apply_finds_nothing_to_do(box: Box) -> None:
    first = box.run("--apply", "--cheap")

    assert first.returncode == 0, first.stdout + first.stderr
    assert "Doing what is left (7 of 10 steps)" in first.stdout
    # start.sh is handed the same choices, and nothing it was not given.
    assert box.started == [f"--root {box.root} --cheap"]
    assert "Looking again, now that it is done:" in first.stdout
    assert "9 of 10 steps are done, 1 could not be seen from here: nothing is left." in first.stdout
    after = first.stdout.split("Looking again")[1]
    stand = rows(after)
    assert stand.pop(NETWORK) == "?"  # these runs do not look at the network
    assert set(stand.values()) == {"ok"} and len(stand) == 9
    assert f"version {NEW[:7]}: the newest pushed" in after
    assert "Running since Mon 2026-12-14 18:00:00 UTC" in after

    before = box.everything()
    second = box.run("--apply", "--cheap")

    assert second.returncode == 0, second.stdout + second.stderr
    assert "there is nothing left to do. Nothing was changed." in second.stdout
    assert len(box.started) == 1  # start.sh was not run again
    assert box.everything() == before
    assert not (box.state / "systemctl.log").exists()  # and the game was not restarted

    look = box.run()
    assert look.returncode == 0
    assert "there is nothing for --apply to do" in look.stdout
    assert "paracosm report" in look.stdout


def test_no_key_is_ever_shown(box: Box) -> None:
    assert box.run("--apply").returncode == 0

    said = box.run().stdout + box.run("--apply").stdout

    assert "Both are saved in" in said
    assert "nobody-should-see" not in said


def test_a_newer_version_is_the_one_thing_left_to_do(box: Box) -> None:
    download(box.archive, OLD)
    assert box.run("--apply", VERSION_FETCHED=OLD).returncode == 0
    download(box.archive, NEW)  # and then something newer is pushed

    look = box.run()

    stand = rows(look.stdout)
    assert stand.pop("The game's files") == "to do"
    assert stand.pop(NETWORK) == "?"
    assert set(stand.values()) == {"ok"}
    assert f"is version {OLD[:7]}; the newest pushed is {NEW[:7]}" in look.stdout
    assert "Stories, keys and settings are not touched." in look.stdout
    assert "8 of 10 steps are done, 1 is left, 1 could not be seen from here." in look.stdout
    # Nothing has to be made ready for an update: the keys are there.
    assert "@BotFather" not in look.stdout

    done = box.run("--apply")

    assert done.returncode == 0 and len(box.started) == 2
    assert "nothing is left." in done.stdout


def test_a_copy_an_older_installer_left_is_brought_up_to_date(box: Box) -> None:
    assert box.run("--apply", VERSION_FETCHED="").returncode == 1  # no version written down

    look = box.run()

    assert rows(look.stdout)["The game's files"] == "to do"
    assert "which version is not written down" in look.stdout
    assert f"--apply brings it to {NEW[:7]}" in look.stdout


def test_a_game_that_is_not_running_is_started(box: Box) -> None:
    assert box.run("--apply").returncode == 0
    (box.state / "active-paracosm").unlink()

    look = box.run()

    assert rows(look.stdout)[SERVICE] == "to do"
    assert "Installed, and not running (systemd says: inactive)." in look.stdout

    assert box.run("--apply").returncode == 0
    assert len(box.started) == 2


def test_a_missing_starter_story_is_counted(box: Box) -> None:
    assert box.run("--apply").returncode == 0
    shutil.rmtree(box.root / "srv" / "paracosm" / "worlds" / "silent-bell")

    look = box.run()

    assert rows(look.stdout)["The starter stories' hidden plans"] == "to do"
    assert "7 of 8 are written. --apply writes the rest (about 15 cents on your" in look.stdout


def test_the_look_and_the_installer_say_the_same_cost_for_the_same_number_of_stories() -> None:
    """Each says what the plans will cost before it is spent, one in shell and one in
    Python. They are reckoned the same way, from what the top writer costs for one."""
    from paracosm.admin.setup import PLAN_USD, plans_cost

    script = (REPO / "private-test.sh").read_text(encoding="utf-8")
    start = script.index("plans_cost() {")
    function = script[start : script.index("\n}\n", start) + 3]
    assert f"cents=$(( $1 * {round(PLAN_USD * 100)} ))" in function

    def looks(count: int, cheap: int = 0) -> str:
        said = subprocess.run(
            ["bash", "-c", f"CHEAP={cheap}\n{function}\nplans_cost {count}"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
        return said

    for count in range(1, 13):
        assert looks(count) == f"{plans_cost(count)} on your OpenRouter key", count
    assert [plans_cost(count) for count in (1, 2, 6, 8, 12)] == [
        "about 15 cents", "about 30 cents", "about $1", "about $1.30", "about $1.90",
    ]  # fmt: skip
    assert plans_cost(8, cheap=True) == "about a cent"
    assert looks(8, cheap=1) == "about a cent, with --cheap"


def test_plans_from_an_older_version_of_the_game_are_written_again(box: Box) -> None:
    """A plan still plays after an update, but what the update fixed in how a story is
    planned is not in it. The look says so, and what writing them again costs."""
    assert box.run("--apply").returncode == 0
    worlds = box.root / "srv" / "paracosm" / "worlds"
    (worlds / "silent-bell" / "plan-meta.json").write_text('{"model": "m", "version": 1}')
    (worlds / "karrow-ford" / "plan-meta.json").unlink()  # written before plans had a version

    look = box.run()

    assert rows(look.stdout)["The starter stories' hidden plans"] == "to do"
    assert "All 8 are written, 2 of them for an older version of the game." in look.stdout
    # What it says writing them costs is for the two, at about 16 cents a story.
    assert "(about 30 cents on your OpenRouter key; about a minute)" in look.stdout
    assert "A story already begun keeps the plan it began with." in look.stdout
    cheap = box.run("--cheap")
    assert "about a cent, with --cheap" in cheap.stdout

    assert box.run("--apply").returncode == 0  # the installer writes them again
    assert rows(box.run().stdout)["The starter stories' hidden plans"] == "ok"


def test_the_script_and_the_game_agree_on_what_a_plan_must_hold() -> None:
    assert f"\nPLAN_VERSION={PLAN_VERSION}\n" in SCRIPT.read_text()


@pytest.mark.skipif(os.geteuid() == 0, reason="the administrator can read everything")
def test_what_only_the_game_can_read_is_said_to_be_unseen_not_missing(box: Box) -> None:
    assert box.run("--apply").returncode == 0
    (box.root / "srv" / "paracosm").chmod(0)
    (box.root / "etc" / "paracosm" / "env").chmod(0)
    try:
        look = box.run()
    finally:
        (box.root / "srv" / "paracosm").chmod(stat.S_IRWXU)

    stand = rows(look.stdout)
    assert stand["The starter stories' hidden plans"] == "?"
    assert stand["The two keys: a bot token and an OpenRouter key"] == "ok"
    assert "which only the game can read" in look.stdout
    assert "2 could not be seen from here" in look.stdout
    assert "there is nothing for --apply to do" in look.stdout


def test_what_apply_cannot_do_is_said_and_nothing_is_run(box: Box) -> None:
    """Settings that name no owner are the owner's to put right: setup never rewrites them."""
    config = box.root / "etc" / "paracosm" / "paracosm.toml"
    config.parent.mkdir(parents=True)
    config.write_text('env = "staging"\n')

    look = box.run()
    assert look.returncode == 1
    assert rows(look.stdout)["The settings, with you as the owner"] == "STOP"
    assert "names no owner" in look.stdout

    done = box.run("--apply")
    assert done.returncode == 1
    assert "Nothing was changed. Put right what says STOP above" in done.stdout
    assert box.started == []


def test_a_start_that_stops_half_way_says_how_to_carry_on(box: Box) -> None:
    (box.state / "start-fails").touch()

    done = box.run("--apply")

    assert done.returncode == 1
    assert "Setup stopped while checking the keys." in done.stdout
    assert "It stopped before the end" in done.stdout
    assert "private-test.sh | bash -s -- --apply" in done.stdout
    assert "Looking again" not in done.stdout


def test_a_start_sh_that_arrives_cut_short_is_not_run(box: Box) -> None:
    whole = box.start.read_text()
    box.start.write_text(whole[: len(whole) // 2])

    done = box.run("--apply")

    assert done.returncode == 1
    assert "start.sh could not be fetched whole" in done.stdout
    assert box.started == []
    assert not (box.root / "opt").exists()


def test_in_a_folder_of_your_own_apply_starts_the_game(box: Box) -> None:
    base = box.tmp / "me"
    where = ("--layout", "home", "--base", str(base))

    box.command("pgrep", "#!/bin/sh\nexit 1\n")
    assert rows(box.run(layout=where).stdout)["The game, running in a terminal"] == "to do"

    # In a terminal the real start.sh becomes the game, and comes back when the game is
    # stopped with Ctrl+C. So the script that started it looks again at a game that has
    # stopped: it used to call that a step left undone, and end as if something had failed.
    done = box.run("--apply", "--foreground", layout=where)

    assert done.returncode == 0, done.stdout + done.stderr
    assert box.started == [f"--layout home --base {base} --foreground"]
    assert "The game has stopped. Looking again at what is set up:" in done.stdout
    again = done.stdout.split("Looking again at what is set up:")[1]
    assert rows(again)["The game, running in a terminal"] == "ok"
    assert "It ran in this window until it was stopped." in again
    assert "It is set up, and it is not running now" in again
    assert "--apply --foreground" in again.split("To start it again:")[1]
    assert "Not every step shows as done" not in done.stdout

    # Run again with nothing changed, it is one step to do: the game is started once more.
    stand = rows(box.run(layout=where).stdout)
    assert stand["The game, running in a terminal"] == "to do"
    # (The network is not looked at in these tests: that step shows as unseen.)
    assert [mark for mark in stand.values() if mark not in ("ok", "?")] == ["to do"]


def test_a_game_running_in_another_window_is_seen(box: Box) -> None:
    base = box.tmp / "me"
    where = ("--layout", "home", "--base", str(base))
    box.run("--apply", "--foreground", layout=where)
    box.command("pgrep", "#!/bin/sh\necho 4242\n")

    done = box.run(layout=where)

    assert "It is running now (process 4242)." in done.stdout
    assert "there is nothing for --apply to do" in done.stdout


# -- the network --------------------------------------------------------------------------------


class Answers(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(404)  # a refusal is an answer: the machine got there
        self.end_headers()

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def answering() -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def online(box: Box, *args: str, **env: str) -> Any:
    """The same run with the network looked at: the script's own probes, pointed here."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PARACOSM_")}
    return subprocess.run(
        ["bash", "-s", "--", "--root", str(box.root), *args],
        input=SCRIPT.read_text(), capture_output=True, text=True, timeout=120, check=False,
        cwd=box.scratch,
        env={**clean, "PATH": f"{box.bin}{os.pathsep}{clean.get('PATH', '')}",
             "STATE": str(box.state), "PARACOSM_ARCHIVE": f"file://{box.archive}",
             "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", **env},
    )  # fmt: skip


@pytest.mark.skipif(shutil.which("curl") is None, reason="no curl here")
def test_a_machine_that_reaches_everything_is_told_so(box: Box, answering: str) -> None:
    done = online(box, "--telegram-api", answering, PARACOSM_MODELS_URL=f"{answering}/models")

    assert done.returncode == 0, done.stdout + done.stderr
    assert rows(done.stdout)[NETWORK] == "ok"
    assert "nothing has to be opened to the outside" in done.stdout


@pytest.mark.skipif(shutil.which("curl") is None, reason="no curl here")
def test_a_service_that_cannot_be_reached_is_named_and_stops_the_look(
    box: Box, answering: str
) -> None:
    nowhere = "http://127.0.0.1:9"  # nothing listens there

    done = online(box, "--telegram-api", answering, PARACOSM_MODELS_URL=nowhere)

    assert done.returncode == 1
    assert rows(done.stdout)[NETWORK] == "STOP"
    assert "cannot reach: OpenRouter (openrouter.ai)." in done.stdout
    assert "Telegram (" not in done.stdout

    done = online(box, "--telegram-api", nowhere, "--apply", PARACOSM_MODELS_URL=answering)

    assert done.returncode == 1
    assert "cannot reach: Telegram (127.0.0.1:9)." in done.stdout
    assert "Nothing was changed." in done.stdout
    assert box.started == []


# -- the script itself ----------------------------------------------------------------------------


def test_the_script_explains_itself_and_refuses_what_it_does_not_know(box: Box) -> None:
    told = box.run("--help")
    assert told.returncode == 0 and "--apply" in told.stdout and "Nothing is changed" in told.stdout
    unknown = box.run("--frobnicate")
    assert unknown.returncode == 2 and "do not know the option" in unknown.stdout


def test_the_two_scripts_agree_on_where_the_game_is_and_which_python_will_do() -> None:
    """One finds what the other will use: the same repository and branch, the same order of
    Pythons, the same parts a Python must have."""
    mine, starts = SCRIPT.read_text(), (REPO / "start.sh").read_text()
    for line in (
        'REPO="${PARACOSM_REPO:-thesubtleforces/paracosm}"',
        'BRANCH="${PARACOSM_BRANCH:-claude/practical-euler-fhbdi8}"',
        'NEEDED_MODULES="sqlite3, ssl, tomllib, json, hashlib, getpass"',
    ):
        assert line in mine and line in starts
    pythons = next(line for line in mine.splitlines() if line.startswith("PYTHONS="))
    assert "/usr/bin/python3 /usr/bin/python3.13" in pythons and pythons in starts
    # The first lines of the script are the two commands a person pastes.
    head = mine.split("set -u")[0]
    assert "private-test.sh | bash\n" in head
    assert "private-test.sh | bash -s -- --apply\n" in head


def test_from_a_working_copy_it_looks_at_that_copy(tmp_path: Path) -> None:
    """Run from a checkout, it would install that checkout, and says so."""
    copy = tmp_path / "copy"
    (copy / "engine" / "src" / "paracosm").mkdir(parents=True)
    (copy / ".git").mkdir()
    shutil.copy2(SCRIPT, copy / "private-test.sh")
    (copy / "start.sh").write_text('#!/bin/sh\necho started from the copy: "$@"\n')
    root = tmp_path / "root"

    look = subprocess.run(
        ["bash", str(copy / "private-test.sh"), "--root", str(root), "--offline"],
        capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip

    assert look.returncode == 0, look.stdout + look.stderr
    assert f"the working copy in {copy}" in look.stdout
    assert f"bash {copy}/private-test.sh --apply" in look.stdout
    assert not root.exists()
