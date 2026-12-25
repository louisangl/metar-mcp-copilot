"""Recorded weather: ask the same question about the same evening twice.

Set METAR_COPILOT_REPLAY to a recording (examples/weather/*.json) and every server answers from
it: METARs and TAFs come from the file, "now" is when it was taken, and any other live source
fails as if it were down. That is what makes an eval on weather repeatable.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

VARIABLE = "METAR_COPILOT_REPLAY"
RAW_KEYS = {"metar": "rawOb", "taf": "rawTAF"}


@lru_cache(maxsize=4)
def _read(path: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    return data


def recording() -> dict[str, Any] | None:
    path = os.environ.get(VARIABLE)
    return _read(path) if path else None


@contextmanager
def replaying(path: Path | None) -> Iterator[None]:
    """Use this recording (None: live data) for the servers started inside the block."""
    before = os.environ.pop(VARIABLE, None)
    if path:
        os.environ[VARIABLE] = str(path.resolve())
    try:
        yield
    finally:
        os.environ.pop(VARIABLE, None)
        if before is not None:
            os.environ[VARIABLE] = before


def now() -> datetime:
    data = recording()
    return datetime.fromisoformat(data["now"]) if data else datetime.now(UTC)


def _respond(request: httpx.Request) -> httpx.Response:
    data, kind = recording() or {}, request.url.path.rsplit("/", 1)[-1]
    if request.url.host != "aviationweather.gov" or kind not in RAW_KEYS:
        raise httpx.ConnectTimeout("", request=request)
    wanted = request.url.params.get("ids", "").split(",")
    reports = [r for r in data[kind] if r["icaoId"] in wanted]
    if request.url.params.get("format") == "raw":
        return httpx.Response(200, text="\n".join(r[RAW_KEYS[kind]] for r in reports))
    return httpx.Response(200, json=reports)


def transport() -> httpx.AsyncBaseTransport | None:
    """What HTTP requests go through: the recording if there is one, else the network."""
    return httpx.MockTransport(_respond) if recording() else None
