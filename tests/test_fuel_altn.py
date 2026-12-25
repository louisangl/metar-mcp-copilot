"""Tests for the fuel-altn MCP server (offline: airport fixtures + mocked METARs)."""

from __future__ import annotations

from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.common import landing, replay, taf, wx
from metar_copilot.common.geo import compass
from metar_copilot.mcp_servers.fuel_altn.server import (
    aircraft_profile,
    estimate_trip_fuel,
    find_alternates,
    list_aircraft_types,
    prepare_flight,
)

pytestmark = pytest.mark.usefixtures("ourairports")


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
    assert r["fuel_capacity_kg"] == 18700
    assert r["co2_trip_kg"] == pytest.approx(fuel["trip"] * 3.16, rel=0.01)


async def test_estimate_trip_fuel_with_given_alternate_and_iata_codes():
    r = await estimate_trip_fuel("TLS", "MAD", "A320", alternate="ZAZ")
    assert r["alternate"] == {
        "ident": "LEZG",
        "name": "Zaragoza Airport",
        "selection": "given",
        "distance_nm": pytest.approx(134.4, abs=0.5),
        "flight_time_min": 34,
    }


async def test_estimate_trip_fuel_unknown_airport():
    with pytest.raises(ToolError, match="Unknown airport"):
        await estimate_trip_fuel("LFBO", "XXXX")


async def test_prepare_flight_reads_each_forecast_at_the_right_time(evening: None):
    # "TLS ORY 6am 25/12 A350": left to combine the tools itself, the agent announced a clear
    # sky at Orly, where the TAF gives a ceiling of 800 ft until 07:00.
    r = await prepare_flight("TLS", "ORY", "2026-12-25 06:00", aircraft_type="A350")
    assert (r["aircraft"], r["distance_nm"], r["flight_time_min"]) == ("Airbus A350-900", 309.0, 55)
    departure, destination, alternate = r["departure"], r["destination"], r["alternate"]
    assert (departure["airport"], departure["time"]) == ("LFBO", "25 Dec 06:00 UTC")
    assert departure["verdict"] == "above minima, with a risk of going below"
    assert departure["forecast"][-1].startswith("40 % chance, at times") and "(fog)" in str(
        departure
    )
    assert (destination["airport"], destination["time"]) == ("LFPO", "25 Dec 06:55 UTC")
    assert destination["verdict"] == "above minima"
    assert "ceiling 800 ft" in destination["forecast"][0]
    assert "observed" not in destination  # the METAR of the evening before
    assert (alternate["airport"], alternate["time"]) == ("LFPG", "25 Dec 07:12 UTC")
    # Good enough to land, not to be chosen as an alternate: a 400 ft ceiling at times.
    assert alternate["verdict"] == "at times below minima"
    assert alternate["minima"].startswith("ceiling 600 ft, visibility 1500 m")
    assert r["fuel_kg"]["total_block"] == 10552 and r["within_fuel_capacity"] is True


async def test_prepare_flight_from_the_arrival_time(evening: None):
    r = await prepare_flight("LEMD", "LFBO", arrival_utc="23:00")
    assert r["departure"]["time"] == "24 Dec 22:04 UTC"
    assert r["destination"]["time"] == "24 Dec 23:00 UTC"
    # Asked in the evening for a long flight, "arrives at 23:00" is tomorrow.
    long = await prepare_flight("LEMD", "GMMX", arrival_utc="21:30")
    assert long["destination"]["time"] == "25 Dec 21:30 UTC"


async def test_prepare_flight_refuses_two_times_that_do_not_agree(evening: None):
    # For "TLS ORY 6am", the agent added an arrival at 08:00, and the flight left at 07:05.
    with pytest.raises(ToolError, match="58 min: leaving at 25 Dec 06:00 it does not arrive at"):
        await prepare_flight("TLS", "ORY", "2026-12-25 06:00", "2026-12-25 08:00")
    r = await prepare_flight("TLS", "ORY", "2026-12-25 06:00", "2026-12-25 07:00")
    assert r["destination"]["time"] == "25 Dec 07:00 UTC"


async def test_prepare_flight_wants_an_alternate_with_a_runway_long_enough(evening: None):
    # Bilbao, 8,530 ft, is nearer than Zaragoza.
    a320 = await prepare_flight("LEMD", "LFBD", arrival_utc="23:00")
    b777 = await prepare_flight("LEMD", "LFBD", arrival_utc="23:00", aircraft_type="B777")
    assert (a320["alternate"]["airport"], b777["alternate"]["airport"]) == ("LEBB", "LEZG")


@pytest.mark.parametrize(
    ("near", "far"),
    [(taf.RISK, taf.ABOVE), (taf.AT_TIMES, taf.RISK), (taf.BELOW, taf.UNKNOWN)],
)
async def test_a_better_forecast_beats_a_nearer_airport(
    evening: None, monkeypatch: pytest.MonkeyPatch, near: str, far: str
):
    def judge(code: str, *_: Any) -> dict[str, Any]:
        return {"airport": code, "verdict": near if code == "LESA" else far}

    monkeypatch.setattr(landing, "judge", judge)
    alts = (await find_alternates("LEMD"))["alternates"]
    assert [a["airport"] for a in alts] == ["LEVD", "LEZG", "LEBB", "LESA"]


def test_the_metar_is_compared_with_the_same_minima():
    metar = {"obsTime": replay.now().timestamp(), "visib": 0.62, "clouds": [], "cover": "CAVOK"}
    for minima, status in [((200, 800), "above minima"), (landing.ALTERNATE, "below minima")]:
        r = landing.judge("LFBO", metar, "not available", replay.now(), *minima)
        assert r["observed"].endswith(status)


async def test_prepare_flight_takes_an_alternate_further_away_for_its_weather(evening: None):
    r = await prepare_flight("TLS", "MAD", arrival_utc="2026-12-25 03:00")
    assert (r["alternate"]["airport"], r["alternate"]["verdict"]) == ("LEZG", "above minima")
    assert r["nearer_but_not_chosen"] == [
        "LESA (Salamanca Airport): below minima",
        "LEVD (Valladolid Airport): below minima",
    ]
    nearest = await estimate_trip_fuel("TLS", "MAD")
    assert r["fuel_kg"]["alternate"] > nearest["fuel_kg"]["alternate"]


async def test_prepare_flight_says_when_there_is_no_alternate(evening: None):
    r = await prepare_flight("LEMD", "GMMX", "23:00")
    assert r["alternate"] == {
        "airport": None,
        "note": "none found within 300 nm: the fuel assumes one 200 nm away",
    }
    assert r["nearer_but_not_chosen"] == []


async def test_prepare_flight_leaves_now_by_default_and_survives_a_weather_outage(
    httpx_mock: HTTPXMock,
):
    httpx_mock.add_response(status_code=503, is_reusable=True)
    r = await prepare_flight("LFBO", "LEMD")
    assert {r[stop]["verdict"] for stop in ("departure", "destination", "alternate")} == {"unknown"}
    assert "HTTP 503" in r["departure"]["observed"]
    assert r["fuel_kg"]["trip"] == pytest.approx(2314, abs=2)


async def test_prepare_flight_rejects_what_it_does_not_know():
    with pytest.raises(ToolError, match="Unknown airport"):
        await prepare_flight("LFBO", "XXXX")
    with pytest.raises(ToolError, match="Invalid time"):
        await prepare_flight("LFBO", "LEMD", "tomorrow morning")


@pytest.mark.parametrize(
    ("bearing", "direction"),
    [(0, "north"), (22, "north"), (23, "northeast"), (121, "southeast"), (246, "southwest"),
     (260, "west"), (337, "northwest"), (338, "north"), (359.9, "north")],
)  # fmt: skip
def test_compass(bearing: float, direction: str):
    assert compass(bearing) == direction


def test_weather_parsing_units():
    assert wx.visibility_m("6+") == 9999
    assert wx.visibility_m(0.5) == 800
    assert wx.visibility_m(None) is None
    clouds = [
        {"cover": "FEW", "base": 300},
        {"cover": "BKN", "base": 800},
        {"cover": "OVC", "base": 500},
    ]
    assert wx.ceiling_ft(clouds) == 500
    assert wx.ceiling_ft([{"cover": "SCT", "base": 200}]) is None


async def test_find_alternates_ranks_by_forecast_then_distance(evening: None):
    # Salamanca and Valladolid are nearer, but in fog when the flight would get there.
    r = await find_alternates("Madrid", arrival_utc="2026-12-25 03:00")
    assert (r["destination"], r["arrival"]) == ("LEMD", "25 Dec 03:00 UTC")
    assert r["minima"] == "ceiling 600 ft, visibility 1500 m (simplified, for an alternate)"
    alts = r["alternates"]
    assert [(a["airport"], a["verdict"]) for a in alts] == [
        ("LEZG", "above minima"),
        ("LEBB", "above minima"),
        ("LESA", "below minima"),
        ("LEVD", "below minima"),
    ]
    assert (alts[0]["name"], alts[0]["time"]) == ("Zaragoza Airport", "25 Dec 03:34 UTC")
    assert (alts[0]["distance_nm"], alts[0]["direction"]) == (134.4, "northeast")
    assert alts[3]["direction"] == "northwest"
    assert "ceiling 100 ft" in alts[3]["forecast"][0]


@pytest.mark.parametrize(
    ("minima", "verdict"),
    [({}, "at times below minima"), ({"min_ceiling_ft": 200, "min_visibility_m": 800}, "above minima")],
)  # fmt: skip
async def test_an_alternate_needs_more_than_landing_minima(
    evening: None, minima: dict[str, int], verdict: str
):
    r = await find_alternates("LFPO", arrival_utc="2026-12-25 06:55", **minima)
    assert [(a["airport"], a["verdict"]) for a in r["alternates"]] == [("LFPG", verdict)]


async def test_find_alternates_reads_all_the_weather_in_two_requests(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json=[], is_reusable=True)
    alts = (await find_alternates("LEMD", "A320", max_results=3))["alternates"]
    assert [a["airport"] for a in alts] == ["LESA", "LEVD", "LEZG"]  # all unknown: by distance
    assert alts[0]["forecast"] == ["TAF not available"]
    requests = httpx_mock.get_requests()
    assert sorted(r.url.path.rsplit("/", 1)[-1] for r in requests) == ["metar", "taf"]
    assert {r.url.params["ids"] for r in requests} == {"LESA,LEVD,LEZG,LEBB"}


async def test_find_alternates_long_runway_requirement_excludes_short_fields(evening: None):
    r = await find_alternates("LEMD", "B77W")  # needs 10,000 ft
    assert [a["airport"] for a in r["alternates"]] == ["LEZG"]
    assert (await find_alternates("GMMX", max_distance_nm=50))["alternates"] == []


async def test_find_alternates_survives_a_weather_outage(httpx_mock: HTTPXMock):
    httpx_mock.add_response(status_code=500, is_reusable=True)
    alts = (await find_alternates("LEMD"))["alternates"]
    assert {a["verdict"] for a in alts} == {"unknown"}
    assert "HTTP 500" in alts[0]["forecast"][0]
