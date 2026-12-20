"""HTTP helpers that turn upstream failures into ToolError.

MCP SDK 2.x forwards only a ToolError's message to the client: any other
exception reaches the model as a bare "Error executing tool <name>", which
leaves it nothing to act on. Every server goes through these helpers.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

DEFAULT_TIMEOUT = 10.0  # seconds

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
    """Send a request; raise ToolError("<source> request failed: ...") on any failure."""
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            r = await client.request(method, url, params=params, data=data, headers=headers)
            r.raise_for_status()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        hint = " (rate limited, retry later)" if status == 429 else ""
        raise ToolError(f"{source} request failed: HTTP {status}{hint}") from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"{source} request failed: {type(exc).__name__} {exc}".rstrip()) from exc
    return r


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
