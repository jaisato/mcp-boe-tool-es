import os
import secrets
import time

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import ValidationError

from .mcp_server import mcp as mcp_server
from .models import JsonRpcRequest, ToolInput
from .observability import TOOL_INVOCATIONS, TOOL_LATENCY, setup_otel
from .tools.boe import search_boedoc

__all__ = ["app", "mcp_server"]

app = FastAPI(title="MCP BOE Tool ES", version="1.0.0")
tracer = setup_otel(app)

@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": "mcp-boe-tool-es"}

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Valor de MCP_API_KEY en .env.example: es público (está en el repositorio), así
# que fuera de APP_ENV=local equivale a no haber configurado ninguna clave.
EXAMPLE_API_KEY = "dev-key"


def _api_key_matches(received: str, expected: str) -> bool:
    # Starlette decodifica las cabeceras como latin-1: `encode("latin-1")` recupera
    # los bytes originales, que se comparan con la clave configurada en UTF-8.
    # compare_digest(str, str) lanzaba TypeError con no-ASCII (500 en vez de 401).
    try:
        raw = received.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return secrets.compare_digest(raw, expected.encode("utf-8"))


@app.post("/mcp/tool.invoke")
def tool_invoke(req: JsonRpcRequest, x_api_key: str | None = Header(default=None)):
    expected = os.getenv("MCP_API_KEY")
    is_local = os.getenv("APP_ENV") == "local"
    if expected == EXAMPLE_API_KEY and not is_local:
        # docker-compose.prod.yml fuerza APP_ENV=prod, pero un .env.prod copiado
        # de .env.example trae esta clave: la API exigía una X-API-Key que
        # cualquiera puede leer en el repositorio. Se falla cerrado, como sin clave.
        raise HTTPException(status_code=503, detail="MCP_API_KEY is the public example value")
    if expected:
        # Solo en modo local se admite la ausencia de cabecera (dev). En cualquier
        # otro caso se exige la clave exacta; una cabecera vacía NO es válida.
        valid = x_api_key is not None and _api_key_matches(x_api_key, expected)
        if not valid and not (is_local and x_api_key is None):
            raise HTTPException(status_code=401, detail="invalid api key")
    elif not is_local:
        # Fail-closed: fuera de APP_ENV=local, olvidar MCP_API_KEY no debe dejar
        # el endpoint abierto a cualquiera.
        raise HTTPException(status_code=503, detail="MCP_API_KEY not configured")
    if req.method != "tool.invoke":
        return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32601, "message": "method not found"}}
    tool = req.params.get("tool")
    if tool != "search_boedoc":
        return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32602, "message": "unknown tool"}}
    start = time.perf_counter()
    with tracer.start_as_current_span("mcp.tool.invoke") as span:
        span.set_attribute("mcp.tool", tool)
        try:
            raw_input = req.params.get("input") or {}
            if not isinstance(raw_input, dict):
                raise TypeError("params.input debe ser un objeto")
            inp = ToolInput(**raw_input)
            data = search_boedoc(inp.query, inp.lang, inp.limit)
            TOOL_INVOCATIONS.labels(tool=tool, status="ok").inc()
            return {"jsonrpc": "2.0", "id": req.id, "result": {"data": data}}
        except (ValidationError, ValueError, TypeError) as exc:
            # Entrada inválida: el mensaje describe el fallo del propio cliente.
            # (ValidationError hereda de ValueError; se nombra por claridad.)
            TOOL_INVOCATIONS.labels(tool=tool, status="error").inc()
            span.record_exception(exc)
            return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001 - JSON-RPC error boundary: any tool failure becomes an error response
            # Fallo interno (E/S, JSON corrupto...): su texto puede llevar rutas o
            # detalles del servidor, así que solo va a la traza, no al cliente.
            TOOL_INVOCATIONS.labels(tool=tool, status="error").inc()
            span.record_exception(exc)
            return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32603, "message": "internal error"}}
        finally:
            TOOL_LATENCY.labels(tool=tool).observe(time.perf_counter() - start)
