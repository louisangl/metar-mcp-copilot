"""Flight tracking MCP server — skeleton.

Real-time ADS-B / Mode-S aircraft tracking using the OpenSky Network REST API.

OpenSky Network: https://opensky-network.org/
- Free tier: anonymous access (rate-limited, lower coverage)
- Authenticated: OAuth2 client credentials only (username/password basic auth
  was retired in March 2026). Create an API client on your OpenSky account
  page, then set OPENSKY_CLIENT_ID + OPENSKY_CLIENT_SECRET in your .env.
  Exchange them for a bearer token at
  https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token
  (grant_type=client_credentials); tokens expire after ~30 minutes.

Endpoints we will use:
- GET /api/states/all              : all current state vectors
- GET /api/states/all?lamin=...    : within a bounding box
- GET /api/states/all?icao24=...   : by aircraft ICAO 24-bit address
- GET /api/flights/aircraft        : history of one aircraft
- GET /api/flights/all             : all flights in a time window

This server will expose:
- aircraft_in_area(lat, lon, radius_nm)   : real-time list within a circle
- aircraft_by_callsign(callsign)          : current position of a specific flight
- aircraft_history(icao24, days)          : recent flights of one aircraft
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.flight-tracking")

mcp = MCPServer(
    "flight-tracking",
    instructions=(
        "Real-time aircraft tracking via OpenSky Network (ADS-B)."
    ),
)


@mcp.tool()
async def aircraft_in_area(
    center_lat: float,
    center_lon: float,
    radius_nm: float = 50.0,
) -> list[dict[str, Any]]:
    """List aircraft currently within `radius_nm` nautical miles of a center.

    Args:
        center_lat: Latitude of the search center.
        center_lon: Longitude of the search center.
        radius_nm: Radius in nautical miles. Default 50.

    Returns:
        List of aircraft state vectors with fields: icao24, callsign, country,
        last_contact, lat, lon, baro_alt_ft, geo_alt_ft, on_ground, velocity_kt,
        heading.

    TODO:
        - Convert nm radius into a lat/lon bounding box (great-circle approx).
        - Query OpenSky /api/states/all with the box.
        - Filter post-hoc by exact distance.
        - Optional auth via env vars.
    """
    logger.warning(
        "aircraft_in_area not yet implemented (lat=%s lon=%s)",
        center_lat,
        center_lon,
    )
    return []


@mcp.tool()
async def aircraft_by_callsign(callsign: str) -> dict[str, Any]:
    """Look up the current state vector of a flight by its callsign.

    Args:
        callsign: Flight callsign (e.g., 'AFR1234', 'IBE0123').

    Returns:
        Single state vector dict, or {'error': '...'} if not currently airborne.

    TODO: scan all states and match callsign (callsigns are 8-char padded).
    """
    logger.warning("aircraft_by_callsign not yet implemented (cs=%s)", callsign)
    return {"error": "Not yet implemented"}


@mcp.tool()
async def aircraft_history(icao24: str, days: int = 7) -> list[dict[str, Any]]:
    """Return the last `days` of flights performed by one aircraft.

    Args:
        icao24: ICAO 24-bit hex transponder code (e.g., '39c1f4').
        days: Look-back window. Default 7. Max recommended 30.

    Returns:
        List of flight legs with fields: firstSeen, lastSeen, estDepartureAirport,
        estArrivalAirport, callsign, icao24.

    TODO: query /api/flights/aircraft with begin/end timestamps.
    """
    logger.warning("aircraft_history not yet implemented (icao24=%s)", icao24)
    return []


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
