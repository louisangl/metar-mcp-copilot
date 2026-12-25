"""Latest METARs and TAFs by station, from aviationweather.gov."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import http

BASE_URL = "https://aviationweather.gov/api/data"
SOURCE = "aviationweather.gov"

Report = dict[str, Any]


async def latest(kind: str, codes: Iterable[str]) -> dict[str, Report]:
    """The most recent 'metar' or 'taf' of each station, in one request."""
    ids = ",".join(dict.fromkeys(codes))
    r = await http.get(f"{BASE_URL}/{kind}", source=SOURCE, params={"ids": ids, "format": "json"})
    found: dict[str, Report] = {}
    for report in http.json_list(r):
        found.setdefault(str(report.get("icaoId")), report)
    return found


async def metars_and_tafs(codes: Iterable[str]) -> dict[str, tuple[Report | str, Report | str]]:
    """METAR and TAF of each station; in place of a missing one, the reason in words."""
    codes = list(codes)
    metars, tafs = await asyncio.gather(
        latest("metar", codes), latest("taf", codes), return_exceptions=True
    )
    return {code: (_pick(metars, code), _pick(tafs, code)) for code in codes}


def _pick(reports: dict[str, Report] | BaseException, code: str) -> Report | str:
    if isinstance(reports, ToolError):
        return f"error: {reports}"
    if isinstance(reports, BaseException):
        raise reports
    return reports.get(code, "not available")


def station_name(*reports: Report | str) -> str | None:
    """The name the weather service gives the station, from the first report that has one."""
    names = (r.get("name") for r in reports if isinstance(r, dict))
    return next(filter(None, names), None)
