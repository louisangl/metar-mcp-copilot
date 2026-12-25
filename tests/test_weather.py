"""Tests for the shared weather code: units, words, TAF periods, arrival verdicts, recordings."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import airports, http, replay, taf, wx
from metar_copilot.common.icao import resolve_icao
from metar_copilot.common.times import parse_utc

EVENING = Path(__file__).parent.parent / "examples" / "weather" / "2026-12-24-toulouse.json"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def group(start: datetime, end: datetime, **fields: Any) -> dict[str, Any]:
    """One TAF group as aviationweather.gov returns it."""
    settled = fields.pop("settled", None)
    return {
        "timeFrom": start.timestamp(),
        "timeTo": end.timestamp(),
        "timeBec": settled.timestamp() if settled else None,
        "fcstChange": None,
        "probability": None,
        "visib": "",
        "wxString": None,
        "clouds": [],
        **fields,
    }


def verdict(arrival: datetime, *groups: dict[str, Any]) -> str:
    return taf.outlook({"rawTAF": "", "fcsts": list(groups)}, arrival, 200, 800)[0]


CLEAR = {"visib": "6+", "clouds": [{"cover": "NSC", "base": None}]}
FOG = {"visib": 0.25, "wxString": "FG"}


# --- units and words ---------------------------------------------------------


@pytest.mark.parametrize(
    ("miles", "metres"),
    [("6+", 9999), (0.25, 400), (0.34, 550), (0.5, 800), (0.93, 1500), (1.86, 3000), (3.11, 5000)],
)
def test_visibility_comes_back_to_the_reported_metres(miles: Any, metres: int):
    assert wx.visibility_m(miles) == metres


def test_visibility_missing_or_unreadable():
    assert wx.visibility_m(None) is None
    assert wx.visibility_m("") is None


@pytest.mark.parametrize(
    ("codes", "words"),
    [
        ("BR", "brume (mist)"),
        ("FG", "brouillard (fog)"),
        ("-RA BR", "light rain, brume (mist)"),
        ("+TSRA", "heavy thunderstorm with rain"),
        ("-SHRA", "light rain showers"),
        ("VCSH", "showers in the vicinity"),
        ("RASN", "rain and snow"),
        ("BCFG", "patches of brouillard (fog)"),
        ("FZFG", "freezing brouillard (fog)"),
        ("NSW", None),
        (None, None),
        ("ZZTOP", "ZZTOP"),
    ],
)
def test_weather_words(codes: str | None, words: str | None):
    assert wx.weather_words(codes) == words


def test_obscured_sky_is_never_reported_as_no_ceiling():
    metar = {"visib": 0.47, "wxString": "FG", "clouds": [], "cover": "OVX"}
    assert wx.derived(metar) == {
        "visibility_m": 750,
        "ceiling_ft": None,
        "weather": "brouillard (fog), sky obscured",
    }
    assert wx.observed({**metar, "visib": 1}).against(200, 800) == "below minima"


def test_a_ceiling_on_the_ground_is_not_no_ceiling():
    # BKN000 is the lowest ceiling there is; the API gives it no height.
    metar = {"visib": 0.5, "wxString": "-DZ FG", "clouds": [], "cover": "BKN"}
    assert wx.derived(metar)["ceiling_ft"] == 0
    assert wx.observed(metar).against(200, 800) == "below minima"
    assert wx.ceiling_ft([{"cover": "SCT", "base": None}, {"cover": "OVC", "base": None}]) == 0


def test_a_station_that_does_not_see_the_clouds_does_not_say_there_are_none():
    seen = wx.observed({"visib": 0.06, "clouds": [], "cover": None})  # AUTO ... 0100 // //////
    assert str(seen) == "visibility 100 m"
    assert not wx.observed({"visib": None, "clouds": [], "cover": None}).comparable


# --- times -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("23:00", at(24, 23)),
        ("2300Z", at(24, 23)),
        ("23h", at(24, 23)),
        ("23h30 UTC", at(24, 23, 30)),
        ("06:00", at(25, 6)),
        ("20:30", at(24, 20, 30)),  # forty minutes ago: still tonight
        ("24:00", at(25, 0)),
        ("2026-12-25 07:15", at(25, 7, 15)),
        ("2026-12-25T07:15Z", at(25, 7, 15)),
        ("2026-12-25T08:15+01:00", at(25, 7, 15)),
        ("2026-12-25 07:15 UTC", at(25, 7, 15)),
    ],
)
def test_parse_utc(text: str, expected: datetime):
    assert parse_utc(text, now=at(24, 21, 10)) == expected


@pytest.mark.parametrize("text", ["tonight", "25:00", "12:75", "2026-12-25", "2026-13-01 10:00"])
def test_parse_utc_says_what_it_expects(text: str):
    with pytest.raises(ToolError, match="Expected 'HH:MM'"):
        parse_utc(text, now=at(24, 21, 10))


# --- TAF: which groups count for an arrival ----------------------------------


def test_becmg_deterioration_counts_from_its_start_and_improvement_from_its_end():
    worse = [
        group(at(24, 18), at(25, 1), **CLEAR),
        group(at(25, 1), at(25, 12), settled=at(25, 3), fcstChange="BECMG", **FOG),
    ]
    assert verdict(at(24, 23), *worse) == taf.ABOVE
    assert verdict(at(25, 1, 30), *worse) == taf.BELOW

    better = [
        group(at(24, 18), at(25, 1), **FOG),
        group(at(25, 1), at(25, 12), settled=at(25, 3), fcstChange="BECMG", **CLEAR),
    ]
    assert verdict(at(25, 2), *better) == taf.BELOW
    assert verdict(at(25, 3, 30), *better) == taf.AT_TIMES  # fog until 03:00, within the hour
    assert verdict(at(25, 5), *better) == taf.ABOVE


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"fcstChange": "TEMPO", **FOG}, taf.AT_TIMES),
        ({"fcstChange": "PROB", "probability": 30, **FOG}, taf.AT_TIMES),
        ({"fcstChange": "TEMPO", "probability": 40, **FOG}, taf.RISK),
        ({"fcstChange": "TEMPO", "visib": 0.31, "wxString": "+TSRA"}, taf.RISK),
        ({"fcstChange": "TEMPO", "visib": 0.31, "wxString": "SHRA FG"}, taf.AT_TIMES),
        ({"fcstChange": "TEMPO", "clouds": [{"cover": "BKN", "base": 100}]}, taf.AT_TIMES),
        ({"fcstChange": "TEMPO", "wspd": 20, "wdir": 240}, taf.ABOVE),
    ],
)
def test_how_much_a_temporary_group_counts(change: dict[str, Any], expected: str):
    main = group(at(24, 18), at(26, 0), **CLEAR)
    assert verdict(at(24, 23), main, group(at(24, 20), at(25, 10), **change)) == expected
    # Out of the hour around the arrival, it does not count.
    assert verdict(at(25, 12), main, group(at(24, 20), at(25, 10), **change)) == taf.ABOVE


def test_a_temporary_improvement_does_not_save_the_arrival():
    main = group(at(24, 18), at(26, 0), **FOG)
    better = group(at(24, 20), at(25, 10), fcstChange="TEMPO", **CLEAR)
    assert verdict(at(24, 23), main, better) == taf.BELOW


def test_vertical_visibility_is_a_ceiling_and_the_unknown_one_is_read_in_the_text():
    main = {"visib": 0.93, "wxString": "BR", "clouds": [{"cover": "OVX", "base": None}]}
    assert verdict(at(24, 23), group(at(24, 18), at(26, 0), vertVis=100, **main)) == taf.BELOW
    report = {
        "rawTAF": "TAF LFBO 241700Z 2418/2524 CAVOK PROB40 TEMPO 2420/2510 0900 FG VV///",
        "fcsts": [
            group(at(24, 18), at(26, 0), **CLEAR),
            group(
                at(24, 20), at(25, 10), fcstChange="TEMPO", probability=40,
                visib=0.56, wxString="FG",
            ),
        ],
    }  # fmt: skip
    assert taf.outlook(report, at(24, 23), 200, 800)[0] == taf.RISK


def test_a_group_without_visibility_nor_cloud_is_not_judged():
    main = group(at(24, 18), at(26, 0), **FOG)
    freezing = group(at(24, 20), at(25, 9), fcstChange="TEMPO", wxString="FZFG")
    _, lines = taf.outlook({"fcsts": [main, freezing]}, at(24, 23), 200, 800)
    assert lines[1] == "at times, until 25 Dec 09:00 UTC: freezing brouillard (fog)"


def test_a_group_inside_the_window_gives_both_its_ends():
    main = group(at(24, 18), at(26, 0), **CLEAR)
    short = group(at(24, 22), at(24, 23), fcstChange="TEMPO", **FOG)
    _, lines = taf.outlook({"fcsts": [main, short]}, at(24, 22, 30), 200, 800)
    assert lines[1].startswith("at times, 24 Dec 22:00 to 23:00 UTC: visibility 400 m")


def test_a_change_of_wind_alone_is_not_a_second_forecast():
    main = group(at(24, 18), at(24, 23), wspd=5, wdir=90, **CLEAR)
    windy = group(
        at(24, 23), at(26, 0), settled=at(25, 1), fcstChange="BECMG", wspd=20, wdir=300, **CLEAR
    )
    _, lines = taf.outlook({"fcsts": [main, windy]}, at(24, 23), 200, 800)
    assert lines == ["main forecast: visibility 10 km or more, no ceiling: above minima"]


def test_the_last_forecast_lasts_until_the_end_of_the_taf():
    # The API left out the last change of a TAF, which only concerned the wind.
    main = group(at(24, 18), at(25, 14), **CLEAR)
    report = {"fcsts": [main], "validTimeTo": at(26, 0).timestamp()}
    assert taf.outlook(report, at(25, 15), 200, 800)[0] == taf.ABOVE
    assert taf.outlook(report, at(26, 2), 200, 800)[0] == taf.UNKNOWN


def test_outside_the_forecast_nothing_is_claimed():
    main = group(at(24, 18), at(25, 18), **CLEAR)
    assert taf.outlook({"fcsts": [main]}, at(26, 3), 200, 800) == (taf.UNKNOWN, [])
    assert taf.outlook({}, at(24, 23), 200, 800) == (taf.UNKNOWN, [])


# --- recorded weather --------------------------------------------------------


@pytest.fixture
def evening(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The evening of 24 December 2026: low cloud at Toulouse, 40 % risk of fog."""
    monkeypatch.setenv(replay.VARIABLE, str(EVENING))
    data: dict[str, Any] = json.loads(EVENING.read_text(encoding="utf-8"))
    return data


def report(data: dict[str, Any], icao: str) -> dict[str, Any]:
    return next(r for r in data["taf"] if r["icaoId"] == icao)


def test_every_recorded_forecast_reads_in_plain_words(evening: dict[str, Any]):
    for r in evening["taf"]:
        lines = [str(p) for p in taf.periods(r)]
        assert len(lines) == len(r["fcsts"]) and all(" UTC: " in line for line in lines)


def test_toulouse_that_evening(evening: dict[str, Any]):
    lines = [str(p) for p in taf.periods(report(evening, "LFBO"))]
    assert lines[:4] == [
        "24 Dec 18:00 to 26 Dec 00:00 UTC: wind variable 3 kt, visibility 10 km or more, ceiling 500 ft",
        "at times, 24 Dec 18:00 to 25 Dec 11:00 UTC: visibility 3000 m, ceiling 200 ft, "
        "brume (mist)",
        "40 % chance, at times, 24 Dec 20:00 to 25 Dec 10:00 UTC: visibility 400 m, "
        "sky obscured, brouillard (fog)",
        "at times, 25 Dec 12:00 to 18:00 UTC: ceiling 1000 ft",
    ]


async def test_replay_answers_from_the_recording_and_nothing_else(evening: dict[str, Any]):
    assert replay.now() == at(24, 21, 10)
    url = "https://aviationweather.gov/api/data/metar"
    r = await http.get(url, source="x", params={"ids": "LFBO,ZZZZ", "format": "json"})
    assert [m["icaoId"] for m in http.json_list(r)] == ["LFBO"]
    r = await http.get(url, source="x", params={"ids": "LFBO", "format": "raw"})
    assert r.text.startswith("METAR LFBO 242100Z")
    with pytest.raises(ToolError, match="OpenSky request failed: ConnectTimeout"):
        await http.get("https://opensky-network.org/api/states/all", source="OpenSky")


def test_replaying_restores_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(replay.VARIABLE, "before.json")
    with replay.replaying(EVENING):
        assert replay.recording() is not None
        assert isinstance(replay.transport(), httpx.MockTransport)
    with replay.replaying(None):
        assert replay.recording() is None and replay.transport() is None
        assert datetime.now(UTC) - replay.now() < at(24, 1) - at(24, 0)
    assert os.environ[replay.VARIABLE] == "before.json"


# --- airport codes -----------------------------------------------------------


async def test_airports_become_icao_codes_in_the_database(ourairports: None):
    assert await resolve_icao(" tls ") == "LFBO"
    assert await resolve_icao("lfbo") == "LFBO"
    assert await resolve_icao("Toulouse") == "LFBO"
    with pytest.raises(ToolError, match="Unknown airport: 'QQQ'"):
        await resolve_icao("QQQ")


async def test_four_capital_letters_may_be_a_city(ourairports: None):
    assert await resolve_icao("ORLY") == "LFPO"
    assert await resolve_icao("LFXX") == "LFXX"  # unknown here, perhaps not to the weather service


async def test_a_code_needs_no_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("METAR_COPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METAR_COPILOT_OFFLINE", "1")
    airports.reset_cache()
    assert await resolve_icao("LFBO") == "LFBO"
    with pytest.raises(ToolError, match="OurAirports data missing"):
        await resolve_icao("Toulouse")
