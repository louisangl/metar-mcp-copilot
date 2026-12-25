"""Tests for the orchestrator loop: real MCP servers in-process, scripted fake LLM."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from pytest_httpx import HTTPXMock

from metar_copilot.agent.orchestrator import (
    ANSWER_GONE,
    Conversation,
    Orchestrator,
    OrchestratorConfig,
    plain,
)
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
    assert contents[0].startswith("ERROR:") and "Unknown airport" in contents[0]
    assert contents[1] == "ERROR: unknown tool 'nope__missing'"
    assert "not a JSON object" in contents[2]


async def test_arguments_that_are_not_an_object_are_an_error_not_a_crash():
    def raw(call_id: str, arguments: str) -> SimpleNamespace:
        function = SimpleNamespace(name="airport_data__get_airport", arguments=arguments)
        return SimpleNamespace(id=call_id, function=function)

    calls = [raw("c1", "null"), raw("c2", "[1]"), raw("c3", '"LFBO"')]
    llm = FakeLLM([FakeMessage(tool_calls=calls), FakeMessage(content="Sorry.")])
    async with orchestrator(llm) as agent:
        result = await agent.ask("Where is LFBO?")
    assert [c.is_error for c in result.tool_calls] == [True, True, True]


async def test_a_tool_called_without_its_prefix_still_answers():
    # get_notams alone was "unknown", and the model announced that there was no NOTAM.
    llm = FakeLLM(
        [FakeMessage(tool_calls=[call("c1", "get_airport", code="TLS")]), FakeMessage(content="Ok")]
    )
    async with orchestrator(llm) as agent:
        result = await agent.ask("Where is TLS?")
    assert result.tools_used == ["airport_data__get_airport"]
    assert not result.tool_calls[0].is_error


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


async def test_follow_up_question_carries_the_earlier_turn_and_its_tool_results():
    llm = FakeLLM(
        [
            FakeMessage(tool_calls=[call("c1", "airport_data__get_airport", code="TLS")]),
            FakeMessage(content="LFBO has two runways."),
            FakeMessage(content="11,483 ft."),
        ]
    )
    conversation = Conversation()
    async with orchestrator(llm) as agent:
        await agent.ask("Runways at TLS?", conversation)
        result = await agent.ask("And the longest?", conversation)

    system, *earlier, question = llm.requests[2]["messages"]
    assert system["role"] == "system" and question["content"] == "And the longest?"
    assert [m["role"] for m in earlier] == ["user", "assistant", "tool", "assistant"]
    assert earlier[1]["tool_calls"][0]["id"] == earlier[2]["tool_call_id"] == "c1"
    assert "11483" in earlier[2]["content"]
    assert result.unsupported == []  # the length comes from the earlier tool result


async def test_questions_without_a_conversation_stay_independent():
    llm = FakeLLM([FakeMessage(content="One."), FakeMessage(content="Two.")])
    async with orchestrator(llm) as agent:
        await agent.ask("First?")
        await agent.ask("Second?")
    assert [m["content"] for m in llm.requests[1]["messages"][1:]] == ["Second?"]


async def test_a_question_that_fails_leaves_the_conversation_as_it_was():
    llm = FakeLLM([FakeMessage(content="One."), FakeMessage(content="")])
    conversation = Conversation()
    async with orchestrator(llm) as agent:
        await agent.ask("First?", conversation)
        await agent.ask("No answer?", conversation)
        with pytest.raises(IndexError):  # the script is over: the LLM call itself fails
            await agent.ask("Third?", conversation)
    assert [m["content"] for m in conversation.messages(1000)] == ["First?", "One."]


def exchange(i: int) -> list[dict[str, Any]]:
    tool_calls = [{"id": "c", "function": {"name": "tool", "arguments": "{}"}}]
    return [
        {"role": "user", "content": f"question {i}"},
        {"role": "assistant", "content": "", "tool_calls": tool_calls},
        {"role": "tool", "tool_call_id": "c", "content": f"result {i} " + "x" * 1000},
        {"role": "assistant", "content": f"answer {i} " + "x" * 300},
    ]


def test_a_long_conversation_keeps_the_last_turns_whole_then_less_and_less():
    conversation = Conversation([exchange(i) for i in range(6)])
    contents = [m["content"].split(" x")[0] for m in conversation.messages(3700)]
    assert contents == [
        *("question 2", ANSWER_GONE),
        *("question 3", "answer 3"),
        *("question 4", "", "result 4", "answer 4"),
        *("question 5", "", "result 5", "answer 5"),
    ]
    assert len(conversation.messages(100_000)) == 24
    assert conversation.messages(50) == conversation.messages(-1) == []


async def test_new_tool_results_push_the_old_ones_out():
    llm = FakeLLM(
        [
            FakeMessage(tool_calls=[call("c1", "airport_data__get_airport", code="TLS")]),
            FakeMessage(content="Two."),
        ]
    )
    async with orchestrator(llm, context_chars=1700) as agent:
        await agent.ask("Runways at TLS?", Conversation([exchange(0)]))
    before, after = (r["messages"][1:] for r in llm.requests)
    assert [m["role"] for m in before] == ["user", "assistant", "tool", "assistant", "user"]
    assert [m["content"].split(" x")[0] for m in after[:2]] == ["question 0", "answer 0"]


# ---------------------------------------------------------------------------
# Airports nobody spoke of, figures that no tool gave
# ---------------------------------------------------------------------------


async def test_an_airport_the_user_did_not_mention_is_sent_back_once():
    # For a flight from Bordeaux, the model passed LFBO and announced the weather of Toulouse.
    llm = FakeLLM(
        [
            FakeMessage(tool_calls=[call("c1", "airport_data__get_airport", code="LFBO")]),
            FakeMessage(tool_calls=[call("c2", "airport_data__get_airport", code="Bordeaux")]),
            FakeMessage(tool_calls=[call("c3", "airport_data__get_airport", code="LFBO")]),
            FakeMessage(content="Done."),
        ]
    )
    async with orchestrator(llm) as agent:
        result = await agent.ask("Runways at Bordeaux?")
    refused, right, insisted = (m for m in llm.requests[3]["messages"] if m["role"] == "tool")
    assert refused["content"].startswith("ERROR: LFBO is Toulouse-Blagnac Airport")
    assert "Bordeaux" in right["content"] and "Toulouse-Blagnac" in insisted["content"]
    assert [c.is_error for c in result.tool_calls] == [True, False, False]


async def test_a_time_taken_for_local_is_sent_back_once(evening: None):
    # "demain à 7h" was prepared for 06:00 UTC, one evaluation out of two.
    def check(call_id: str, time: str) -> FakeMessage:
        args = {"airport": "ORY", "arrival_utc": f"2026-12-25 {time}"}
        return FakeMessage(tool_calls=[call(call_id, "metar_taf__check_landing_weather", **args)])

    script = [check("c1", "06:00"), check("c2", "07:00"), check("c3", "06:00")]
    llm = FakeLLM([*script, FakeMessage(content="Done.")])
    async with orchestrator(llm) as agent:
        result = await agent.ask("Se poser à ORY demain à 7h ?")
    assert [c.is_error for c in result.tool_calls] == [True, False, False]
    assert "the user wrote 07:00" in llm.requests[1]["messages"][-1]["content"]


async def test_every_airport_of_a_list_is_checked():
    codes = ["Bordeaux", "LFBO"]
    llm = FakeLLM(
        [
            FakeMessage(tool_calls=[call("c1", "metar_taf__get_weather_brief", icao_codes=codes)]),
            FakeMessage(content="Done."),
        ]
    )
    async with orchestrator(llm) as agent:
        await agent.ask("Weather at Bordeaux?")
    refused = llm.requests[1]["messages"][-1]
    assert refused["content"].startswith("ERROR: LFBO is Toulouse-Blagnac Airport")


async def test_an_invented_figure_sends_the_model_back_to_the_tools():
    llm = FakeLLM(
        [
            FakeMessage(content="The longest is 9,999 ft."),
            FakeMessage(tool_calls=[call("c1", "airport_data__get_airport", code="TLS")]),
            FakeMessage(content="The longest is 11,483 ft (3 500 m)."),
        ]
    )
    conversation = Conversation()
    async with orchestrator(llm) as agent:
        result = await agent.ask("Longest runway at TLS?", conversation)

    draft, check = llm.requests[1]["messages"][-2:]
    assert draft["content"] == "The longest is 9,999 ft."
    assert check["role"] == "user" and "no tool result contains 9999." in check["content"]
    assert result.answer == "The longest is 11,483 ft (3 500 m)." and result.unsupported == []
    # The exchange about the draft is not part of the conversation.
    assert [m["role"] for m in conversation.turns[0]] == ["user", "assistant", "tool", "assistant"]


async def test_a_figure_the_model_insists_on_is_reported(capsys: pytest.CaptureFixture[str]):
    llm = FakeLLM([FakeMessage(content="AFR1234 at 35000 ft."), FakeMessage(content="35000 ft.")])
    async with orchestrator(llm) as agent:
        result = await agent.ask("Who is flying around TLS?")
    assert (result.answer, result.unsupported) == ("35000 ft.", ["35000"])
    assert len(llm.requests) == 2  # one chance, not a loop


async def test_a_figure_invented_once_is_not_accepted_the_next_time():
    llm = FakeLLM([FakeMessage(content="Taxi: 150 kg.") for _ in range(4)])
    conversation = Conversation()
    async with orchestrator(llm) as agent:
        for question in ("Fuel for TLS MAD?", "And the taxi fuel?"):
            result = await agent.ask(question, conversation)
            assert result.unsupported == ["150"]


async def test_figures_of_an_earlier_turn_are_still_known():
    llm = FakeLLM(
        [
            FakeMessage(tool_calls=[call("c1", "airport_data__get_airport", code="TLS")]),
            FakeMessage(content="11,483 ft."),
            FakeMessage(content="Still 11,483 ft."),
        ]
    )
    conversation = Conversation()
    # Too small a context to keep the tool result in the prompt.
    async with orchestrator(llm, context_chars=300) as agent:
        await agent.ask("Longest runway at TLS?", conversation)
        result = await agent.ask("Sure?", conversation)
    assert "tool" not in [m["role"] for m in llm.requests[2]["messages"]]
    assert result.unsupported == []


async def test_the_time_it_was_given_and_what_it_searched_for_are_no_inventions(evening: None):
    llm = FakeLLM(
        [
            FakeMessage(
                tool_calls=[call("c1", "airport_data__nearest_airports", lat=43.6, lon=1.4,
                                 max_distance_nm=150)]
            ),
            FakeMessage(content="At 21:10 UTC, within 150 nm: none."),
        ]
    )  # fmt: skip
    async with orchestrator(llm) as agent:
        result = await agent.ask("Which airports are nearby?")
    assert result.unsupported == []


async def test_no_answer_to_the_check_keeps_the_draft():
    llm = FakeLLM([FakeMessage(content="11,483 ft, or 999 ft."), FakeMessage(content="")])
    async with orchestrator(llm) as agent:
        result = await agent.ask("Longest runway at TLS?")
    assert result.answer == "11,483 ft, or 999 ft."
    assert result.unsupported == ["11483", "999"]


def test_plain_drops_the_markdown_a_terminal_would_show():
    text = "### ⚠️ Verdict\n\n---\n\n**LFBO** : 200 ft → ✅ OK\n- 2 * 3 = 6, piste #14"
    assert plain(text) == "Verdict\n\nLFBO : 200 ft → OK\n- 2 * 3 = 6, piste #14"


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
