"""Evaluation runner: replays the scenarios against the orchestrator and scores them.

For each scenario:
- tools: every expected group satisfied by at least one tool the agent called;
- facts: every `must_include` item found in the answer (case-insensitive, digit
  grouping ignored, an inner list means any one of its strings), and none of the
  `must_not_include` ones;
- names: every airport the answer names next to its code ("LFBO (Toulouse)",
  "Toulouse (LFBO)", "LFBO - Toulouse") matches OurAirports. Small models fill
  missing names with invented ones ("LFBO (Le Bourget)");
- figures: every figure from 100 up, every time and every callsign of the answer is in the
  questions or in a tool result (agent/grounding.py);
- pass: tools, facts, names and figures all OK and a non-empty answer.

A scenario that `follows` another is asked in the same conversation. One with a `weather`
recording is asked about that recorded weather (see common/replay.py), so its expected
facts stay true whatever the sky does today.

Results go to <out>/<date>-<model>.json and .md.

    metar-copilot-eval                         # all scenarios, default model
    metar-copilot-eval --only 01-metar-single,07-fuel-estimate
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from difflib import get_close_matches
from itertools import groupby
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from metar_copilot.agent.grounding import GENERIC_WORDS, ungroup
from metar_copilot.agent.orchestrator import AgentResult, Conversation, Orchestrator
from metar_copilot.common import airports, replay

WORD = r"[A-ZÀ-Ý][\w'\u2019.-]*"
CODE_THEN_NAME = re.compile(
    r"\b([A-Z]{4})\b\**\s*(?:\(([^()\n]{2,60})\)|[-\u2013\u2014]\s+([^\n,;:(|*]{2,40}))"
)
NAME_THEN_CODE = re.compile(rf"((?:{WORD}\s+){{0,2}}{WORD})\**\s*\(([A-Z]{{4}})\)")
NAME_START = re.compile(r"[A-ZÀ-Ý][a-zà-ÿ]")
PROPER_NOUN = re.compile(r"[A-ZÀ-Ý][a-zà-ÿ'\u2019]{2,}")
WX_CODES = {"SHRA", "TSRA", "RASN", "SNRA", "FZRA", "FZDZ", "DZRA", "VCSH", "VCTS", "BCFG"}


@dataclass
class Scenario:
    id: str
    query: str
    expected_tools: list[list[str]]
    must_include: list[str | list[str]]
    must_not_include: list[str] = field(default_factory=list)
    follows: str | None = None
    weather: str | None = None
    note: str | None = None


@dataclass
class Score:
    id: str
    passed: bool
    tools_ok: bool
    facts_ok: bool
    missing_tool_groups: list[list[str]]
    missing_facts: list[str | list[str]]
    wrong_facts: list[str]
    misnamed_airports: list[str]
    unsupported_figures: list[str]
    tools_called: list[str]
    tool_errors: int
    iterations: int
    duration_s: float
    prompt_tokens: int
    completion_tokens: int
    answer: str
    calls: list[dict[str, Any]]
    error: str | None = None


def load_scenarios(path: Path) -> list[Scenario]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Scenario(**s) for s in raw["scenarios"]]


def select(scenarios: list[Scenario], wanted: set[str]) -> list[Scenario]:
    """The wanted scenarios, with the earlier questions of their conversation."""
    kept = set(wanted)
    for s in reversed(scenarios):
        if s.id in kept and s.follows:
            kept.add(s.follows)
    return [s for s in scenarios if s.id in kept]


def normalize(text: str) -> str:
    """Lowercase, plain spaces, no digit grouping ('11,483' and '3 500' -> '11483', '3500')."""
    return ungroup(re.sub(r"[\u00a0\u202f]", " ", text)).lower()


def _says(text: str, fact: str) -> bool:
    """Is the fact in a normalized text? '500 m' is not in '1500 m'."""
    return bool(re.search(r"(?<!\d)" + re.escape(normalize(fact)), text))


def misnamed_airports(answer: str, db: airports.AirportDB | None) -> list[str]:
    """Airport names in the answer that do not match the airport's code."""
    if db is None:
        return []
    pairs = [(m[1], m[2] or m[3]) for m in CODE_THEN_NAME.finditer(answer)]
    pairs += [(m[2], m[1]) for m in NAME_THEN_CODE.finditer(answer)]
    wrong: list[str] = []
    for code, name in pairs:
        airport = db.get(code)
        if code in WX_CODES or airport is None or airport.type not in airports.TYPE_RANK:
            continue
        name = name.strip()
        if not NAME_START.match(name) or len(name.split()) > 6:
            continue  # a flight category, a time, a sentence: not a name
        words = {
            w
            for w in (airports.fold(t) for t in PROPER_NOUN.findall(name.replace("-", " ")))
            if w not in GENERIC_WORDS
        }
        if not words:
            continue
        known = airports.fold(f"{airport.name} {airport.municipality} {airport.keywords}")
        known_words = re.findall(r"\w+", known)
        # Substring or close spelling ('Marrakech' for 'Marrakesh').
        if not any(w in known or get_close_matches(w, known_words, n=1, cutoff=0.8) for w in words):
            wrong.append(f"{code} ({name})")
    return list(dict.fromkeys(wrong))


def score(
    scenario: Scenario,
    result: AgentResult | None,
    error: str | None = None,
    db: airports.AirportDB | None = None,
) -> Score:
    called = result.tools_used if result else []
    answer = result.answer if result else ""
    missing_groups = [g for g in scenario.expected_tools if not set(g) & set(called)]
    text = normalize(answer)
    missing_facts = [
        item
        for item in scenario.must_include
        if not any(_says(text, alt) for alt in ([item] if isinstance(item, str) else item))
    ]
    wrong_facts = [item for item in scenario.must_not_include if normalize(item) in text]
    misnamed = misnamed_airports(answer, db)
    unsupported = result.unsupported if result else []
    tools_ok, facts_ok = not missing_groups, not missing_facts and not wrong_facts
    return Score(
        id=scenario.id,
        passed=tools_ok
        and facts_ok
        and not misnamed
        and not unsupported
        and bool(answer)
        and error is None,
        tools_ok=tools_ok,
        facts_ok=facts_ok,
        missing_tool_groups=missing_groups,
        missing_facts=missing_facts,
        wrong_facts=wrong_facts,
        misnamed_airports=misnamed,
        unsupported_figures=unsupported,
        tools_called=called,
        tool_errors=sum(c.is_error for c in result.tool_calls) if result else 0,
        iterations=result.iterations if result else 0,
        duration_s=result.duration_s if result else 0.0,
        prompt_tokens=result.prompt_tokens if result else 0,
        completion_tokens=result.completion_tokens if result else 0,
        answer=answer,
        calls=[asdict(c) for c in result.tool_calls] if result else [],
        error=error,
    )


async def run_eval(
    scenarios: list[Scenario], timeout_s: float, recordings: Path
) -> tuple[list[Score], dict[str, Any]]:
    scores: list[Score] = []
    meta: dict[str, Any] = {}
    db = await airports.load()
    # The servers read the recording when they start: one set of servers per recording.
    for weather, group in groupby(scenarios, key=lambda s: s.weather):
        with replay.replaying(recordings / weather if weather else None):
            async with Orchestrator() as agent:
                meta = {
                    "provider": agent.config.provider,
                    "model": agent.config.model,
                    "tools": len(agent.catalog),
                    "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
                }
                conversation = Conversation()
                for s in group:
                    if not s.follows:
                        conversation = Conversation()
                    print(f"[{s.id}] {s.query}", flush=True)
                    sc = await _run_one(agent, s, conversation, timeout_s, db)
                    status = "PASS" if sc.passed else "FAIL"
                    print(f"  {status} tools={sc.tools_called} {sc.duration_s}s", flush=True)
                    for problem in problems(sc):
                        print(f"    {problem}", flush=True)
                    scores.append(sc)
    return scores, meta


async def _run_one(
    agent: Orchestrator,
    scenario: Scenario,
    conversation: Conversation,
    timeout_s: float,
    db: airports.AirportDB,
) -> Score:
    try:
        result = await asyncio.wait_for(agent.ask(scenario.query, conversation), timeout_s)
    except TimeoutError:
        return score(scenario, None, error=f"timeout after {timeout_s:.0f}s")
    except Exception as exc:  # noqa: BLE001 - one failing scenario must not stop the run
        return score(scenario, None, error=f"{type(exc).__name__}: {exc}")
    return score(scenario, result, db=db)


def problems(s: Score) -> list[str]:
    """Why a scenario failed, one line per reason."""
    found = {
        "Missing tools, one of": s.missing_tool_groups,
        "Missing facts": s.missing_facts,
        "Wrong facts": s.wrong_facts,
        "Invented airport names": s.misnamed_airports,
        "Figures in no tool result": s.unsupported_figures,
        "Error": s.error,
    }
    return [f"{label}: {what}" for label, what in found.items() if what]


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(scores: list[Score], meta: dict[str, Any], scenarios: list[Scenario]) -> str:
    n = len(scores)
    passed = sum(s.passed for s in scores)
    tools_ok = sum(s.tools_ok for s in scores)
    facts_ok = sum(s.facts_ok for s in scores)
    names_ok = sum(not s.misnamed_airports for s in scores)
    figures_ok = sum(not s.unsupported_figures for s in scores)
    durations = sorted(s.duration_s for s in scores)
    median = durations[n // 2] if n else 0.0
    queries = {s.id: s for s in scenarios}
    lines = [
        f"# Eval — {meta['provider']}:{meta['model']}",
        "",
        f"{meta['date']} · {n} scenarios · {meta['tools']} tools",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Passed | **{passed}/{n}** |",
        f"| Right tools called | {tools_ok}/{n} |",
        f"| Required facts in answer | {facts_ok}/{n} |",
        f"| No invented airport name | {names_ok}/{n} |",
        f"| Every figure from a tool | {figures_ok}/{n} |",
        f"| Median latency | {median:.1f} s |",
        f"| Tool calls that errored | {sum(s.tool_errors for s in scores)} |",
        "",
        "| Scenario | Pass | Tools | Facts | Names | Figures | Tools called | Rounds | Time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        called = ", ".join(t.split("__", 1)[-1] for t in s.tools_called) or "—"
        lines.append(
            f"| {s.id} | {'✅' if s.passed else '❌'} | {'✓' if s.tools_ok else '✗'} "
            f"| {'✓' if s.facts_ok else '✗'} | {'✗' if s.misnamed_airports else '✓'} "
            f"| {'✗' if s.unsupported_figures else '✓'} "
            f"| {_cell(called)} | {s.iterations} "
            f"| {s.duration_s:.1f} s |"
        )
    lines += ["", "## Answers", ""]
    for s in scores:
        sc = queries[s.id]
        lines += [f"### {s.id}", "", f"> {sc.query}", ""]
        if sc.follows:
            lines += [f"_Follow-up of {sc.follows}._", ""]
        if sc.note:
            lines += [f"_Note: {sc.note}_", ""]
        lines += [f"- {problem}" for problem in problems(s)]
        lines += ["", s.answer or "_(no answer)_", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the orchestrator eval scenarios.")
    parser.add_argument("--scenarios", type=Path, default=Path("examples/scenarios.json"))
    parser.add_argument("--only", help="comma-separated scenario ids")
    parser.add_argument("--out", type=Path, default=Path("docs/eval"))
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds per scenario")
    args = parser.parse_args()
    load_dotenv()
    logging.basicConfig(level=logging.WARNING)

    scenarios = load_scenarios(args.scenarios)
    if args.only:
        scenarios = select(scenarios, set(args.only.split(",")))
        if not scenarios:
            parser.error(f"no scenario has one of these ids: {args.only}")
    recordings = args.scenarios.parent / "weather"
    scores, meta = asyncio.run(run_eval(scenarios, args.timeout, recordings))

    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now(UTC):%Y-%m-%d}-{re.sub(r'[^A-Za-z0-9.-]+', '-', meta['model'])}"
    (args.out / f"{stem}.json").write_text(
        json.dumps(
            {"meta": meta, "scores": [asdict(s) for s in scores]}, indent=2, ensure_ascii=False
        )
        + "\n",
        encoding="utf-8",
    )
    (args.out / f"{stem}.md").write_text(render_markdown(scores, meta, scenarios), encoding="utf-8")
    print(f"\n{sum(s.passed for s in scores)}/{len(scores)} passed -> {args.out / stem}.md")


if __name__ == "__main__":
    main()
