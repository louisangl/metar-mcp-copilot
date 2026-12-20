"""Fuel & alternate planning MCP server.

Two dispatch helpers built on the other data sources:
- estimate_trip_fuel: great-circle distance + a per-type cruise table, with the
  usual reserve components (contingency, alternate, final reserve, taxi).
- find_alternates: airports near the destination with a long enough hard runway,
  ranked by current weather (one METAR request for all candidates) and distance.

This is **not** a certified flight-planning tool. The aircraft figures in
aircraft.json are typical public values; real planning uses the operator's
performance data, winds aloft, the actual route and the regulator's reserve rules.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import airports, http, wx
from metar_copilot.common.geo import great_circle_nm, initial_bearing_deg

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logger = logging.getLogger("mcp.fuel-altn")

mcp = MCPServer(
    "fuel-altn",
    instructions=(
        "Flight planning helpers: trip fuel estimates and alternate airport selection. "
        "Educational estimates only, not for operational use."
    ),
)

ROUTE_FACTOR = 1.05  # airways are longer than the great circle
CLIMB_DESCENT_ALLOWANCE_H = 0.25  # extra time for climb, descent and approach
CONTINGENCY = 0.05  # 5 % of trip fuel
FINAL_RESERVE_H = 0.5  # 30 minutes, counted at cruise fuel flow (conservative)
DEFAULT_ALTERNATE_NM = 200.0  # when no alternate can be found
MAX_AUTO_ALTERNATE_NM = 300.0
CO2_PER_KG_FUEL = 3.16  # kg of CO2 per kg of jet fuel burned
METAR_URL = "https://aviationweather.gov/api/data/metar"
DISCLAIMER = "Educational estimate, not for operational use."


@dataclass(frozen=True)
class AircraftType:
    code: str
    name: str
    cruise_tas_kt: float
    cruise_burn_kg_h: float
    taxi_fuel_kg: float
    min_runway_ft: int
    max_fuel_kg: float


def _load_aircraft() -> tuple[dict[str, AircraftType], dict[str, str]]:
    raw = json.loads((Path(__file__).parent / "aircraft.json").read_text(encoding="utf-8"))
    types = {code: AircraftType(code=code, **spec) for code, spec in raw["types"].items()}
    return types, raw["aliases"]


AIRCRAFT, ALIASES = _load_aircraft()


def aircraft_profile(aircraft_type: str) -> AircraftType:
    """Resolve 'A320', 'a320neo', 'Boeing 737-800', ... to a profile, or raise ToolError."""
    key = aircraft_type.upper().replace(" ", "").replace("AIRBUS", "").replace("BOEING", "")
    code = key if key in AIRCRAFT else ALIASES.get(key)
    if code is None:
        known = ", ".join(sorted(AIRCRAFT))
        raise ToolError(f"Unknown aircraft type '{aircraft_type}'. Known types: {known}.")
    return AIRCRAFT[code]


def _flight_time_h(distance_nm: float, ac: AircraftType) -> float:
    return distance_nm * ROUTE_FACTOR / ac.cruise_tas_kt + CLIMB_DESCENT_ALLOWANCE_H


def _usable_runway(db: airports.AirportDB, airport: airports.Airport, min_ft: int) -> int | None:
    """Longest open hard-surface runway if it is at least `min_ft` long, else None."""
    lengths = [
        r.length_ft
        for r in db.runways_for(airport)
        if not r.closed and r.hard_surface and r.length_ft and r.length_ft >= min_ft
    ]
    return max(lengths) if lengths else None


def _candidates(
    db: airports.AirportDB, dest: airports.Airport, min_runway_ft: int, max_distance_nm: float
) -> list[tuple[airports.Airport, float, int]]:
    """Civil airports (scheduled service) near `dest` with a usable runway, nearest first."""
    found: list[tuple[airports.Airport, float, int]] = []
    for a, d in db.nearest(
        dest.lat, dest.lon, max_results=200, max_distance_nm=max_distance_nm, exclude=dest.ident
    ):
        runway = _usable_runway(db, a, min_runway_ft)
        if a.scheduled_service and a.icao and runway:
            found.append((a, d, runway))
    return found


@mcp.tool()
async def list_aircraft_types() -> list[dict[str, Any]]:
    """List the aircraft types the fuel and alternate tools know, with their assumptions.

    Returns:
        One dict per type: code (e.g. 'A320'), name, cruise_tas_kt, cruise_burn_kg_h,
        taxi_fuel_kg, min_runway_ft, max_fuel_kg.
    """
    return [vars(ac) for ac in AIRCRAFT.values()]


@mcp.tool()
async def estimate_trip_fuel(
    departure: str,
    destination: str,
    aircraft_type: str = "A320",
    alternate: str | None = None,
) -> dict[str, Any]:
    """Rough block fuel estimate for a flight, with the usual reserve components.

    Distance is the great circle x 1.05; time adds 15 min for climb, descent and
    approach; fuel uses the type's average cruise fuel flow. Reserves: 5 % contingency,
    fuel to the alternate, 30 min final reserve, plus taxi. If no alternate is given,
    the nearest civil airport with a long enough runway is used (weather not checked).

    Args:
        departure: ICAO or IATA code of the departure airport (e.g. 'LFBO').
        destination: ICAO or IATA code of the destination (e.g. 'LEMD').
        aircraft_type: Type code or name, e.g. 'A320', 'A320neo', 'B737', 'A350', 'ATR72'.
        alternate: Optional ICAO or IATA code of the destination alternate.

    Returns:
        great_circle_nm, est_flight_time_min, fuel_kg (taxi, trip, contingency,
        alternate, final_reserve, total_block), alternate details, co2_trip_kg,
        within_fuel_capacity, assumptions, disclaimer. Masses in kg.
    """
    ac = aircraft_profile(aircraft_type)
    db = await airports.load()
    dep, dest = db.require(departure), db.require(destination)
    distance = great_circle_nm(dep.lat, dep.lon, dest.lat, dest.lon)
    time_h = _flight_time_h(distance, ac)
    trip = time_h * ac.cruise_burn_kg_h

    if alternate:
        alt = db.require(alternate)
        alt_distance = great_circle_nm(dest.lat, dest.lon, alt.lat, alt.lon)
        alt_info: dict[str, Any] = {"ident": alt.ident, "name": alt.name, "selection": "given"}
    else:
        candidates = _candidates(db, dest, ac.min_runway_ft, MAX_AUTO_ALTERNATE_NM)
        if candidates:
            a, alt_distance, _ = candidates[0]
            alt_info = {
                "ident": a.ident,
                "name": a.name,
                "selection": "nearest civil airport with a long enough runway, weather not checked",
            }
        else:
            alt_distance = DEFAULT_ALTERNATE_NM
            alt_info = {"ident": None, "name": None, "selection": "assumed 200 nm"}
    alt_info["distance_nm"] = round(alt_distance, 1)

    fuel = {
        "taxi": ac.taxi_fuel_kg,
        "trip": trip,
        "contingency": CONTINGENCY * trip,
        "alternate": _flight_time_h(alt_distance, ac) * ac.cruise_burn_kg_h,
        "final_reserve": FINAL_RESERVE_H * ac.cruise_burn_kg_h,
    }
    fuel["total_block"] = sum(fuel.values())
    return {
        "aircraft": {"code": ac.code, "name": ac.name},
        "departure": {"ident": dep.ident, "name": dep.name},
        "destination": {"ident": dest.ident, "name": dest.name},
        "great_circle_nm": round(distance, 1),
        "est_flight_time_min": round(time_h * 60),
        "fuel_kg": {k: round(v) for k, v in fuel.items()},
        "alternate": alt_info,
        "co2_trip_kg": round(trip * CO2_PER_KG_FUEL),
        "within_fuel_capacity": fuel["total_block"] <= ac.max_fuel_kg,
        "assumptions": [
            f"cruise {ac.cruise_tas_kt:.0f} kt TAS at {ac.cruise_burn_kg_h:.0f} kg/h, no wind",
            f"route = great circle x {ROUTE_FACTOR}, +{CLIMB_DESCENT_ALLOWANCE_H * 60:.0f} min "
            "climb/descent/approach",
            "contingency 5 % of trip, final reserve 30 min at cruise fuel flow",
        ],
        "disclaimer": DISCLAIMER,
    }


@mcp.tool()
async def find_alternates(
    destination: str,
    aircraft_type: str = "A320",
    max_distance_nm: float = 200.0,
    min_runway_ft: int | None = None,
    min_ceiling_ft: int = 600,
    min_visibility_m: int = 1500,
    max_results: int = 5,
) -> list[dict[str, Any]]:
    """Suggest alternate airports for a destination, ranked by current weather then distance.

    Candidates are civil airports with scheduled service within `max_distance_nm` that
    have an open hard runway at least `min_runway_ft` long. Their current METARs are
    fetched in one request and compared with simplified minima (ceiling and visibility).

    Args:
        destination: ICAO or IATA code of the intended destination (e.g. 'LEMD').
        aircraft_type: Type code or name, sets the default runway length (e.g. 'A320').
        max_distance_nm: Search radius around the destination (default 200 nm).
        min_runway_ft: Minimum runway length; defaults to the aircraft type's value.
        min_ceiling_ft: Simplified ceiling minimum (default 600 ft).
        min_visibility_m: Simplified visibility minimum (default 1500 m).
        max_results: Maximum number of alternates returned (default 5).

    Returns:
        List of {ident, name, distance_nm, bearing_deg (from the destination),
        longest_usable_runway_ft, weather: {flight_category, ceiling_ft, visibility_m,
        raw_metar}, suitable (bool or null if no METAR), reason}. Suitable ones first.
    """
    ac = aircraft_profile(aircraft_type)
    db = await airports.load()
    dest = db.require(destination)
    runway_min = min_runway_ft or ac.min_runway_ft
    candidates = _candidates(db, dest, runway_min, max_distance_nm)[: max(1, max_results) * 2]
    if not candidates:
        return []

    ids = ",".join(a.icao for a, _, _ in candidates)
    metars = http.json_list(
        await http.get(
            METAR_URL, source="aviationweather.gov", params={"ids": ids, "format": "json"}
        )
    )
    by_icao = {m.get("icaoId"): m for m in metars}

    results: list[dict[str, Any]] = []
    for a, distance, runway in candidates:
        m = by_icao.get(a.icao)
        weather: dict[str, Any] = {
            "flight_category": None,
            "ceiling_ft": None,
            "visibility_m": None,
        }
        if m is None:
            suitable, reason = None, "no current METAR, weather unknown"
        else:
            ceiling, vis = wx.ceiling_ft(m.get("clouds")), wx.visibility_m(m.get("visib"))
            weather = {
                "flight_category": m.get("fltCat"),
                "ceiling_ft": ceiling,
                "visibility_m": vis,
                "raw_metar": m.get("rawOb"),
            }
            problems = []
            if ceiling is not None and ceiling < min_ceiling_ft:
                problems.append(f"ceiling {ceiling} ft < {min_ceiling_ft} ft")
            if vis is not None and vis < min_visibility_m:
                problems.append(f"visibility {vis} m < {min_visibility_m} m")
            suitable = not problems
            reason = "above simplified minima" if suitable else "; ".join(problems)
        results.append(
            {
                "ident": a.ident,
                "name": a.name,
                "distance_nm": round(distance, 1),
                "bearing_deg": round(initial_bearing_deg(dest.lat, dest.lon, a.lat, a.lon)),
                "longest_usable_runway_ft": runway,
                "weather": weather,
                "suitable": suitable,
                "reason": reason,
            }
        )
    rank = {True: 0, None: 1, False: 2}
    results.sort(key=lambda r: (rank[r["suitable"]], r["distance_nm"]))
    return results[: max(1, max_results)]


def main() -> None:
    """Run the MCP server in stdio mode."""
    logger.info("Starting fuel-altn MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
