import os
import secrets
import time

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .models import JsonRpcRequest, ToolInput
from .observability import TOOL_INVOCATIONS, TOOL_LATENCY, setup_otel
from .tools.boe import search_boedoc

app = FastAPI(title="MCP BOE Tool ES", version="1.0.0")
tracer = setup_otel(app)

@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": "mcp-boe-tool-es"}

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.post("/mcp/tool.invoke")
def tool_invoke(req: JsonRpcRequest, x_api_key: str | None = Header(default=None)):
    expected = os.getenv("MCP_API_KEY")
    is_local = os.getenv("APP_ENV") == "local"
    if expected:
        # Solo en modo local se admite la ausencia de cabecera (dev). En cualquier
        # otro caso se exige la clave exacta; una cabecera vacía NO es válida.
        # Comparar bytes: compare_digest(str, str) lanza TypeError con no-ASCII (500).
        valid = x_api_key is not None and secrets.compare_digest(x_api_key.encode("utf-8"), expected.encode("utf-8"))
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
        except Exception as exc:  # noqa: BLE001 - JSON-RPC error boundary: any tool failure becomes an error response
            TOOL_INVOCATIONS.labels(tool=tool, status="error").inc()
            span.record_exception(exc)
            return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32000, "message": str(exc)}}
        finally:
            TOOL_LATENCY.labels(tool=tool).observe(time.perf_counter() - start)
