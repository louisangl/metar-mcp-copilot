"""Tests for the metar-taf MCP server.

These tests use pytest-httpx to mock the upstream aviationweather.gov API,
so they run offline and deterministically.
"""

from __future__ import annotations

import re

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.mcp_servers.metar_taf.server import (
    check_landing_weather,
    get_metar,
    get_metar_decoded,
    get_taf,
    get_taf_decoded,
    get_weather_brief,
    mcp,
)

BASE = "https://aviationweather.gov/api/data"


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
    httpx_mock.add_response(
        url=f"{BASE}/metar?ids=LFBO&format=raw&hours=2", status_code=502, is_reusable=True
    )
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


METAR_JSON = re.compile(r"https://aviationweather\.gov/api/data/metar\?.*format=json.*")
TAF_JSON = re.compile(r"https://aviationweather\.gov/api/data/taf\?.*format=json.*")


async def test_get_weather_brief_two_requests_for_all_stations(
    httpx_mock: HTTPXMock, ourairports: None
):
    httpx_mock.add_response(
        url=METAR_JSON,
        json=[
            {
                "icaoId": "LFBO",
                "name": "Toulouse/Blagnac Arpt, OC, FR",
                "rawOb": "LFBO 221200Z 32008KT 9999 BKN016 18/06 Q1023",
                "fltCat": "MVFR",
                "visib": "6+",
                "clouds": [{"cover": "BKN", "base": 1600}],
            },
            {"icaoId": "LEMD", "rawOb": "LEMD 221230Z 22010KT CAVOK 22/05 Q1018", "visib": "6+"},
        ],
    )
    httpx_mock.add_response(
        url=TAF_JSON,
        json=[
            {
                "icaoId": "LFBO",
                "name": "Toulouse/Blagnac Arpt",
                "rawTAF": "TAF LFBO 221100Z 2212/2312 24010KT 9999 -RA BKN012",
                "fcsts": [
                    {
                        "timeFrom": 1771761600,
                        "timeTo": 1771848000,
                        "wdir": 240,
                        "wspd": 10,
                        "visib": "6+",
                        "wxString": "-RA",
                        "clouds": [{"cover": "BKN", "base": 1200}],
                    }
                ],
            }
        ],
    )

    brief = await get_weather_brief(["LFBO", " lemd "])
    assert list(brief) == ["LFBO", "lemd"]
    assert brief["LFBO"] == {
        "icao": "LFBO",
        "name": "Toulouse/Blagnac Arpt, OC, FR",
        "now": {
            "metar": "LFBO 221200Z 32008KT 9999 BKN016 18/06 Q1023",
            "flight_category": "MVFR",
            "visibility_m": 9999,
            "ceiling_ft": 1600,
            "weather": None,
        },
        "forecast": [
            "22 Feb 12:00 to 23 Feb 12:00 UTC: wind 240° 10 kt, visibility 10 km or more, "
            "ceiling 1200 ft, light rain"
        ],
    }
    assert brief["lemd"]["icao"] == "LEMD" and brief["lemd"]["now"]["ceiling_ft"] is None
    assert brief["lemd"]["forecast"] == "not available"
    ids = {r.url.params["ids"] for r in httpx_mock.get_requests()}
    assert ids == {"LFBO,LEMD"}


async def test_get_weather_brief_one_failing_source_keeps_the_other(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=METAR_JSON, status_code=503, is_reusable=True)
    period = {"timeFrom": 1771761600, "timeTo": 1771848000, "visib": 0.25, "wxString": "FG"}
    httpx_mock.add_response(
        url=TAF_JSON, json=[{"icaoId": "LFBO", "name": "Toulouse", "fcsts": [period]}]
    )
    brief = await get_weather_brief(["LFBO"])
    assert brief["LFBO"] == {
        "icao": "LFBO",
        "name": "Toulouse",
        "now": "error: aviationweather.gov request failed: HTTP 503",
        "forecast": ["22 Feb 12:00 to 23 Feb 12:00 UTC: visibility 400 m, brouillard (fog)"],
    }


async def test_get_weather_brief_reports_unknown_airport_inline(ourairports: None):
    brief = await get_weather_brief(["XX"])
    assert brief == {"XX": {"error": brief["XX"]["error"]}}
    assert brief["XX"]["error"].startswith("Unknown airport: 'XX'")


# ---------------------------------------------------------------------------
# check_landing_weather, on the recorded evening of 24 December 2026
# ---------------------------------------------------------------------------


async def test_landing_at_toulouse_that_evening(evening: None):
    # The agent used to answer "no", call BR fog, and quote 300-500 ft minima of its own.
    assert await check_landing_weather("TLS", "23:00") == {
        "airport": "LFBO",
        "name": "Toulouse/Blagnac Arpt",
        "time": "24 Dec 23:00 UTC",
        "verdict": "above minima, with a risk of going below",
        "forecast": [
            "main forecast: visibility 10 km or more, ceiling 500 ft: above minima",
            "at times, until 25 Dec 11:00 UTC: visibility 3000 m, ceiling 200 ft, "
            "brume (mist): right at the minima",
            "40 % chance, at times, until 25 Dec 10:00 UTC: visibility 400 m, sky obscured, "
            "brouillard (fog): below minima",
        ],
        "minima": "ceiling 200 ft, visibility 800 m "
        "(ILS CAT I, assumed: the approach chart decides)",
        "if_below": "a CAT II or III approach (equipped runway, trained crew), or an alternate",
        "observed": "24 Dec 21:00 UTC: visibility 5000 m, ceiling 200 ft, brume (mist): "
        "right at the minima",
        "taf_issued": "24 Dec 18:03 UTC",
    }


async def test_landing_with_the_minima_of_another_approach(evening: None):
    r = await check_landing_weather("LFBO", "23:00", min_ceiling_ft=550, min_visibility_m=1500)
    assert r["verdict"] == "below minima"  # the main forecast has a 500 ft ceiling
    assert r["minima"] == "ceiling 550 ft, visibility 1500 m"
    assert r["if_below"] == "an approach with lower minima, or an alternate"


async def test_landing_now_by_default_and_beyond_the_forecast(evening: None):
    assert (await check_landing_weather("LEMD"))["time"] == "24 Dec 21:10 UTC"
    late = await check_landing_weather("LEMD", "2026-12-27 10:00")
    assert late["verdict"] == "unknown"
    assert late["forecast"] == ["the TAF does not cover this time"]


async def test_landing_only_quotes_the_metar_when_it_is_soon(evening: None):
    # The agent read "CAVOK now" as the weather of the next morning.
    assert "observed" in await check_landing_weather("ORY", "23:10")
    assert "observed" not in await check_landing_weather("ORY", "23:11")
    assert "observed" not in await check_landing_weather("ORY", "2026-12-20 06:00")


async def test_landing_without_a_taf_or_a_metar(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=METAR_JSON, status_code=503, is_reusable=True)
    httpx_mock.add_response(url=TAF_JSON, status_code=204)
    r = await check_landing_weather("LFBO")
    assert r["verdict"] == "unknown" and r["forecast"] == ["TAF not available"]
    assert r["observed"] == "METAR error: aviationweather.gov request failed: HTTP 503"


async def test_landing_says_when_the_forecast_cannot_be_read(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=METAR_JSON, json=[])
    httpx_mock.add_response(url=TAF_JSON, status_code=503, is_reusable=True)
    r = await check_landing_weather("LFBO")
    assert (r["verdict"], r["name"], r["observed"]) == ("unknown", None, "METAR not available")
    assert r["forecast"] == ["TAF error: aviationweather.gov request failed: HTTP 503"]


async def test_brief_is_keyed_by_the_codes_given(evening: None):
    # With LFBO and LFPO as the only labels, the agent gave Orly's weather for "TLS".
    brief = await get_weather_brief(["TLS", "Paris-Orly"])
    assert [(k, e["icao"], e["now"]["flight_category"]) for k, e in brief.items()] == [
        ("TLS", "LFBO", "LIFR"),
        ("Paris-Orly", "LFPO", "VFR"),
    ]


async def test_taf_decoded_is_in_plain_words(evening: None):
    r = await get_taf_decoded("ORY")
    assert (r["icao"], r["name"], r["issued"]) == (
        "LFPO",
        "Paris/Orly Fld",
        "24 Dec 17:00 UTC",
    )
    # The agent read this one as "remains CAVOK through the morning".
    assert r["forecast"][1] == (
        "changing 24 Dec 19:00 to 21:00, then until 25 Dec 07:00 UTC: wind 220° 8 kt, "
        "visibility 10 km or more, ceiling 800 ft"
    )
    assert r["taf"].startswith("TAF LFPO 241700Z")
    assert "error" in await get_taf_decoded("LFZZ")


# ---------------------------------------------------------------------------
# Through the MCP protocol
# ---------------------------------------------------------------------------


async def test_tool_errors_reach_the_client_with_their_message(ourairports: None):
    # MCP SDK 2.x hides the message of any exception that is not a ToolError.
    async with Client(mcp) as client:
        result = await client.call_tool("get_metar", {"icao": "XX"})
    assert result.is_error
    text = " ".join(getattr(block, "text", "") for block in result.content)
    assert "Unknown airport: 'XX'" in text
