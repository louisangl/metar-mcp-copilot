# Roadmap

## v0.1 — MVP

- [x] Project scaffolding
- [x] `metar-taf` MCP server (functional)
- [x] Test suite for `metar-taf` (with `pytest-httpx` mocks)
- [x] Migrate to MCP Python SDK 2.x (`MCPServer`)
- [ ] `notam` MCP server (FAA backend, then EUROCONTROL adapter)
- [ ] `airport-data` MCP server (OurAirports CSV ingestion)
- [ ] `flight-tracking` MCP server (OpenSky Network)
- [ ] `fuel-altn` MCP server (great-circle + aircraft cruise table)
- [ ] `orchestrator.py` ReAct loop with Groq tool calling (LangGraph once the tool catalog is stable)
- [ ] Run the 10 scenarios in `examples/scenarios.json` and publish results
- [ ] `docker-compose.yml` for local end-to-end
- [ ] README polish + 30-second demo GIF

## v0.2 — Production touches

- [x] CI: GitHub Actions running lint, strict types and tests on push
- [ ] Pre-commit hooks (ruff + mypy)
- [ ] Structured logging with JSON output option
- [ ] Caching layer for static data (airports CSV, ICAO tables)
- [ ] Rate limiting + retries on OpenSky calls
- [ ] Per-server Dockerfiles + a `compose.yml` covering the lot
- [ ] Langfuse integration for orchestrator traces (free tier)

## v0.3 — Aeronautical depth

- [ ] METAR/TAF decoder built-in (not just raw text)
- [ ] Q-code lookup table for NOTAMs
- [ ] Aircraft type performance tables (A320/A330/A350/B737/B777/ATR72) in `data/aircraft.json`
- [ ] Equal-time-point and Point-of-no-return calculators for ETOPS routes
- [ ] Crosswind / tailwind components for runway selection
- [ ] AIRMET / SIGMET ingestion (severe-weather alerts)

## Stretch / blog-worthy

- [ ] Multi-LLM benchmark (Claude vs GPT-4o vs Mistral on the 10 scenarios)
- [ ] Voice interface for the dispatcher REPL (Whisper + ElevenLabs)
- [ ] Embedded eval suite — track regression in scenario pass rate over commits
- [ ] Public demo deployment (Cloud Run + Modal)

## Out of scope

- Operational flight planning (this is a learning / portfolio project, not a certified tool)
- Filing real flight plans with EUROCONTROL / FAA
- Real-time alerting / paging
- Multi-tenant authentication
