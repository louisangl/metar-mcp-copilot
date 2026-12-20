"""Tests for the fuel-altn MCP server (offline: airport fixtures + mocked METARs)."""

from __future__ import annotations

import re

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.common import wx
from metar_copilot.mcp_servers.fuel_altn.server import (
    aircraft_profile,
    estimate_trip_fuel,
    find_alternates,
    list_aircraft_types,
)

pytestmark = pytest.mark.usefixtures("ourairports")

METAR_URL = re.compile(r"https://aviationweather\.gov/api/data/metar\?.*")


@pytest.mark.parametrize(
    ("name", "code"),
    [("A320", "A320"), ("a320neo", "A20N"), ("Boeing 737-800", "B738"), ("ATR 72", "AT76")],
)
def test_aircraft_profile_resolves_names_and_aliases(name: str, code: str):
    assert aircraft_profile(name).code == code


def test_aircraft_profile_unknown_type_lists_known_ones():
    with pytest.raises(ToolError, match=r"Unknown aircraft type 'Concorde'.*A320"):
        aircraft_profile("Concorde")


async def test_list_aircraft_types():
    types = {t["code"]: t for t in await list_aircraft_types()}
    assert types["A320"]["cruise_burn_kg_h"] == 2500


async def test_estimate_trip_fuel_lfbo_lemd():
    r = await estimate_trip_fuel("LFBO", "LEMD", "A320")
    assert r["great_circle_nm"] == pytest.approx(289.5, abs=0.5)
    assert r["est_flight_time_min"] == 56
    fuel = r["fuel_kg"]
    assert fuel["trip"] == pytest.approx(2314, abs=2)
    assert fuel["contingency"] == pytest.approx(0.05 * fuel["trip"], abs=1)
    assert fuel["final_reserve"] == 1250
    assert fuel["total_block"] == pytest.approx(
        sum(v for k, v in fuel.items() if k != "total_block"), abs=2
    )
    # Nearest civil airport around Madrid with a runway long enough for an A320.
    assert r["alternate"]["ident"] == "LESA"
    assert r["within_fuel_capacity"] is True
    assert r["co2_trip_kg"] == pytest.approx(fuel["trip"] * 3.16, rel=0.01)


async def test_estimate_trip_fuel_with_given_alternate_and_iata_codes():
    r = await estimate_trip_fuel("TLS", "MAD", "A320", alternate="ZAZ")
    assert r["alternate"] == {
        "ident": "LEZG",
        "name": "Zaragoza Airport",
        "selection": "given",
        "distance_nm": pytest.approx(134.4, abs=0.5),
    }


async def test_estimate_trip_fuel_unknown_airport():
    with pytest.raises(ToolError, match="Unknown airport code"):
        await estimate_trip_fuel("LFBO", "XXXX")


def test_weather_parsing_units():
    assert wx.visibility_m("6+") == 9999
    assert wx.visibility_m(0.5) == 805
    assert wx.visibility_m(None) is None
    clouds = [
        {"cover": "FEW", "base": 300},
        {"cover": "BKN", "base": 800},
        {"cover": "OVC", "base": 500},
    ]
    assert wx.ceiling_ft(clouds) == 500
    assert wx.ceiling_ft([{"cover": "SCT", "base": 200}]) is None


async def test_find_alternates_ranks_by_weather_then_distance(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=METAR_URL,
        json=[
            # Salamanca, nearest, but in fog: below minima.
            {
                "icaoId": "LESA",
                "visib": 0.25,
                "clouds": [{"cover": "OVC", "base": 200}],
                "fltCat": "LIFR",
                "rawOb": "LESA 201800Z 00000KT 0400 FG OVC002",
            },
            {
                "icaoId": "LEVD",
                "visib": "6+",
                "clouds": [{"cover": "BKN", "base": 2600}],
                "fltCat": "MVFR",
                "rawOb": "LEVD 201800Z 30020KT 9999 BKN026",
            },
            # LEZG: no METAR in the response.
            {"icaoId": "LEBB", "visib": "6+", "clouds": [], "fltCat": "VFR", "rawOb": "LEBB CAVOK"},
        ],
    )
    alts = await find_alternates("LEMD", "A320", max_results=4)
    assert [a["ident"] for a in alts] == ["LEVD", "LEBB", "LEZG", "LESA"]
    assert alts[0]["suitable"] is True and alts[0]["weather"]["ceiling_ft"] == 2600
    assert alts[2]["suitable"] is None
    assert alts[3]["suitable"] is False
    assert "ceiling 200 ft < 600 ft" in alts[3]["reason"]
    # One METAR request for all candidates.
    request = httpx_mock.get_requests()[0]
    assert request.url.params["ids"] == "LESA,LEVD,LEZG,LEBB"


async def test_find_alternates_long_runway_requirement_excludes_short_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=METAR_URL, json=[])
    alts = await find_alternates("LEMD", "B77W")  # needs 10,000 ft
    assert [a["ident"] for a in alts] == ["LEZG"]


async def test_find_alternates_upstream_failure(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=METAR_URL, status_code=500, is_reusable=True)
    with pytest.raises(ToolError, match=r"aviationweather\.gov request failed"):
        await find_alternates("LEMD")
