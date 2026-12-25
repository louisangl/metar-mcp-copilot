"""Tests for the eval scoring and the scenario file itself."""

from __future__ import annotations

import importlib
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from mcp import Client

from metar_copilot.agent.orchestrator import (
    SEP,
    SERVERS,
    AgentResult,
    Conversation,
    ToolCallRecord,
)
from metar_copilot.common import airports, replay
from metar_copilot.eval import (
    Scenario,
    load_scenarios,
    main,
    misnamed_airports,
    normalize,
    problems,
    render_markdown,
    run_eval,
    score,
    select,
)

SCENARIOS = Path(__file__).parent.parent / "examples" / "scenarios.json"


def result(answer: str, *tools: str, error_tools: tuple[str, ...] = ()) -> AgentResult:
    calls = [ToolCallRecord(t, {}, t in error_tools, 0.1, "") for t in tools]
    return AgentResult(answer=answer, tool_calls=calls, iterations=2, duration_s=3.0)


def test_normalize_ignores_digit_grouping_and_case():
    assert normalize("Longest: 11,483 ft (3 500 m), LFBO") == "longest: 11483 ft (3500 m), lfbo"


def test_score_tool_groups_and_facts():
    sc = Scenario(
        id="x",
        query="q",
        expected_tools=[["a__metar", "a__brief"], ["b__notam"]],
        must_include=["LFBO", ["11483", "3500"]],
    )
    ok = score(sc, result("LFBO longest runway 3,500 m", "a__brief", "b__notam"))
    assert ok.passed and ok.tools_ok and ok.facts_ok

    partial = score(sc, result("lfbo", "a__metar", error_tools=("a__metar",)))
    assert not partial.passed
    assert partial.missing_tool_groups == [["b__notam"]]
    assert partial.missing_facts == [["11483", "3500"]]
    assert partial.tool_errors == 1
    assert problems(partial) == [
        "Missing tools, one of: [['b__notam']]",
        "Missing facts: [['11483', '3500']]",
    ]
    assert problems(ok) == []


def test_score_fails_on_a_known_wrong_statement():
    sc = Scenario(
        id="x",
        query="q",
        expected_tools=[],
        must_include=["LFBO"],
        must_not_include=["brouillard (BR)"],
    )
    assert score(sc, result("LFBO : brume (BR)")).passed
    wrong = score(sc, result("LFBO : Brouillard (BR)"))
    assert not wrong.passed and wrong.wrong_facts == ["brouillard (BR)"]


def test_a_figure_is_not_found_inside_a_longer_one():
    sc = Scenario(id="x", query="q", expected_tools=[], must_include=["500 m"])
    assert not score(sc, result("Minima : 600 ft, 1500 m")).passed
    assert score(sc, result("Visibilité 500 m")).passed


def test_french_spacing_does_not_hide_a_fact():
    sc = Scenario(id="x", query="q", expected_tools=[], must_include=["500 ft", "40 %"])
    assert score(sc, result("Plafond 500\u00a0ft\u202f; 40\u00a0% de brouillard.")).passed


def test_an_unknown_scenario_is_refused(monkeypatch: pytest.MonkeyPatch):
    argv = ["metar-copilot-eval", "--scenarios", str(SCENARIOS), "--only", "13"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit):
        main()


def test_select_brings_the_earlier_questions_of_a_conversation():
    def scenario(id_: str, follows: str | None = None) -> Scenario:
        return Scenario(id=id_, query="q", expected_tools=[], must_include=[], follows=follows)

    scenarios = [scenario("a"), scenario("b"), scenario("c", "b"), scenario("d", "c")]
    assert [s.id for s in select(scenarios, {"d"})] == ["b", "c", "d"]
    assert [s.id for s in select(scenarios, {"a", "c"})] == ["a", "b", "c"]


async def test_run_eval_shares_the_conversation_and_the_recorded_weather(
    ourairports: None, monkeypatch: pytest.MonkeyPatch
):
    """Each question sees the turns it follows, and the weather file it asks for."""
    seen: list[tuple[str, int, str | None]] = []

    class FakeAgent:
        config = SimpleNamespace(provider="test", model="fake")
        catalog: ClassVar[list[None]] = []

        async def __aenter__(self) -> FakeAgent:
            return self

        async def __aexit__(self, *exc: object) -> None: ...

        async def ask(self, query: str, conversation: Conversation) -> AgentResult:
            data = replay.recording()
            seen.append((query, len(conversation.turns), data and data["now"]))
            if query == "boom":
                raise RuntimeError("model gone")
            conversation.turns.append([{"role": "user", "content": query}])
            return AgentResult(answer="ok")

    monkeypatch.setattr("metar_copilot.eval.Orchestrator", FakeAgent)
    weather = "2026-12-24-toulouse.json"
    scenarios = [
        Scenario("1", "live", [], []),
        Scenario("2", "first", [], [], weather=weather),
        Scenario("3", "second", [], [], weather=weather, follows="2"),
        Scenario("4", "other", [], [], weather=weather),
        Scenario("5", "boom", [], []),
    ]
    scores, meta = await run_eval(scenarios, 5, SCENARIOS.parent / "weather")
    evening = "2026-12-24T21:10:00Z"
    assert seen == [
        ("live", 0, None),
        ("first", 0, evening),
        ("second", 1, evening),
        ("other", 0, evening),
        ("boom", 0, None),
    ]
    assert [s.passed for s in scores] == [True, True, True, True, False]
    assert scores[-1].error == "RuntimeError: model gone"
    assert meta["model"] == "fake"


def test_score_without_result_fails():
    sc = Scenario(id="x", query="q", expected_tools=[], must_include=[])
    s = score(sc, None, error="timeout after 5s")
    assert not s.passed and s.error == "timeout after 5s"


def test_render_markdown_summarises_run():
    sc = Scenario(
        id="01", query="METAR LFBO?", expected_tools=[["m__get_metar"]], must_include=["LFBO"]
    )
    md = render_markdown(
        [score(sc, result("METAR LFBO 1130Z", "m__get_metar"))],
        {"provider": "ollama", "model": "m", "tools": 17, "date": "2026-12-20"},
        [sc],
    )
    assert "| Passed | **1/1** |" in md
    assert "| 01 | ✅ |" in md


async def test_scenario_file_only_references_existing_tools():
    known: set[str] = set()
    for server, module in SERVERS.items():
        mcp = importlib.import_module(module).mcp
        async with Client(mcp) as client:
            known |= {f"{server}{SEP}{t.name}" for t in (await client.list_tools()).tools}
    scenarios = load_scenarios(SCENARIOS)
    assert len({s.id for s in scenarios}) == len(scenarios)
    referenced = {tool for s in scenarios for group in s.expected_tools for tool in group}
    assert referenced <= known, referenced - known


def test_scenario_file_conversations_and_recordings_exist():
    scenarios = load_scenarios(SCENARIOS)
    for before, s in pairwise(scenarios):
        if s.follows:  # asked right after the one it follows, about the same weather
            assert (s.follows, s.weather) == (before.id, before.weather)
    for s in scenarios:
        assert s.weather is None or (SCENARIOS.parent / "weather" / s.weather).is_file()


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Latest METAR for LFBO (Le Bourget, France):", ["LFBO (Le Bourget, France)"]),
        ("### Departure: LFBO (Marina di Campo, Italy)", ["LFBO (Marina di Campo, Italy)"]),
        ("**LFBO (Toulouse):** MVFR", []),
        ("Toulouse-Blagnac (LFBO) has 2 runways", []),
        ("Pour un atterrissage à Marseille (LFML) en A320", []),
        ("1. **LEZG - Zaragoza** (134 nm)", []),
        ("LEMD (Madrid-Barajas, Spain)", []),
        ("LFBO (MVFR, 11:30 UTC) and LEMD (VFR)", []),  # no proper noun: not a name
        ("Route LFBO - LEMD tonight", []),  # a code is not a name
        ("Madrid (LFBO)", ["LFBO (Madrid)"]),
        ("GMMX (Marrakech)", []),  # spelling variant of 'Marrakesh'
        ("for LFML or GMMX (FAA credentials required for non-Canadian airports)", []),
    ],
)
async def test_misnamed_airports(ourairports: None, answer: str, expected: list[str]):
    db = await airports.load()
    assert misnamed_airports(answer, db) == expected


async def test_invented_name_fails_the_scenario(ourairports: None):
    db = await airports.load()
    sc = Scenario(id="01", query="q", expected_tools=[["m__get_metar"]], must_include=["LFBO"])
    s = score(sc, result("METAR for LFBO (Le Bourget):", "m__get_metar"), db=db)
    assert s.tools_ok and s.facts_ok and not s.passed
