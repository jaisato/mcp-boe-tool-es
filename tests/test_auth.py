from fastapi.testclient import TestClient

from app.main import _api_key_matches, app

client = TestClient(app)
PAYLOAD = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tool.invoke",
    "params": {"tool": "search_boedoc", "input": {"query": "contrato", "lang": "es"}},
}


def test_missing_key_config_fails_closed_outside_local(monkeypatch):
    monkeypatch.delenv("MCP_API_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", "prod")
    assert client.post("/mcp/tool.invoke", json=PAYLOAD).status_code == 503


def test_missing_key_config_allowed_in_local(monkeypatch):
    monkeypatch.delenv("MCP_API_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", "local")
    r = client.post("/mcp/tool.invoke", json=PAYLOAD)
    assert r.status_code == 200 and r.json()["result"]["data"]


def test_wrong_key_rejected(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "nope"})
    assert r.status_code == 401
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "secret"})
    assert r.status_code == 200


def test_limit_upper_bound_and_non_object_input(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    bad = {**PAYLOAD, "params": {"tool": "search_boedoc", "input": {"query": "ley", "limit": 10**6}}}
    r = client.post("/mcp/tool.invoke", json=bad, headers={"x-api-key": "secret"})
    assert "error" in r.json()
    bad = {**PAYLOAD, "params": {"tool": "search_boedoc", "input": ["x"]}}
    r = client.post("/mcp/tool.invoke", json=bad, headers={"x-api-key": "secret"})
    assert "error" in r.json()


def test_non_ascii_key_is_401_not_500(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")
    c = TestClient(app, raise_server_exceptions=False)
    r = c.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": b"clave-\xc3\xb1"})
    assert r.status_code == 401


def test_non_ascii_configured_key_is_accepted(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "clave-ñ")
    monkeypatch.setenv("APP_ENV", "prod")
    c = TestClient(app, raise_server_exceptions=False)
    ok = c.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "clave-ñ".encode()})
    assert ok.status_code == 200
    bad = c.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": b"clave-n"})
    assert bad.status_code == 401
    assert _api_key_matches("\u0100", "clave-ñ") is False


def test_invalid_input_is_invalid_params(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    bad = {**PAYLOAD, "params": {"tool": "search_boedoc", "input": {"query": "ley", "lang": "en"}}}
    r = client.post("/mcp/tool.invoke", json=bad, headers={"x-api-key": "secret"})
    assert r.json()["error"]["code"] == -32602
    assert "lang" in r.json()["error"]["message"]


def test_internal_error_does_not_leak_details(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")

    def boom(*_args, **_kwargs):
        raise OSError("[Errno 2] No such file: '/app/app/data/boe_samples.json'")

    monkeypatch.setattr("app.main.search_boedoc", boom)
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "secret"})
    err = r.json()["error"]
    assert err == {"code": -32603, "message": "internal error"}


def test_example_key_fails_closed_outside_local(monkeypatch):
    """`.env.prod` copiado de `.env.example` trae MCP_API_KEY=dev-key: con
    APP_ENV=prod la API pedía una clave pública. Ahora responde 503, como sin clave."""
    monkeypatch.setenv("MCP_API_KEY", "dev-key")
    monkeypatch.setenv("APP_ENV", "prod")
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "dev-key"})
    assert r.status_code == 503
    assert client.post("/mcp/tool.invoke", json=PAYLOAD).status_code == 503


def test_example_key_still_works_in_local(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "dev-key")
    monkeypatch.setenv("APP_ENV", "local")
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "dev-key"})
    assert r.status_code == 200 and r.json()["result"]["data"]


def test_internal_value_error_is_internal_not_invalid_params(monkeypatch, corrupt_corpus):
    """JSONDecodeError hereda de ValueError: con un corpus corrupto la API
    respondía -32602 ("invalid params") con el texto del decodificador."""
    monkeypatch.setenv("MCP_API_KEY", "secret")
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "secret"})
    assert r.json()["error"] == {"code": -32603, "message": "internal error"}


def test_internal_type_error_is_internal_not_invalid_params(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")

    def boom(*_args, **_kwargs):
        raise TypeError("unsupported operand type(s) for +: 'NoneType' and 'str'")

    monkeypatch.setattr("app.main.search_boedoc", boom)
    r = client.post("/mcp/tool.invoke", json=PAYLOAD, headers={"x-api-key": "secret"})
    assert r.json()["error"] == {"code": -32603, "message": "internal error"}


def test_non_object_input_is_still_invalid_params(monkeypatch):
    monkeypatch.setenv("MCP_API_KEY", "secret")
    bad = {**PAYLOAD, "params": {"tool": "search_boedoc", "input": ["x"]}}
    r = client.post("/mcp/tool.invoke", json=bad, headers={"x-api-key": "secret"})
    assert r.json()["error"] == {"code": -32602, "message": "params.input debe ser un objeto"}
