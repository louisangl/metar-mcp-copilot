"""Fuel & alternate planning MCP server.

Dispatch helpers built on the other data sources:
- prepare_flight: a whole flight in one call. The arrival time is computed, the forecast is
  compared with landing minima at both ends, and an alternate is chosen on its own forecast.
- estimate_trip_fuel: great-circle distance + a per-type cruise table, with the
  usual reserve components (contingency, alternate, final reserve, taxi).
- find_alternates: airports near the destination with a long enough hard runway, ranked by
  their forecast at the time the flight would reach them, then by distance.

This is **not** a certified flight-planning tool. The aircraft figures in
aircraft.json are typical public values; real planning uses the operator's
performance data, winds aloft, the actual route and the regulator's reserve rules.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import airports, landing, replay, reports, taf
from metar_copilot.common.geo import compass, great_circle_nm, initial_bearing_deg
from metar_copilot.common.times import clock, parse_utc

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
ALTERNATES_CHECKED = 20  # the nearest ones, whose weather comes in one request
REJECTED_SHOWN = 5
TIMES_AGREE = timedelta(minutes=15)
BEST_FIRST = (taf.ABOVE, taf.RISK, taf.AT_TIMES, taf.UNKNOWN, taf.BELOW)
CO2_PER_KG_FUEL = 3.16  # kg of CO2 per kg of jet fuel burned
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


async def _alternates(
    db: airports.AirportDB,
    dest: airports.Airport,
    ac: AircraftType,
    arriving: datetime,
    *,
    max_distance_nm: float,
    min_runway_ft: int,
    minima: tuple[int, int],
) -> list[dict[str, Any]]:
    """Airports near `dest`, judged at the time the flight would reach them, best first."""
    options = _candidates(db, dest, min_runway_ft, max_distance_nm)[:ALTERNATES_CHECKED]
    found = await reports.metars_and_tafs(a.station for a, _, _ in options) if options else {}
    judged: list[dict[str, Any]] = []
    for a, distance, runway in options:
        minutes = round(_flight_time_h(distance, ac) * 60)
        at = arriving + timedelta(minutes=minutes)
        bearing = initial_bearing_deg(dest.lat, dest.lon, a.lat, a.lon)
        judged.append(
            {
                **landing.judge(a.station, *found[a.station], at, *minima),
                "name": a.name,
                "distance_nm": round(distance, 1),
                "direction": compass(bearing),
                "flight_time_min": minutes,
                "longest_usable_runway_ft": runway,
            }
        )
    return sorted(judged, key=lambda r: (BEST_FIRST.index(r["verdict"]), r["distance_nm"]))


@mcp.tool()
async def list_aircraft_types() -> list[dict[str, Any]]:
    """List the aircraft types the fuel and alternate tools know, with their assumptions.

    Returns:
        One dict per type: code (e.g. 'A320'), name, cruise_tas_kt, cruise_burn_kg_h,
        taxi_fuel_kg, min_runway_ft, max_fuel_kg.
    """
    return [vars(ac) for ac in AIRCRAFT.values()]


@mcp.tool()
async def prepare_flight(
    departure: str,
    destination: str,
    departure_utc: str | None = None,
    arrival_utc: str | None = None,
    aircraft_type: str = "A320",
) -> dict[str, Any]:
    """Prepare a flight: arrival time, weather at both ends, alternate airport, fuel.

    Use it as soon as the user gives a route ("TLS ORY 6am A350"). The forecast is read at the
    time that matters for each airport and compared with landing minima here: report the
    verdicts, do not judge the weather again. NOTAMs are not included.

    Args:
        departure: Departure airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.
        destination: Destination, written the same way.
        departure_utc: Departure time in UTC, 'HH:MM' or 'YYYY-MM-DD HH:MM'. Default: now.
        arrival_utc: Arrival time instead, only if that is what the user gave: never both.
        aircraft_type: Type code or name, e.g. 'A320', 'B737', 'A350'.

    Returns:
        aircraft, distance_nm, flight_time_min, then departure, destination and alternate, each
        with airport, name, time, verdict (is the forecast above the minima?) and the forecast
        lines behind it; minima; nearer_but_not_chosen (five at most, with their verdict);
        fuel_kg (with that alternate), within_fuel_capacity. A departure airport that may go
        below landing minima calls for a take-off alternate: the flight could not come back.
    """
    now = replay.now()
    ac = aircraft_profile(aircraft_type)
    db = await airports.load()
    dep, dest = db.require(departure), db.require(destination)
    distance = great_circle_nm(dep.lat, dep.lon, dest.lat, dest.lon)
    duration = timedelta(minutes=round(_flight_time_h(distance, ac) * 60))
    leaving = parse_utc(departure_utc, now) if departure_utc else now
    if arrival_utc:
        # "Arrives at 23:00", asked at 21:00 for a flight of eight hours, is tomorrow evening.
        arriving = parse_utc(arrival_utc, now + duration)
        if departure_utc and abs(leaving + duration - arriving) > TIMES_AGREE:
            raise ToolError(
                f"The flight takes {duration.seconds // 60} min: leaving at {clock(leaving)} it "
                f"does not arrive at {clock(arriving)}. Give only the time the user gave: "
                "departure_utc or arrival_utc."
            )
        leaving = arriving - duration
    at_departure, at_destination, options = await asyncio.gather(
        landing.check(dep.station, leaving, *landing.ILS_CAT_I),
        landing.check(dest.station, leaving + duration, *landing.ILS_CAT_I),
        _alternates(
            db,
            dest,
            ac,
            leaving + duration,
            max_distance_nm=MAX_AUTO_ALTERNATE_NM,
            min_runway_ft=ac.min_runway_ft,
            minima=landing.ALTERNATE,
        ),
    )
    alternate: dict[str, Any] = {
        "airport": None,
        "note": f"none found within {MAX_AUTO_ALTERNATE_NM:.0f} nm: the fuel assumes one "
        f"{DEFAULT_ALTERNATE_NM:.0f} nm away",
    }
    if options:
        alternate = {**options[0], "minima": landing.minima_text(*landing.ALTERNATE)}
    nearer = [
        f"{o['airport']} ({o['name']}): {o['verdict']}"
        for o in options
        if o["distance_nm"] < alternate["distance_nm"]
    ]
    plan = await estimate_trip_fuel(dep.ident, dest.ident, ac.code, alternate["airport"])
    return {
        "aircraft": ac.name,
        "distance_nm": plan["great_circle_nm"],
        "flight_time_min": plan["est_flight_time_min"],
        "departure": at_departure,
        "destination": at_destination,
        "minima": landing.minima_text(*landing.ILS_CAT_I),
        "alternate": alternate,
        "nearer_but_not_chosen": nearer[:REJECTED_SHOWN],
        "fuel_kg": plan["fuel_kg"],
        "within_fuel_capacity": plan["within_fuel_capacity"],
        "disclaimer": DISCLAIMER,
    }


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
    the nearest civil airport with a long enough runway is used, whatever its weather:
    prepare_flight chooses one on its forecast.

    Args:
        departure: Departure airport as the user wrote it: 'LFBO', 'TLS' or 'Toulouse'.
        destination: Destination, written the same way.
        aircraft_type: Type code or name, e.g. 'A320', 'A320neo', 'B737', 'A350', 'ATR72'.
        alternate: Optional destination alternate, written the same way.

    Returns:
        great_circle_nm, est_flight_time_min, fuel_kg (taxi, trip, contingency,
        alternate, final_reserve, total_block), alternate details, co2_trip_kg,
        within_fuel_capacity, fuel_capacity_kg, assumptions, disclaimer. Masses in kg.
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
    alt_time_h = _flight_time_h(alt_distance, ac)
    alt_info["distance_nm"] = round(alt_distance, 1)
    alt_info["flight_time_min"] = round(alt_time_h * 60)

    fuel = {
        "taxi": ac.taxi_fuel_kg,
        "trip": trip,
        "contingency": CONTINGENCY * trip,
        "alternate": alt_time_h * ac.cruise_burn_kg_h,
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
        "fuel_capacity_kg": ac.max_fuel_kg,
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
    arrival_utc: str | None = None,
    max_distance_nm: float = 200.0,
    min_runway_ft: int | None = None,
    min_ceiling_ft: int = landing.ALTERNATE[0],
    min_visibility_m: int = landing.ALTERNATE[1],
    max_results: int = 5,
) -> dict[str, Any]:
    """Where to divert: airports near a destination, ranked by their forecast, then distance.

    Candidates are the twenty nearest civil airports with airline service and an open hard
    runway long enough for the aircraft. Each forecast is read at the time the flight would get there
    and compared with minima here: report the verdicts, do not judge the weather again.

    Args:
        destination: Intended destination as the user wrote it: 'LEMD', 'MAD' or 'Madrid'.
        aircraft_type: Type code or name, sets the runway length needed (e.g. 'A320').
        arrival_utc: When the flight reaches the destination, in UTC, 'HH:MM' or
            'YYYY-MM-DD HH:MM'. Default: now.
        max_distance_nm: Search radius around the destination (default 200 nm).
        min_runway_ft: Minimum runway length; defaults to the aircraft type's value.
        min_ceiling_ft: Ceiling minimum for an alternate (default 600 ft, higher than landing
            minima on purpose: change it only if the user gives a value).
        min_visibility_m: Visibility minimum for an alternate (default 1500 m, same remark).
        max_results: Maximum number of alternates returned (default 5).

    Returns:
        destination, arrival, minima, and alternates, best first: {airport, name, time (when
        the flight would get there), verdict, forecast lines, taf_issued, observed (latest
        METAR, if that time is within two hours), distance_nm and direction (from the
        destination), flight_time_min, longest_usable_runway_ft}.
    """
    ac = aircraft_profile(aircraft_type)
    db = await airports.load()
    dest, now = db.require(destination), replay.now()
    arriving = parse_utc(arrival_utc, now) if arrival_utc else now
    minima = (min_ceiling_ft, min_visibility_m)
    found = await _alternates(
        db,
        dest,
        ac,
        arriving,
        max_distance_nm=max_distance_nm,
        min_runway_ft=min_runway_ft or ac.min_runway_ft,
        minima=minima,
    )
    return {
        "destination": dest.station,
        "arrival": f"{clock(arriving)} UTC",
        "minima": landing.minima_text(*minima),
        "alternates": found[: max(1, max_results)],
    }


def main() -> None:
    """Run the MCP server in stdio mode."""
    logger.info("Starting fuel-altn MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
