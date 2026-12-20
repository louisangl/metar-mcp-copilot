"""NOTAM MCP server.

NOTAMs (Notices to Airmen) are time-critical advisories about facility, service,
procedure or hazard changes that affect operations.

Tools:

- get_notams(icao, hours_ahead, critical_only, max_results) : NOTAMs active in a window
- search_notams(query, icao, max_results)                   : full-text search at one airport

Every NOTAM is parsed from its ICAO text (item id, Q-line, B/C validity, E text),
the Q-code is decoded (subject + condition) and an ``is_critical`` heuristic flags
closures, unserviceable ILS/navaids, runway lighting outages and airspace
restrictions at the field. Cancellation NOTAMs (NOTAMC) are skipped.

Backends (one HTTP request per tool call, selected with ``NOTAM_BACKEND``)
---------------------------------------------------------------------------
Source research, 2026-12-20 (there is NO free, keyless source that covers European
or African airports today):

- ``navcanada``  NAV CANADA Collaborative Flight Planning Service
  (https://plan.navcanada.ca/weather/api/alpha/). No key, verified live. Only
  returns data for Canadian locations (CY*/CZ*): LFPG and KJFK return nothing.
  Aerodrome NOTAMs only; FIR-level NOTAMs (item A = FIR) are not returned.
- ``faa``  FAA NOTAM API (https://external-api.faa.gov/notamapi/v1/notams), the
  official API on api.faa.gov. Needs a free client id/secret, given through
  ``FAA_NOTAM_CLIENT_ID`` and ``FAA_NOTAM_CLIENT_SECRET``. It is the only
  candidate that can serve international ICAO locations. NOT verified live here
  (no credentials in the development environment): the response parsing follows
  the documented schema and is covered by an offline fixture only.

``NOTAM_BACKEND`` is ``auto`` (default: FAA when both credentials are set, else
NAV CANADA for Canadian codes, else a ToolError explaining what to configure),
``faa`` or ``navcanada``.

Rejected sources: FAA NOTAM Search website (notams.aim.faa.gov/notamSearch) answers
HTTP 403 (Akamai) to non-browser clients and is not an API, so it is not used;
FAA NMS (access by request to notams@faa.gov); ICAO API Data Service, Autorouter
(HTTP 401, login required), Notamify, SkyLink (all keyed); EUROCONTROL EAD (no
public API, account required); NATS PIB XML (UK only, keyless: possible future
adapter for EG* airports).

Limits: not for operational use. Freshness is that of the upstream service. The
D) schedule field is not interpreted, so a NOTAM active only on some hours of the
window can be listed. Dates are UTC.

Usage (stdio mode):
    python -m metar_copilot.mcp_servers.notam.server
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import http
from metar_copilot.common.icao import normalize_icao

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("mcp.notam")

USER_AGENT = "metar-mcp-copilot (educational project)"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json"}

NAVCANADA_URL = "https://plan.navcanada.ca/weather/api/alpha/"
NAVCANADA = "NAV CANADA"
FAA_URL = "https://external-api.faa.gov/notamapi/v1/notams"
FAA = "FAA NOTAM API"

ENV_BACKEND = "NOTAM_BACKEND"
ENV_FAA_ID = "FAA_NOTAM_CLIENT_ID"
ENV_FAA_SECRET = "FAA_NOTAM_CLIENT_SECRET"

mcp = MCPServer(
    "notam",
    instructions=(
        "NOTAM (Notice to Airmen) server. Use 4-letter ICAO airport codes. "
        "get_notams lists the NOTAMs active in the next hours (critical ones first), "
        "search_notams searches the text of one airport's NOTAMs. Coverage depends on "
        "the configured backend: without FAA credentials only Canadian airports "
        "work. Informational only, not for operational use."
    ),
)

# ---------------------------------------------------------------------------
# Q-code decoding
# ---------------------------------------------------------------------------

# Subject: letters 2-3 of the Q-code (QMRLC -> "MR").
SUBJECTS: dict[str, str] = {
    "MR": "Runway",
    "MX": "Taxiway",
    "MA": "Movement area",
    "MN": "Apron",
    "FA": "Aerodrome",
    "IC": "ILS",
    "ID": "ILS DME",
    "IG": "ILS glide path",
    "IL": "ILS localizer",
    "IS": "ILS category I",
    "IT": "ILS category II",
    "IU": "ILS category III",
    "NV": "VOR",
    "NB": "NDB",
    "ND": "DME",
    "NM": "VOR/DME",
    "NT": "TACAN",
    "LR": "Runway lighting (all)",
    "LL": "Runway lighting (low intensity)",
    "LX": "Taxiway centre line lighting",
    "LY": "Taxiway edge lighting",
    "LE": "Runway edge lighting",
    "LC": "Runway centre line lighting",
    "LH": "Runway lighting (high intensity)",
    "LT": "Threshold lighting",
    "LZ": "Touchdown zone lighting",
    "LA": "Approach lighting",
    "LP": "PAPI",
    "OB": "Obstacle",
    "OL": "Obstacle lights",
    "PI": "Instrument approach procedure",
    "PD": "Departure procedure",
    "PA": "Arrival procedure",
    "SA": "ATIS",
    "RT": "Temporary restricted area",
    "RD": "Danger area",
    "RP": "Prohibited area",
    "RR": "Restricted area",
    "WU": "Unmanned aircraft",
    "WM": "Missile, gun or rocket firing",
    "WE": "Exercises",
    "WP": "Parachute jumping",
}
# Group fallbacks when the exact pair is unknown (first letter of the subject).
SUBJECT_GROUPS: dict[str, str] = {
    "M": "Movement area",
    "F": "Facilities",
    "I": "Instrument landing system",
    "N": "Navigation aid",
    "L": "Lighting",
    "O": "Obstacle",
    "P": "Procedure",
    "R": "Airspace restriction",
    "W": "Navigation warning",
    "C": "Communications",
    "S": "Air traffic service",
}
# Condition: letters 4-5 of the Q-code (QMRLC -> "LC").
CONDITIONS: dict[str, str] = {
    "AC": "withdrawn for maintenance",
    "AH": "hours of service changed",
    "AK": "resumed normal operation",
    "AL": "operative with limitations",
    "AO": "operational",
    "AP": "available on prior permission",
    "AR": "available on request",
    "AS": "unserviceable",
    "AU": "not available",
    "AW": "completely withdrawn",
    "CA": "activated",
    "CC": "completed",
    "CD": "deactivated",
    "CE": "erected",
    "CG": "downgraded",
    "CH": "changed",
    "CM": "displaced",
    "CN": "cancelled",
    "CO": "operating",
    "CR": "temporarily replaced",
    "CS": "installed",
    "CT": "on test, do not use",
    "HV": "work completed",
    "HW": "work in progress",
    "LC": "closed",
    "LT": "limited",
    "XX": "other",
}

# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_ID_RE = re.compile(r"\(?\s*([A-Z]\d{4}/\d{2})\s+NOTAM([NRC])")
_Q_RE = re.compile(
    r"Q\)\s*([A-Z]{4})/Q([A-Z]{4})/[^/]*/[^/]*/[^/]*/\d{3}/\d{3}/(\d{4}[NS]\d{5}[EW])?(\d{3})?"
)
_B_RE = re.compile(r"\bB\)\s*(\d{10})")
_C_RE = re.compile(r"\bC\)\s*(PERM|\d{10})(\s*EST)?")
_E_RE = re.compile(r"\bE\)\s*(.*?)(?=\n\s*[FG]\)|\Z)", re.DOTALL)
_A_RE = re.compile(r"\bA\)\s*([A-Z0-9 ]+?)\s*(?=B\))")

_RWY_CLOSED_RE = re.compile(r"\b(RWY|AD|AERODROME|AIRPORT)\b[^\n]*\b(CLSD|CLOSED)\b")
_AID_OUT_RE = re.compile(
    r"\b(ILS|LOC|LOCALIZER|GP|GLIDE ?PATH|VOR|NDB|DME)\b[^\n]*"
    r"(\bU/S\b|UNSERVICEABLE|OUT OF SERVICE|NOT AVBL|NOT AVAILABLE)"
)

_UNAVAILABLE = {"AS", "AU", "AW", "LC", "CT"}
_RUNWAY_LIGHTING = {"LR", "LL", "LE", "LC", "LH", "LT", "LZ"}


@dataclass
class Notam:
    """One parsed NOTAM. ``start``/``end`` are None when unknown / permanent."""

    id: str
    location: str
    kind: str  # N (new), R (replace) or C (cancel)
    start: datetime | None
    end: datetime | None
    end_label: str | None  # "PERM" or None
    end_estimated: bool
    q_code: str
    subject: str
    condition: str
    radius_nm: int | None
    is_critical: bool
    raw_text: str

    def as_dict(self) -> dict[str, Any]:
        effective_to: str
        if self.end is not None:
            effective_to = _iso(self.end)
        else:
            effective_to = self.end_label or "PERM"
        out: dict[str, Any] = {
            "id": self.id,
            "location": self.location,
            "effective_from": _iso(self.start) if self.start else "",
            "effective_to": effective_to,
            "q_code": self.q_code,
            "subject": self.subject,
            "condition": self.condition,
            "is_critical": self.is_critical,
            "raw_text": self.raw_text,
        }
        if self.end_estimated:
            out["end_estimated"] = True
        return out


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def _parse_icao_date(s: str) -> datetime:
    """YYMMDDHHMM (UTC) -> datetime."""
    return datetime.strptime(s, "%y%m%d%H%M").replace(tzinfo=UTC)


def _parse_iso(value: Any) -> datetime | None:
    """ISO 8601 from an upstream field; naive values are UTC. None if unparsable."""
    if not isinstance(value, str) or not value or value.upper() in ("PERM", "EST"):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def decode_q_code(q_code: str) -> tuple[str, str]:
    """Return (subject, condition) in plain English for a code like 'QMRLC'."""
    code = q_code.upper()
    if len(code) != 5 or not code.startswith("Q"):
        return "other", "other"
    subj_key, cond_key = code[1:3], code[3:5]
    subject = SUBJECTS.get(subj_key) or SUBJECT_GROUPS.get(subj_key[0], "other")
    condition = CONDITIONS.get(cond_key, "other")
    return subject, condition


def is_critical(q_code: str, text: str, radius_nm: int | None = None) -> bool:
    """Heuristic: closure, unserviceable ILS/navaid, runway lighting out, airspace restriction."""
    code = q_code.upper()
    subj, cond = (code[1:3], code[3:5]) if len(code) == 5 else ("", "")
    unavailable = cond in _UNAVAILABLE
    if subj in {"MR", "MA", "FA"} and unavailable:
        return True
    if subj[:1] in {"I", "N"} and subj and unavailable and cond != "LC":
        return True
    if subj in _RUNWAY_LIGHTING and cond in {"AS", "AU", "AW", "CT"}:
        return True
    if (
        subj[:1] == "R"
        and cond not in {"CD", "AK", "CN", "CC"}
        and (radius_nm is None or radius_nm <= 10)
    ):
        return True
    # Text fallback for "other"/unknown Q-codes and formats without a Q-line.
    if cond in {"XX", ""} or subj not in SUBJECTS:
        body = text.upper()
        if _RWY_CLOSED_RE.search(body):
            return True
        if _AID_OUT_RE.search(body):
            return True
    return False


def parse_notam(
    raw: str,
    *,
    location: str = "",
    start: Any = None,
    end: Any = None,
) -> Notam | None:
    """Parse one ICAO-format NOTAM. ``start``/``end`` are upstream fallbacks (ISO strings)."""
    raw = raw.strip()
    if raw.startswith("("):
        raw = raw[1:]
    if raw.endswith(")"):
        raw = raw[:-1]
    m = _ID_RE.search(raw)
    if not m:
        return None
    notam_id, kind = m.group(1), m.group(2)

    q_code, radius = "", None
    q = _Q_RE.search(raw)
    if q:
        q_code = "Q" + q.group(2)
        if q.group(4):
            radius = int(q.group(4))
    subject, condition = decode_q_code(q_code) if q_code else ("other", "other")

    a = _A_RE.search(raw)
    loc = a.group(1).split()[0] if a else location

    start_dt = _parse_icao_date(b.group(1)) if (b := _B_RE.search(raw)) else _parse_iso(start)
    end_dt: datetime | None
    end_label: str | None = None
    estimated = False
    c = _C_RE.search(raw)
    if c:
        if c.group(1) == "PERM":
            end_dt, end_label = None, "PERM"
        else:
            end_dt = _parse_icao_date(c.group(1))
            estimated = bool(c.group(2))
    else:
        end_dt = _parse_iso(end)
        if end_dt is None:
            end_label = "PERM"

    e = _E_RE.search(raw)
    text = e.group(1) if e else raw
    return Notam(
        id=notam_id,
        location=loc or location,
        kind=kind,
        start=start_dt,
        end=end_dt,
        end_label=end_label,
        end_estimated=estimated,
        q_code=q_code,
        subject=subject,
        condition=condition,
        radius_nm=radius,
        is_critical=is_critical(q_code, text, radius),
        raw_text=raw,
    )


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


def _no_backend_error(code: str) -> ToolError:
    return ToolError(
        f"NOTAMs for {code} could not be checked: their status is UNKNOWN, which is not "
        f"the same as no NOTAMs. The keyless backend (NAV CANADA) only "
        f"covers Canadian airports (CY*/CZ*). For other airports the server needs free "
        f"FAA NOTAM API credentials in the environment variables {ENV_FAA_ID} and "
        f"{ENV_FAA_SECRET} (register on https://api.faa.gov)."
    )


def _select_backend(code: str) -> str:
    choice = os.environ.get(ENV_BACKEND, "auto").strip().lower()
    have_faa = bool(os.environ.get(ENV_FAA_ID) and os.environ.get(ENV_FAA_SECRET))
    if choice not in {"auto", "faa", "navcanada"}:
        raise ToolError(f"Invalid {ENV_BACKEND}='{choice}'. Expected auto, faa or navcanada.")
    if choice == "faa" or (choice == "auto" and have_faa):
        if not have_faa:
            raise ToolError(f"The faa backend needs {ENV_FAA_ID} and {ENV_FAA_SECRET} to be set.")
        return "faa"
    if code.startswith(("CY", "CZ")):
        return "navcanada"
    raise _no_backend_error(code)


async def _fetch_navcanada(code: str) -> list[Notam]:
    r = await http.get(
        NAVCANADA_URL, source=NAVCANADA, params={"site": code, "alpha": "notam"}, headers=HEADERS
    )
    try:
        items = r.json().get("data") or []
    except ValueError as exc:
        raise ToolError(f"{NAVCANADA} returned an unreadable response") from exc
    notams: list[Notam] = []
    for item in items:
        try:
            raw = json.loads(item.get("text") or "{}").get("raw") or ""
        except (ValueError, AttributeError):
            continue
        n = parse_notam(
            raw,
            location=item.get("location") or "",
            start=item.get("startValidity"),
            end=item.get("endValidity"),
        )
        # The service also returns neighbours (radial search) and FIR-level notices.
        if n and n.location == code:
            notams.append(n)
    return notams


async def _fetch_faa(code: str) -> list[Notam]:
    headers = {
        **HEADERS,
        "client_id": os.environ[ENV_FAA_ID],
        "client_secret": os.environ[ENV_FAA_SECRET],
    }
    r = await http.get(
        FAA_URL,
        source=FAA,
        params={"icaoLocation": code, "pageSize": 1000, "pageNum": 1},
        headers=headers,
    )
    try:
        items = r.json().get("items") or []
    except ValueError as exc:
        raise ToolError(f"{FAA} returned an unreadable response") from exc

    notams: list[Notam] = []
    for item in items:
        core = ((item.get("properties") or {}).get("coreNOTAMData") or {}).get("notam") or {}
        raw = core.get("icaoMessage") or core.get("text") or ""
        n = parse_notam(
            raw,
            location=core.get("icaoLocation") or core.get("location") or code,
            start=core.get("effectiveStart"),
            end=core.get("effectiveEnd"),
        )
        if n:
            notams.append(n)
    return notams


async def _fetch(code: str) -> tuple[list[Notam], str]:
    backend = _select_backend(code)
    logger.info("notam fetch icao=%s backend=%s", code, backend)
    notams = await (_fetch_faa(code) if backend == "faa" else _fetch_navcanada(code))
    return notams, FAA if backend == "faa" else NAVCANADA


def _active_between(n: Notam, start: datetime, end: datetime) -> bool:
    """True if the NOTAM's validity overlaps [start, end]."""
    if n.start and n.start > end:
        return False
    return not (n.end and n.end < start)


def _sort_key(n: Notam) -> tuple[int, datetime]:
    return (0 if n.is_critical else 1, n.start or datetime.min.replace(tzinfo=UTC))


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def get_notams(
    icao: str,
    hours_ahead: int = 24,
    critical_only: bool = False,
    max_results: int = 25,
) -> dict[str, Any]:
    """List the NOTAMs of an airport that are active at some point from now to now + hours_ahead.

    Each NOTAM has: id, location, effective_from / effective_to (ISO 8601 UTC, or
    "PERM"; end_estimated=true when the end is only estimated), q_code with decoded
    subject and condition, is_critical (heuristic: runway/aerodrome closed, ILS or
    navaid unserviceable, runway lighting out, airspace restriction at the field)
    and raw_text. Critical NOTAMs come first, then by start time. Cancellation
    NOTAMs are skipped. Informational only, not for operational use.

    Args:
        icao: 4-letter ICAO airport code (e.g., 'CYUL'; other regions need FAA
              credentials configured on the server, otherwise an error explains it).
        hours_ahead: Window length in hours from now (1-720). Default 24.
        critical_only: If true, return only the NOTAMs flagged is_critical.
        max_results: Maximum number of NOTAMs returned (1-100). Default 25.

    Returns:
        Dict with icao, source, window (from/to), total_matching, returned,
        truncated and notams[]. An empty notams[] means none are active.

    Raises:
        ToolError: if the ICAO code is malformed, no backend covers the airport, or
        the upstream call fails.
    """
    code = normalize_icao(icao)
    hours = _clamp(hours_ahead, 1, 720)
    limit = _clamp(max_results, 1, 100)
    notams, source = await _fetch(code)

    now = datetime.now(UTC)
    end = now + timedelta(hours=hours)
    active = [n for n in notams if n.kind != "C" and _active_between(n, now, end)]
    if critical_only:
        active = [n for n in active if n.is_critical]
    active.sort(key=_sort_key)
    return {
        "icao": code,
        "source": source,
        "window": {"from": _iso(now), "to": _iso(end)},
        "total_matching": len(active),
        "returned": min(len(active), limit),
        "truncated": len(active) > limit,
        "notams": [n.as_dict() for n in active[:limit]],
    }


@mcp.tool()
async def search_notams(
    query: str, icao: str | None = None, max_results: int = 10
) -> dict[str, Any]:
    """Case-insensitive full-text search in the currently valid NOTAMs of one airport.

    The source cannot search without a location, so `icao` is required in practice.
    Every word of the query must appear in the NOTAM text or in its decoded subject
    or condition (so 'runway closed' also finds 'RWY 09/27 CLSD' coded as
    Runway/closed, and 'ILS' or 'PAPI' work). Expired NOTAMs are ignored; critical
    ones come first. Informational only, not for operational use.

    Args:
        query: Words to look for (e.g., 'runway closed', 'PAPI', 'crane').
        icao: 4-letter ICAO airport code whose NOTAMs are searched (required).
        max_results: Maximum number of NOTAMs returned (1-100). Default 10.

    Returns:
        Dict with icao, source, query, total_matching, returned, truncated and
        notams[] (same item shape as get_notams).

    Raises:
        ToolError: if icao is missing or malformed, the query is empty, no backend
        covers the airport, or the upstream call fails.
    """
    if not icao or not icao.strip():
        raise ToolError("icao is required: NOTAMs can only be searched for a given airport.")
    terms = query.lower().split()
    if not terms:
        raise ToolError("query is empty.")
    code = normalize_icao(icao)
    limit = _clamp(max_results, 1, 100)
    notams, source = await _fetch(code)

    now = datetime.now(UTC)
    matches = []
    for n in notams:
        if n.kind == "C" or (n.end and n.end < now):
            continue
        haystack = f"{n.raw_text} {n.subject} {n.condition}".lower()
        if all(t in haystack for t in terms):
            matches.append(n)
    matches.sort(key=_sort_key)
    return {
        "icao": code,
        "source": source,
        "query": query,
        "total_matching": len(matches),
        "returned": min(len(matches), limit),
        "truncated": len(matches) > limit,
        "notams": [n.as_dict() for n in matches[:limit]],
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Run the MCP server in stdio mode (default for local clients)."""
    logger.info("Starting notam MCP server (stdio).")
    mcp.run()


if __name__ == "__main__":
    main()
