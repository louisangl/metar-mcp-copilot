"""UTC times, in and out."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from mcp.server.mcpserver.exceptions import ToolError

TIME_ONLY = re.compile(r"(\d{1,2})\s*[:hH]?\s*(\d{2})?\s*(?:Z|UTC)?", re.IGNORECASE)


def clock(t: datetime) -> str:
    return f"{t:%d %b %H:%M}"


def span(start: datetime, end: datetime) -> str:
    """'24 Dec 18:00 to 21:00', with the second date only when it differs."""
    return f"{clock(start)} to {f'{end:%H:%M}' if end.date() == start.date() else clock(end)}"


def parse_utc(text: str, now: datetime) -> datetime:
    """'23:00', '2300Z', '23h' or 'YYYY-MM-DD HH:MM' as an aware UTC datetime.

    A time alone is its next occurrence; one less than an hour ago still means today.
    """
    text = text.strip()
    if match := TIME_ONLY.fullmatch(text):
        hour, minute = int(match[1]) % 24 if match[1] == "24" else int(match[1]), int(match[2] or 0)
        if hour < 24 and minute < 60:
            t = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return t if t >= now - timedelta(hours=1) else t + timedelta(days=1)
    elif ":" in text or "T" in text.upper():
        try:
            t = datetime.fromisoformat(re.sub(r"\s*UTC$", "", text, flags=re.IGNORECASE))
        except ValueError:
            pass
        else:
            return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    raise ToolError(f"Invalid time: '{text}'. Expected 'HH:MM' or 'YYYY-MM-DD HH:MM', in UTC.")
