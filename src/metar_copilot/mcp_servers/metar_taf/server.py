"""METAR/TAF MCP server.

Provides aviation weather data (METAR observations and TAF forecasts) for any
ICAO airport, sourced from aviationweather.gov (NOAA's Aviation Weather Center).

This server exposes 5 tools via the Model Context Protocol:

- get_metar(icao, hours)        : raw latest METAR for an airport
- get_taf(icao)                 : raw latest TAF for an airport
- get_metar_decoded(icao)       : parsed METAR as a structured dict
- get_taf_decoded(icao)         : parsed TAF as a structured dict
- get_weather_brief(icao_codes) : METAR + TAF for several airports, two requests

No API key is required — aviationweather.gov is fully open.

Usage (stdio mode, for Claude Desktop / Cowork / Inspector):
    python -m metar_copilot.mcp_servers.metar_taf.server

Usage (programmatic, from an agent):
    See metar_copilot/agent/orchestrator.py
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import http, wx
from metar_copilot.common.icao import normalize_icao

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp.metar-taf")

BASE_URL = "https://aviationweather.gov/api/data"
SOURCE = "aviationweather.gov"


# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = MCPServer(
    "metar-taf",
    instructions=(
        "Aviation weather server. Use ICAO codes (4 letters, e.g., 'LFBO' for "
        "Toulouse-Blagnac, 'LEMD' for Madrid-Barajas, 'KJFK' for New York JFK)."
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
        icao: 4-letter ICAO airport code (e.g., 'LFBO').
        hours: Look-back window in hours. Default 2. Set higher if the station
               reports infrequently.

    Returns:
        Raw METAR text. Example: "LFBO 221200Z 32008KT 9999 FEW046 BKN200
        18/06 Q1023 NOSIG".

    Raises:
        ToolError: if the ICAO code is malformed or the upstream API call fails.
    """
    code = normalize_icao(icao)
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
        icao: 4-letter ICAO airport code (e.g., 'LFBO').

    Returns:
        Raw TAF text. Example: "TAF LFBO 221100Z 2212/2318 32010KT 9999 FEW040
        BECMG 2218/2220 28005KT ...".

    Raises:
        ToolError: if the ICAO code is malformed or the upstream API call fails.
    """
    code = normalize_icao(icao)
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
    or more), ceiling_ft (lowest BKN/OVC/VV layer, null if none), altim (hPa), wxString, clouds[], rawOb, etc.

    Args:
        icao: 4-letter ICAO airport code (e.g., 'LFBO').

    Returns:
        Dict with parsed METAR fields, or {'error': '...'} if no data.
    """
    code = normalize_icao(icao)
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
    """Fetch the latest TAF for an airport and return it parsed.

    Returns the JSON object as decoded by aviationweather.gov, including
    issueTime, validTimeFrom, validTimeTo, forecast[] (a list of periods with
    wind, visibility, wxString, clouds, etc.), and rawTAF.

    Args:
        icao: 4-letter ICAO airport code (e.g., 'LFBO').

    Returns:
        Dict with parsed TAF fields, or {'error': '...'} if no data.
    """
    code = normalize_icao(icao)
    logger.info("get_taf_decoded icao=%s", code)

    data = http.json_list(
        await http.get(f"{BASE_URL}/taf", source=SOURCE, params={"ids": code, "format": "json"})
    )

    if not data:
        return {"error": f"No TAF available for {code}."}
    return data[0]


# ---------------------------------------------------------------------------
# Convenience tool — multi-airport brief
# ---------------------------------------------------------------------------


async def _latest_by_station(endpoint: str, ids: str) -> dict[str, dict[str, Any]]:
    """One JSON request for several stations; most recent report per station."""
    r = await http.get(
        f"{BASE_URL}/{endpoint}", source=SOURCE, params={"ids": ids, "format": "json"}
    )
    latest: dict[str, dict[str, Any]] = {}
    for report in http.json_list(r):
        latest.setdefault(str(report.get("icaoId")), report)
    return latest


@mcp.tool()
async def get_weather_brief(icao_codes: list[str]) -> dict[str, dict[str, Any]]:
    """Latest METAR and TAF for several airports at once (departure, destination, alternates).

    Args:
        icao_codes: List of ICAO codes, e.g. ['LFBO', 'LEMD', 'LEBL'].

    Returns:
        Dict keyed by ICAO code. Each entry: name (station name from the weather
        service), metar (raw text), taf (raw text), flight_category (VFR, MVFR, IFR,
        LIFR), visibility_m (9999 = 10 km or more), ceiling_ft (null if no ceiling).
        A missing report reads "not available"; an invalid code gets {"error": ...}.
    """
    brief: dict[str, dict[str, Any]] = {}
    codes: list[str] = []
    for icao in icao_codes:
        try:
            codes.append(normalize_icao(icao))
        except ToolError as exc:
            brief[icao.strip().upper()] = {"error": str(exc)}
    if not codes:
        return brief

    ids = ",".join(dict.fromkeys(codes))
    logger.info("get_weather_brief ids=%s", ids)
    metars, tafs = await asyncio.gather(
        _latest_by_station("metar", ids), _latest_by_station("taf", ids), return_exceptions=True
    )
    for code in codes:
        entry: dict[str, Any] = {"name": None}
        for kind, reports, raw_key in (("metar", metars, "rawOb"), ("taf", tafs, "rawTAF")):
            if isinstance(reports, ToolError):
                entry[kind] = f"error: {reports}"
            elif isinstance(reports, BaseException):
                raise reports
            elif code in reports:
                entry[kind] = reports[code].get(raw_key)
                entry["name"] = entry["name"] or reports[code].get("name")
            else:
                entry[kind] = "not available"
        if isinstance(metars, dict) and code in metars:
            entry["flight_category"] = metars[code].get("fltCat")
            entry.update(wx.derived(metars[code]))
        brief[code] = entry
    return brief


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Run the MCP server in stdio mode (default for local clients)."""
    logger.info("Starting metar-taf MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
