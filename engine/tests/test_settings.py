"""Changing one setting with one command, without touching anything else in the file."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

import pytest

from paracosm.admin import settings
from paracosm.admin.cli import main
from paracosm.config import load_config

AS_SETUP_WRITES_IT = (
    "# Paracosm's settings on this machine. Written by setup on 12 Dec 2026.\n"
    "# It is yours to edit: setup does not write to it again.\n\n"
    'env = "staging"\n'
    'home = "/srv/paracosm"\n\n'
    "[access]\n"
    'mode = "allowlist"          # only you, and whoever you let in with /invite\n'
    "owner_telegram_id = 4242\n\n"
    "[backup]\n"
    'dir = "/srv/paracosm-backups"\n'
)


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "paracosm.toml"
    path.write_text(AS_SETUP_WRITES_IT)
    os.chmod(path, 0o640)
    return path


def test_one_line_changes_and_every_other_line_is_as_it_was(file: Path) -> None:
    said = settings.apply(file, "access.mode", "open")
    assert said == 'mode = "open"   (under [access])'
    after = file.read_text()
    before_lines, after_lines = AS_SETUP_WRITES_IT.splitlines(), after.splitlines()
    changed = [(a, b) for a, b in zip(before_lines, after_lines, strict=True) if a != b]
    assert changed == [
        (
            'mode = "allowlist"          # only you, and whoever you let in with /invite',
            'mode = "open"  # only you, and whoever you let in with /invite',
        )
    ]
    assert load_config(file).access_mode == "open"
    assert file.stat().st_mode & 0o777 == 0o640  # as private as it was


def test_a_setting_not_yet_in_the_file_goes_under_its_own_heading(file: Path) -> None:
    settings.apply(file, "legal.terms_version", "2027-01")
    settings.apply(file, "legal.seller", "Lantern & Reed LLC")
    settings.apply(file, "access.pilot_plan", "resident")
    settings.apply(file, "workers", "48")
    settings.apply(file, "api.origins", '["https://play.example", "https://www.play.example"]')
    settings.apply(file, "storage.encrypted", "true")
    raw = tomllib.loads(file.read_text())
    assert raw["legal"] == {"terms_version": "2027-01", "seller": "Lantern & Reed LLC"}
    assert raw["access"] == {"mode": "allowlist", "owner_telegram_id": 4242,
                             "pilot_plan": "resident"}  # fmt: skip
    assert raw["workers"] == 48 and raw["storage"]["encrypted"] is True
    assert raw["api"]["origins"] == ["https://play.example", "https://www.play.example"]
    assert raw["backup"]["dir"] == "/srv/paracosm-backups" and raw["env"] == "staging"
    text = file.read_text()
    # The new line sits with its own section, not after the next one's heading.
    assert text.index("pilot_plan") < text.index("[backup]")
    assert text.index("workers = 48") < text.index("[access]")


def test_words_with_quotes_hashes_and_other_alphabets_are_kept_whole(file: Path) -> None:
    for words in ('Ада "Lantern" Co. # 1', "it's 100% ours", "a\\b", "true story", "7 Stars"):
        settings.apply(file, "maker.name", words)
        assert settings.read(file, "maker.name") == words
        assert load_config(file).section("maker")["name"] == words


def test_a_commented_example_becomes_the_setting_and_a_real_one_wins(tmp_path: Path) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text('[api]\n# port = 8787            # listens on this machine only\n'
                    '# site = "https://example.com"\n\n[links]\nterms = ""\n')  # fmt: skip
    settings.apply(path, "api.port", "8787")
    settings.apply(path, "api.site", "https://play.example")
    text = path.read_text()
    assert "port = 8787  # listens on this machine only" in text and "# port" not in text
    assert tomllib.loads(text)["api"] == {"port": 8787, "site": "https://play.example"}
    settings.apply(path, "api.port", "9000")
    assert text.count("port") == path.read_text().count("port")  # changed in place, not added


def test_what_the_game_could_not_start_with_is_refused_and_nothing_is_written(file: Path) -> None:
    for key, value, why in (
        ("access.mode", "ajar", "access.mode must be allowlist or open"),
        ("budgets.pilot", "-5", "non-negative"),
        ("switches.maintenance", "maybe", "true or false"),
        ("workers", "many", "invalid literal"),
    ):
        with pytest.raises(settings.Refused, match=why):
            settings.apply(file, key, value)
    assert file.read_text() == AS_SETUP_WRITES_IT
    assert not file.with_name(file.name + ".partial").exists()


def test_a_key_or_a_misspelt_name_is_refused_with_the_reason(file: Path) -> None:
    with pytest.raises(settings.Refused, match="keys do not go in the settings file"):
        settings.apply(file, "telegram.bot_token", "123:abc", new=True)
    with pytest.raises(settings.Refused, match=r"Did you mean legal.seller\?"):
        settings.apply(file, "access.seller", "Somebody")
    with pytest.raises(settings.Refused, match="not a setting's name"):
        settings.apply(file, "legal.seller.name", "x")
    with pytest.raises(settings.Refused, match="one setting at a time"):
        settings.apply(file, "maker.name", "{a = 1}")
    assert file.read_text() == AS_SETUP_WRITES_IT


def test_one_setting_puts_a_plan_or_a_single_purchase_on_sale(file: Path, tmp_path: Path) -> None:
    from paracosm.app import build_services
    from paracosm.billing.plans import CatalogueError, load_catalogue, on_sale

    shipped = load_catalogue()
    assert not shipped.products["chronicle"].enabled and not shipped.plans["architect"].enabled
    assert shipped.plans["resident"].enabled
    # The price list that ships is not touched: the maker's word is kept in their settings.
    assert settings.apply(file, "sell.chronicle", "true") == "chronicle = true   (under [sell])"
    settings.apply(file, "sell.architect", "true")
    svc = build_services(load_config(file, home=tmp_path / "home"))
    try:
        assert svc.catalogue.products["chronicle"].enabled
        assert svc.catalogue.plans["architect"].enabled
        assert not svc.catalogue.products["daypass"].enabled  # nothing else opened with them
        assert svc.catalogue.plans["architect"].stars == shipped.plans["architect"].stars
    finally:
        svc.close()
    # It closes the same way, and a plan can be taken off sale too.
    assert not on_sale(shipped, {"resident": False}).plans["resident"].enabled
    with pytest.raises(settings.Refused, match="true or false"):
        settings.apply(file, "sell.daypass", "soon")
    with pytest.raises(settings.Refused, match="no setting called sell.chronical"):
        settings.apply(file, "sell.chronical", "true")
    with pytest.raises(CatalogueError, match="nothing called hat"):
        on_sale(shipped, {"hat": True})


def test_settings_the_game_cannot_use_are_said_in_one_line_the_way_the_checker_says_it(
    file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Written by hand, past the command that would have refused it.
    file.write_text(file.read_text() + "\n[sell]\nhat = true\n")
    assert main(["--config", str(file), "--home", str(tmp_path / "home"), "doctor"]) == 2
    assert capsys.readouterr().err == (
        "FAIL  settings: sell.hat: the price list has nothing called hat\n"
    )
    file.write_text(AS_SETUP_WRITES_IT.replace('"allowlist"', '"ajar"'))
    assert main(["--config", str(file), "--home", str(tmp_path / "home"), "budget"]) == 2
    assert capsys.readouterr().err.startswith("FAIL  settings: access.mode must be")


def test_the_last_change_can_be_put_back(file: Path) -> None:
    settings.apply(file, "access.mode", "open")
    assert settings.put_back(file) is True
    assert file.read_text() == AS_SETUP_WRITES_IT
    assert settings.put_back(file) is False  # there is one step back, not a history


def test_every_setting_the_example_names_can_be_listed_and_set(file: Path) -> None:
    names = settings.known()
    for name in ("access.mode", "legal.terms_version", "legal.seller", "links.terms",
                 "maker.name", "api.port", "api.site", "api.origins", "workers",
                 "limits.new_players_per_day", "backup.age_recipient"):  # fmt: skip
        assert name in names, name
    assert "payments cannot be switched on without it" in names["legal.seller"]
    listed = settings.listing(file)
    assert 'access.mode                  "allowlist"' in listed and "legal.seller" in listed


def test_the_command_changes_reads_lists_and_undoes(
    file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--config", str(file)]
    assert main([*base, "set", "legal.terms_version", "2027-01"]) == 0
    assert 'terms_version = "2027-01"' in capsys.readouterr().out
    assert main([*base, "set", "legal.terms_version"]) == 0
    assert capsys.readouterr().out.strip() == '"2027-01"'
    assert main([*base, "set", "maker.name", "Ada", "of", "the", "Lamp", "Road"]) == 0
    assert settings.read(file, "maker.name") == "Ada of the Lamp Road"
    capsys.readouterr()
    assert main([*base, "set"]) == 0 and "legal.terms_version" in capsys.readouterr().out
    assert main([*base, "set", "access.mode", "ajar"]) == 1
    assert "not changed: access.mode must be allowlist or open" in capsys.readouterr().err
    assert main([*base, "set", "--undo"]) == 0
    assert settings.read(file, "maker.name") is None
    # No database was made by any of it: the settings file is all this command touches.
    assert sorted(p.name for p in file.parent.iterdir()) == ["paracosm.toml"]
