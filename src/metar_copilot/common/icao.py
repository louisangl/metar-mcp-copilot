"""Airport codes."""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import airports


async def resolve_icao(code: str) -> str:
    """ICAO code from an ICAO code, an IATA code or a city: 'TLS' or 'Toulouse' -> 'LFBO'.

    A small model that has to find the code by itself gets it wrong: it read the weather of
    LFQL (Lens) for TLS, and tried LFM for Toulouse.
    """
    text = code.strip()
    coded = len(text) == 4 and text.isalnum() and text.isupper()
    try:
        db = await airports.load()
    except ToolError:
        if coded:
            return text
        raise
    if coded and db.get(text) is None and not db.named(text):
        return text  # the weather service may know a station that OurAirports does not
    return db.require(text).station
