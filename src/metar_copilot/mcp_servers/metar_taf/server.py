"""METAR/TAF MCP server.

Provides aviation weather data (METAR observations and TAF forecasts) for any
ICAO airport, sourced from aviationweather.gov (NOAA's Aviation Weather Center).

This server exposes 4 tools via the Model Context Protocol:

- get_metar(icao, hours)      : raw latest METAR for an airport
- get_taf(icao)               : raw latest TAF for an airport
- get_metar_decoded(icao)     : parsed METAR as a structured dict
- get_taf_decoded(icao)       : parsed TAF as a structured dict

No API key is required — aviationweather.gov is fully open.

Usage (stdio mode, for Claude Desktop / Cowork / Inspector):
    python -m metar_copilot.mcp_servers.metar_taf.server

Usage (programmatic, from an agent):
    See src/agent/orchestrator.py
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp.metar-taf")

BASE_URL = "https://aviationweather.gov/api/data"
DEFAULT_TIMEOUT = 10.0  # seconds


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


def _normalize_icao(icao: str) -> str:
    """Uppercase + strip; raise ToolError if not 4 alphanumeric chars."""
    code = icao.strip().upper()
    if len(code) != 4 or not code.isalnum():
        raise ToolError(
            f"Invalid ICAO code: '{icao}'. Expected 4 alphanumeric characters."
        )
    return code


async def _fetch(endpoint: str, params: dict[str, str | int]) -> httpx.Response:
    """GET an aviationweather.gov endpoint, turning upstream failures into ToolError.

    MCP SDK 2.x only forwards the message of a ToolError to the client: any other
    exception reaches the model as a bare "Error executing tool <name>".
    """
    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            r = await client.get(f"{BASE_URL}/{endpoint}", params=params)
            r.raise_for_status()
    except httpx.HTTPError as exc:
        raise ToolError(f"aviationweather.gov request failed: {exc}") from exc
    return r


def _json_list(r: httpx.Response) -> list[dict[str, Any]]:
    """Decode a JSON list; unknown stations come back as 204 with an empty body."""
    if not r.content:
        return []
    data: list[dict[str, Any]] = r.json()
    return data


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
    code = _normalize_icao(icao)
    logger.info("get_metar icao=%s hours=%s", code, hours)

    r = await _fetch("metar", {"ids": code, "format": "raw", "hours": hours})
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
    code = _normalize_icao(icao)
    logger.info("get_taf icao=%s", code)

    r = await _fetch("taf", {"ids": code, "format": "raw"})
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
    visib (sm or 'P6SM'), altim (mb), wxString, clouds[], rawOb, etc.

    Args:
        icao: 4-letter ICAO airport code (e.g., 'LFBO').

    Returns:
        Dict with parsed METAR fields, or {'error': '...'} if no data.
    """
    code = _normalize_icao(icao)
    logger.info("get_metar_decoded icao=%s", code)

    data = _json_list(await _fetch("metar", {"ids": code, "format": "json"}))

    if not data:
        return {"error": f"No METAR available for {code}."}
    # API returns a list — take the most recent (first).
    return data[0]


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
    code = _normalize_icao(icao)
    logger.info("get_taf_decoded icao=%s", code)

    data = _json_list(await _fetch("taf", {"ids": code, "format": "json"}))

    if not data:
        return {"error": f"No TAF available for {code}."}
    return data[0]


# ---------------------------------------------------------------------------
# Convenience tool — multi-airport brief
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_weather_brief(icao_codes: list[str]) -> dict[str, dict[str, str]]:
    """Fetch raw METAR + TAF for multiple airports in a single call.

    Useful for preparing flight briefs covering departure, destination, and
    alternates in one shot.

    Args:
        icao_codes: List of ICAO codes, e.g., ['LFBO', 'LEMD', 'LEBL'].

    Returns:
        Dict mapping each ICAO to its {metar, taf} pair.
        Failed lookups produce {'metar': 'error: ...', 'taf': 'error: ...'}.
    """
    brief: dict[str, dict[str, str]] = {}
    for icao in icao_codes:
        try:
            metar = await get_metar(icao)
        except Exception as exc:  # noqa: BLE001
            metar = f"error: {exc}"
        try:
            taf = await get_taf(icao)
        except Exception as exc:  # noqa: BLE001
            taf = f"error: {exc}"
        # Key by the cleaned-up code so " lfbo " and "LFBO" land on the same entry.
        brief[icao.strip().upper()] = {
            "metar": metar,
            "taf": taf,
        }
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
