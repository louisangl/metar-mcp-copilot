"""Airport and runway reference data from OurAirports (public domain, updated nightly).

The two CSV files (~16 MB) are downloaded on first use into a cache directory and
refreshed after 30 days. Set METAR_COPILOT_DATA_DIR to choose the directory and
METAR_COPILOT_OFFLINE=1 to never download (use whatever is there).

https://ourairports.com/data/
"""

from __future__ import annotations

import asyncio
import csv
import json
import logging
import os
import re
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import get_close_matches
from pathlib import Path
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common.geo import bounding_box, great_circle_nm

logger = logging.getLogger("metar_copilot.airports")

BASE_URL = "https://davidmegginson.github.io/ourairports-data"
FILES = ("airports.csv", "runways.csv")
MAX_AGE_S = 30 * 24 * 3600
DOWNLOAD_TIMEOUT = 120.0

# Hard surfaces, as OurAirports spells them (free text, so match on prefixes).
HARD_SURFACE_PREFIXES = ("ASP", "CON", "PEM", "BIT", "TAR", "PAV", "ASPH", "CONC")
TYPE_RANK = {"large_airport": 3, "medium_airport": 2, "small_airport": 1}
WORDS = re.compile(r"\w+")
SAINT = {"st": "saint", "ste": "sainte"}
CITY_END = re.compile(r"\s*[(,/]")  # 'Paris (Orly, Val-de-Marne)', 'Toulouse/Blagnac'


def data_dir() -> Path:
    default = Path.home() / ".cache" / "metar-mcp-copilot"
    return Path(os.environ.get("METAR_COPILOT_DATA_DIR") or default)


def fold(text: str) -> str:
    """Casefold and strip accents, so 'Barajas' matches 'barajas' and 'Orléans' 'orleans'."""
    norm = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in norm if not unicodedata.combining(c))


def _key(name: str) -> str:
    """How names are compared: 'Saint-Exupéry', 'saint exupery' and 'St Exupéry' are the same."""
    return " ".join(SAINT.get(w, w) for w in WORDS.findall(fold(name)))


def _load_cities() -> dict[str, list[str]]:
    """Names OurAirports does not have (Genève, Orly) or gives to several places (Naples)."""
    table = json.loads((Path(__file__).parent / "cities.json").read_text(encoding="utf-8"))
    return {_key(n): codes.split() for names, codes in table.items() for n in names.split(",")}


CITIES = _load_cities()


def _float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _int(value: str) -> int | None:
    f = _float(value)
    return None if f is None else round(f)


@dataclass(frozen=True)
class Runway:
    le_ident: str
    he_ident: str
    length_ft: int | None
    width_ft: int | None
    surface: str
    lighted: bool
    closed: bool
    le_heading_deg_true: float | None

    @property
    def hard_surface(self) -> bool:
        return self.surface.upper().startswith(HARD_SURFACE_PREFIXES)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["hard_surface"] = self.hard_surface
        return d


@dataclass(frozen=True)
class Airport:
    ident: str
    icao: str
    iata: str
    name: str
    type: str
    lat: float
    lon: float
    elevation_ft: int | None
    country: str
    region: str
    municipality: str
    scheduled_service: bool
    keywords: str = field(default="", repr=False)

    @property
    def station(self) -> str:
        """The code weather reports use."""
        return self.icao or self.ident

    @property
    def words(self) -> set[str]:
        """Every word that names it: 'toulouse', 'blagnac', 'tls'..."""
        return set(_key(f"{self.name} {self.municipality} {self.keywords} {self.iata}").split())

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        del d["keywords"]
        return d


class AirportDB:
    """In-memory index of OurAirports airports and runways."""

    def __init__(self, airports: list[Airport], runways: dict[str, list[Runway]]) -> None:
        self.airports = airports
        self.runways = runways
        self._by_code: dict[str, Airport] = {}
        # Later keys win, so register the weakest identifiers first.
        for a in airports:
            if a.iata:
                self._by_code.setdefault(a.iata.upper(), a)
        for a in airports:
            for code in (a.ident, a.icao):
                if code:
                    self._by_code[code.upper()] = a

    @classmethod
    def from_csv(cls, directory: Path) -> AirportDB:
        names: dict[str, list[str]] = {}
        for name, idents in CITIES.items():
            for ident in idents:
                names.setdefault(ident, []).append(name)
        airports: list[Airport] = []
        with (directory / "airports.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                lat, lon = _float(row["latitude_deg"]), _float(row["longitude_deg"])
                if lat is None or lon is None:
                    continue
                airports.append(
                    Airport(
                        ident=row["ident"],
                        icao=row.get("icao_code", "") or row.get("gps_code", ""),
                        iata=row["iata_code"],
                        name=row["name"],
                        type=row["type"],
                        lat=lat,
                        lon=lon,
                        elevation_ft=_int(row["elevation_ft"]),
                        country=row["iso_country"],
                        region=row["iso_region"],
                        municipality=row["municipality"],
                        scheduled_service=row["scheduled_service"] == "yes",
                        keywords=", ".join(
                            filter(None, [row.get("keywords"), *names.get(row["ident"], [])])
                        ),
                    )
                )
        runways: dict[str, list[Runway]] = {}
        with (directory / "runways.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                runways.setdefault(row["airport_ident"], []).append(
                    Runway(
                        le_ident=row["le_ident"],
                        he_ident=row["he_ident"],
                        length_ft=_int(row["length_ft"]),
                        width_ft=_int(row["width_ft"]),
                        surface=row["surface"],
                        lighted=row["lighted"] == "1",
                        closed=row["closed"] == "1",
                        le_heading_deg_true=_float(row["le_heading_degT"]),
                    )
                )
        logger.info("Loaded %d airports, %d with runways", len(airports), len(runways))
        return cls(airports, runways)

    def get(self, code: str) -> Airport | None:
        """Look up by OurAirports ident, ICAO code, or (3 letters) IATA code."""
        return self._by_code.get(code.strip().upper())

    def require(self, code: str) -> Airport:
        """The airport for a code ('LFBO', 'TLS') or the name of just one ('Toulouse')."""
        text = code.strip()
        if not _key(text):
            raise ToolError("No airport given. Give its code or its name.")
        airport = self.get(text)
        word = text.istitle()  # PAU is in Myanmar, Pau in France
        if airport and airport.scheduled_service and not word:
            return airport
        found = self.named(text)
        if len(found) == 1:
            return found[0]
        near = found
        if not near and (airport is None or word):
            near = self._alike(text)
        if near:
            problem = "has several airports" if found else "is not the name of an airline airport"
            names = ", ".join(f"{a.ident} ({a.name})" for a in near)
            raise ToolError(f"'{text}' {problem}. Give a code: {names}?")
        if airport is None:
            raise ToolError(f"Unknown airport: '{text}'. Give its code, or its name in English.")
        return airport

    def named(self, text: str) -> list[Airport]:
        """The airline airports of that city or name, never a guess: several if in doubt."""
        key = _key(text)
        if key in CITIES:
            return [a for ident in CITIES[key] if (a := self.get(ident))]
        airlines = [a for a in self.airports if a.scheduled_service and a.type in TYPE_RANK]
        found = [
            a
            for a in airlines
            if key
            and (
                _key(CITY_END.split(a.municipality)[0]) == key
                or f"{_key(a.name)} ".startswith(f"{key} ")
            )
        ]
        words = set(key.split())
        if not found and len(words) > 1:  # 'Madrid-Barajas', 'Paris CDG'
            found = [a for a in airlines if words <= a.words]
        return found

    def _alike(self, text: str) -> list[Airport]:
        """What to suggest for a name: the same words, or nearly, but not just the same letters.

        'Anvers' is in 'Danvers', and 'Le Caire' in 'Martinique Aimé Césaire'.
        """
        q, words = fold(text), set(_key(text).split())
        same = [a for a in self._ranked(q, fuzzy=False) if a.type in TYPE_RANK and words <= a.words]
        return (same or self._ranked(q, fuzzy=True))[:5]

    def runways_for(self, airport: Airport) -> list[Runway]:
        return self.runways.get(airport.ident, [])

    def search(self, query: str, limit: int = 5) -> list[Airport]:
        """Rank airports for a free-text query (code, name, city, keywords)."""
        q = fold(query.strip())
        if not q:
            return []
        exact = self.get(query)
        # No substring match: tolerate spelling variants ('Marrakech' vs 'Marrakesh')
        # on airports with scheduled service, which keeps the fuzzy pass cheap.
        results = (self._ranked(q, fuzzy=False) or self._ranked(q, fuzzy=True))[:limit]
        if exact is not None:
            results = [exact, *[a for a in results if a is not exact][: limit - 1]]
        return results

    def _ranked(self, q: str, *, fuzzy: bool) -> list[Airport]:
        """Airports matching every word of a folded query, best first."""
        tokens = q.split()
        scored: list[tuple[float, Airport]] = []
        for a in self.airports:
            if a.type == "closed" or (fuzzy and not a.scheduled_service):
                continue
            haystack = fold(f"{a.name} {a.municipality} {a.keywords}")
            if fuzzy:
                words = re.findall(r"\w+", haystack)
                if not all(get_close_matches(t, words, n=1, cutoff=0.8) for t in tokens):
                    continue
            elif not all(t in haystack for t in tokens):
                continue
            score = 30.0 if fuzzy else 50.0
            if fold(a.name).startswith(q) or fold(a.municipality).startswith(q):
                score += 20
            score += 8 * TYPE_RANK.get(a.type, 0) + (5 if a.scheduled_service else 0)
            scored.append((score, a))
        return [a for _, a in sorted(scored, key=lambda s: -s[0])]

    def nearest(
        self,
        lat: float,
        lon: float,
        *,
        max_results: int = 5,
        max_distance_nm: float | None = None,
        types: tuple[str, ...] = ("large_airport", "medium_airport"),
        exclude: str | None = None,
    ) -> list[tuple[Airport, float]]:
        """Closest airports of the given types, as (airport, distance_nm), nearest first."""
        box = bounding_box(lat, lon, max_distance_nm) if max_distance_nm else None
        # The box stops at 180°, the circle does not: there, latitude alone narrows the search.
        date_line = box is not None and (box[1] <= -180 or box[3] >= 180)
        found: list[tuple[Airport, float]] = []
        for a in self.airports:
            if types and a.type not in types:
                continue
            if exclude and a.ident == exclude:
                continue
            if box and not box[0] <= a.lat <= box[2]:
                continue
            if box and not date_line and not box[1] <= a.lon <= box[3]:
                continue
            d = great_circle_nm(lat, lon, a.lat, a.lon)
            if max_distance_nm is None or d <= max_distance_nm:
                found.append((a, d))
        found.sort(key=lambda x: x[1])
        return found[:max_results]


_db: AirportDB | None = None
_lock = asyncio.Lock()


def reset_cache() -> None:
    """Forget the loaded data (tests use this after pointing at fixture files)."""
    global _db
    _db = None


def _stale(path: Path) -> bool:
    return not path.exists() or time.time() - path.stat().st_mtime > MAX_AGE_S


async def _download(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
        for name in FILES:
            tmp = directory / f"{name}.part"
            async with client.stream("GET", f"{BASE_URL}/{name}") as r:
                r.raise_for_status()
                with tmp.open("wb") as f:
                    async for chunk in r.aiter_bytes():
                        f.write(chunk)
            tmp.replace(directory / name)
            logger.info("Downloaded %s", name)


async def load() -> AirportDB:
    """Return the airport database, downloading or refreshing the CSVs if needed."""
    global _db
    async with _lock:
        if _db is not None:
            return _db
        directory = data_dir()
        paths = [directory / name for name in FILES]
        offline = os.environ.get("METAR_COPILOT_OFFLINE") == "1"
        if not offline and any(_stale(p) for p in paths):
            try:
                await _download(directory)
            except httpx.HTTPError as exc:
                if not all(p.exists() for p in paths):
                    raise ToolError(f"Could not download OurAirports data: {exc}") from exc
                logger.warning("OurAirports refresh failed, using cached files: %s", exc)
        if not all(p.exists() for p in paths):
            raise ToolError(f"OurAirports data missing in {directory} (offline mode).")
        _db = await asyncio.to_thread(AirportDB.from_csv, directory)
        return _db
