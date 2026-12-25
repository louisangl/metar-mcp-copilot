"""Airport data MCP server.

Static reference data about airports worldwide, from OurAirports.com (public
domain, updated nightly): codes, position, elevation, country, type, runways.

The CSV files are downloaded on first use and cached for 30 days, see
`metar_copilot.common.airports` for the cache location and offline mode.

Tools:
- get_airport(code)                      : one airport, with a runway summary
- find_airport(query, limit)             : search by name, city, ICAO or IATA code
- list_runways(code)                     : runway-by-runway details
- nearest_airports(lat, lon, ...)        : closest airports to a coordinate
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from metar_copilot.common import airports

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.airport-data")

mcp = MCPServer(
    "airport-data",
    instructions=(
        "Airport reference data (OurAirports.com). Codes may be ICAO ('LFBO') or "
        "IATA ('TLS'). Use find_airport when you only have a name or a city."
    ),
)


def _runway_summary(db: airports.AirportDB, airport: airports.Airport) -> dict[str, Any]:
    runways = [r for r in db.runways_for(airport) if not r.closed]
    lengths = [r.length_ft for r in runways if r.length_ft]
    return {
        "runway_count": len(runways),
        "longest_runway_ft": max(lengths) if lengths else None,
    }


@mcp.tool()
async def get_airport(code: str) -> dict[str, Any]:
    """Return the reference record for one airport.

    Args:
        code: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.

    Returns:
        ident, icao, iata, name, type (large_airport, medium_airport, ...), lat, lon
        (degrees), elevation_ft, country (ISO 3166), region, municipality,
        scheduled_service, runway_count (open runways), longest_runway_ft.
    """
    db = await airports.load()
    airport = db.require(code)
    return {**airport.to_dict(), **_runway_summary(db, airport)}


@mcp.tool()
async def find_airport(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search airports by name, city, keyword, ICAO or IATA code.

    Larger airports with scheduled service rank first. Closed airports are skipped.

    Args:
        query: Free text, e.g. 'Toulouse', 'Barajas', 'Marrakech', 'CDG'.
        limit: Maximum number of results (default 5).

    Returns:
        List of {ident, icao, iata, name, type, municipality, country, lat, lon}.
    """
    db = await airports.load()
    keys = ("ident", "icao", "iata", "name", "type", "municipality", "country", "lat", "lon")
    return [{k: a.to_dict()[k] for k in keys} for a in db.search(query, limit=max(1, limit))]


@mcp.tool()
async def list_runways(code: str, include_closed: bool = False) -> list[dict[str, Any]]:
    """List an airport's runways, longest first.

    Args:
        code: Airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.
        include_closed: Also list runways marked closed (default False).

    Returns:
        One dict per runway: le_ident / he_ident (the two runway ends, e.g. '14R' and
        '32L'), length_ft, width_ft, surface, hard_surface, lighted, closed,
        le_heading_deg_true.
    """
    db = await airports.load()
    airport = db.require(code)
    runways = [r for r in db.runways_for(airport) if include_closed or not r.closed]
    runways.sort(key=lambda r: -(r.length_ft or 0))
    return [r.to_dict() for r in runways]


@mcp.tool()
async def nearest_airports(
    lat: float,
    lon: float,
    max_results: int = 5,
    max_distance_nm: float | None = None,
    include_small: bool = False,
) -> list[dict[str, Any]]:
    """Return the airports closest to a coordinate, nearest first.

    Args:
        lat: Latitude in degrees (-90 to 90).
        lon: Longitude in degrees (-180 to 180).
        max_results: Maximum number of airports (default 5).
        max_distance_nm: Only airports within this great-circle distance (nautical miles).
        include_small: Also include small airfields (default: large and medium airports).

    Returns:
        List of {ident, icao, iata, name, type, municipality, country, distance_nm,
        runway_count, longest_runway_ft}.
    """
    db = await airports.load()
    types = ("large_airport", "medium_airport") + (("small_airport",) if include_small else ())
    found = db.nearest(
        lat, lon, max_results=max(1, max_results), max_distance_nm=max_distance_nm, types=types
    )
    keys = ("ident", "icao", "iata", "name", "type", "municipality", "country")
    return [
        {
            **{k: a.to_dict()[k] for k in keys},
            "distance_nm": round(d, 1),
            **_runway_summary(db, a),
        }
        for a, d in found
    ]


def main() -> None:
    """Run the MCP server in stdio mode."""
    logger.info("Starting airport-data MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
