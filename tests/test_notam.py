"""Tests for the notam MCP server (offline, upstream mocked with pytest-httpx)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.mcp_servers.notam import server
from metar_copilot.mcp_servers.notam.server import (
    decode_q_code,
    get_notams,
    is_critical,
    parse_notam,
    search_notams,
)

FIXTURES = Path(__file__).parent / "fixtures" / "notam"
NAV_URL = "https://plan.navcanada.ca/weather/api/alpha/?site=CYUL&alpha=notam"
FAA_URL = (
    "https://external-api.faa.gov/notamapi/v1/notams?icaoLocation=LFPG&pageSize=1000&pageNum=1"
)
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz: Any = None) -> FrozenDatetime:  # type: ignore[override]
        return cls.fromtimestamp(NOW.timestamp(), tz)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("NOTAM_BACKEND", "FAA_NOTAM_CLIENT_ID", "FAA_NOTAM_CLIENT_SECRET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(server, "datetime", FrozenDatetime)


def ids(result: dict[str, Any]) -> list[str]:
    return [n["id"] for n in result["notams"]]


# ---------------------------------------------------------------------------
# Q-code decoding and criticality
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("QMRLC", ("Runway", "closed")),
        ("QMXAS", ("Taxiway", "unserviceable")),
        ("QICAS", ("ILS", "unserviceable")),
        ("QNVAU", ("VOR", "not available")),
        ("QLRAS", ("Runway lighting (all)", "unserviceable")),
        ("QOBCE", ("Obstacle", "erected")),
        ("QWZZZ", ("Navigation warning", "other")),
        ("QZZXX", ("other", "other")),
        ("garbage", ("other", "other")),
    ],
)
def test_decode_q_code(q: str, expected: tuple[str, str]):
    assert decode_q_code(q) == expected


def test_is_critical_rules():
    assert is_critical("QMRLC", "")
    assert is_critical("QFALC", "")
    assert is_critical("QICAS", "")
    assert is_critical("QLRAS", "")
    assert is_critical("QRTCA", "", radius_nm=5)
    assert not is_critical("QRTCA", "", radius_nm=60)
    assert not is_critical("QMXLC", "TWY B CLSD")
    assert not is_critical("QOBCE", "CRANE")
    assert not is_critical("QMRAK", "RWY RESUMED")
    # Text fallback when the Q-code says nothing.
    assert is_critical("QXXXX", "AD CLSD TO ALL TRAFFIC")
    assert is_critical("", "ILS RWY 24R U/S")
    assert not is_critical("QXXXX", "BIRD ACTIVITY")


def test_parse_notam_fields():
    raw = (
        "(E6878/26 NOTAMN\nQ) CZUL/QMRLC/IV/NBO/A/000/999/4528N07344W005\n"
        "A) CYUL B) 2610291425 C) 2701012359 EST\nE) RWY 06L CLSD.)"
    )
    n = parse_notam(raw)
    assert n is not None
    assert (n.id, n.kind, n.location, n.q_code, n.radius_nm) == (
        "E6878/26",
        "N",
        "CYUL",
        "QMRLC",
        5,
    )
    d = n.as_dict()
    assert d["effective_from"] == "2026-10-29T14:25Z"
    assert d["effective_to"] == "2027-01-01T23:59Z"
    assert d["end_estimated"] is True
    assert (d["subject"], d["condition"], d["is_critical"]) == ("Runway", "closed", True)


def test_parse_notam_perm_and_garbage():
    n = parse_notam(
        "A0001/26 NOTAMN\nQ) X/QOBCE/IV/M/AE/000/002/4859N00232E005\nA) LFPG B) 2612190000 C) PERM\nE) X"
    )
    assert n is not None
    assert n.as_dict()["effective_to"] == "PERM"
    assert parse_notam("not a notam") is None


# ---------------------------------------------------------------------------
# get_notams (NAV CANADA backend)
# ---------------------------------------------------------------------------


async def test_get_notams_window_filter_and_sorting(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await get_notams("cyul", hours_ahead=24)

    assert r["source"] == "NAV CANADA"
    assert r["window"] == {"from": "2026-12-20T12:00Z", "to": "2026-12-21T12:00Z"}
    got = ids(r)
    # Excluded: expired Z0006, starts after window Z0007, cancellation Z0008,
    # neighbour airport CYQB (H8097) and FIR-level notice (H8061).
    for excluded in ("Z0006/26", "Z0007/26", "Z0008/26", "H8097/26", "H8061/26"):
        assert excluded not in got
    assert {"Z0001/26", "Z0002/26", "Z0003/26", "Z0004/26", "Z0005/26", "E6878/26"} <= set(got)

    # Critical first, then by start time.
    flags = [n["is_critical"] for n in r["notams"]]
    assert flags == sorted(flags, reverse=True)
    crit = [n for n in r["notams"] if n["is_critical"]]
    assert [n["id"] for n in crit] == ["Z0003/26", "Z0002/26", "Z0004/26", "Z0005/26", "Z0001/26"]
    starts = [n["effective_from"] for n in r["notams"] if not n["is_critical"]]
    assert starts == sorted(starts)

    first = r["notams"][0]
    assert first["effective_to"] == "PERM"
    assert first["q_code"] == "QLRAS"
    assert first["subject"] == "Runway lighting (all)"
    assert "EDGE LGT U/S" in first["raw_text"]
    ils = next(n for n in r["notams"] if n["id"] == "Z0002/26")
    assert ils["end_estimated"] is True


async def test_get_notams_sends_user_agent(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    await get_notams("CYUL")
    (req,) = httpx_mock.get_requests()
    assert req.headers["user-agent"] == "metar-mcp-copilot (educational project)"


async def test_get_notams_short_window(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await get_notams("CYUL", hours_ahead=1)
    # Z0001 starts 14:00 and Z0005 12:00 +... only those beginning <= 13:00 remain.
    assert "Z0001/26" not in ids(r)
    assert "Z0005/26" in ids(r)  # starts exactly at 12:00


async def test_get_notams_critical_only(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await get_notams("CYUL", critical_only=True)
    assert r["total_matching"] == 5
    assert all(n["is_critical"] for n in r["notams"])


async def test_get_notams_max_results_truncates(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await get_notams("CYUL", max_results=2)
    assert r["returned"] == 2
    assert r["truncated"] is True
    assert r["total_matching"] > 2
    assert len(r["notams"]) == 2


async def test_get_notams_empty_result(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_empty.json"))
    r = await get_notams("CYUL")
    assert r["notams"] == []
    assert r["total_matching"] == 0
    assert r["truncated"] is False


async def test_get_notams_ambiguous_airport(ourairports: None):
    with pytest.raises(ToolError, match="'PARIS' has several airports"):
        await get_notams("PARIS")


async def test_get_notams_uncovered_airport_explains_configuration(httpx_mock: HTTPXMock):
    with pytest.raises(ToolError, match="FAA_NOTAM_CLIENT_ID"):
        await get_notams("LFPG")
    assert httpx_mock.get_requests() == []  # no request made for an uncovered airport


async def test_get_notams_upstream_failure(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, status_code=503, is_reusable=True)
    with pytest.raises(ToolError, match=r"NAV CANADA request failed: HTTP 503"):
        await get_notams("CYUL")


async def test_get_notams_unreadable_response(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, text="<html>maintenance</html>")
    with pytest.raises(ToolError, match="unreadable"):
        await get_notams("CYUL")


# ---------------------------------------------------------------------------
# search_notams
# ---------------------------------------------------------------------------


async def test_search_matches_text_case_insensitively(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await search_notams("edge lgt", icao="cyul")
    assert ids(r) == ["Z0003/26"]


async def test_search_matches_decoded_subject_and_condition(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"))
    r = await search_notams("runway closed", icao="CYUL")
    assert "Z0001/26" in ids(r)  # coded QMRLC
    assert "Z0006/26" not in ids(r)  # expired


async def test_search_no_match_and_limit(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=NAV_URL, json=fixture("navcanada_cyul.json"), is_reusable=True)
    assert (await search_notams("volcano", icao="CYUL"))["notams"] == []
    r = await search_notams("cyul", icao="CYUL", max_results=3)
    assert r["returned"] == 3
    assert r["truncated"] is True


async def test_search_requires_icao_and_query():
    with pytest.raises(ToolError, match="icao is required"):
        await search_notams("runway")
    with pytest.raises(ToolError, match="query is empty"):
        await search_notams("  ", icao="CYUL")


# ---------------------------------------------------------------------------
# FAA backend (optional, credentials from the environment)
# ---------------------------------------------------------------------------


async def test_faa_backend_with_credentials(httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FAA_NOTAM_CLIENT_ID", "test-id")
    monkeypatch.setenv("FAA_NOTAM_CLIENT_SECRET", "test-secret")
    httpx_mock.add_response(url=FAA_URL, json=fixture("faa_lfpg.json"))

    r = await get_notams("LFPG")

    (req,) = httpx_mock.get_requests()
    assert req.headers["client_id"] == "test-id"
    assert req.headers["client_secret"] == "test-secret"
    assert r["source"] == "FAA NOTAM API"
    assert ids(r) == ["A1234/26", "A1300/26"]  # critical runway closure first
    assert r["notams"][0]["is_critical"] is True
    assert r["notams"][1]["effective_to"] == "PERM"


async def test_faa_backend_forced_without_credentials(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOTAM_BACKEND", "faa")
    with pytest.raises(ToolError, match="FAA_NOTAM_CLIENT_ID"):
        await get_notams("LFPG")


async def test_invalid_backend_setting(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOTAM_BACKEND", "bogus")
    with pytest.raises(ToolError, match="NOTAM_BACKEND"):
        await get_notams("CYUL")
