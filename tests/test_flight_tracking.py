"""Tests for the flight-tracking MCP server (OpenSky), offline via pytest-httpx."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.mcp_servers.flight_tracking import server
from metar_copilot.mcp_servers.flight_tracking.server import (
    aircraft_by_callsign,
    aircraft_history,
    aircraft_in_area,
)

STATES_URL = "https://opensky-network.org/api/states/all"
TOKEN_URL = server.TOKEN_URL
STATES_RE = re.compile(r"https://opensky-network\.org/api/states/all.*")
LFBO = (43.6291, 1.3638)


def state(
    icao24: str = "39b123",
    callsign: str | None = "AFR123  ",
    lat: float | None = 43.7,
    lon: float | None = 1.4,
    baro: float | None = 3048.0,
    vel: float | None = 100.0,
) -> list[Any]:
    return [
        icao24, callsign, "France", 1700000000, 1700000005, lon, lat, baro, False,
        vel, 123.4, -5.08, None, 3100.0, "1000", False, 0, 4,
    ]  # fmt: skip


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv("OPENSKY_CLIENT_ID", raising=False)
    monkeypatch.delenv("OPENSKY_CLIENT_SECRET", raising=False)
    server._token_cache = None
    yield
    server._token_cache = None


@pytest.fixture
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENSKY_CLIENT_ID", "cid")
    monkeypatch.setenv("OPENSKY_CLIENT_SECRET", "secret")


def token_response(expires_in: int = 1800, token: str = "tok1") -> dict[str, Any]:
    return {"access_token": token, "expires_in": expires_in}


# ---------------------------------------------------------------------------
# aircraft_in_area
# ---------------------------------------------------------------------------


async def test_in_area_parses_and_converts_units(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={"time": 1700000000, "states": [state()]})
    result = await aircraft_in_area(*LFBO, radius_nm=50)
    assert result["count"] == 1
    ac = result["aircraft"][0]
    assert ac["callsign"] == "AFR123"
    assert ac["baro_altitude_ft"] == 10000
    assert ac["geo_altitude_ft"] == 10171
    assert ac["ground_speed_kt"] == 194
    assert ac["vertical_rate_fpm"] == -1000
    assert ac["track_deg"] == 123
    assert ac["last_contact"] == "2023-11-14T22:13:25Z"
    assert 0 < ac["distance_nm"] < 10
    assert 0 <= ac["bearing_deg"] < 360
    assert "type" in result["note"]
    # Anonymous: no Authorization header, bbox params present.
    request = httpx_mock.get_requests()[0]
    assert "authorization" not in request.headers
    assert "lamin" in request.url.params


async def test_in_area_filters_distance_prefix_and_sorts(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        json={
            "states": [
                state("a", "AFR2", 44.0, 1.4),  # ~22 nm
                state("b", "EZY1", 43.65, 1.37),  # ~1 nm
                state("c", "AFR1", 43.7, 1.4),  # ~4 nm
                state("d", "AFR9", 46.0, 1.4),  # ~140 nm: in no box here, filtered by distance
                state("e", None, None, None),  # no position
            ]
        }
    )
    result = await aircraft_in_area(*LFBO, radius_nm=50, callsign_prefix="afr")
    assert [a["icao24"] for a in result["aircraft"]] == ["c", "a"]
    assert result["count"] == 2


async def test_in_area_max_results_caps_but_counts_all(httpx_mock: HTTPXMock):
    rows = [state(f"{i:06x}", f"AFR{i}", 43.63 + i * 0.01, 1.36) for i in range(5)]
    httpx_mock.add_response(json={"states": rows})
    result = await aircraft_in_area(*LFBO, max_results=2)
    assert (result["count"], result["returned"]) == (5, 2)


async def test_in_area_null_states_is_empty(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={"time": 1, "states": None})
    result = await aircraft_in_area(*LFBO)
    assert result["aircraft"] == []


async def test_in_area_bad_arguments():
    with pytest.raises(ToolError, match="radius_nm"):
        await aircraft_in_area(*LFBO, radius_nm=0)
    with pytest.raises(ToolError, match="center_lat"):
        await aircraft_in_area(95, 0)


async def test_in_area_rate_limit_is_toolerror(httpx_mock: HTTPXMock):
    httpx_mock.add_response(status_code=429)
    with pytest.raises(ToolError, match=r"OpenSky request failed: HTTP 429.*rate limited"):
        await aircraft_in_area(*LFBO)


async def test_in_area_network_failure_is_toolerror(httpx_mock: HTTPXMock):
    import httpx

    httpx_mock.add_exception(httpx.ConnectTimeout("boom"), is_reusable=True)
    with pytest.raises(ToolError, match="OpenSky request failed"):
        await aircraft_in_area(*LFBO)


# ---------------------------------------------------------------------------
# aircraft_by_callsign
# ---------------------------------------------------------------------------


async def test_by_callsign_matches_padded_callsign(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        json={"states": [state("x", "BAW1    "), state("y", "AFR1234 ", 44, 2)]}
    )
    result = await aircraft_by_callsign(" afr1234 ")
    assert result["icao24"] == "y"
    assert result["callsign"] == "AFR1234"
    assert "note" in result


async def test_by_callsign_not_found_is_toolerror(httpx_mock: HTTPXMock):
    httpx_mock.add_response(json={"states": [state("x", "BAW1    ")]})
    with pytest.raises(ToolError, match="AFR9999"):
        await aircraft_by_callsign("AFR9999")


async def test_by_callsign_rejects_bad_input():
    with pytest.raises(ToolError, match="callsign"):
        await aircraft_by_callsign("TOOLONGCALLSIGN")


# ---------------------------------------------------------------------------
# aircraft_history + auth
# ---------------------------------------------------------------------------


async def test_history_requires_credentials():
    with pytest.raises(ToolError, match="OPENSKY_CLIENT_ID"):
        await aircraft_history("3c675a")


async def test_history_validates_inputs(creds: None):
    with pytest.raises(ToolError, match="icao24"):
        await aircraft_history("zzz")
    with pytest.raises(ToolError, match="days"):
        await aircraft_history("3c675a", days=3)


async def test_history_fetches_token_and_converts(httpx_mock: HTTPXMock, creds: None):
    httpx_mock.add_response(url=TOKEN_URL, json=token_response())
    httpx_mock.add_response(
        json=[
            {"icao24": "3c675a", "firstSeen": 1700000000, "lastSeen": 1700003600,
             "estDepartureAirport": "LFBO", "estArrivalAirport": None, "callsign": "AFR12   "},
            {"icao24": "3c675a", "firstSeen": 1700010000, "lastSeen": 1700013600,
             "estDepartureAirport": "LFPG", "estArrivalAirport": "LFBO", "callsign": "AFR13   "},
        ]
    )  # fmt: skip
    result = await aircraft_history("3C675A")
    assert result["count"] == 2
    assert result["flights"][0]["callsign"] == "AFR13"  # newest first
    assert result["flights"][1]["first_seen"] == "2023-11-14T22:13:20Z"
    assert result["flights"][1]["arrival_airport"] is None
    token_req, api_req = httpx_mock.get_requests()
    assert b"grant_type=client_credentials" in token_req.content
    assert b"client_id=cid" in token_req.content
    assert api_req.headers["authorization"] == "Bearer tok1"
    params = api_req.url.params
    assert params["icao24"] == "3c675a"
    assert int(params["end"]) - int(params["begin"]) == 86400


async def test_history_404_means_no_flights(httpx_mock: HTTPXMock, creds: None):
    httpx_mock.add_response(url=TOKEN_URL, json=token_response())
    httpx_mock.add_response(status_code=404)
    result = await aircraft_history("3c675a")
    assert result == {"icao24": "3c675a", "count": 0, "flights": []}


async def test_token_is_reused_across_calls(httpx_mock: HTTPXMock, creds: None):
    httpx_mock.add_response(url=TOKEN_URL, json=token_response())
    httpx_mock.add_response(url=STATES_RE, json={"states": []}, is_reusable=True)
    await aircraft_in_area(*LFBO)
    await aircraft_in_area(*LFBO)
    urls = [str(r.url) for r in httpx_mock.get_requests()]
    assert sum(u.startswith(TOKEN_URL) for u in urls) == 1


async def test_token_refreshed_when_near_expiry(httpx_mock: HTTPXMock, creds: None):
    # expires_in below the safety margin: cache is immediately stale.
    httpx_mock.add_response(url=TOKEN_URL, json=token_response(expires_in=30), is_reusable=True)
    httpx_mock.add_response(url=STATES_RE, json={"states": []}, is_reusable=True)
    await aircraft_in_area(*LFBO)
    await aircraft_in_area(*LFBO)
    urls = [str(r.url) for r in httpx_mock.get_requests()]
    assert sum(u.startswith(TOKEN_URL) for u in urls) == 2


async def test_401_triggers_one_token_refresh(httpx_mock: HTTPXMock, creds: None):
    httpx_mock.add_response(url=TOKEN_URL, json=token_response(token="old"))
    httpx_mock.add_response(url=STATES_RE, status_code=401)
    httpx_mock.add_response(url=TOKEN_URL, json=token_response(token="new"))
    httpx_mock.add_response(url=STATES_RE, json={"states": []})
    result = await aircraft_in_area(*LFBO)
    assert result["count"] == 0
    assert httpx_mock.get_requests()[-1].headers["authorization"] == "Bearer new"


async def test_token_endpoint_failure_is_toolerror(httpx_mock: HTTPXMock, creds: None):
    httpx_mock.add_response(url=TOKEN_URL, status_code=401)
    with pytest.raises(ToolError, match="OpenSky auth request failed: HTTP 401"):
        await aircraft_in_area(*LFBO)


def test_fixture_json_roundtrip():
    # Guards the positional layout the parser relies on (18 fields).
    assert len(json.loads(json.dumps(state()))) == 18
