from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.store.db import MainDB


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def config(home: Path) -> Config:
    return load_config(None, home=home)


@pytest.fixture
def db(home: Path) -> Iterator[MainDB]:
    database = MainDB.at_home(home)
    yield database
    database.close()


@pytest.fixture
def services(config: Config, clock: FakeClock) -> Iterator[Services]:
    svc = build_services(config, clock)
    yield svc
    svc.close()
