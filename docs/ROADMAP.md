# Roadmap

## v0.1 — MVP

- [x] Project scaffolding
- [x] `metar-taf` MCP server (functional)
- [x] Test suite for `metar-taf` (with `pytest-httpx` mocks)
- [x] Migrate to MCP Python SDK 2.x (`MCPServer`)
- [x] `notam` MCP server: shared ICAO parser, Q-code decoding, criticality flag; NAV CANADA (keyless, Canada only) and FAA NOTAM API (credentials) backends
- [x] `airport-data` MCP server (OurAirports CSVs, cached 30 days)
- [x] `flight-tracking` MCP server (OpenSky Network, optional OAuth2)
- [x] `fuel-altn` MCP server (great-circle + aircraft cruise table, alternates near the destination)
- [x] Orchestrator: tool-calling loop over all five servers, any OpenAI-compatible API (local Ollama by default, Groq)
- [x] Eval runner over `examples/scenarios.json`, results in `docs/eval/`
- [x] Conversations: follow-up questions keep the flight being discussed
- [x] `check_landing_weather` and `prepare_flight`: TAF at the right time against approach minima, computed in code
- [x] Callsigns, times and figures of an answer looked up in the tool results before it is shown
- [x] Recorded weather, so eval scenarios have the same right answer every day
- [x] `docker-compose.yml` for local end-to-end
- [ ] 30-second demo GIF

## v0.2 — Production touches

- [x] CI: GitHub Actions running lint, strict types and tests on push
- [ ] Pre-commit hooks (ruff + mypy)
- [ ] Structured logging with JSON output option
- [x] Caching layer for static data (airports CSV)
- [ ] Rate limiting + retries on OpenSky calls
- [ ] Per-server Dockerfiles + a `compose.yml` covering the lot
- [ ] Langfuse integration for orchestrator traces (free tier)
- [ ] FAA NOTAM backend checked against a live response; NATS adapter for UK airports
- [ ] Short-lived cache of the OpenSky global snapshot (callsign lookups cost 4 credits)

## v0.3 — Aeronautical depth

- [x] METARs and TAFs in plain words (metres, ceilings, weather, UTC times) on top of the API's decoding
- [x] Alternates judged on their TAF at the diversion time, not on the current METAR
- [ ] Part-CAT (airline) rules for reading a TAF, checked at the source
- [ ] Real approach minima per runway instead of an assumed ILS CAT I
- [x] Q-code lookup table for NOTAMs
- [x] Aircraft type performance tables (A320/A330/A350/B737/B777/ATR72...) in `fuel_altn/aircraft.json`
- [ ] Equal-time-point and Point-of-no-return calculators for ETOPS routes
- [ ] Crosswind / tailwind components for runway selection
- [ ] AIRMET / SIGMET ingestion (severe-weather alerts)

## Stretch / blog-worthy

- [ ] Multi-LLM benchmark on the eval scenarios (local 9B vs hosted models)
- [ ] Voice interface for the dispatcher REPL (Whisper + ElevenLabs)
- [ ] Track the scenario pass rate over commits
- [ ] Public demo deployment (Cloud Run + Modal)

## Out of scope

- Operational flight planning (this is a learning / portfolio project, not a certified tool)
- Filing real flight plans with EUROCONTROL / FAA
- Real-time alerting / paging
- Multi-tenant authentication
