"""Tests for the shared HTTP helper: error mapping and the single retry."""

from __future__ import annotations

import httpx
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from pytest_httpx import HTTPXMock

from metar_copilot.common import http

URL = "https://example.test/data"


async def test_get_retries_once_after_a_server_error(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=URL, status_code=503)
    httpx_mock.add_response(url=URL, text="ok")
    r = await http.get(URL, source="Example")
    assert r.text == "ok"
    assert len(httpx_mock.get_requests()) == 2


async def test_get_retries_once_after_a_timeout(httpx_mock: HTTPXMock):
    httpx_mock.add_exception(httpx.ReadTimeout("slow"))
    httpx_mock.add_response(url=URL, text="ok")
    assert (await http.get(URL, source="Example")).text == "ok"


async def test_get_gives_up_after_the_retry(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=URL, status_code=502, is_reusable=True)
    with pytest.raises(ToolError, match=r"^Example request failed: HTTP 502$"):
        await http.get(URL, source="Example")
    assert len(httpx_mock.get_requests()) == 2


@pytest.mark.parametrize(
    ("status", "message"), [(404, "HTTP 404"), (429, "HTTP 429 (rate limited")]
)
async def test_client_errors_are_not_retried(httpx_mock: HTTPXMock, status: int, message: str):
    httpx_mock.add_response(url=URL, status_code=status)
    with pytest.raises(ToolError, match=message.replace("(", r"\(")):
        await http.get(URL, source="Example")
    assert len(httpx_mock.get_requests()) == 1


async def test_post_is_not_retried(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=URL, method="POST", status_code=503)
    with pytest.raises(ToolError, match="HTTP 503"):
        await http.post(URL, source="Example", data={"a": "b"})
    assert len(httpx_mock.get_requests()) == 1


def test_json_list_empty_body_is_no_data():
    assert http.json_list(httpx.Response(204)) == []
