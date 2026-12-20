"""NOTAM MCP server — skeleton.

NOTAMs (Notices to Airmen) are time-critical advisories about facility, service,
procedure, or hazard changes that affect operations.

This server will expose:
- get_notams(icao, hours_ahead)   : list NOTAMs valid in the given window
- search_notams(query)            : full-text search across recent NOTAMs

Backend options (TODO — pick one):
- FAA NOTAM Search (US airports, free, no key, scraping-based)
  https://notams.aim.faa.gov/notamSearch/
- EUROCONTROL NM B2B (EU airspace, free tier, requires registration)
  https://www.eurocontrol.int/service/network-manager-b2b-web-services
- ICAO API Data Service (consolidated, paid)

For the MVP we will start with the FAA NOTAM API (works for KJFK, KLAX, etc.)
and extend later with a EUROCONTROL adapter for European airports.

Reference for NOTAM Q-code format:
    https://www.faa.gov/air_traffic/publications/atpubs/notam_html/appendix_b.html
"""

from __future__ import annotations

import logging
import os

from mcp.server.mcpserver import MCPServer

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.notam")

mcp = MCPServer(
    "notam",
    instructions=(
        "NOTAM (Notice to Airmen) server. Provides operational notices for "
        "airports identified by ICAO code."
    ),
)


@mcp.tool()
async def get_notams(icao: str, hours_ahead: int = 24) -> list[dict[str, str]]:
    """List active NOTAMs for an airport in the given time window.

    Args:
        icao: 4-letter ICAO airport code.
        hours_ahead: How far in the future to look. Default 24h.

    Returns:
        List of NOTAM dicts with fields: id, location, effective_from,
        effective_to, condition, q_code, raw_text.

    TODO:
        - Implement HTTP client against FAA NOTAM Search.
        - Parse Q-code (e.g., 'QMRLC' = Runway/Limitations/Closed).
        - Add EUROCONTROL adapter as fallback for non-US airports.
    """
    logger.warning("get_notams not yet implemented (icao=%s)", icao)
    return [
        {
            "id": "stub",
            "location": icao.upper(),
            "effective_from": "",
            "effective_to": "",
            "condition": "NOT IMPLEMENTED — see TODO in server.py",
            "q_code": "",
            "raw_text": "",
        }
    ]


@mcp.tool()
async def search_notams(query: str, icao: str | None = None) -> list[dict[str, str]]:
    """Full-text search across recent NOTAMs.

    Args:
        query: Free-text search ('runway closed', 'PAPI inop', etc.).
        icao: Optional filter to a specific airport.

    Returns:
        List of matching NOTAM dicts. See get_notams for shape.

    TODO: implement.
    """
    logger.warning("search_notams not yet implemented (query=%s)", query)
    return []


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
