"""Flight tracking MCP server.

Real-time ADS-B / Mode-S aircraft tracking from the OpenSky Network REST API
(https://openskynetwork.github.io/opensky-api/rest.html).

Tools:

- aircraft_in_area(center_lat, center_lon, radius_nm, callsign_prefix, max_results)
- aircraft_by_callsign(callsign)
- aircraft_history(icao24, days)

Authentication: anonymous by default (400 API credits/day per IP for /states/*).
Optionally set OPENSKY_CLIENT_ID and OPENSKY_CLIENT_SECRET (OAuth2 client
credentials, created on the OpenSky account page) for a bigger quota and for
the /flights/* endpoint, which the history tool needs. Basic auth was retired
by OpenSky in March 2026 and is not supported. Tokens last ~30 minutes and are
cached in memory.

Usage (stdio):
    python -m metar_copilot.mcp_servers.flight_tracking.server
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import geo, http

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp.flight-tracking")

BASE_URL = "https://opensky-network.org/api"
TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
)
SOURCE = "OpenSky"
AUTH_SOURCE = "OpenSky auth"

M_TO_FT = 3.280839895
MS_TO_KT = 1.943844492
MS_TO_FPM = 196.850394  # m/s -> ft/min
TOKEN_MARGIN_S = 60.0
DEFAULT_TOKEN_TTL_S = 1800.0
MAX_HISTORY_DAYS = 2  # /flights/aircraft rejects intervals longer than 2 days

TYPE_NOTE = (
    "OpenSky state vectors carry no aircraft type or airline name: do not infer "
    "a type (A320, B738...) from the data. The callsign prefix is the airline "
    "ICAO code (AFR = Air France)."
)

mcp = MCPServer(
    "flight-tracking",
    instructions=(
        "Live aircraft positions from OpenSky Network (ADS-B). Positions are "
        "real-time snapshots, not forecasts. Altitudes are in feet, speeds in "
        "knots, distances in nautical miles. Aircraft type is NOT available."
    ),
)

# In-memory OAuth token cache: (access_token, monotonic expiry).
_token_cache: tuple[str, float] | None = None


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


def _credentials() -> tuple[str, str] | None:
    client_id = os.environ.get("OPENSKY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("OPENSKY_CLIENT_SECRET", "").strip()
    if client_id and client_secret:
        return client_id, client_secret
    return None


async def _get_token(*, force: bool = False) -> str | None:
    """Return a cached bearer token, fetching one if needed; None when anonymous."""
    global _token_cache
    creds = _credentials()
    if creds is None:
        return None
    if not force and _token_cache and time.monotonic() < _token_cache[1]:
        return _token_cache[0]
    r = await http.post(
        TOKEN_URL,
        source=AUTH_SOURCE,
        data={
            "grant_type": "client_credentials",
            "client_id": creds[0],
            "client_secret": creds[1],
        },
    )
    body = r.json()
    token = body.get("access_token")
    if not token:
        raise ToolError("OpenSky auth request failed: no access_token in response")
    ttl = float(body.get("expires_in", DEFAULT_TOKEN_TTL_S))
    _token_cache = (token, time.monotonic() + max(ttl - TOKEN_MARGIN_S, 0.0))
    return str(token)


async def _api_get(path: str, params: dict[str, str | int | float]) -> Any:
    """GET an OpenSky endpoint with a bearer token when credentials are configured."""
    for attempt in (0, 1):
        token = await _get_token(force=attempt == 1)
        headers = {"Authorization": f"Bearer {token}"} if token else None
        try:
            r = await http.get(f"{BASE_URL}{path}", source=SOURCE, params=params, headers=headers)
        except ToolError as exc:
            # Expired/revoked token: refresh once, then give up.
            if token and attempt == 0 and "HTTP 401" in str(exc):
                continue
            raise
        return r.json() if r.content else None
    raise ToolError("OpenSky request failed: authentication rejected")  # pragma: no cover


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _iso(epoch: float | int | None) -> str | None:
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _scaled(value: float | None, factor: float, ndigits: int = 0) -> float | int | None:
    if value is None:
        return None
    out = round(value * factor, ndigits)
    return int(out) if ndigits == 0 else out


def _parse_state(row: list[Any]) -> dict[str, Any]:
    """Map an OpenSky positional state vector to a dict with aviation units."""
    return {
        "icao24": row[0],
        "callsign": (row[1] or "").strip() or None,
        "origin_country": row[2],
        "lat": row[6],
        "lon": row[5],
        "baro_altitude_ft": _scaled(row[7], M_TO_FT),
        "geo_altitude_ft": _scaled(row[13], M_TO_FT),
        "on_ground": row[8],
        "ground_speed_kt": _scaled(row[9], MS_TO_KT),
        "track_deg": None if row[10] is None else round(row[10]),
        "vertical_rate_fpm": _scaled(row[11], MS_TO_FPM),
        "squawk": row[14],
        "last_contact": _iso(row[4]),
    }


def _states(payload: Any) -> list[list[Any]]:
    if not payload:
        return []
    states: list[list[Any]] | None = payload.get("states")
    return states or []


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def aircraft_in_area(
    center_lat: float,
    center_lon: float,
    radius_nm: float = 50.0,
    callsign_prefix: str | None = None,
    max_results: int = 25,
) -> dict[str, Any]:
    """List aircraft currently within a radius of a point (live ADS-B snapshot).

    Aircraft TYPE is not available from OpenSky: you cannot filter or report
    "A320" etc. A callsign prefix (airline ICAO code) is the closest proxy.

    Args:
        center_lat: Latitude of the center, decimal degrees (-90..90).
        center_lon: Longitude of the center, decimal degrees (-180..180).
        radius_nm: Search radius in nautical miles (default 50, max 500).
        callsign_prefix: Optional case-insensitive callsign prefix, e.g. 'AFR'
            for Air France, 'EZY' for easyJet.
        max_results: Maximum aircraft returned, nearest first (default 25).

    Returns:
        {"count": matches found, "returned": len(aircraft), "aircraft": [...],
        "note": ...}. Each aircraft has icao24, callsign, origin_country, lat,
        lon, baro_altitude_ft, geo_altitude_ft, on_ground, ground_speed_kt,
        track_deg, vertical_rate_fpm (+ = climbing), squawk, last_contact (ISO
        UTC), distance_nm and bearing_deg (true, from the center to the aircraft).
        Fields are null when the aircraft did not report them. Anonymous access
        is rate-limited (daily credit quota): errors mention it on HTTP 429.
    """
    if not -90 <= center_lat <= 90 or not -180 <= center_lon <= 180:
        raise ToolError("center_lat must be in [-90, 90] and center_lon in [-180, 180]")
    if not 0 < radius_nm <= 500:
        raise ToolError("radius_nm must be in (0, 500]")
    if max_results < 1:
        raise ToolError("max_results must be >= 1")

    lamin, lomin, lamax, lomax = geo.bounding_box(center_lat, center_lon, radius_nm)
    payload = await _api_get(
        "/states/all",
        {"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax},
    )

    prefix = (callsign_prefix or "").strip().upper()
    found: list[dict[str, Any]] = []
    for row in _states(payload):
        if row[5] is None or row[6] is None:
            continue
        dist = geo.great_circle_nm(center_lat, center_lon, row[6], row[5])
        if dist > radius_nm:
            continue
        state = _parse_state(row)
        if prefix and not (state["callsign"] or "").upper().startswith(prefix):
            continue
        state["distance_nm"] = round(dist, 1)
        state["bearing_deg"] = round(
            geo.initial_bearing_deg(center_lat, center_lon, row[6], row[5])
        )
        found.append(state)

    found.sort(key=lambda s: s["distance_nm"])
    shown = found[:max_results]
    return {
        "count": len(found),
        "returned": len(shown),
        "aircraft": shown,
        "note": TYPE_NOTE,
    }


@mcp.tool()
async def aircraft_by_callsign(callsign: str) -> dict[str, Any]:
    """Get the current position and state of one flight by callsign.

    OpenSky cannot filter by callsign server-side, so this scans the global
    snapshot (the cheapest option: 4 API credits). Raises a ToolError when no
    aircraft with that exact callsign is currently being received (not
    airborne, not yet departed, or no ADS-B coverage).

    Args:
        callsign: Flight callsign, e.g. 'AFR1234' (case-insensitive, padding ignored).
            This is the ATC callsign (ICAO airline code + number), not the
            commercial IATA flight number (AF1234).

    Returns:
        One aircraft dict: icao24, callsign, origin_country, lat, lon,
        baro_altitude_ft, geo_altitude_ft, on_ground, ground_speed_kt,
        track_deg, vertical_rate_fpm, squawk, last_contact (ISO UTC), note.
        Aircraft type is not available from OpenSky.
    """
    wanted = callsign.strip().upper()
    if not wanted or len(wanted) > 8:
        raise ToolError("callsign must be 1-8 characters, e.g. 'AFR1234'")
    payload = await _api_get("/states/all", {})
    for row in _states(payload):
        if (row[1] or "").strip().upper() == wanted:
            state = _parse_state(row)
            state["note"] = TYPE_NOTE
            return state
    raise ToolError(
        f"No aircraft with callsign {wanted} currently tracked by OpenSky "
        "(not airborne, not yet departed, or outside ADS-B coverage)."
    )


@mcp.tool()
async def aircraft_history(icao24: str, days: int = 1) -> dict[str, Any]:
    """List recent flight legs of one aircraft (by transponder address).

    Requires OpenSky credentials (env OPENSKY_CLIENT_ID and
    OPENSKY_CLIENT_SECRET on the server); without them a ToolError explains
    this. OpenSky updates flights nightly: today's flights are not included,
    and the window is limited to 2 days.

    Args:
        icao24: 24-bit ICAO transponder address, 6 hex characters (e.g. '3c675a').
            Get it from aircraft_in_area / aircraft_by_callsign.
        days: Look-back window in days, 1 or 2 (default 1).

    Returns:
        {"icao24": ..., "count": n, "flights": [...]} newest first. Each flight
        has callsign, departure_airport and arrival_airport (ICAO, estimated,
        may be null), first_seen and last_seen (ISO UTC). An empty list means
        no flights recorded in the window.
    """
    addr = icao24.strip().lower()
    if len(addr) != 6 or any(c not in "0123456789abcdef" for c in addr):
        raise ToolError("icao24 must be 6 hexadecimal characters, e.g. '3c675a'")
    if not 1 <= days <= MAX_HISTORY_DAYS:
        raise ToolError(f"days must be between 1 and {MAX_HISTORY_DAYS} (OpenSky interval limit)")
    if _credentials() is None:
        raise ToolError(
            "aircraft_history needs OpenSky authentication. Create an API client on "
            "your OpenSky account page and set OPENSKY_CLIENT_ID and "
            "OPENSKY_CLIENT_SECRET in the server environment."
        )

    end = int(time.time())
    begin = end - days * 86400
    try:
        payload = await _api_get("/flights/aircraft", {"icao24": addr, "begin": begin, "end": end})
    except ToolError as exc:
        if "HTTP 404" in str(exc):  # OpenSky answers 404 when there are no flights
            payload = []
        else:
            raise
    flights = [
        {
            "callsign": (f.get("callsign") or "").strip() or None,
            "departure_airport": f.get("estDepartureAirport"),
            "arrival_airport": f.get("estArrivalAirport"),
            "first_seen": _iso(f.get("firstSeen")),
            "last_seen": _iso(f.get("lastSeen")),
        }
        for f in sorted(payload or [], key=lambda f: f.get("firstSeen", 0), reverse=True)
    ]
    return {"icao24": addr, "count": len(flights), "flights": flights}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
