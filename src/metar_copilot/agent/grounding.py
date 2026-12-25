"""What the model brings that nobody gave it: airports and times in its calls, figures in answers.

A small model fills gaps with plausible values. Asked about Bordeaux, it passed LFBO, which is
Toulouse; asked who was flying around Toulouse, it listed five aircraft without calling the
traffic tool. So both are compared, in code, with the questions and the tool results.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common.airports import Airport, AirportDB, fold

DIGIT_GROUP = re.compile(r"(?<=\d)[\s,.\u00a0\u202f'](?=\d{3}(?!\d))")
THREE_DECIMALS = re.compile(r"(?<![\d.,])\d{1,3}\.\d{3}(?![\d.,]*\d)")
DATE = re.compile(  # 2026, but not 2045 ft
    r"\b20\d\d-\d\d-\d\d|\b20[23]\d\b(?!\s?(?:ft|feet|pieds|m|km|nm|kt|kg|lb|t)\b)"
)
TIME = re.compile(  # 18:00, 18h00, 1800Z, 241800Z, and both ends of '0600 à 1100 UTC'
    r"\b(\d{1,2})(?::|\s?h\s?)(\d\d)(?:\b|(?=Z\b))"
    r"|\b(?:\d\d)?(\d\d)(\d\d)(?=(?:\s?(?:-|\u2013|à|to|et|and)\s?\d{4})?\s?(?:Z|UTC)\b)",
    re.IGNORECASE,
)
HOUR = re.compile(  # '23h', '9 heures', '6am', '09 UTC'
    r"(?<![\w.,:])(\d{1,2})\s?(h|heures?|am|pm|utc|z)\b", re.IGNORECASE
)
# In an answer, '2 h' is also a duration: it is a time after one of these words.
CLOCK_WORD = re.compile(
    r"\b(?:à|vers|avant|après|dès|depuis|jusqu.à|at|by|before|after|around|until|from|since) $",
    re.IGNORECASE,
)
LOCAL_TIME = re.compile(  # then the model is right to convert
    r"\b(?:local(?:e|es)?|LT|CES?T|heure (?:fran[cç]aise|d.été|d.hiver)|(?-i:heure de [A-Z])\w+"
    r"|(?-i:[A-Z])[a-z]+ time)\b",
    re.IGNORECASE,
)
FLIGHT_TIME = re.compile(r"flight_time_min\W+(\d+)")
TAF_HOURS = re.compile(r"\b\d\d(\d\d)/\d\d(\d\d)\b|\bFM\d\d(\d\d)")  # 2418/2600, FM251200
FIGURE = re.compile(  # '3900', '3900kg', but not A320
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)(?![.,]?\d)"
    # The unit may come after a second number: '3500 x 45 m', 'entre 3000 et 3500 m'.
    r"(?:(?=(?:\s?(?:x|\u00d7|et|à|and|to|-|\u2013)\s?\d+(?:[.,]\d+)?)?\s?"
    r"(k?m|(?:kilo)?m[eè]tres?|(?:kilo)?meters?)\b))?",
    re.IGNORECASE,
)
CALLSIGN = re.compile(  # AFR1234, but not RWY32, QNH1025 or ATR72
    r"\b(?!(?:QNH|QFE|RWY|RVR|ILS|VOR|DME|VRB|FEW|SCT|BKN|OVC|ATR|CRJ|ERJ|DHC)\d)"
    r"[A-Z]{3}\d{1,4}[A-Z]{0,2}\b"
)
KILOMETRES = re.compile(r"(\d+(?:\.\d+)?) ?km\b")
WIND = re.compile(r"\b(\d{3})\d{2,3}(?:G\d{2,3})?KT")
CLOUD = re.compile(r"(?:FEW|SCT|BKN|OVC|VV)(\d{3})")
FEET_TO_M, NM_TO_KM = 0.3048, 1.852  # the tools give ft, nm and kt
SMALLEST = 100  # below, a number is as likely a rank, a count or a date

CLOSE = 0.7  # 'Bruxelles' is Brussels (0.71), 'Rennes' is not Nantes (0.67)
GENERIC_WORDS = {
    "airport", "aeroport", "international", "intl", "arpt", "departure", "destination",
    "alternate", "depart", "arrivee", "runway", "piste", "france", "spain", "espagne",
    "italy", "italie", "morocco", "maroc", "portugal", "canada", "usa", "metar", "taf",
    # In the keywords of Toulouse, or close to 'Gaulle' and 'Londres'.
    "airbus", "boeing", "aller", "longest",
}  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w{3,}", fold(text)) if w not in GENERIC_WORDS}


def unexpected_airport(place: str, questions: str, results: str, db: AirportDB) -> Airport | None:
    """The airport of a code or name that no question and no tool result speaks of, else None.

    'LFBO' is expected if it was written or returned, or if a question names Toulouse.
    """
    try:
        airport = db.require(place)
    except ToolError:
        return None  # unknown or ambiguous: the tool says so
    codes = _words(f"{airport.ident} {airport.icao} {airport.iata}")
    own = codes | _words(" ".join(airport.words))
    asked = _words(questions)
    if own & asked or codes & _words(results):
        return None
    alike = (
        SequenceMatcher(None, a, b).ratio() >= CLOSE
        for a in own
        for b in asked
        if min(len(a), len(b)) > 4
    )
    return None if any(alike) else airport


def ungroup(text: str) -> str:
    """'11,483' and '3 500' -> '11483' and '3500'."""
    return DIGIT_GROUP.sub("", text)


def _spell(text: str) -> str:
    """'QNH1018' -> 'QNH 1018', 'FL350' -> '35000 ft': figures stuck to a word."""
    text = re.sub(r"\bFL ?(\d{3})\b", r"\g<1>00 ft", text)
    return re.sub(r"\b(QNH|QFE|Q)(?=\d{3,4}\b)", r"\1 ", text)


def _known(sources: str) -> set[float]:
    """Every number of the sources, and those they imply: metres, wind and cloud in METARs."""
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", _spell(ungroup(sources)))}
    found |= {float(k) * 1000 for k in KILOMETRES.findall(sources)}
    found |= {float(d) for d in WIND.findall(sources)}
    return found | {float(h) * 100 for h in CLOUD.findall(sources)}


def _times(text: str) -> dict[str, int]:
    """The times written in a text, in minutes after midnight."""
    return {m[0]: int(m[1] or m[3]) % 24 * 60 + int(m[2] or m[4]) for m in TIME.finditer(text)}


def _minutes(hour: str, unit: str) -> int:
    """'9', 'h' -> 540; '11', 'pm' -> 1380."""
    twelve = unit.lower() in {"am", "pm"}
    return (int(hour) % 12 + 12 * (unit.lower() == "pm") if twelve else int(hour) % 24) * 60


def _known_times(sources: str) -> set[int]:
    sources = re.sub(r"T(?=\d\d:)", " ", sources)  # 2026-12-24T18:00
    hours = [int(h) for groups in TAF_HOURS.findall(sources) for h in groups if h]
    found = {h % 24 * 60 for h in hours} | {_minutes(*m) for m in HOUR.findall(sources)}
    return found | set(_times(sources).values())


def shifted_time(value: str, question: str) -> str | None:
    """The time the user gave, if a tool argument is that time moved by one or two hours.

    Times are UTC. Asked for "7h", the model at times passed 06:00, taking it for French time.
    """
    given = _known_times(question)
    passed = _known_times(value)
    if LOCAL_TIME.search(question) or passed <= given:
        return None
    for minutes in passed:
        for offset in (60, -60, 120, -120):
            meant = (minutes + offset) % 1440
            if meant in given:
                return f"{meant // 60:02}:{meant % 60:02}"
    return None


def _unknown_times(answer: str, sources: str) -> list[str]:
    known, durations = _known_times(sources), {int(d) for d in FLIGHT_TIME.findall(sources)}
    missing = [
        written
        for written, minutes in _times(answer).items()
        # '1h30' may also be a flight time, given in minutes.
        if minutes not in known and not ("h" in written.lower() and minutes in durations)
    ]
    text = TIME.sub(lambda m: "#" * len(m[0]), answer)
    for m in HOUR.finditer(text):
        clock = m[2].lower() in {"am", "pm", "utc", "z"} or CLOCK_WORD.search(text[: m.start()])
        if clock and _minutes(m[1], m[2]) not in known:
            missing.append(m[0])
    return missing


def _step(number: str) -> float:
    """The precision a number is written with: 10 for '290', 0.1 for '289.5'."""
    whole, _, decimals = number.partition(".")
    if decimals:
        return 10.0 ** -len(decimals)
    return 10.0 ** (len(whole) - len(whole.rstrip("0")))


def unsupported(answer: str, sources: Iterable[str]) -> list[str]:
    """Figures (100 and more), times and callsigns of the answer found in none of the sources.

    A figure may be rounded, or converted to metric: '290 nm' and '536 km' are both 289.5 nm.
    """
    given = "\n".join(sources)
    known, missing = _known(given), _unknown_times(answer, given)
    text = TIME.sub(" ", DATE.sub(" ", answer))
    # '43.629' is a latitude if a tool gave it, else 43 629.
    text = THREE_DECIMALS.sub(
        lambda m: " " if any(abs(k - float(m[0])) <= 0.001 for k in known) else m[0], text
    )
    text = _spell(ungroup(text))
    for number, unit in FIGURE.findall(text):
        number = number.replace(",", ".")
        value = float(number)
        margin = min(_step(number) / 2, 0.02 * value)  # '3000' is not a way to write 2590
        factors = {1.0, NM_TO_KM if unit[:1] in "kK" else FEET_TO_M} if unit else {1.0}
        if value >= SMALLEST and not any(
            abs(k * factor - value) <= margin or int(k * factor) == value  # 149 for 149.6
            for k in known
            for factor in factors
        ):
            missing.append(number)
    missing += [c for c in CALLSIGN.findall(text) if c not in given]
    return list(dict.fromkeys(missing))
