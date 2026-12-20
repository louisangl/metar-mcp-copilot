"""Derived weather fields from aviationweather.gov JSON (units models get wrong)."""

from __future__ import annotations

from typing import Any

SM_TO_M = 1609.34
CEILING_COVERS = frozenset({"BKN", "OVC", "OVX", "VV"})


def visibility_m(visib: Any) -> int | None:
    """Visibility in metres from the API's statute miles (a number, or '6+').

    '6+' is how the API reports 9999 / P6SM, i.e. 10 km or more: returned as 9999.
    """
    if visib is None:
        return None
    text = str(visib).strip()
    if text.endswith("+"):
        return 9999
    try:
        return min(round(float(text) * SM_TO_M), 9999)
    except ValueError:
        return None


def ceiling_ft(clouds: Any) -> int | None:
    """Lowest broken/overcast layer or vertical visibility, in ft; None if no ceiling."""
    bases = [
        int(c["base"])
        for c in clouds or []
        if c.get("cover") in CEILING_COVERS and c.get("base") is not None
    ]
    return min(bases) if bases else None


def derived(observation: dict[str, Any]) -> dict[str, Any]:
    """visibility_m and ceiling_ft for one METAR (or TAF period) dict."""
    return {
        "visibility_m": visibility_m(observation.get("visib")),
        "ceiling_ft": ceiling_ft(observation.get("clouds")),
    }
