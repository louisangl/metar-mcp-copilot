"""Tests for the airport-data MCP server and the OurAirports loader (offline fixtures)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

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
    with pytest.raises(ToolError, match="Unknown airport"):
        await get_airport("ZZZZ")


@pytest.mark.parametrize(
    ("text", "ident"),
    [
        ("LFBO", "LFBO"),
        (" lfbo ", "LFBO"),
        ("tls", "LFBO"),
        ("Toulouse", "LFBO"),
        ("TOULOUSE", "LFBO"),
        ("Madrid", "LEMD"),  # the airline airport, not the air bases around it
        ("Madrid-Barajas", "LEMD"),
        ("Paris CDG", "LFPG"),
        ("Orly", "LFPO"),  # four letters, but a name
        ("Barcelone", "LEBL"),  # OurAirports only has Barcelona
        ("saragosse", "LEZG"),
        ("FR-0167", "FR-0167"),
    ],
)
async def test_airports_are_found_by_code_or_clear_name(text: str, ident: str):
    assert (await airports.load()).require(text).ident == ident


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Paris", "'Paris' has several airports. Give a code: LFPG (Charles de Gaulle"),
        ("Toulous", "'Toulous' is not the name of an airline airport. Give a code: LFBO (Toul"),
        ("Mar", "Unknown airport: 'Mar'. Give its code"),  # not Marseille, nor Marrakesh
    ],
)
async def test_a_name_is_never_a_guess(text: str, problem: str):
    with pytest.raises(ToolError, match=re.escape(problem)):
        (await airports.load()).require(text)


def airport(ident: str, name: str, city: str, **fields: Any) -> airports.Airport:
    values = {"icao": ident, "iata": "", "type": "medium_airport", "scheduled_service": True}
    values |= {"lat": 0.0, "lon": 0.0, "elevation_ft": 0, "country": "", "region": ""}
    return airports.Airport(
        **{"ident": ident, "name": name, "municipality": city, **values, **fields}
    )


def test_names_that_once_gave_another_airport():
    db = airports.AirportDB(
        [
            airport("KAPF", "Naples Municipal Airport", "Naples"),
            airport("LIRN", "Naples International Airport", "Napoli"),
            airport("KMSY", "Louis Armstrong New Orleans International Airport", "New Orleans"),
            airport("LFOZ", "Orléans-Saint-Denis Airport", "Orléans", scheduled_service=False),
            airport("LTCS", "Sanliurfa GAP Airport", "Sanliurfa"),
            airport("AYGP", "Gusap Airport", "Gusap", iata="GAP"),
            airport("BR-1", "Tibagi Heliport", "Tibagi", icao="SION", type="heliport"),
            airport("LSGS", "Sion Airport", "Sion", scheduled_service=False),
            airport("VYPU", "Pauk Airport", "Pauk", iata="PAU", scheduled_service=False),
            airport("LFBP", "Pau Pyrénées Airport", "Pau"),
            airport("FR-1", "Cannes Heliport", "Cannes", type="heliport"),
        ],
        {},
    )
    assert db.require("Naples").ident == "LIRN"
    assert db.require("Pau").ident == db.require("PAU").ident == "LFBP"
    assert db.require("Sion").ident == "LSGS"
    assert db.require("GAP").ident == "AYGP"  # a code, written as one
    for name in ("Orléans", "Gap", "Cannes"):
        with pytest.raises(ToolError):
            db.require(name)


def test_saint_may_be_shortened():
    db = airports.AirportDB(
        [
            airport("LFLL", "Lyon Saint-Exupéry Airport", "Lyon"),
            airport("KSTL", "St. Louis Lambert International Airport", "St. Louis"),
        ],
        {},
    )
    for name in ("Lyon St Exupéry", "St-Exupéry", "Lyon Saint-Exupéry"):
        assert db.require(name).ident == "LFLL"
    assert db.require("St Louis").ident == db.require("Saint Louis").ident == "KSTL"


@pytest.mark.parametrize("text", ["", "  ", "?"])
async def test_no_name_is_not_every_airport(text: str):
    with pytest.raises(ToolError, match="No airport given"):
        (await airports.load()).require(text)


def test_nearest_across_the_date_line():
    db = airports.AirportDB(
        [airport("NFNA", "Nausori", "Suva", lat=-18.04, lon=178.56)], {}
    )  # fmt: skip
    ((found, distance),) = db.nearest(-18.0, -179.5, max_distance_nm=200)
    assert found.ident == "NFNA" and 100 < distance < 120
    assert db.nearest(-18.0, -170.0, max_distance_nm=200) == []


def test_city_names_point_to_one_or_several_codes():
    assert airports.CITIES["maurice"] == ["FIMP"]  # it was Maurice Bishop, in Grenada
    assert airports.CITIES["nagoya"][0] == "RJGG" and airports.CITIES["panama"][0] == "MPTO"
    assert airports.CITIES["geneve"] == ["LSGG"]
    assert airports.CITIES["londres"][:2] == ["EGLL", "EGKK"]
    codes = [code for idents in airports.CITIES.values() for code in idents]
    assert all(re.fullmatch(r"[A-Z]{4}", code) for code in codes)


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
