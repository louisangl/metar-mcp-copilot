"""Orchestrator agent — skeleton.

This is the LLM-powered agent that consumes the MCP servers via the Anthropic
SDK + LangGraph, and resolves dispatch questions in a ReAct loop.

The basic flow:

    user query -> Claude (with tool definitions = MCP tools)
                     |
                     v
                 tool call(s) -> dispatch to MCP server
                     |
                     v
                 tool result -> back to Claude
                     |
                     v
                 final answer -> user

This module exposes:
- Orchestrator class: connects MCP servers, builds tool catalog, runs the loop.
- main(): a small REPL for interactive testing.
- evaluate_scenarios(): runs the 10 benchmark scenarios in examples/scenarios.json.

The skeleton uses synchronous Anthropic Messages API for clarity. Migrate to
LangGraph streaming once the tool catalog stabilizes.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass

# These imports are commented out so this file is parseable without the heavy
# `agent` extra installed. Uncomment when implementing.
# from anthropic import Anthropic
# from mcp import ClientSession, StdioServerParameters
# from mcp.client.stdio import stdio_client

logger = logging.getLogger("agent.orchestrator")

SYSTEM_PROMPT = """\
You are a flight dispatch copilot for a fictional airline operations centre.
You have access to MCP tools that provide:

- Weather observations (METAR) and forecasts (TAF) via aviationweather.gov.
- NOTAMs (FAA and EUROCONTROL).
- Airport reference data (runways, coordinates, elevation).
- Real-time ADS-B traffic via OpenSky Network.
- Fuel and alternate planning helpers.

When the user asks a question:

1. Decide which MCP tools you need.
2. Call them, ideally in parallel when there is no dependency.
3. Reason step by step in your scratchpad.
4. Return a concise, structured answer with units and ICAO codes preserved.
5. Cite any safety-critical information ("METAR at 12:00 UTC says...").

Aircraft type defaults to A320 if not specified.
All times are UTC unless explicitly otherwise.
"""

SERVERS = {
    "metar-taf": ["python", "-m", "src.mcp_servers.metar_taf.server"],
    "notam": ["python", "-m", "src.mcp_servers.notam.server"],
    "airport-data": ["python", "-m", "src.mcp_servers.airport_data.server"],
    "flight-tracking": ["python", "-m", "src.mcp_servers.flight_tracking.server"],
    "fuel-altn": ["python", "-m", "src.mcp_servers.fuel_altn.server"],
}


@dataclass
class OrchestratorConfig:
    model: str = "claude-sonnet-4-5"  # update to your preferred model
    max_tokens: int = 4096
    max_iters: int = 12

    @classmethod
    def from_env(cls) -> OrchestratorConfig:
        return cls(
            model=os.environ.get("ANTHROPIC_MODEL", cls.model),
            max_tokens=int(os.environ.get("ANTHROPIC_MAX_TOKENS", cls.max_tokens)),
            max_iters=int(os.environ.get("AGENT_MAX_ITERS", cls.max_iters)),
        )


class Orchestrator:
    """Stub orchestrator. Implement once the MCP servers stabilize.

    Implementation outline:

    1. __aenter__: spawn each MCP server as a subprocess via stdio_client(),
       open a ClientSession on each, call list_tools(), and build a flat tool
       catalog where each tool name is prefixed by its server (e.g.,
       "metar_taf__get_metar").

    2. ask(query): build initial messages = [{"role": "user", "content": query}].
       Loop up to max_iters:
         - Anthropic .messages.create(messages, tools=catalog).
         - If response.stop_reason == "tool_use":
             For each tool_use in response.content:
               result = await self._call_tool(name, input)
               append a tool_result block to messages.
           Continue loop.
         - Else: return response.

    3. _call_tool: route to the right ClientSession based on prefix.

    4. __aexit__: close all sessions cleanly.
    """

    def __init__(self, config: OrchestratorConfig | None = None) -> None:
        self.config = config or OrchestratorConfig.from_env()
        self.sessions: dict[str, object] = {}  # server_name -> ClientSession
        # self.client = Anthropic()  # uncomment when implementing

    async def __aenter__(self) -> Orchestrator:
        logger.info("Orchestrator startup — TODO: connect to MCP servers")
        return self

    async def __aexit__(self, *exc: object) -> None:
        logger.info("Orchestrator shutdown")

    async def ask(self, query: str) -> str:
        """Single-question entry point. TODO: implement ReAct loop."""
        logger.warning("Orchestrator.ask is a stub. Query was: %s", query)
        return "Not yet implemented — see TODOs in orchestrator.py."


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


async def repl() -> None:
    """Interactive REPL for manual testing."""
    print("metar-mcp-copilot orchestrator — type 'exit' to quit.\n")
    async with Orchestrator() as agent:
        while True:
            try:
                q = input("dispatch> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if q.lower() in {"exit", "quit", ":q"}:
                return
            if not q:
                continue
            answer = await agent.ask(q)
            print(f"\n{answer}\n")


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    asyncio.run(repl())


if __name__ == "__main__":
    main()
