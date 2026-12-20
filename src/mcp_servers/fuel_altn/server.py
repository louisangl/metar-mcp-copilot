"""Fuel & alternate planning MCP server — skeleton.

Custom business logic for flight dispatch:
- Estimate trip fuel based on great-circle distance + aircraft cruise burn.
- Identify suitable alternates within a destination's vicinity, respecting
  basic operational criteria (runway length, current/forecast weather, NOTAMs).

This is **not** a certified flight-planning tool. It demonstrates how to
compose multiple MCP servers (weather + airport-data + custom logic) into
domain-specific reasoning useful for an agent demo.

Backends:
- Uses `airport-data` server for runway info and lat/lon.
- Uses `metar-taf` server for current weather.
- Uses `notam` server for active notices.
- Aircraft cruise data: a small hard-coded JSON of common types (A320, A330,
  A350, B737, B777, ATR72, etc.) — to be filled in data/aircraft.json.
"""

from __future__ import annotations

import logging
import math
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.fuel-altn")

mcp = MCPServer(
    "fuel-altn",
    instructions=(
        "Flight planning helpers: fuel estimation and alternate selection. "
        "Demonstrative only, not for operational use."
    ),
)

EARTH_RADIUS_NM = 3440.065  # nautical miles


def _great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in nautical miles using the haversine formula."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_NM * c


@mcp.tool()
async def estimate_trip_fuel(
    departure_icao: str,
    destination_icao: str,
    aircraft_type: str = "A320",
) -> dict[str, Any]:
    """Rough trip fuel estimate from departure to destination.

    Args:
        departure_icao: 4-letter ICAO of departure.
        destination_icao: 4-letter ICAO of destination.
        aircraft_type: Aircraft type (e.g., 'A320', 'B737', 'A330').

    Returns:
        Dict with great_circle_nm, est_flight_time_min, est_trip_fuel_kg,
        plus reserves (contingency, alternate, final reserve) and total fuel
        recommended. Educational only.

    TODO:
        - Fetch coordinates from airport-data server (or local CSV).
        - Lookup cruise speed + burn from data/aircraft.json.
        - Add ICAO-style reserves: 5% contingency + alternate (200nm typical) + 30 min final.
    """
    logger.warning(
        "estimate_trip_fuel not yet implemented (dep=%s dest=%s)",
        departure_icao,
        destination_icao,
    )
    return {"error": "Not yet implemented — see TODO."}


@mcp.tool()
async def find_alternates(
    destination_icao: str,
    aircraft_type: str = "A320",
    max_distance_nm: float = 200.0,
    min_runway_ft: int = 6500,
) -> list[dict[str, Any]]:
    """Suggest suitable alternate airports within range of the destination.

    Filters:
        - Within `max_distance_nm` great-circle of destination.
        - Has at least one runway >= `min_runway_ft` long.
        - Currently above minima per METAR (visibility > 1500m, ceiling > 600ft).

    Args:
        destination_icao: 4-letter ICAO of intended destination.
        aircraft_type: Used to set defaults (e.g., min runway for A320 ≈ 6500ft).
        max_distance_nm: Search radius.
        min_runway_ft: Minimum runway length in feet.

    Returns:
        Ranked list of alternates with reasoning.

    TODO:
        - Compose airport-data.nearest_airports + airport-data.list_runways
          + metar-taf.get_metar_decoded.
    """
    logger.warning(
        "find_alternates not yet implemented (dest=%s)", destination_icao
    )
    return []


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
