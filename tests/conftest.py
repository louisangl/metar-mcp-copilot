"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from metar_copilot.common import airports, http, replay

FIXTURES = Path(__file__).parent / "fixtures"
EVENING = Path(__file__).parent.parent / "examples" / "weather" / "2026-12-24-toulouse.json"


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "RETRY_DELAY_S", 0.0)


@pytest.fixture(autouse=True)
def ourairports(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The airport database is the small OurAirports extract in tests/fixtures.

    For every test: otherwise some pass only where the real one is already downloaded.
    """
    monkeypatch.setenv("METAR_COPILOT_DATA_DIR", str(FIXTURES / "ourairports"))
    monkeypatch.setenv("METAR_COPILOT_OFFLINE", "1")
    airports.reset_cache()
    yield
    airports.reset_cache()


@pytest.fixture
def evening(monkeypatch: pytest.MonkeyPatch, ourairports: None) -> None:
    """The recorded evening of 24 December 2026, 21:10 UTC: low cloud and mist at Toulouse."""
    monkeypatch.setenv(replay.VARIABLE, str(EVENING))
