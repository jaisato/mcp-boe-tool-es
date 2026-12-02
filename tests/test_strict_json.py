import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.strict_json import strict_loads

OK_PARAMS = '"params": {"tool": "search_boedoc", "input": {"query": "contrato"}}'


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.delenv("MCP_API_KEY", raising=False)
    # Sin raise_server_exceptions=False el TestClient relanza la excepción en vez de
    # devolver el 500 que ve un cliente real.
    return TestClient(main.app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    "body",
    [
        # json.loads acepta NaN/Infinity y escapes \ud800 sin pareja. El 422 de
        # validación repetía el valor en "input" y la respuesta JSON-RPC devolvía el
        # "id": ninguna de las dos se podía serializar y salía un 500.
        '{"jsonrpc": "2.0", "id": NaN, "method": "tool.invoke", ' + OK_PARAMS + "}",
        '{"jsonrpc": "2.0", "id": 1, "method": NaN, ' + OK_PARAMS + "}",
        '{"jsonrpc": "2.0", "id": -Infinity, "method": "tool.invoke", ' + OK_PARAMS + "}",
        '{"jsonrpc": "2.0", "id": "\\ud800", "method": "tool.invoke", ' + OK_PARAMS + "}",
        # 1e999 no es una constante: desborda el float y json.loads lo deja en inf.
        '{"jsonrpc": "2.0", "id": 1e999, "method": "tool.invoke", ' + OK_PARAMS + "}",
        '{"jsonrpc": "2.0", "id": 1, "method": -1e999, ' + OK_PARAMS + "}",
        # Anidados en objetos y listas, en valores y en claves.
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "ley", "limit": NaN}}}',
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "a\\udfff"}}}',
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "ley", "\\ud800": 1}}}',
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "ley"}, "x": [{"y": [Infinity]}]}}',
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "ley"}, "x": [1, {"y": 1e999}]}}',
        '{"id": 1, "method": "tool.invoke", "params": {"tool": "search_boedoc", "input": {"query": "ley"}, "x": [["\\udc00"]]}}',
    ],
)
def test_json_that_cannot_be_answered_is_422_not_500(client, monkeypatch, body):
    calls = []
    monkeypatch.setattr(main, "search_boedoc", lambda *args: calls.append(args) or [])
    r = client.post("/mcp/tool.invoke", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["type"] == "json_invalid"
    assert calls == []


def test_paired_surrogate_escape_is_still_valid_text(client):
    body = '{"jsonrpc": "2.0", "id": "\\ud83d\\ude00", "method": "tool.invoke", ' + OK_PARAMS + "}"
    r = client.post("/mcp/tool.invoke", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "\U0001f600" and r.json()["result"]["data"]


def test_strict_json_still_parses_what_json_loads_parses():
    doc = '{"a": [1, -2.5, 1e308, 12345678901234567890, true, null], "b": {"c": "\\ud83d\\ude00 ñ"}}'
    assert strict_loads(doc.encode()) == json.loads(doc)
    assert strict_loads(doc.encode("utf-16")) == json.loads(doc)
