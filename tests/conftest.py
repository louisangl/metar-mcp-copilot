"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from metar_copilot.common import airports, http

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "RETRY_DELAY_S", 0.0)


@pytest.fixture
def ourairports(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Point the airport database at the small OurAirports extract in tests/fixtures."""
    monkeypatch.setenv("METAR_COPILOT_DATA_DIR", str(FIXTURES / "ourairports"))
    monkeypatch.setenv("METAR_COPILOT_OFFLINE", "1")
    airports.reset_cache()
    yield
    airports.reset_cache()
