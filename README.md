# metar-mcp-copilot

> Five Model Context Protocol (MCP) servers for flight dispatch (weather, NOTAMs, airports, live traffic, fuel and alternates) and a small agent that answers dispatch questions with them.

[![CI](https://github.com/louisangl/metar-mcp-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/louisangl/metar-mcp-copilot/actions/workflows/ci.yml)
![version](https://img.shields.io/badge/version-0.1-blue)
![python](https://img.shields.io/badge/python-3.11+-blue?logo=python&logoColor=white)
![mcp](https://img.shields.io/badge/MCP_SDK-2.x-FF6B35)
![license](https://img.shields.io/badge/license-MIT-green)

---

## Why this project

A dispatcher preparing one flight opens four or five tools: METAR/TAF for the weather, NOTAMs, an airport database for runways, an ADS-B map for traffic, a fuel sheet. Each of those sources becomes an MCP server here, so any MCP client (Claude Desktop, an IDE, your own agent) can use them. The repo also ships its own agent, which runs on a local 9B model and is scored on a fixed set of scenarios.

Real output from the eval run (local `qwen3.5:9b`, 20 Dec 2026, 12:06 UTC):

```text
dispatch> Find an alternate for an A320 arriving at LEMD if Madrid weather goes below minima tonight.
  -> fuel_altn__find_alternates({"destination": "LEMD", "aircraft_type": "A320", "max_distance_nm": 200})

Here are the top alternate airports for an A320 arriving at LEMD (Madrid), ranked by current weather suitability and distance:

| Airport | ICAO | Distance (nm) | Bearing | Runway (ft) | Weather Category | Ceiling (ft) | Visibility (m) | Suitable |
|---------|------|---------------|---------|-------------|------------------|--------------|----------------|----------|
| Salamanca | LESA | 92.0 | 288° | 8,245 | VFR | — | 9,999 | ✅ Yes |
| Valladolid | LEVD | 93.0 | 322° | 9,843 | MVFR | 2,600 | 9,999 | ✅ Yes |
| Zaragoza | LEZG | 134.4 | 58° | 12,198 | VFR | 8,000 | 9,999 | ✅ Yes |
| Vitoria | LEVT | 148.4 | 15° | 11,483 | IFR | 2,000 | 4,506 | ✅ Yes |
| Valencia | LEVC | 154.4 | 112° | 8,858 | VFR | — | 9,999 | ✅ Yes |

All listed alternates are currently above simplified minima (ceiling ≥ 600 ft, visibility ≥ 1,500 m). Salamanca (LESA) and Valladolid (LEVD) are the closest options.
```

## The servers

| Server | Tools | Source | Key needed |
|---|---|---|---|
| `metar-taf` | `get_metar`, `get_taf`, `get_metar_decoded`, `get_taf_decoded`, `get_weather_brief` | [aviationweather.gov](https://aviationweather.gov/data/api/) | no |
| `airport-data` | `get_airport`, `find_airport`, `list_runways`, `nearest_airports` | [OurAirports](https://ourairports.com/data/) (public domain, cached 30 days) | no |
| `flight-tracking` | `aircraft_in_area`, `aircraft_by_callsign`, `aircraft_history` | [OpenSky Network](https://openskynetwork.github.io/opensky-api/) | optional (history needs it) |
| `fuel-altn` | `estimate_trip_fuel`, `find_alternates`, `list_aircraft_types` | great circle + a cruise table, alternates ranked on live METARs | no |
| `notam` | `get_notams`, `search_notams` | NAV CANADA (keyless, Canada only) or the FAA NOTAM API | yes, outside Canada |

Every tool returns the units dispatchers use (ft, kt, nm, metres of visibility) and fails with a short message the model can repeat, never a stack trace.

What the data cannot do, stated in the tools themselves so the model does not make it up:

- **NOTAMs:** there is no free, keyless NOTAM source for Europe or Africa today. Without FAA API credentials, `get_notams("LFPG")` returns an error that explains this.
- **Traffic:** OpenSky gives positions and callsigns, not aircraft types. "Air France A320s" can only be answered as "AFR callsigns".
- **Fuel:** typical public figures for 13 types, no wind, no route. It gives an order of magnitude for training, not a flight plan.

## Architecture

```text
            dispatcher question
                    |
        +-----------v------------+      OpenAI-compatible chat API
        |  orchestrator          |<---> Ollama (local, default) | Groq | any
        |  tool-calling loop     |
        +-----------+------------+
                    | MCP over stdio, one subprocess per server
   +----------+-----+------+--------------+-------------+
   v          v            v              v             v
metar-taf   notam    airport-data   flight-tracking   fuel-altn
                                                  (uses airport-data's
                                                   cache + live METARs)
```

The servers share a small `common/` package: HTTP errors turned into readable tool errors, ICAO code checks, great-circle maths, the OurAirports loader.

## Quick start

```bash
git clone https://github.com/louisangl/metar-mcp-copilot
cd metar-mcp-copilot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[agent,dev]"
```

The agent uses a local model by default. Ollama's default context (4096 tokens) is smaller than the tool catalog, so build the model once from the Modelfile, which raises the context to 16k:

```bash
ollama pull qwen3.5:9b
ollama create metar-copilot -f ollama/Modelfile
```

Then ask:

```bash
metar-copilot "Quel temps fait-il à Madrid-Barajas ?"   # one question
metar-copilot                                           # interactive
```

To use Groq instead, set `GROQ_API_KEY`; for any other OpenAI-compatible API, set `LLM_PROVIDER=openai-compatible`, `LLM_BASE_URL` and `LLM_MODEL`. All the settings are in [`.env.example`](.env.example).

## Using the servers from Claude Desktop

Each server is a console script (`mcp-metar-taf`, `mcp-notam`, `mcp-airport-data`, `mcp-flight-tracking`, `mcp-fuel-altn`):

```json
{
  "mcpServers": {
    "metar-taf": { "command": "/abs/path/metar-mcp-copilot/.venv/bin/mcp-metar-taf" },
    "airport-data": { "command": "/abs/path/metar-mcp-copilot/.venv/bin/mcp-airport-data" },
    "fuel-altn": { "command": "/abs/path/metar-mcp-copilot/.venv/bin/mcp-fuel-altn" }
  }
}
```

## Evaluation

`examples/scenarios.json` holds 12 dispatch questions, two of them in French. A scenario passes when the agent calls the right tools (each expected step can be met by any of several tools) and the answer contains the required facts.

```bash
metar-copilot-eval                 # writes docs/eval/<date>-<model>.md and .json
metar-copilot-eval --only 05-alternates,07-fuel-estimate
```

Results on the local `metar-copilot` model (qwen3.5:9b, 16k context):

| Run | Passed | Right tools | Facts | No invented airport name | Median latency |
|---|---|---|---|---|---|
| [1, before fixes](docs/eval/2026-12-20-metar-copilot-run1.md) | 9/12 | 11/12 | 12/12 | 10/12 | 21 s |
| [2, after fixes](docs/eval/2026-12-20-metar-copilot-run2.md) | 12/12 | 12/12 | 12/12 | 12/12 | 17 s |

Reading run 1 by hand showed what the first checks missed: the model named LFBO "Le Bourget" and "Marina di Campo", because the weather tools gave codes without names, and it judged "should I wait an hour?" without the TAF. The fixes went into the tools first (station names in the weather brief, visibility in metres, one retry on upstream errors), then into two prompt rules. An airport-name check now catches the first kind of error automatically.

12/12 does not mean the answers are flawless. Run 2's report lists what a human still catches: an invented cloud height, cloud bases misread, and missing NOTAMs read as "no NOTAMs". A 9B model picks the right tools reliably; reading raw METAR codes is where it still slips.

## Development

```bash
ruff check src tests && ruff format --check src tests
mypy src      # strict
pytest        # offline: HTTP mocked with pytest-httpx, airports from a small fixture
```

CI runs these on Python 3.11 and 3.12 for every push and pull request.

## Roadmap

See [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Not for operational use

This is a learning project. It does not replace official briefings, NOTAM services, certified flight planning or the operator's procedures.

## License

MIT — see [LICENSE](LICENSE).

## Author

Built by [Louis Angleys](https://www.linkedin.com/in/louis-angleys-10110422a/): ENAC engineer, building LLM agents at Prisme.ai. Aviation is what I studied, and still a hobby.
