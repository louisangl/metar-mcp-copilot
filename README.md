# metar-mcp-copilot

> A Model Context Protocol (MCP) toolkit for building flight dispatch AI copilots.
> Aggregates aviation weather (METAR/TAF), NOTAMs, ADS-B traffic, and airport data into a unified agent interface.

![status](https://img.shields.io/badge/status-WIP-orange)
![python](https://img.shields.io/badge/python-3.11+-blue?logo=python&logoColor=white)
![mcp](https://img.shields.io/badge/MCP-1.0+-FF6B35)
![license](https://img.shields.io/badge/license-MIT-green)

---

## Why this project

Flight dispatchers consult 4–5 disconnected systems per flight: METAR/TAF for weather, NOTAMs for notices to airmen, airport databases for runway and facility info, and ADS-B feeds for real-time traffic. This project provides a set of **Model Context Protocol servers** that expose each of these sources as standardized tools, plus an **orchestrator agent** that uses them to answer dispatch questions in natural language.

Example queries the finished copilot will handle:

- *"Prepare a weather brief for an A320 flight LFBO → LEMD departing tonight at 18:00 UTC."*
- *"List critical NOTAMs affecting LFPG over the next 24 hours."*
- *"Which alternate is best for a Madrid arrival given current conditions?"*
- *"Show me Air France A320s currently within 50 nm of Toulouse."*

## Architecture

```
+-------------------------+     +-------------------+
|  Claude / Ollama agent  |<--->|  LangGraph        |
|  (orchestrator)         |     |  ReAct loop       |
+-------------------------+     +-------------------+
            |
            | MCP (JSON-RPC)
            |
+-----------+-------------+-------------+--------------+----------------+
|           |             |             |              |                |
v           v             v             v              v                v
metar-taf   notam     airport-data  flight-tracking   fuel-altn     (more...)
(weather)   (FAA)     (OurAirports)   (OpenSky)       (custom)
```

Each MCP server is independently runnable, testable, and Dockerizable.

## Quick start

```bash
# 1. Clone & install
git clone https://github.com/louisangl/metar-mcp-copilot
cd metar-mcp-copilot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[agent,dev]"

# 2. Configure
cp .env.example .env
# Edit .env with your API keys

# 3. Run a single MCP server (stdio mode) — for use with Claude Desktop, Cowork, etc.
python -m metar_copilot.mcp_servers.metar_taf.server

# 4. Run the orchestrator agent (interactive REPL)
python -m metar_copilot.agent.orchestrator
```

## Using with Claude Desktop / Cowork

Add to your MCP client config:

```json
{
  "mcpServers": {
    "metar-taf": {
      "command": "python",
      "args": ["-m", "metar_copilot.mcp_servers.metar_taf.server"],
      "cwd": "/absolute/path/to/metar-mcp-copilot"
    }
  }
}
```

Restart Claude Desktop, then ask: *"Get me the latest METAR for LFBO."*

## Project status

| Server | Status | Source |
|--------|--------|--------|
| `metar-taf` | ✅ functional | aviationweather.gov |
| `notam` | 🚧 skeleton | FAA NOTAM Search |
| `airport-data` | 🚧 skeleton | OurAirports.com |
| `flight-tracking` | 🚧 skeleton | OpenSky Network |
| `fuel-altn` | 🚧 skeleton | custom logic |
| Orchestrator agent | 🚧 skeleton | LangGraph + Claude |

## Roadmap

See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Learn the stack

If you're new to MCP, agents, or aeronautical concepts, start with [`docs/LEARNING_GUIDE.pdf`](docs/LEARNING_GUIDE.pdf) — a self-contained guide covering everything you need to iterate on this project.

## License

MIT — see [LICENSE](LICENSE).

## Author

Built by [Louis Angleys](https://www.linkedin.com/in/louis-angleys-10110422a/) — ENAC 2025, IA & Agents Génératifs.
