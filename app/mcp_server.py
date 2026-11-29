from __future__ import annotations

import time
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from .models import ToolInput
from .observability import TOOL_INVOCATIONS, TOOL_LATENCY
from .tools.boe import InvalidToolInput, search_boedoc

mcp = FastMCP("mcp-boe-tool-es")


@mcp.tool(
    name="search_boedoc",
    description="Busca disposiciones del BOE por texto libre con fragmentos verificados por SHA-256.",
)
def search_boedoc_tool(query: str, lang: str = "es", limit: int = 5) -> list[dict[str, Any]]:
    start = time.perf_counter()
    try:
        inp = ToolInput(query=query, lang=lang, limit=limit)
        results = search_boedoc(inp.query, inp.lang, inp.limit)
        TOOL_INVOCATIONS.labels(tool="search_boedoc", status="ok").inc()
        return results
    except (ValidationError, InvalidToolInput):
        # Entrada inválida: el mensaje es útil al cliente. Un ValueError cualquiera
        # (p. ej. el JSONDecodeError de un corpus corrupto) es un fallo interno.
        TOOL_INVOCATIONS.labels(tool="search_boedoc", status="error").inc()
        raise
    except Exception as exc:
        # FastMCP devuelve str(exc) al cliente; un fallo interno puede llevar rutas
        # del servidor, así que se sustituye por un mensaje genérico.
        TOOL_INVOCATIONS.labels(tool="search_boedoc", status="error").inc()
        raise RuntimeError("internal error") from exc
    finally:
        TOOL_LATENCY.labels(tool="search_boedoc").observe(time.perf_counter() - start)


if __name__ == "__main__":
    mcp.run(transport="stdio")
