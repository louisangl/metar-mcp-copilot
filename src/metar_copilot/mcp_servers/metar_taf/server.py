"""METAR/TAF MCP server.

Provides aviation weather data (METAR observations and TAF forecasts) for any
ICAO airport, sourced from aviationweather.gov (NOAA's Aviation Weather Center).

This server exposes 6 tools via the Model Context Protocol:

- check_landing_weather(airport, arrival_utc) : forecast at the arrival against approach minima
- get_metar(icao, hours)        : raw latest METAR for an airport
- get_taf(icao)                 : raw latest TAF for an airport
- get_metar_decoded(icao)       : parsed METAR as a structured dict
- get_taf_decoded(icao)         : TAF in plain words, one line per forecast period
- get_weather_brief(icao_codes) : weather now and forecast for several airports, two requests

Codes and arithmetic are handled here, in code: a small model that reads raw TAF groups gets
their times and meanings wrong.

No API key is required — aviationweather.gov is fully open.

Usage (stdio mode, for Claude Desktop / Cowork / Inspector):
    python -m metar_copilot.mcp_servers.metar_taf.server

Usage (programmatic, from an agent):
    See metar_copilot/agent/orchestrator.py
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import http, landing, replay, taf, wx
from metar_copilot.common.icao import resolve_icao
from metar_copilot.common.reports import BASE_URL, SOURCE, metars_and_tafs, station_name
from metar_copilot.common.times import parse_utc

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp.metar-taf")


# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = MCPServer(
    "metar-taf",
    instructions=(
        "Aviation weather server. Airports are written as the user wrote them: "
        "'LFBO', 'TLS' or 'Toulouse'."
    ),
)


# ---------------------------------------------------------------------------
# Tools — raw text
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_metar(icao: str, hours: int = 2) -> str:
    """Fetch the latest raw METAR observation for an ICAO airport.

    A METAR is a short coded weather observation issued typically every 30 minutes
    by airports. It contains wind, visibility, weather phenomena, clouds,
    temperature, dew point, and altimeter setting.

    Args:
        icao: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.
        hours: Look-back window in hours. Default 2. Set higher if the station
               reports infrequently.

    Returns:
        Raw METAR text. Example: "LFBO 221200Z 32008KT 9999 FEW046 BKN200
        18/06 Q1023 NOSIG".

    Raises:
        ToolError: if the airport is unknown or ambiguous, or the upstream call fails.
    """
    code = await resolve_icao(icao)
    logger.info("get_metar icao=%s hours=%s", code, hours)

    r = await http.get(
        f"{BASE_URL}/metar", source=SOURCE, params={"ids": code, "format": "raw", "hours": hours}
    )
    text = r.text.strip()

    if not text:
        return f"No METAR available for {code} in the last {hours} hour(s)."
    return text


@mcp.tool()
async def get_taf(icao: str) -> str:
    """Fetch the latest raw TAF forecast for an ICAO airport.

    A TAF is a coded weather forecast typically valid for 24-30 hours, issued
    4 times per day (00, 06, 12, 18 UTC). It describes expected wind, visibility,
    weather, and cloud cover over distinct time periods.

    Args:
        icao: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.

    Returns:
        Raw TAF text. Example: "TAF LFBO 221100Z 2212/2318 32010KT 9999 FEW040
        BECMG 2218/2220 28005KT ...".

    Raises:
        ToolError: if the airport is unknown or ambiguous, or the upstream call fails.
    """
    code = await resolve_icao(icao)
    logger.info("get_taf icao=%s", code)

    r = await http.get(f"{BASE_URL}/taf", source=SOURCE, params={"ids": code, "format": "raw"})
    text = r.text.strip()

    if not text:
        return f"No TAF available for {code}."
    return text


# ---------------------------------------------------------------------------
# Tools — decoded / structured
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_metar_decoded(icao: str) -> dict[str, Any]:
    """Fetch the latest METAR for an airport and return it parsed.

    Returns the JSON object as decoded by aviationweather.gov, including:
    icaoId, obsTime, temp (C), dewp (C), wdir (deg true), wspd (kt), wgst (kt),
    visib (statute miles, '6+' = 10 km or more), visibility_m (metres, 9999 = 10 km
    or more), ceiling_ft (lowest BKN/OVC/VV layer, null if none), weather (in words), altim (hPa),
    clouds[], rawOb, etc.

    Args:
        icao: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.

    Returns:
        Dict with parsed METAR fields, or {'error': '...'} if no data.
    """
    code = await resolve_icao(icao)
    logger.info("get_metar_decoded icao=%s", code)

    data = http.json_list(
        await http.get(f"{BASE_URL}/metar", source=SOURCE, params={"ids": code, "format": "json"})
    )

    if not data:
        return {"error": f"No METAR available for {code}."}
    # API returns a list — take the most recent (first).
    return {**data[0], **wx.derived(data[0])}


@mcp.tool()
async def get_taf_decoded(icao: str) -> dict[str, Any]:
    """Latest TAF for an airport in plain words, one line per forecast period.

    Args:
        icao: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.

    Returns:
        Dict: icao, name, issued, forecast (one line per period: when, how likely, wind,
        visibility, ceiling, weather), taf (raw text); or {'error': '...'} if no data.
    """
    code = await resolve_icao(icao)
    logger.info("get_taf_decoded icao=%s", code)

    data = http.json_list(
        await http.get(f"{BASE_URL}/taf", source=SOURCE, params={"ids": code, "format": "json"})
    )

    if not data:
        return {"error": f"No TAF available for {code}."}
    report = data[0]
    return {
        "icao": code,
        "name": report.get("name"),
        "issued": taf.issued(report),
        "forecast": [str(p) for p in taf.periods(report)],
        "taf": report.get("rawTAF"),
    }


# ---------------------------------------------------------------------------
# Convenience tool — multi-airport brief
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_weather_brief(icao_codes: list[str]) -> dict[str, dict[str, Any]]:
    """Weather now and forecast for several airports at once (departure, destination, alternates).

    Args:
        icao_codes: Airports as the user wrote them, e.g. ['LFBO', 'MAD', 'Barcelona'].

    Returns:
        Dict keyed by the airports you gave. Each entry: icao, name (from the weather service),
        now (latest METAR: metar in raw text, flight_category VFR/MVFR/IFR/LIFR, visibility_m
        where 9999 = 10 km or more, ceiling_ft or null, weather in words) and forecast (the
        TAF in plain words, one line per period: only this one is about later).
        A missing report reads "not available"; an unknown airport gets {"error": ...}.
    """
    brief: dict[str, dict[str, Any]] = {}
    codes: dict[str, str] = {}
    for icao in icao_codes:
        given = icao.strip()
        try:
            codes[given] = await resolve_icao(icao)
        except ToolError as exc:
            brief[given] = {"error": str(exc)}
    if not codes:
        return brief

    logger.info("get_weather_brief %s", codes)
    found = await metars_and_tafs(dict.fromkeys(codes.values()))
    for given, code in codes.items():
        metar, report = found[code]
        entry: dict[str, Any] = {"icao": code, "name": station_name(metar, report)}
        entry["now"] = metar
        if isinstance(metar, dict):
            entry["now"] = {
                "metar": metar.get("rawOb"),
                "flight_category": metar.get("fltCat"),
                **wx.derived(metar),
            }
        entry["forecast"] = report
        if isinstance(report, dict):
            entry["forecast"] = [str(p) for p in taf.periods(report)]
        brief[given] = entry
    return brief


# ---------------------------------------------------------------------------
# Can it land?
# ---------------------------------------------------------------------------


@mcp.tool()
async def check_landing_weather(
    airport: str,
    arrival_utc: str | None = None,
    min_ceiling_ft: int = 200,
    min_visibility_m: int = 800,
) -> dict[str, Any]:
    """Can a flight land? Compares the TAF around the arrival time with approach minima.

    Use it whenever the question is about landing or arriving somewhere, now or later. The
    comparison is done here: report the verdict, do not judge the weather codes again. Only
    ceiling and visibility are compared, not the wind nor thunderstorms.

    Args:
        airport: Arrival airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.
        arrival_utc: Arrival time in UTC, 'HH:MM' or 'YYYY-MM-DD HH:MM'. Default: now.
        min_ceiling_ft: Decision height of the approach. Default 200 (ILS CAT I).
        min_visibility_m: Visibility minimum of the approach. Default 800 (ILS CAT I).

    Returns:
        Dict: airport, name, time, verdict (is the forecast above the minima?), forecast (what
        applies within an hour of that time, each line compared with the minima), taf_issued,
        observed (latest METAR, only when the landing is within two hours), minima, if_below
        (what it takes to land below them).
    """
    code = await resolve_icao(airport)
    now = replay.now()
    arrival = parse_utc(arrival_utc, now) if arrival_utc else now
    logger.info("check_landing_weather airport=%s arrival=%s", code, arrival)
    cat_i = (min_ceiling_ft, min_visibility_m) == landing.ILS_CAT_I
    lower = (
        "a CAT II or III approach (equipped runway, trained crew)"
        if cat_i
        else "an approach with lower minima"
    )
    return {
        **await landing.check(code, arrival, min_ceiling_ft, min_visibility_m),
        "minima": landing.minima_text(min_ceiling_ft, min_visibility_m),
        "if_below": f"{lower}, or an alternate",
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Run the MCP server in stdio mode (default for local clients)."""
    logger.info("Starting metar-taf MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
