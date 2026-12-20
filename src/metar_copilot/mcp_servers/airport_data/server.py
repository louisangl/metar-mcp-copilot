"""Airport data MCP server — skeleton.

Provides static reference data about airports worldwide:
- ICAO / IATA codes
- Position (lat/lon)
- Elevation
- Country, municipality
- Runways (count, length, surface, identifiers)
- Facility type (large airport / heliport / etc.)

Backend (recommended for MVP):
    OurAirports.com — free CSV download, updated monthly.
    https://ourairports.com/data/

The CSV is downloaded once on startup and cached locally (default in
$CACHE_DIR or ./data/cache).

This server will expose:
- find_airport(query)            : fuzzy search by name / city / IATA / ICAO
- get_airport(icao)              : full record for one ICAO
- list_runways(icao)             : runway-by-runway details
- nearest_airports(lat, lon, n)  : N closest airports to a coordinate
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.airport-data")

mcp = MCPServer(
    "airport-data",
    instructions=(
        "Airport reference data server (OurAirports.com)."
    ),
)


@mcp.tool()
async def get_airport(icao: str) -> dict[str, Any]:
    """Return the full record for a given ICAO airport.

    TODO: download + cache airports.csv from OurAirports on first call.
    Parse with csv module or polars; index by ident column.
    """
    logger.warning("get_airport not yet implemented (icao=%s)", icao)
    return {"error": "Not yet implemented — see TODO in server.py"}


@mcp.tool()
async def find_airport(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Fuzzy search across airports by name, city, IATA, or ICAO.

    TODO: implement using rapidfuzz over the cached CSV.
    """
    logger.warning("find_airport not yet implemented (query=%s)", query)
    return []


@mcp.tool()
async def list_runways(icao: str) -> list[dict[str, Any]]:
    """Return runway-by-runway details for an airport.

    Fields: le_ident, he_ident, length_ft, width_ft, surface, lighted, closed.

    TODO: parse runways.csv from OurAirports.
    """
    logger.warning("list_runways not yet implemented (icao=%s)", icao)
    return []


@mcp.tool()
async def nearest_airports(
    lat: float, lon: float, max_results: int = 5
) -> list[dict[str, Any]]:
    """Return the N closest airports to a given coordinate.

    Args:
        lat: Latitude in degrees (-90 to 90).
        lon: Longitude in degrees (-180 to 180).
        max_results: Maximum number of results to return.

    TODO: implement great-circle distance computation; cache index by hashing
    lat/lon to 1° cells for performance.
    """
    logger.warning("nearest_airports not yet implemented (lat=%s lon=%s)", lat, lon)
    return []


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
