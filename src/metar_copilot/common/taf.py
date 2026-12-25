"""TAFs in plain words, and what they say about one arrival time.

A TAF is a main forecast plus groups that amend it: FM and BECMG replace it, TEMPO and PROB add
something that may happen. How much each group counts follows EASA's "Application of aerodrome
forecasts" for non-commercial flights (AMC1 NCO.OP.160; the rules for airlines, Part-CAT, were
not checked):

- BECMG: a deterioration counts from the start of the change, an improvement from its end;
- TEMPO, or PROB30/40 alone: lasting deteriorations (mist, fog, low cloud) count, showers and
  thunderstorms may be ignored;
- PROB30/40 TEMPO: may be ignored for planning, so it is reported as a risk;
- a temporary improvement never counts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any

from metar_copilot.common import wx
from metar_copilot.common.times import clock, span

GROUP = re.compile(r"\s(?=(?:FM\d{6}|BECMG|PROB\d{2}|TEMPO)\b)")
WINDOW = timedelta(hours=1)  # planning looks one hour either side of the arrival
SHOWERY = re.compile(r"SH|TS|SQ")
LASTING = re.compile(r"FG|BR|HZ|FU|DU|SA|DS|SS")

ABOVE = "above minima"
RISK = "above minima, with a risk of going below"
AT_TIMES = "at times below minima"
BELOW = "below minima"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Period:
    """One group of a TAF. `settled` is when a BECMG change is complete."""

    start: datetime
    end: datetime
    conditions: wx.Conditions
    wind: str | None
    temporary: bool = False  # TEMPO
    probability: int | None = None  # PROB30 / PROB40
    settled: datetime | None = None
    showery: bool = False

    @property
    def main(self) -> bool:
        return not self.temporary and self.probability is None

    @property
    def likelihood(self) -> str:
        chance = f"{self.probability} % chance" if self.probability else ""
        return ", ".join(filter(None, [chance, "at times" if self.temporary else ""]))

    def __str__(self) -> str:
        when = span(self.start, self.end)
        if self.settled:
            when = f"changing {span(self.start, self.settled)}, then until {clock(self.end)}"
        head = ", ".join(filter(None, [self.likelihood, when]))
        return f"{head} UTC: {', '.join(filter(None, [self.wind, str(self.conditions)]))}"

    def overlaps(self, start: datetime, end: datetime) -> bool:
        return self.start < end and self.end > start


def _groups(raw: str) -> list[str]:
    """The raw text of each group: the main forecast, then one per change."""
    groups: list[str] = []
    for part in GROUP.split(raw):
        if groups and re.fullmatch(r"PROB\d{2}", groups[-1].strip()):
            groups[-1] += f" {part}"  # PROB40 TEMPO is one group
        else:
            groups.append(part)
    return groups


def _wind(f: dict[str, Any]) -> str | None:
    speed, direction = f.get("wspd"), f.get("wdir")
    if speed is None:
        return None
    if speed == 0:
        return "wind calm"
    origin = f"{direction}°" if isinstance(direction, int) else "variable"
    gusts = f" gusting {f['wgst']} kt" if f.get("wgst") else ""
    return f"wind {origin} {speed} kt{gusts}"


def _time(epoch: Any) -> datetime:
    return datetime.fromtimestamp(int(epoch), UTC)


def periods(report: dict[str, Any]) -> list[Period]:
    """The groups of a TAF, from aviationweather.gov's JSON."""
    forecasts = report.get("fcsts") or []
    raw = _groups(str(report.get("rawTAF") or ""))
    texts = raw if len(raw) == len(forecasts) else [""] * len(forecasts)
    found: list[Period] = []
    for f, text in zip(forecasts, texts, strict=True):
        # Vertical visibility comes apart from the cloud layer, and VV/// not at all: read the text.
        clouds = [
            {**c, "base": f.get("vertVis")} if c.get("cover") == "OVX" else c
            for c in f.get("clouds") or []
        ]
        codes = str(f.get("wxString") or "")
        change = f.get("fcstChange")
        found.append(
            Period(
                start=_time(f["timeFrom"]),
                end=_time(f["timeTo"]),
                conditions=wx.Conditions(
                    visibility_m=wx.visibility_m(f.get("visib")),
                    ceiling_ft=wx.ceiling_ft(clouds),
                    weather=wx.weather_words(codes),
                    sky_given=bool(clouds),
                    sky_obscured="VV///" in text,
                ),
                wind=_wind(f),
                temporary=change == "TEMPO",
                probability=f.get("probability"),
                settled=_time(f["timeBec"]) if change == "BECMG" and f.get("timeBec") else None,
                showery=bool(SHOWERY.search(codes)) and not LASTING.search(codes),
            )
        )
    return found


def issued(report: dict[str, Any]) -> str:
    return f"{clock(datetime.fromisoformat(report['issueTime']))} UTC"


def _in_force(found: list[Period], valid_to: Any) -> list[Period]:
    """Main periods, each kept until the change that ends it is complete."""
    main = [p for p in found if p.main]
    if main and valid_to:  # the API may leave out a last change that only concerns the wind
        main[-1] = replace(main[-1], end=max(main[-1].end, _time(valid_to)))
    kept = [replace(p, end=after.settled or after.start) for p, after in pairwise(main)]
    merged: list[Period] = []
    for p in kept + main[-1:]:
        if merged and p.conditions == merged[-1].conditions:  # only the wind changes
            merged[-1] = replace(merged[-1], end=p.end)
        else:
            merged.append(p)
    return merged


def _bounds(p: Period, start: datetime, end: datetime) -> str:
    """When a period applies, as far as it matters for a window: '' if it covers it all."""
    if p.settled and p.settled > start:
        return f"changing {span(p.start, p.settled)} UTC"
    if p.start > start and p.end < end:
        return f"{span(p.start, p.end)} UTC"
    if p.start > start:
        return f"from {clock(p.start)} UTC"
    return "" if p.main and p.end >= end else f"until {clock(p.end)} UTC"


def outlook(
    report: dict[str, Any], arrival: datetime, min_ceiling_ft: int, min_visibility_m: int
) -> tuple[str, list[str]]:
    """Verdict for an arrival, and one line per forecast that supports it."""
    found = periods(report)
    main = _in_force(found, report.get("validTimeTo"))
    if not any(p.start <= arrival <= p.end for p in main):
        return UNKNOWN, []
    start, end = arrival - WINDOW, arrival + WINDOW
    verdicts, lines = {ABOVE}, []
    for p in [*main, *(p for p in found if not p.main)]:
        if not p.overlaps(start, end) or not str(p.conditions):
            continue
        head = ", ".join(filter(None, [p.likelihood or "main forecast", _bounds(p, start, end)]))
        if not p.conditions.comparable:
            lines.append(f"{head}: {p.conditions}")
            continue
        status = p.conditions.against(min_ceiling_ft, min_visibility_m)
        lines.append(f"{head}: {p.conditions}: {status}")
        if status != BELOW:
            continue
        if p.main:
            verdicts.add(BELOW if p.start <= arrival <= p.end else AT_TIMES)
        else:
            planned = not p.showery and not (p.temporary and p.probability)
            verdicts.add(AT_TIMES if planned else RISK)
    return next(v for v in (BELOW, AT_TIMES, RISK, ABOVE) if v in verdicts), lines
