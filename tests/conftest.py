from pathlib import Path

import pytest

from flint.rules import parse_game

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def push():
    return parse_game((FIXTURES / "push.flint").read_text())


def _load(name):
    return parse_game((FIXTURES / f"{name}.flint").read_text())


@pytest.fixture
def rocks():
    return _load("rocks")


@pytest.fixture
def lamps():
    return _load("lamps")


@pytest.fixture
def both():
    return _load("both")


@pytest.fixture(autouse=True)
def _no_hosted_mind(monkeypatch):
    """Tests never reach the real hosted mind, whatever this machine is signed in to."""
    monkeypatch.setenv("FLINT_HOSTED", "off")
    monkeypatch.delenv("FLINT_TOKEN", raising=False)
