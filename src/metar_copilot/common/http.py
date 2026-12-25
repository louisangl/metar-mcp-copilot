"""HTTP helpers that turn upstream failures into ToolError.

MCP SDK 2.x forwards only a ToolError's message to the client: any other
exception reaches the model as a bare "Error executing tool <name>", which
leaves it nothing to act on. Every server goes through these helpers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.common import replay

DEFAULT_TIMEOUT = 10.0  # seconds
RETRY_STATUSES = frozenset({500, 502, 503, 504})
RETRY_DELAY_S = 0.5  # one retry, GET only: public APIs fail transiently

Params = Mapping[str, str | int | float]


async def request(
    method: str,
    url: str,
    *,
    source: str,
    params: Params | None = None,
    data: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> httpx.Response:
    """Send a request; raise ToolError("<source> request failed: ...") on any failure.

    A GET is retried once after a 5xx or a network error (timeouts included).
    """
    attempts = 2 if method == "GET" else 1
    for attempt in range(1, attempts + 1):
        retry = attempt < attempts
        try:
            async with httpx.AsyncClient(
                timeout=timeout, follow_redirects=True, transport=replay.transport()
            ) as client:
                r = await client.request(method, url, params=params, data=data, headers=headers)
                r.raise_for_status()
            return r
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if retry and status in RETRY_STATUSES:
                await asyncio.sleep(RETRY_DELAY_S)
                continue
            hint = " (rate limited, retry later)" if status == 429 else ""
            raise ToolError(f"{source} request failed: HTTP {status}{hint}") from exc
        except httpx.HTTPError as exc:
            if retry and isinstance(exc, httpx.TransportError):
                await asyncio.sleep(RETRY_DELAY_S)
                continue
            message = f"{source} request failed: {type(exc).__name__} {exc}".rstrip()
            raise ToolError(message) from exc
    raise AssertionError("unreachable")  # pragma: no cover


async def get(url: str, *, source: str, **kwargs: Any) -> httpx.Response:
    return await request("GET", url, source=source, **kwargs)


async def post(url: str, *, source: str, **kwargs: Any) -> httpx.Response:
    return await request("POST", url, source=source, **kwargs)


def json_list(r: httpx.Response) -> list[dict[str, Any]]:
    """Decode a JSON list; an empty body (e.g. HTTP 204) means no data."""
    if not r.content:
        return []
    data: list[dict[str, Any]] = r.json()
    return data
