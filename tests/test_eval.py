"""Tests for the eval scoring and the scenario file itself."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from mcp import Client

from metar_copilot.agent.orchestrator import SEP, SERVERS, AgentResult, ToolCallRecord
from metar_copilot.common import airports
from metar_copilot.eval import (
    Scenario,
    load_scenarios,
    misnamed_airports,
    normalize,
    render_markdown,
    score,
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
