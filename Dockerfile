FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System deps (minimal — extend if you add scientific libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy project and install
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install -e ".[agent]"

# Default to running the orchestrator. Override with --command in compose.
CMD ["python", "-m", "metar_copilot.agent.orchestrator"]
