"""Weather in the units and words dispatchers use, from aviationweather.gov JSON.

The API speaks statute miles and codes. A small model misreads both, so the tools translate them
before the model sees them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SM_TO_M = 1609.34
CEILING_COVERS = frozenset({"BKN", "OVC", "OVX", "VV"})
INTENSITY = {"-": "light ", "+": "heavy "}
DESCRIPTORS = {
    "MI": "shallow ", "PR": "partial ", "BC": "patches of ", "DR": "drifting ", "BL": "blowing ",
    "FZ": "freezing ",
}  # fmt: skip
# In French too for the three it mixes up: it translated mist by "brouillard", which is fog.
PHENOMENA = {
    "DZ": "bruine (drizzle)", "RA": "rain", "SN": "snow", "SG": "snow grains", "IC": "ice crystals",
    "PL": "ice pellets", "GR": "hail", "GS": "small hail", "UP": "unknown precipitation",
    "BR": "brume (mist)", "FG": "brouillard (fog)", "FU": "smoke", "VA": "volcanic ash", "DU": "dust", "SA": "sand",
    "HZ": "haze", "PO": "dust whirls", "SQ": "squalls", "FC": "funnel cloud", "SS": "sandstorm",
    "DS": "duststorm",
}  # fmt: skip


def visibility_m(visib: Any) -> int | None:
    """Visibility in metres from the API's statute miles (a number, or '6+').

    '6+' is how the API reports 9999 / P6SM, i.e. 10 km or more: returned as 9999.
    Other values are rounded back to the step reports use (50 m below 800 m, 100 m below 5 km,
    then 1 km): the API keeps two decimals of a mile, which turns 1500 m into 1497.
    """
    if visib is None:
        return None
    text = str(visib).strip()
    if text.endswith("+"):
        return 9999
    try:
        metres = float(text) * SM_TO_M
    except ValueError:
        return None
    step = 50 if metres < 800 else 100 if metres < 5000 else 1000
    return min(round(metres / step) * step, 9999)


def ceiling_ft(clouds: Any) -> int | None:
    """Lowest broken/overcast layer or vertical visibility, in ft; None if no ceiling.

    The API gives no base for a layer on the ground (BKN000), the lowest ceiling there is.
    """
    bases = [
        int(c.get("base") or 0)
        for c in clouds or []
        if c.get("cover") in CEILING_COVERS
        and (c.get("base") is not None or c["cover"] in {"BKN", "OVC"})
    ]
    return min(bases) if bases else None


def _phenomenon(token: str) -> str:
    """One weather group in words: '-SHRA' -> 'light rain showers'. Unknown codes are kept."""
    vicinity, body = token.startswith("VC"), token.removeprefix("VC").lstrip("+-")
    codes = [body[i : i + 2] for i in range(0, len(body), 2)]
    known = {"SH", "TS", *DESCRIPTORS, *PHENOMENA}
    if not codes or not known.issuperset(codes):
        return token
    words = " and ".join(PHENOMENA[c] for c in codes if c in PHENOMENA)
    words = "".join(DESCRIPTORS[c] for c in codes if c in DESCRIPTORS) + words
    if "SH" in codes:
        words = f"{words} showers".strip()
    if "TS" in codes:
        words = f"thunderstorm with {words}" if words else "thunderstorm"
    return INTENSITY.get(token[0], "") + words + (" in the vicinity" if vicinity else "")


def weather_words(wx_string: Any) -> str | None:
    """'-RA BR' -> 'light rain, mist'; None when there is nothing to report."""
    tokens = [t for t in str(wx_string or "").split() if t != "NSW"]
    return ", ".join(_phenomenon(t) for t in tokens) or None


@dataclass(frozen=True)
class Conditions:
    """What one METAR, or one group of a TAF, says about visibility, cloud and weather."""

    visibility_m: int | None  # None: not given
    ceiling_ft: int | None  # None: no ceiling, not given, or obscured
    weather: str | None
    sky_given: bool = True  # a TAF group, or an automatic station, may say nothing about cloud
    sky_obscured: bool = False  # VV///: the sky is hidden and nobody knows how low

    def __str__(self) -> str:
        parts = []
        if self.visibility_m is not None:
            far = self.visibility_m >= 9999
            parts.append("visibility " + ("10 km or more" if far else f"{self.visibility_m} m"))
        if self.sky_obscured:
            parts.append("sky obscured")
        elif self.sky_given:
            parts.append(
                "no ceiling" if self.ceiling_ft is None else f"ceiling {self.ceiling_ft} ft"
            )
        if self.weather:
            parts.append(self.weather)
        return ", ".join(parts)

    @property
    def comparable(self) -> bool:
        """Whether there is anything to compare: 'TEMPO TS' gives no visibility and no cloud."""
        return self.visibility_m is not None or self.sky_given or self.sky_obscured

    def against(self, min_ceiling_ft: int, min_visibility_m: int) -> str:
        """'below minima', 'right at the minima' or 'above minima'."""
        margins = []
        if self.visibility_m is not None:
            margins.append(self.visibility_m - min_visibility_m)
        if self.ceiling_ft is not None:
            margins.append(self.ceiling_ft - min_ceiling_ft)
        if self.sky_obscured or any(m < 0 for m in margins):
            return "below minima"
        return "right at the minima" if 0 in margins else "above minima"


def observed(metar: dict[str, Any]) -> Conditions:
    """Conditions of one METAR."""
    cover = metar.get("cover")
    clouds = metar.get("clouds") or [{"cover": cover}]  # all that is left of BKN000 and VV///
    ceiling = ceiling_ft(clouds)
    return Conditions(
        visibility_m=visibility_m(metar.get("visib")),
        ceiling_ft=ceiling,
        weather=weather_words(metar.get("wxString")),
        sky_given=any(c.get("cover") for c in clouds),
        sky_obscured=ceiling is None and cover == "OVX",
    )


def derived(metar: dict[str, Any]) -> dict[str, Any]:
    """visibility_m, ceiling_ft and weather (in words) for one METAR."""
    c = observed(metar)
    weather = ", ".join(filter(None, [c.weather, "sky obscured" if c.sky_obscured else None]))
    return {
        "visibility_m": c.visibility_m,
        "ceiling_ft": c.ceiling_ft,
        "weather": weather or None,
    }
