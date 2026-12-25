"""Can a flight land at a given place and time? The TAF against approach minima."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from metar_copilot.common import replay, taf, wx
from metar_copilot.common.reports import Report, metars_and_tafs, station_name
from metar_copilot.common.times import clock

ILS_CAT_I = (200, 800)  # decision height in ft, visibility in m
ALTERNATE = (600, 1500)  # simplified, and higher on purpose: an alternate must not fail too
METAR_REACH = timedelta(hours=2)  # beyond, today's observation only misleads


async def check(
    code: str, at: datetime, min_ceiling_ft: int, min_visibility_m: int
) -> dict[str, Any]:
    """`judge` with the latest reports."""
    metar, report = (await metars_and_tafs([code]))[code]
    return judge(code, metar, report, at, min_ceiling_ft, min_visibility_m)


def judge(
    code: str,
    metar: Report | str,
    report: Report | str,
    at: datetime,
    min_ceiling_ft: int,
    min_visibility_m: int,
) -> dict[str, Any]:
    """airport, name, time, verdict, forecast lines, and the METAR if `at` is close to now."""
    result: dict[str, Any] = {
        "airport": code,
        "name": station_name(report, metar),
        "time": f"{clock(at)} UTC",
    }
    if isinstance(report, str):
        result |= {"verdict": taf.UNKNOWN, "forecast": [f"TAF {report}"]}
    else:
        verdict, lines = taf.outlook(report, at, min_ceiling_ft, min_visibility_m)
        result |= {
            "verdict": verdict,
            "forecast": lines or ["the TAF does not cover this time"],
            "taf_issued": taf.issued(report),
        }
    if abs(at - replay.now()) <= METAR_REACH:
        result["observed"] = (
            f"METAR {metar}"
            if isinstance(metar, str)
            else _observed(metar, min_ceiling_ft, min_visibility_m)
        )
    return result


def _observed(metar: dict[str, Any], min_ceiling_ft: int, min_visibility_m: int) -> str:
    seen, at = wx.observed(metar), datetime.fromtimestamp(metar["obsTime"], UTC)
    status = seen.against(min_ceiling_ft, min_visibility_m) if seen.comparable else taf.UNKNOWN
    return f"{clock(at)} UTC: {str(seen) or 'no visibility or cloud reported'}: {status}"


def minima_text(min_ceiling_ft: int, min_visibility_m: int) -> str:
    notes = {
        ILS_CAT_I: " (ILS CAT I, assumed: the approach chart decides)",
        ALTERNATE: " (simplified, for an alternate)",
    }
    note = notes.get((min_ceiling_ft, min_visibility_m), "")
    return f"ceiling {min_ceiling_ft} ft, visibility {min_visibility_m} m{note}"
