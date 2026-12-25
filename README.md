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

Real session (local `qwen3.5:9b`, weather recorded on 24 Dec 2026 at 21:10 UTC, answers cut at `[...]`). The first call gives two times that do not fit together; the tool refuses, and the model corrects itself:

```text
dispatch> Can an A320 leaving Madrid land at Toulouse around 23:00 UTC?
  -> fuel_altn__prepare_flight({"departure": "MAD", "destination": "TLS", "departure_utc": "2026-12-24 21:10", "arrival_utc": "2026-12-24 23:00", "aircraft_type": "A320"}) (error) 1.02s
  -> notam__get_notams({"icao": "MAD", "hours_ahead": 24}) (error) 1.03s
  -> notam__get_notams({"icao": "TLS", "hours_ahead": 24}) (error) 1.03s
  -> fuel_altn__prepare_flight({"departure": "MAD", "destination": "TLS", "arrival_utc": "2026-12-24 23:00", "aircraft_type": "A320"}) 0.08s
  -> metar_taf__get_weather_brief({"icao_codes": ["MAD", "TLS"]}) 0.51s

Yes, an A320 leaving Madrid can land at Toulouse around 23:00 UTC, but with a risk of going below minima due to deteriorating weather.

Toulouse (LFBO) at 23:00 UTC:
- Verdict: above minima, with a risk of going below
- Minima: ceiling 200 ft, visibility 800 m (ILS CAT I)
- Forecast at arrival: visibility 10 km or more, ceiling 500 ft: above minima
- Risk: at times until 11:00 UTC next day, visibility 3000 m, ceiling 200 ft, mist: right at the minima
- 40% chance: visibility 400 m, sky obscured, fog: below minima
[...]

dispatch> And if it closes, where do I send it?
  -> fuel_altn__find_alternates({"destination": "TLS", "aircraft_type": "A320", "arrival_utc": "2026-12-24 23:00", "max_distance_nm": 200}) 0.03s

If Toulouse closes, here are the best alternates ranked by forecast and distance:

1. Carcassonne (LFMK) - BEST OPTION
- Distance: 48 nm southeast
- Flight time: 22 min
- Runway: 6726 ft
- Verdict: above minima
- Forecast: visibility 10 km or more, no ceiling

2. Tarbes-Lourdes (LFBT)
- Distance: 66 nm southwest
- Flight time: 24 min
- Runway: 9843 ft
- Verdict: above minima
- Forecast: visibility 10 km or more, no ceiling
[...]
```

## The servers

| Server | Tools | Source | Key needed |
|---|---|---|---|
| `metar-taf` | `check_landing_weather`, `get_metar`, `get_taf`, `get_metar_decoded`, `get_taf_decoded`, `get_weather_brief` | [aviationweather.gov](https://aviationweather.gov/data/api/) | no |
| `airport-data` | `get_airport`, `find_airport`, `list_runways`, `nearest_airports` | [OurAirports](https://ourairports.com/data/) (public domain, cached 30 days) | no |
| `flight-tracking` | `aircraft_in_area`, `aircraft_by_callsign`, `aircraft_history` | [OpenSky Network](https://openskynetwork.github.io/opensky-api/) | optional (history needs it) |
| `fuel-altn` | `prepare_flight`, `estimate_trip_fuel`, `find_alternates`, `list_aircraft_types` | great circle + a cruise table, live METARs and TAFs | no |
| `notam` | `get_notams`, `search_notams` | NAV CANADA (keyless, Canada only) or the FAA NOTAM API | yes, outside Canada |

Every tool returns the units dispatchers use (ft, kt, nm, metres of visibility) and fails with a short message the model can repeat, never a stack trace. Tools take an airport as the user wrote it (LFBO, TLS, Toulouse, Genève), so the model never has to find the code itself; a name that could mean two airports gets an error listing them, not a guess.

Judgement stays in the tools too. `check_landing_weather` reads the TAF around the arrival time, compares each forecast with the approach minima and gives the verdict. Mist or fog announced as TEMPO counts, a PROB40 TEMPO is a risk to report: that is EASA's table for non-commercial flights ([AMC1 NCO.OP.160](https://www.aerocomsystem.com/e-system/amcgmText/list.html?show_code=NCO.OP.160&part_code=NCO&limit_date=2021%2F11%2F15&amcgm_id=1910)); I have not checked the airline rules (Part-CAT) against it. `prepare_flight` does the same for a whole flight, each airport at the time the aircraft would be there, and picks the nearest alternate whose forecast is good enough, with higher minima (600 ft, 1500 m). The model only has to explain the result.

What the data cannot do, stated in the tools themselves so the model does not make it up:

- **NOTAMs:** there is no free, keyless NOTAM source for Europe or Africa today. Without FAA API credentials, `get_notams("LFPG")` returns an error that explains this.
- **Landing minima:** OurAirports does not list the approaches of each runway. The check assumes an ILS CAT I (200 ft, 800 m), says so, and takes other values. It compares ceiling and visibility only, not the wind nor thunderstorms.
- **Traffic:** OpenSky gives positions and callsigns, not aircraft types. "Air France A320s" can only be answered as "AFR callsigns".
- **Fuel:** typical public figures for 13 types, no wind, no route. It gives an order of magnitude for training, not a flight plan.

## Architecture

```text
            dispatcher question
                    |
        +-----------v------------+      OpenAI-compatible chat API
        |  orchestrator          |<---> Ollama (local, default) | Groq | any
        |  tool-calling loop,    |
        |  airports and figures  |
        |  checked in code       |
        +-----------+------------+
                    | MCP over stdio, one subprocess per server
   +----------+-----+------+--------------+-------------+
   v          v            v              v             v
metar-taf   notam    airport-data   flight-tracking   fuel-altn
                                                  (uses airport-data's
                                                   cache + live weather)
```

The servers share a small `common/` package: HTTP errors turned into readable tool errors, METARs and TAFs in plain words, the comparison with minima, great-circle maths, the OurAirports loader.

A small model fills gaps with plausible values. Asked who was flying around Toulouse, it once listed five aircraft without calling the traffic tool; asked about a flight from Bordeaux, it passed LFBO, which is Toulouse; asked about "7h", it passed 06:00, taking it for French time. So the agent checks all three in code ([`grounding.py`](src/metar_copilot/agent/grounding.py)):

- **airports:** a tool call about an airport nobody mentioned is sent back once;
- **times:** all times are UTC; a call one or two hours away from the time in the question is sent back once, unless the user speaks of local time;
- **figures:** the callsigns, the times and the figures from 100 up in an answer are looked up in the questions and the tool results. If some are in neither, the model gets one chance to call the right tool or drop them; what remains is flagged under the answer.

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
metar-copilot                                           # interactive, keeps the context
```

In the interactive mode, "and if it closes, where do I send it?" is about the flight you were discussing. The agent sends the earlier turns again with each new one, the last ones with their tool results, within what a 16k context can hold; `new` starts over.

To replay a recorded evening instead of live weather (low cloud at Toulouse, 40 % risk of fog):

```bash
METAR_COPILOT_REPLAY=examples/weather/2026-12-24-toulouse.json metar-copilot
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

`examples/scenarios.json` holds 20 dispatch questions, nine of them in French. Eight are played on recorded weather, so their right answer is known; five of those are follow-ups that make no sense without the question before. A scenario passes when the agent calls the right tools (each expected step can be met by any of several tools), and when its answer:

- contains the required facts, and none of the errors already seen;
- gives no airport a name that is not its own;
- has no figure, time or callsign that no tool returned.

```bash
metar-copilot-eval                 # writes docs/eval/<date>-<model>.md and .json
metar-copilot-eval --only 05-alternates,07-fuel-estimate
```

Results on the local `metar-copilot` model (qwen3.5:9b, 16k context):

| Run | Passed | Right tools | Facts | No invented airport name | Median latency |
|---|---|---|---|---|---|
| [1, before fixes](docs/eval/2026-12-20-metar-copilot-run1.md) | 9/12 | 11/12 | 12/12 | 10/12 | 21 s |
| [2, after fixes](docs/eval/2026-12-20-metar-copilot-run2.md) | 12/12 | 12/12 | 12/12 | 12/12 | 17 s |
| [3, conversations, verdicts in code, 20 questions](docs/eval/2026-12-24-metar-copilot-run3.md) | 17/20 | 19/20 | 18/20 | 20/20 | 27 s |
| [4, times checked in code](docs/eval/2026-12-25-metar-copilot-run4.md) | 18/20 | 19/20 | 20/20 | 20/20 | 38 s |

Reading run 1 by hand showed what the first checks missed: the model named LFBO "Le Bourget" and "Marina di Campo", because the weather tools gave codes without names, and it judged "should I wait an hour?" without the TAF. The fixes went into the tools first (station names in the weather brief, visibility in metres, one retry on upstream errors), then into two prompt rules. An airport-name check now catches the first kind of error automatically.

12/12 did not mean the answers were flawless: run 2's report lists what a human still catches. Runs 3 and 4 ask harder questions and more of them, so their scores do not compare with the first two.

Run 3 took "7h" for French time, although all times are UTC. In run 4 it is read as 07:00 UTC. Of its two failures, one is a true figure (the default search radius) that the tool does not return; in the other the model reused the alternates it had just listed instead of asking again. Some passes hide a weakness too: it calls a later departure slightly better although the verdict is the same. OpenSky was unreachable for both runs, so the two traffic questions only show that the agent says so.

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
