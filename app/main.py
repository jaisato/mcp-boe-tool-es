import os
import secrets
import time

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse, Response
from opentelemetry.trace import Span, Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import ValidationError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .mcp_server import mcp as mcp_server
from .models import JsonRpcRequest, ToolInput
from .observability import TOOL_INVOCATIONS, TOOL_LATENCY, setup_otel
from .strict_json import StrictJSONRoute
from .tools.boe import InvalidToolInput, search_boedoc

__all__ = ["app", "mcp_server"]

# Una petición válida ocupa ~1 KB (query ≤ 1000 caracteres; ~12 KB en el peor caso,
# con cada carácter escapado como par suplente \uXXXX\uXXXX): 64 KiB sobra.
MAX_BODY_BYTES = 64 * 1024
BODY_TOO_LARGE = "request body too large"


class BodySizeLimitMiddleware:
    """Corta con 413 los cuerpos de más de ``max_bytes`` antes de leerlos enteros.

    FastAPI lee y parsea el JSON del cuerpo antes de ejecutar el endpoint, y la
    comprobación de X-API-Key está dentro del endpoint: sin este tope, cualquiera
    sin clave podía mandar cientos de MB que se cargaban en memoria y se
    convertían en objetos Python antes de recibir el 401. Con ``Content-Length``
    se responde sin consumir el cuerpo; sin él (chunked) se cuentan los bytes
    según llegan y se corta en cuanto se pasa del tope.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = _content_length(scope)
        if declared is not None and declared > self.max_bytes:
            await JSONResponse({"detail": BODY_TOO_LARGE}, status_code=413)(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # FastAPI relanza las HTTPException que surgen al leer el cuerpo
                    # y la respuesta es un 413 sin que el endpoint llegue a ejecutarse.
                    raise HTTPException(status_code=413, detail=BODY_TOO_LARGE)
            return message

        await self.app(scope, limited_receive, send)


def _content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


app = FastAPI(title="MCP BOE Tool ES", version="1.0.0")
# Antes de declarar las rutas: NaN/Infinity y surrogates sueltos dan 422 (ver strict_json.py).
app.router.route_class = StrictJSONRoute
app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_BODY_BYTES)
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


def _record_input_error(span: Span, exc: Exception) -> None:
    """Marca el span como error sin copiar en la traza lo que envió el cliente.

    `span.record_exception(exc)` guarda `str(exc)`, y el de una ValidationError
    repite el valor recibido (`input_value='contrato de Juan Pérez...'`): la
    consulta del usuario, con los datos personales que lleve, acababa en la traza
    aunque el span `boe.search` solo guarde su longitud. Se guarda el tipo de
    error y, en las de validación, el campo y el tipo de cada fallo.
    """
    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
    span.set_attribute("error.type", type(exc).__name__)
    if isinstance(exc, ValidationError):
        span.set_attribute(
            "mcp.input.errors",
            [
                f"{'.'.join(str(parte) for parte in error['loc'])}:{error['type']}"
                for error in exc.errors(include_input=False, include_url=False)
            ],
        )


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
                raise InvalidToolInput("params.input debe ser un objeto")
            inp = ToolInput(**raw_input)
            data = search_boedoc(inp.query, inp.lang, inp.limit)
            TOOL_INVOCATIONS.labels(tool=tool, status="ok").inc()
            return {"jsonrpc": "2.0", "id": req.id, "result": {"data": data}}
        except (ValidationError, InvalidToolInput) as exc:
            # Entrada inválida: el mensaje describe el fallo del propio cliente.
            # Solo estas dos: un ValueError/TypeError cualquiera puede venir de un
            # fallo interno (JSON corrupto...) y debe ir por la rama de abajo.
            TOOL_INVOCATIONS.labels(tool=tool, status="error").inc()
            _record_input_error(span, exc)
            return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32602, "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001 - JSON-RPC error boundary: any tool failure becomes an error response
            # Fallo interno (E/S, JSON corrupto...): su texto puede llevar rutas o
            # detalles del servidor, así que solo va a la traza, no al cliente.
            TOOL_INVOCATIONS.labels(tool=tool, status="error").inc()
            span.record_exception(exc)
            return {"jsonrpc": "2.0", "id": req.id, "error": {"code": -32603, "message": "internal error"}}
        finally:
            TOOL_LATENCY.labels(tool=tool).observe(time.perf_counter() - start)
