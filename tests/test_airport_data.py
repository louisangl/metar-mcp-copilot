"""Tests for the airport-data MCP server and the OurAirports loader (offline fixtures)."""

from __future__ import annotations

from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.common import airports
from metar_copilot.mcp_servers.airport_data.server import (
    find_airport,
    get_airport,
    list_runways,
    nearest_airports,
)

pytestmark = pytest.mark.usefixtures("ourairports")

FIXTURES = Path(__file__).parent / "fixtures" / "ourairports"


async def test_get_airport_by_icao_includes_runway_summary():
    a = await get_airport("lfbo")
    assert a["name"] == "Toulouse-Blagnac Airport"
    assert a["iata"] == "TLS"
    assert a["runway_count"] == 2
    assert a["longest_runway_ft"] == 11483
    assert a["elevation_ft"] == 499


async def test_get_airport_by_iata():
    assert (await get_airport("MAD"))["ident"] == "LEMD"


async def test_get_airport_unknown_code_raises_tool_error():
    with pytest.raises(ToolError, match="Unknown airport code"):
        await get_airport("ZZZZ")


@pytest.mark.parametrize(
    ("query", "expected"),
    [("Toulouse", "LFBO"), ("barajas", "LEMD"), ("CDG", "LFPG"), ("Marrakech", "GMMX")],
)
async def test_find_airport(query: str, expected: str):
    results = await find_airport(query)
    assert results[0]["ident"] == expected


async def test_find_airport_ranks_scheduled_large_airports_first():
    results = await find_airport("Madrid")
    assert [r["ident"] for r in results][:2] == ["LEMD", "LETO"]


async def test_list_runways_longest_first():
    runways = await list_runways("LEMD")
    assert [r["length_ft"] for r in runways] == [14271, 13084, 11483, 11483]
    assert runways[0]["le_ident"] == "18R"
    assert runways[0]["hard_surface"] is True


async def test_nearest_airports_filters_by_type_and_distance():
    found = await nearest_airports(40.4934, -3.5722, max_results=10, max_distance_nm=150)
    idents = [a["ident"] for a in found]
    assert idents[0] == "LEMD"
    assert found[0]["distance_nm"] == 0.0
    assert "LELL" not in idents  # small airfield, and too far
    assert all(a["distance_nm"] <= 150 for a in found)
    distances = [a["distance_nm"] for a in found]
    assert distances == sorted(distances)


async def test_nearest_airports_include_small():
    found = await nearest_airports(41.52, 2.10, max_results=1, include_small=True)
    assert found[0]["ident"] == "LELL"


async def test_load_downloads_missing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, httpx_mock: HTTPXMock
):
    monkeypatch.setenv("METAR_COPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("METAR_COPILOT_OFFLINE")
    airports.reset_cache()
    for name in airports.FILES:
        httpx_mock.add_response(
            url=f"{airports.BASE_URL}/{name}", content=(FIXTURES / name).read_bytes()
        )
    db = await airports.load()
    assert db.require("LFBO").name == "Toulouse-Blagnac Airport"
    assert (tmp_path / "airports.csv").exists()


async def test_load_without_cache_and_download_failure_raises_tool_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, httpx_mock: HTTPXMock
):
    monkeypatch.setenv("METAR_COPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("METAR_COPILOT_OFFLINE")
    airports.reset_cache()
    httpx_mock.add_response(
        url=f"{airports.BASE_URL}/airports.csv", status_code=503, is_reusable=True
    )
    with pytest.raises(ToolError, match="Could not download OurAirports data"):
        await airports.load()
