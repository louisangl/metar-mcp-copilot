"""Tests for the metar-taf MCP server.

These tests use pytest-httpx to mock the upstream aviationweather.gov API,
so they run offline and deterministically.
"""

from __future__ import annotations

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.common.icao import normalize_icao
from metar_copilot.mcp_servers.metar_taf.server import (
    get_metar,
    get_metar_decoded,
    get_taf,
    get_weather_brief,
    mcp,
)

BASE = "https://aviationweather.gov/api/data"


# ---------------------------------------------------------------------------
# normalize_icao
# ---------------------------------------------------------------------------


def test_normalize_icao_uppercases_and_strips():
    assert normalize_icao(" lfbo ") == "LFBO"


@pytest.mark.parametrize("bad", ["abc", "TOOLONG", "12!4", ""])
def test_normalize_icao_rejects_malformed(bad: str):
    with pytest.raises(ToolError, match="Invalid ICAO code"):
        normalize_icao(bad)


# ---------------------------------------------------------------------------
# get_metar
# ---------------------------------------------------------------------------


async def test_get_metar_returns_text(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2",
        text="LFBO 221200Z 32008KT 9999 FEW046 BKN200 18/06 Q1023 NOSIG",
    )
    result = await get_metar("lfbo")
    assert result.startswith("LFBO")
    assert "Q1023" in result


async def test_get_metar_empty_response_returns_explanation(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2",
        text="",
    )
    result = await get_metar("LFBO")
    assert "No METAR available" in result


async def test_get_metar_upstream_failure_raises_tool_error(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2", status_code=502)
    with pytest.raises(ToolError, match=r"aviationweather\.gov request failed"):
        await get_metar("LFBO")


# ---------------------------------------------------------------------------
# get_taf
# ---------------------------------------------------------------------------


async def test_get_taf_returns_text(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/taf?ids=LEMD&format=raw",
        text="TAF LEMD 221100Z 2212/2318 22010KT CAVOK BECMG 2218/2220 18005KT",
    )
    result = await get_taf("LEMD")
    assert "TAF LEMD" in result
    assert "CAVOK" in result


# ---------------------------------------------------------------------------
# get_metar_decoded
# ---------------------------------------------------------------------------


async def test_get_metar_decoded_returns_dict(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=json",
        json=[
            {
                "icaoId": "LFBO",
                "obsTime": 1709640000,
                "temp": 18.0,
                "dewp": 6.0,
                "wdir": 320,
                "wspd": 8,
                "altim": 1023,
                "visib": "6+",
                "clouds": [{"cover": "FEW", "base": 4600}, {"cover": "BKN", "base": 20000}],
                "rawOb": "LFBO 221200Z 32008KT 9999 FEW046 BKN200 18/06 Q1023",
            }
        ],
    )
    result = await get_metar_decoded("LFBO")
    assert result["icaoId"] == "LFBO"
    assert result["temp"] == 18.0
    # Derived fields in the units dispatchers use.
    assert result["visibility_m"] == 9999
    assert result["ceiling_ft"] == 20000


async def test_get_metar_decoded_empty_returns_error(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=json",
        json=[],
    )
    result = await get_metar_decoded("LFBO")
    assert "error" in result


async def test_get_metar_decoded_unknown_station_204_returns_error(httpx_mock: HTTPXMock):
    # aviationweather.gov answers 204 with an empty body for an unknown station.
    httpx_mock.add_response(url=f"{BASE}/metar?ids=ZZZZ&format=json", status_code=204)
    result = await get_metar_decoded("ZZZZ")
    assert result == {"error": "No METAR available for ZZZZ."}


# ---------------------------------------------------------------------------
# get_weather_brief
# ---------------------------------------------------------------------------


async def test_get_weather_brief_aggregates_multiple(httpx_mock: HTTPXMock):
    # 2 airports x 2 calls (METAR + TAF) = 4 mocks
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2",
        text="LFBO 221200Z 32008KT 9999 18/06 Q1023",
    )
    httpx_mock.add_response(
        url=f"{BASE}/taf?ids=LFBO&format=raw",
        text="TAF LFBO ...",
    )
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LEMD&format=raw&hours=2",
        text="LEMD 221230Z 22010KT CAVOK 22/05 Q1018",
    )
    httpx_mock.add_response(
        url=f"{BASE}/taf?ids=LEMD&format=raw",
        text="TAF LEMD ...",
    )

    brief = await get_weather_brief(["LFBO", "LEMD"])
    assert set(brief.keys()) == {"LFBO", "LEMD"}
    assert "Q1023" in brief["LFBO"]["metar"]
    assert "CAVOK" in brief["LEMD"]["metar"]


async def test_get_weather_brief_keys_by_normalized_icao(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2",
        text="LFBO 221200Z 32008KT 9999 18/06 Q1023",
    )
    httpx_mock.add_response(url=f"{BASE}/taf?ids=LFBO&format=raw", text="TAF LFBO ...")

    brief = await get_weather_brief([" lfbo "])
    assert list(brief.keys()) == ["LFBO"]
    assert "Q1023" in brief["LFBO"]["metar"]


async def test_get_weather_brief_reports_invalid_code_inline():
    brief = await get_weather_brief(["XX"])
    assert brief["XX"]["metar"].startswith("error: Invalid ICAO code")
    assert brief["XX"]["taf"].startswith("error: Invalid ICAO code")


# ---------------------------------------------------------------------------
# Through the MCP protocol
# ---------------------------------------------------------------------------


async def test_tool_errors_reach_the_client_with_their_message():
    # MCP SDK 2.x hides the message of any exception that is not a ToolError.
    async with Client(mcp) as client:
        result = await client.call_tool("get_metar", {"icao": "XX"})
    assert result.is_error
    text = " ".join(getattr(block, "text", "") for block in result.content)
    assert "Invalid ICAO code" in text
