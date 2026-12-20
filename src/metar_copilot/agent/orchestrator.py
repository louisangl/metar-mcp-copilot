"""Orchestrator agent: an LLM that answers dispatch questions with the MCP servers' tools.

    user query -> LLM (tool catalog = every MCP server's tools)
                   |  tool calls (run in parallel)
                   v
                 MCP servers (stdio subprocesses) -> results back to the LLM
                   |  ... up to max_iters rounds
                   v
                 final answer

The LLM is reached through any OpenAI-compatible chat API, chosen by env vars:
- LLM_PROVIDER=ollama (default when GROQ_API_KEY is unset): local Ollama, no key.
  Default model `metar-copilot`, built from ollama/Modelfile (qwen3.5:9b with a
  16k context: Ollama's 4k default is too small for the tool catalog).
- LLM_PROVIDER=groq: api.groq.com with GROQ_API_KEY.
- LLM_PROVIDER=openai-compatible: LLM_BASE_URL + LLM_API_KEY.
LLM_MODEL overrides the model, LLM_BASE_URL (or OLLAMA_BASE_URL / GROQ_BASE_URL) the URL; LLM_REASONING_EFFORT sets reasoning_effort
(default "none" on Ollama so thinking models answer directly).

Usage:
    python -m metar_copilot.agent.orchestrator                    # interactive REPL
    python -m metar_copilot.agent.orchestrator "METAR at LFBO?"   # one question
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters
from mcp.server.mcpserver import MCPServer

logger = logging.getLogger("agent.orchestrator")

SYSTEM_PROMPT = """\
You are a flight dispatch copilot for an airline operations centre. Current time: {now} UTC.

Your tools give you live aviation data: METAR/TAF weather, NOTAMs, airport and runway
reference data, live ADS-B traffic, and fuel/alternate planning helpers.

Rules:
- Use the tools for every fact about weather, NOTAMs, traffic, runways or fuel. Never invent
  values. If a tool fails or has no data, say so plainly and continue with what you have.
- Airports are identified by ICAO codes (LFBO, LEMD). If you only have a city or a name,
  look the airport up first. Write an airport's name only if a tool returned it (airport
  data, weather brief, decoded METAR); otherwise write the ICAO code alone.
- A METAR is the weather now. For anything later (a departure tonight, "should I wait an
  hour?"), also read the TAF.
- Call independent tools in the same turn.
- Answer concisely, in the user's language, with units and ICAO codes, and cite the
  observation or forecast time of safety-relevant data ("METAR LFBO 1730Z: ...").
- Aircraft type defaults to A320. All times are UTC.
- This is decision support for a trained dispatcher, not an operational clearance.
"""

SERVERS: dict[str, str] = {
    "metar_taf": "metar_copilot.mcp_servers.metar_taf.server",
    "notam": "metar_copilot.mcp_servers.notam.server",
    "airport_data": "metar_copilot.mcp_servers.airport_data.server",
    "flight_tracking": "metar_copilot.mcp_servers.flight_tracking.server",
    "fuel_altn": "metar_copilot.mcp_servers.fuel_altn.server",
}
SEP = "__"  # tool names in the catalog are "<server>__<tool>"
MIN_OLLAMA_CONTEXT = 8192

PROVIDERS = {
    "ollama": ("http://localhost:11434/v1", "OLLAMA_API_KEY", "metar-copilot"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
}


class ChatClient(Protocol):
    """The slice of openai.AsyncOpenAI the orchestrator uses (tests pass a fake)."""

    @property
    def chat(self) -> Any: ...


@dataclass
class OrchestratorConfig:
    provider: str
    base_url: str
    api_key: str
    model: str
    reasoning_effort: str | None = None
    max_iters: int = 8
    max_tokens: int = 2048
    temperature: float = 0.0
    tool_result_chars: int = 8000

    @classmethod
    def from_env(cls) -> OrchestratorConfig:
        env = os.environ
        provider = env.get("LLM_PROVIDER") or ("groq" if env.get("GROQ_API_KEY") else "ollama")
        if provider in PROVIDERS:
            base_url, key_var, model = PROVIDERS[provider]
            base_url = (
                env.get("LLM_BASE_URL") or env.get(f"{provider.upper()}_BASE_URL") or base_url
            )
            api_key = env.get(key_var) or env.get("LLM_API_KEY") or "not-needed"
        elif provider == "openai-compatible":
            base_url, model = env["LLM_BASE_URL"], env.get("LLM_MODEL", "")
            api_key = env.get("LLM_API_KEY", "not-needed")
        else:
            raise ValueError(f"Unknown LLM_PROVIDER '{provider}'")
        effort = env.get("LLM_REASONING_EFFORT") or ("none" if provider == "ollama" else None)
        return cls(
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            model=env.get("LLM_MODEL") or model,
            reasoning_effort=effort,
            max_iters=int(env.get("AGENT_MAX_ITERS", cls.max_iters)),
            max_tokens=int(env.get("LLM_MAX_TOKENS", cls.max_tokens)),
        )


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict[str, Any]
    is_error: bool
    duration_s: float
    result_preview: str


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    iterations: int = 0
    duration_s: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def tools_used(self) -> list[str]:
        return [c.name for c in self.tool_calls]


class Orchestrator:
    """Connects to the MCP servers, exposes their tools to the LLM and runs the loop.

    `servers` maps a server name to what `mcp.Client` accepts: an `MCPServer` instance
    (in-process, used by tests) or `StdioServerParameters` (a subprocess, the default).
    """

    def __init__(
        self,
        config: OrchestratorConfig | None = None,
        *,
        llm: ChatClient | None = None,
        servers: dict[str, MCPServer | StdioServerParameters] | None = None,
    ) -> None:
        self.config = config or OrchestratorConfig.from_env()
        self._llm = llm
        self._servers = servers if servers is not None else default_servers()
        self._clients: dict[str, Client] = {}
        self._stack = AsyncExitStack()
        self.catalog: list[dict[str, Any]] = []

    async def __aenter__(self) -> Orchestrator:
        if self._llm is None:
            from openai import AsyncOpenAI  # the `agent` extra

            self._llm = AsyncOpenAI(base_url=self.config.base_url, api_key=self.config.api_key)
        for name, target in self._servers.items():
            client = await self._stack.enter_async_context(Client(target))
            self._clients[name] = client
            for tool in (await client.list_tools()).tools:
                self.catalog.append(
                    {
                        "type": "function",
                        "function": {
                            "name": f"{name}{SEP}{tool.name}",
                            "description": (tool.description or "").strip(),
                            "parameters": tool.input_schema,
                        },
                    }
                )
        logger.info("Connected to %d servers, %d tools", len(self._clients), len(self.catalog))
        if self.config.provider == "ollama":
            await self._check_ollama_context()
        return self

    async def _check_ollama_context(self) -> None:
        """Warn when the Ollama model runs with a context too small for the tool catalog.

        Ollama truncates the prompt silently, and its OpenAI-compatible API cannot set
        num_ctx, so the model must carry it (ollama/Modelfile) or the server must
        (OLLAMA_CONTEXT_LENGTH).
        """
        import httpx

        url = self.config.base_url.removesuffix("/").removesuffix("/v1") + "/api/show"
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.post(url, json={"model": self.config.model})
                r.raise_for_status()
                params = r.json().get("parameters") or ""
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Could not read Ollama model info at %s: %s", url, exc)
            return
        match = re.search(r"num_ctx\s+(\d+)", params)
        if match is None and os.environ.get("OLLAMA_CONTEXT_LENGTH"):
            return  # set on the server side; cannot check it from here
        if match is None or int(match.group(1)) < MIN_OLLAMA_CONTEXT:
            logger.warning(
                "Ollama model '%s' has num_ctx %s; the tool catalog alone needs ~4k tokens and "
                "Ollama truncates longer prompts silently. Build the model from "
                "ollama/Modelfile (`ollama create metar-copilot -f ollama/Modelfile`).",
                self.config.model,
                match.group(1) if match else "unset (server default, often 4096)",
            )

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    async def _call_tool(self, name: str, raw_args: str) -> tuple[str, ToolCallRecord]:
        start = time.perf_counter()
        server, _, tool = name.partition(SEP)
        try:
            args = json.loads(raw_args or "{}")
        except json.JSONDecodeError as exc:
            args, content, is_error = {}, f"ERROR: arguments are not valid JSON ({exc})", True
        else:
            client = self._clients.get(server)
            if client is None:
                content, is_error = f"ERROR: unknown tool '{name}'", True
            else:
                result = await client.call_tool(tool, args)
                is_error = result.is_error
                text = "\n".join(getattr(b, "text", "") for b in result.content)
                if not text and result.structured_content is not None:
                    text = json.dumps(result.structured_content)
                content = f"ERROR: {text}" if is_error else text
        content = content[: self.config.tool_result_chars]
        record = ToolCallRecord(
            name=name,
            arguments=args,
            is_error=is_error,
            duration_s=round(time.perf_counter() - start, 2),
            result_preview=content[:300],
        )
        return content, record

    async def ask(self, query: str) -> AgentResult:
        """Answer one question, from a fresh conversation."""
        assert self._llm is not None, "use `async with Orchestrator() as agent:`"
        start = time.perf_counter()
        now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT.format(now=now)},
            {"role": "user", "content": query},
        ]
        result = AgentResult(answer="")
        extra = (
            {"reasoning_effort": self.config.reasoning_effort}
            if self.config.reasoning_effort
            else {}
        )
        for iteration in range(1, self.config.max_iters + 1):
            last = iteration == self.config.max_iters
            response = await self._llm.chat.completions.create(
                model=self.config.model,
                messages=messages,
                # On the last round, withhold the tools to force an answer.
                **({} if last else {"tools": self.catalog, "tool_choice": "auto"}),
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
                extra_body=extra,
            )
            if response.usage:
                result.prompt_tokens += response.usage.prompt_tokens
                result.completion_tokens += response.usage.completion_tokens
            message = response.choices[0].message
            result.iterations = iteration
            if not message.tool_calls:
                result.answer = (message.content or "").strip()
                break
            messages.append(message.model_dump(exclude_none=True))
            outcomes = await asyncio.gather(
                *(
                    self._call_tool(c.function.name, c.function.arguments)
                    for c in message.tool_calls
                )
            )
            for call, (content, record) in zip(message.tool_calls, outcomes, strict=True):
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
                result.tool_calls.append(record)
        result.duration_s = round(time.perf_counter() - start, 1)
        return result


def default_servers() -> dict[str, MCPServer | StdioServerParameters]:
    """Every MCP server as a stdio subprocess of the current Python interpreter."""
    env = {**os.environ, "LOG_LEVEL": os.environ.get("SERVER_LOG_LEVEL", "WARNING")}
    return {
        name: StdioServerParameters(command=sys.executable, args=["-m", module], env=env)
        for name, module in SERVERS.items()
    }


def _print_result(result: AgentResult, verbose: bool) -> None:
    if verbose:
        for c in result.tool_calls:
            flag = " (error)" if c.is_error else ""
            print(f"  -> {c.name}({json.dumps(c.arguments)}){flag} {c.duration_s}s")
    print(f"\n{result.answer}\n")
    if verbose:
        print(f"  [{result.iterations} rounds, {result.duration_s}s]\n")


async def run(question: str | None, verbose: bool) -> None:
    async with Orchestrator() as agent:
        cfg = agent.config
        print(f"metar-mcp-copilot — {cfg.provider}:{cfg.model}, {len(agent.catalog)} tools")
        if question:
            _print_result(await agent.ask(question), verbose)
            return
        print("Type 'exit' to quit.\n")
        while True:
            try:
                q = input("dispatch> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if q.lower() in {"exit", "quit", ":q"}:
                return
            if q:
                _print_result(await agent.ask(q), verbose)


def main() -> None:
    parser = argparse.ArgumentParser(description="Flight dispatch copilot.")
    parser.add_argument("question", nargs="?", help="ask one question (default: REPL)")
    parser.add_argument("-q", "--quiet", action="store_true", help="hide tool calls")
    args = parser.parse_args()
    load_dotenv()
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "WARNING"))
    asyncio.run(run(args.question, verbose=not args.quiet))


if __name__ == "__main__":
    main()
