"""Tests for the orchestrator loop: real MCP servers in-process, scripted fake LLM."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_httpx import HTTPXMock

from metar_copilot.agent.orchestrator import Orchestrator, OrchestratorConfig
from metar_copilot.mcp_servers.airport_data.server import mcp as airport_mcp
from metar_copilot.mcp_servers.metar_taf.server import mcp as metar_mcp

pytestmark = pytest.mark.usefixtures("ourairports")

RAW = "LFBO 201130Z 24014KT 9999 BKN016 09/07 Q1004"


@dataclass
class FakeMessage:
    content: str | None = None
    tool_calls: list[Any] | None = None
    role: str = "assistant"

    def model_dump(self, exclude_none: bool = False) -> dict[str, Any]:
        calls = [
            {"id": c.id, "type": "function", "function": vars(c.function)}
            for c in self.tool_calls or []
        ]
        return {"role": self.role, "content": self.content, "tool_calls": calls}


def call(call_id: str, name: str, **arguments: Any) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


@dataclass
class FakeLLM:
    """Replays scripted assistant messages and records every request."""

    script: list[FakeMessage]
    requests: list[dict[str, Any]] = field(default_factory=list)

    @property
    def chat(self) -> Any:
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        message = self.script.pop(0)
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=10)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def config(**overrides: Any) -> OrchestratorConfig:
    return OrchestratorConfig(provider="test", base_url="", api_key="", model="fake", **overrides)


def orchestrator(llm: FakeLLM, **overrides: Any) -> Orchestrator:
    servers = {"metar_taf": metar_mcp, "airport_data": airport_mcp}
    return Orchestrator(config(**overrides), llm=llm, servers=servers)  # type: ignore[arg-type]


async def test_catalog_namespaces_tools_by_server():
    async with orchestrator(FakeLLM([])) as agent:
        names = {t["function"]["name"] for t in agent.catalog}
    assert {"metar_taf__get_metar", "airport_data__find_airport"} <= names
    tool = next(t for t in agent.catalog if t["function"]["name"] == "metar_taf__get_metar")
    assert tool["function"]["parameters"]["required"] == ["icao"]


async def test_ask_runs_tool_calls_and_feeds_results_back(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=re.compile(r"https://aviationweather\.gov/api/data/metar\?ids=LFBO.*"), text=RAW
    )
    llm = FakeLLM(
        [
            FakeMessage(
                tool_calls=[
                    call("c1", "metar_taf__get_metar", icao="LFBO"),
                    call("c2", "airport_data__get_airport", code="TLS"),
                ]
            ),
            FakeMessage(content="LFBO: BKN016, 24014KT."),
        ]
    )
    async with orchestrator(llm) as agent:
        result = await agent.ask("Météo à Toulouse ?")

    assert result.answer == "LFBO: BKN016, 24014KT."
    assert result.tools_used == ["metar_taf__get_metar", "airport_data__get_airport"]
    assert result.iterations == 2
    assert result.prompt_tokens == 200
    assert not any(c.is_error for c in result.tool_calls)
    # Second request carries the assistant tool calls, then one tool message per call.
    history = llm.requests[1]["messages"]
    assert history[0]["role"] == "system" and history[1]["content"] == "Météo à Toulouse ?"
    tool_messages = [m for m in history if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["c1", "c2"]
    assert RAW in tool_messages[0]["content"]
    assert "Toulouse-Blagnac" in tool_messages[1]["content"]


async def test_tool_errors_are_reported_to_the_model():
    llm = FakeLLM(
        [
            FakeMessage(
                tool_calls=[
                    call("c1", "airport_data__get_airport", code="ZZZZ"),
                    call("c2", "nope__missing"),
                    SimpleNamespace(
                        id="c3",
                        function=SimpleNamespace(name="airport_data__get_airport", arguments="{"),
                    ),
                ]
            ),
            FakeMessage(content="Unknown airport."),
        ]
    )
    async with orchestrator(llm) as agent:
        result = await agent.ask("Where is ZZZZ?")

    assert [c.is_error for c in result.tool_calls] == [True, True, True]
    contents = [m["content"] for m in llm.requests[1]["messages"] if m["role"] == "tool"]
    assert contents[0].startswith("ERROR:") and "Unknown airport code" in contents[0]
    assert contents[1] == "ERROR: unknown tool 'nope__missing'"
    assert "not valid JSON" in contents[2]


async def test_last_round_withholds_tools_to_force_an_answer():
    looping = [
        FakeMessage(tool_calls=[call(f"c{i}", "airport_data__get_airport", code="LFBO")])
        for i in range(2)
    ]
    llm = FakeLLM([*looping, FakeMessage(content="Done.")])
    async with orchestrator(llm, max_iters=3) as agent:
        result = await agent.ask("Loop")

    assert result.answer == "Done."
    assert result.iterations == 3
    assert "tools" in llm.requests[0] and "tools" not in llm.requests[2]


def test_config_defaults_to_local_ollama(monkeypatch: pytest.MonkeyPatch):
    for var in (
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "GROQ_API_KEY",
        "LLM_REASONING_EFFORT",
    ):
        monkeypatch.delenv(var, raising=False)
    cfg = OrchestratorConfig.from_env()
    assert (cfg.provider, cfg.model) == ("ollama", "metar-copilot")
    assert cfg.base_url == "http://localhost:11434/v1"
    assert cfg.reasoning_effort == "none"


def test_config_uses_groq_when_key_is_set(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    cfg = OrchestratorConfig.from_env()
    assert cfg.provider == "groq" and cfg.api_key == "gsk_test"
    assert cfg.base_url == "https://api.groq.com/openai/v1"
    assert cfg.reasoning_effort is None


def test_config_rejects_unknown_provider(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "carrier-pigeon")
    with pytest.raises(ValueError, match="carrier-pigeon"):
        OrchestratorConfig.from_env()
