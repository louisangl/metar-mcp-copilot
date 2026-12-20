"""ICAO airport code validation."""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError


def normalize_icao(icao: str) -> str:
    """Uppercase + strip; raise ToolError if not 4 alphanumeric characters."""
    code = icao.strip().upper()
    if len(code) != 4 or not code.isalnum():
        raise ToolError(f"Invalid ICAO code: '{icao}'. Expected 4 alphanumeric characters.")
    return code
