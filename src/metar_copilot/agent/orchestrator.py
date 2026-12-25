"""Orchestrator agent: an LLM that answers dispatch questions with the MCP servers' tools.

    user query -> LLM (tool catalog = every MCP server's tools)
                   |  tool calls (run in parallel; an airport the user did not mention is
                   |  sent back once: the model confuses codes)
                   v
                 MCP servers (stdio subprocesses) -> results back to the LLM
                   |  ... up to max_iters rounds
                   v
                 answer -> its figures are looked up in the tool results (grounding.py);
                           if some are in none of them, the LLM gets one chance to correct

The LLM is reached through any OpenAI-compatible chat API, chosen by env vars:
- LLM_PROVIDER=ollama (default when GROQ_API_KEY is unset): local Ollama, no key.
  Default model `metar-copilot`, built from ollama/Modelfile (qwen3.5:9b with a
  16k context: Ollama's 4k default is too small for the tool catalog).
- LLM_PROVIDER=groq: api.groq.com with GROQ_API_KEY.
- LLM_PROVIDER=openai-compatible: LLM_BASE_URL + LLM_API_KEY.
LLM_MODEL overrides the model, LLM_BASE_URL (or OLLAMA_BASE_URL / GROQ_BASE_URL) the URL; LLM_REASONING_EFFORT sets reasoning_effort
(default "none" on Ollama so thinking models answer directly).

Usage:
    python -m metar_copilot.agent.orchestrator                    # interactive, keeps the context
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
from typing import Any, Protocol

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from metar_copilot.agent.grounding import shifted_time, unexpected_airport, unsupported
from metar_copilot.common import airports, replay

logger = logging.getLogger("agent.orchestrator")

SYSTEM_PROMPT = """\
You are a flight dispatch copilot for an airline operations centre. Current time: {now} UTC.

Your tools give you live aviation data: METAR/TAF weather, NOTAMs, airport and runway
reference data, live ADS-B traffic, and fuel/alternate planning helpers.

Rules:
- Use the tools for every fact about weather, NOTAMs, traffic, runways or fuel. Never invent
  values. If a tool fails or has no data, say so plainly and continue with what you have.
- Tools take an airport as the user wrote it, LFBO, TLS or Toulouse: never convert it into a
  code yourself. Write an airport's name only if a tool returned it; otherwise write the code
  alone.
- A METAR is the weather now. For anything later (a departure tonight, "should I wait an
  hour?"), also read the forecast.
- Can a flight land? Call check_landing_weather for the arrival airport and time. Give its
  verdict, its minima and the lines behind it; never add minima or times of your own. Where
  to divert? Call find_alternates with the same arrival time.
- Two airports, perhaps a time and an aircraft: preparing a flight, or asking whether to go or
  to wait? Call prepare_flight, and get_notams for both airports. Report the verdict for each
  airport.
- Follow-up questions are about the flight already discussed (airports, time, aircraft): do
  not ask for them again. Weather and traffic change: call the tools again for new values.
- Call independent tools in the same turn.
- Aircraft type defaults to A320. All times are UTC, those of the user too: "7h" is 07:00 UTC,
  never convert it unless the user says it is local time.
- This is decision support for a trained dispatcher, not an operational clearance.
- Give units and ICAO codes, and cite the observation or forecast time of safety-relevant
  data ("METAR LFBO 1730Z: ...").
- Answer in the user's language, verdicts included: one sentence that answers the question,
  then at most six short lines with the figures that matter. Plain text for a terminal, no
  table or emoji.
"""

CHECK = """\
Automatic check: no tool result contains {figures}. If a tool gives these values, call it now.
Otherwise answer again without them. Do not mention this check."""

SERVERS: dict[str, str] = {
    "metar_taf": "metar_copilot.mcp_servers.metar_taf.server",
    "notam": "metar_copilot.mcp_servers.notam.server",
    "airport_data": "metar_copilot.mcp_servers.airport_data.server",
    "flight_tracking": "metar_copilot.mcp_servers.flight_tracking.server",
    "fuel_altn": "metar_copilot.mcp_servers.fuel_altn.server",
}
AIRPORT_ARGS = ("airport", "code", "icao", "icao_codes", "departure", "destination", "alternate")
TIME_ARGS = ("departure_utc", "arrival_utc")
SEP = "__"  # tool names in the catalog are "<server>__<tool>"
MIN_OLLAMA_CONTEXT = 16384  # tool catalog ~5k tokens, then the conversation, results, answer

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
    # Ollama ships qwen3.5 with 1.5, which punishes a token for having been used already: asked
    # about LFBO, the model wrote LFM, and LFQL for TLS. Codes and figures must be repeated.
    presence_penalty: float = 0.0
    tool_result_chars: int = 8000
    # The conversation and the tool results of one prompt: about 8k tokens, which with the tool
    # catalog and the answer fills a 16k context. Ollama truncates a longer prompt silently.
    # Earlier turns are cut to fit; the current one is sent whole.
    context_chars: int = 20_000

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


Message = dict[str, Any]
ANSWER_GONE = "(answer not kept)"


def _facts(message: Message) -> str:
    """What a message brings: a question, a tool result, or what a tool was asked.

    Not an answer: a figure invented once would be accepted the next time.
    """
    if message["role"] == "assistant":
        return " ".join(c["function"]["arguments"] for c in message.get("tool_calls") or [])
    return str(message["content"])


def _chars(messages: list[Message]) -> int:
    return len(json.dumps(messages, ensure_ascii=False))


@dataclass
class Conversation:
    """The turns of a session: each one is a question, its tool calls and results, its answer."""

    turns: list[list[Message]] = field(default_factory=list)

    def messages(self, max_chars: int) -> list[Message]:
        """What fits of the earlier turns, the recent ones first.

        The last turns come back whole. Without its figures in front of it, a small model
        invents them: it once kept the right fuel total and made up every line below it. For an
        older turn only the exchange is left, then only the question, which still tells the
        airports and the time.
        """
        kept: list[Message] = []
        for turn in reversed(self.turns):
            question, answer = turn[0], turn[-1]
            gone = {"role": "assistant", "content": ANSWER_GONE}
            for version in (turn, [question, answer], [question, gone]):
                if _chars(version) + _chars(kept) <= max_chars:
                    kept = [*version, *kept]
                    break
            else:
                break
        return kept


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
    unsupported: list[str] = field(default_factory=list)  # figures found in no tool result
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
                "Ollama model '%s' has num_ctx %s; the tool catalog alone needs ~5k tokens and "
                "Ollama truncates longer prompts silently. Build the model from "
                "ollama/Modelfile (`ollama create metar-copilot -f ollama/Modelfile`).",
                self.config.model,
                match.group(1) if match else "unset (server default, often 4096)",
            )

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    async def _doubt(self, args: dict[str, Any], heard: list[Message]) -> str | None:
        """What to answer a tool call that brings an airport nobody spoke of, or moves a time.

        Once the reply is in the conversation the airport counts as known, and the time is
        accepted, so that the model can insist.
        """
        values = [args[key] for key in AIRPORT_ARGS if key in args]
        places = [str(p) for v in values for p in (v if isinstance(v, list) else [v])]
        questions, results = (
            "\n".join(str(m.get("content")) for m in heard if m["role"] == role)
            for role in ("user", "tool")
        )
        question = next(str(m["content"]) for m in reversed(heard) if m["role"] == "user")
        for key in TIME_ARGS:
            if meant := shifted_time(str(args.get(key) or ""), question):
                doubt = (
                    f"ERROR: {key} is {args[key]}, but the user wrote {meant}. The user's times "
                    f"are already UTC: pass {meant}. If you did not convert it, call again."
                )
                if doubt not in results:
                    return doubt
        try:
            db = await airports.load()
        except ToolError:
            return None
        for place in places:
            if airport := unexpected_airport(place, questions, results, db):
                return (
                    f"ERROR: {place} is {airport.name} ({airport.municipality}), which the user "
                    "did not mention. Pass each airport exactly as the user wrote it. If "
                    f"{airport.ident} is really the one, call again."
                )
        return None

    async def _call_tool(
        self, name: str, raw_args: str, heard: list[Message]
    ) -> tuple[str, ToolCallRecord]:
        start = time.perf_counter()
        # The model drops the prefix at times: the call failed and it read "no NOTAM" in that.
        names = [t["function"]["name"] for t in self.catalog]
        full = [n for n in names if n.endswith(f"{SEP}{name}")]
        name = full[0] if len(full) == 1 else name
        server, _, tool = name.partition(SEP)
        try:
            args = json.loads(raw_args or "{}") or {}
            if not isinstance(args, dict):
                raise ValueError("not an object")
        except ValueError as exc:
            args, content, is_error = {}, f"ERROR: arguments are not a JSON object ({exc})", True
        else:
            client = self._clients.get(server)
            if client is None:
                content, is_error = f"ERROR: unknown tool '{name}'", True
            elif doubt := await self._doubt(args, heard):
                content, is_error = doubt, True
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

    async def ask(self, query: str, conversation: Conversation | None = None) -> AgentResult:
        """Answer one question, as a follow-up when given the `conversation` it belongs to.

        The conversation gains the turn once it is answered.
        """
        assert self._llm is not None, "use `async with Orchestrator() as agent:`"
        start = time.perf_counter()
        now = replay.now().strftime("%Y-%m-%d %H:%M")
        conversation = conversation or Conversation()
        turn: list[Message] = [{"role": "user", "content": query}]
        system = {"role": "system", "content": SYSTEM_PROMPT.format(now=now)}
        review: list[Message] = []
        result = AgentResult(answer="")
        extra = (
            {"reasoning_effort": self.config.reasoning_effort}
            if self.config.reasoning_effort
            else {}
        )
        for iteration in range(1, self.config.max_iters + 1):
            last = iteration == self.config.max_iters
            earlier = conversation.messages(self.config.context_chars - _chars(turn))
            response = await self._llm.chat.completions.create(
                model=self.config.model,
                messages=[system, *earlier, *turn],
                # On the last round, withhold the tools to force an answer.
                **({} if last else {"tools": self.catalog, "tool_choice": "auto"}),
                temperature=self.config.temperature,
                presence_penalty=self.config.presence_penalty,
                max_tokens=self.config.max_tokens,
                extra_body=extra,
            )
            if response.usage:
                result.prompt_tokens += response.usage.prompt_tokens
                result.completion_tokens += response.usage.completion_tokens
            message = response.choices[0].message
            result.iterations = iteration
            heard = [m for t in [*conversation.turns, turn] for m in t if m not in review]
            if not message.tool_calls:
                answer = (message.content or "").strip()
                if answer or not review:  # else the draft is all there is
                    result.answer = answer
                    result.unsupported = unsupported(answer, [now, *map(_facts, heard)])
                if review or last or not result.unsupported:
                    break
                figures = ", ".join(result.unsupported)
                review = [
                    {"role": "assistant", "content": result.answer},
                    {"role": "user", "content": CHECK.format(figures=figures)},
                ]
                turn += review
                continue
            turn.append(message.model_dump(exclude_none=True))
            outcomes = await asyncio.gather(
                *(
                    self._call_tool(c.function.name, c.function.arguments, heard)
                    for c in message.tool_calls
                )
            )
            for call, (content, record) in zip(message.tool_calls, outcomes, strict=True):
                turn.append({"role": "tool", "tool_call_id": call.id, "content": content})
                result.tool_calls.append(record)
        if result.answer:
            kept = [m for m in turn if m not in review]
            conversation.turns.append([*kept, {"role": "assistant", "content": result.answer}])
        result.duration_s = round(time.perf_counter() - start, 1)
        return result


def default_servers() -> dict[str, MCPServer | StdioServerParameters]:
    """Every MCP server as a stdio subprocess of the current Python interpreter."""
    env = {**os.environ, "LOG_LEVEL": os.environ.get("SERVER_LOG_LEVEL", "WARNING")}
    return {
        name: StdioServerParameters(command=sys.executable, args=["-m", module], env=env)
        for name, module in SERVERS.items()
    }


def plain(text: str) -> str:
    """Drop what a terminal shows as noise: bold and heading marks, rules, emoji."""
    text = re.sub(
        r"\*\*|^#+ +|^-{3,}$\n?|[\u2600-\u27bf\U0001f300-\U0001faff]\ufe0f? ?", "", text, flags=re.M
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _print_result(result: AgentResult, verbose: bool) -> None:
    if verbose:
        for c in result.tool_calls:
            flag = " (error)" if c.is_error else ""
            print(f"  -> {c.name}({json.dumps(c.arguments)}){flag} {c.duration_s}s")
    print(f"\n{plain(result.answer)}\n")
    if result.unsupported:
        print(f"  ! in no tool result, check before use: {', '.join(result.unsupported)}\n")
    if verbose:
        print(f"  [{result.iterations} rounds, {result.duration_s}s]\n")


async def run(question: str | None, verbose: bool) -> None:
    async with Orchestrator() as agent:
        cfg = agent.config
        print(f"metar-mcp-copilot — {cfg.provider}:{cfg.model}, {len(agent.catalog)} tools")
        if replay.recording():
            print(f"Recorded weather of {replay.now():%d %b %Y, %H:%M} UTC, not live data.")
        if question:
            _print_result(await agent.ask(question), verbose)
            return
        print("Follow-up questions keep the context. Type 'new' to start over, 'exit' to quit.\n")
        conversation = Conversation()
        while True:
            try:
                q = input("dispatch> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if q.lower() in {"exit", "quit", ":q"}:
                return
            if q.lower() == "new":
                conversation = Conversation()
            elif q:
                _print_result(await agent.ask(q, conversation), verbose)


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
