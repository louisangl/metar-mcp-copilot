"""Spherical-earth geodesy, good to a fraction of a percent: plenty for dispatch estimates."""

from __future__ import annotations

import math

EARTH_RADIUS_NM = 3440.065
NM_PER_DEG_LAT = 60.0
COMPASS = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest")


def great_circle_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in nautical miles (haversine)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_NM * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial true course from point 1 to point 2, in degrees [0, 360)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)
    y = math.sin(d_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def compass(bearing_deg: float) -> str:
    """246 -> 'southwest'. Left to do it alone, a small model said 'northwest'."""
    return COMPASS[round(bearing_deg / 45) % 8]


def bounding_box(lat: float, lon: float, radius_nm: float) -> tuple[float, float, float, float]:
    """(lamin, lomin, lamax, lomax) of a box that contains the circle of `radius_nm`.

    The box is a superset of the circle: filter by `great_circle_nm` afterwards.
    """
    d_lat = radius_nm / NM_PER_DEG_LAT
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    d_lon = min(radius_nm / (NM_PER_DEG_LAT * cos_lat), 180.0)
    return (
        max(lat - d_lat, -90.0),
        max(lon - d_lon, -180.0),
        min(lat + d_lat, 90.0),
        min(lon + d_lon, 180.0),
    )
