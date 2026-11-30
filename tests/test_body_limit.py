import asyncio
import json

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)
PAYLOAD = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tool.invoke",
    "params": {"tool": "search_boedoc", "input": {"query": "contrato", "lang": "es"}},
}


def test_oversized_body_is_413_before_auth(monkeypatch):
    """Sin el tope, FastAPI parseaba el cuerpo entero antes del 401 por falta de clave."""
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    big = {**PAYLOAD, "params": {"pad": "x" * (main.MAX_BODY_BYTES + 1)}}
    r = client.post("/mcp/tool.invoke", json=big)
    assert r.status_code == 413
    assert r.json() == {"detail": main.BODY_TOO_LARGE}


def test_chunked_oversized_body_is_cut_while_streaming(monkeypatch):
    """Sin Content-Length el tope se aplica contando los bytes según llegan."""
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    chunk = b"x" * 4096
    total_chunks = (main.MAX_BODY_BYTES // len(chunk)) * 50
    delivered = 0
    sent: list[dict] = []

    async def receive():
        nonlocal delivered
        delivered += 1
        return {"type": "http.request", "body": chunk, "more_body": delivered < total_chunks}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/mcp/tool.invoke",
        "raw_path": b"/mcp/tool.invoke",
        "root_path": "",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"transfer-encoding", b"chunked")],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "state": {},
    }
    asyncio.run(main.app(scope, receive, send))

    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 413
    # Se deja de leer en cuanto se supera el tope, no al final del cuerpo.
    assert delivered * len(chunk) <= main.MAX_BODY_BYTES + len(chunk)


def test_normal_request_still_works(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    body = json.dumps(PAYLOAD).encode()
    assert len(body) < main.MAX_BODY_BYTES
    r = client.post(
        "/mcp/tool.invoke",
        content=body,
        headers={"content-type": "application/json", "x-api-key": "secret"},
    )
    assert r.status_code == 200 and r.json()["result"]["data"]


def test_longest_valid_query_fits_under_the_limit(monkeypatch):
    """La consulta más larga admitida (1000 caracteres astrales escapados) cabe."""
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    payload = {**PAYLOAD, "params": {"tool": "search_boedoc", "input": {"query": "😀" * 1000}}}
    body = json.dumps(payload, ensure_ascii=True).encode()
    assert len(body) < main.MAX_BODY_BYTES
    r = client.post(
        "/mcp/tool.invoke",
        content=body,
        headers={"content-type": "application/json", "x-api-key": "secret"},
    )
    assert r.status_code == 200 and "result" in r.json()
