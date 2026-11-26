from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import observability
from app.tools import boe


def test_otlp_https_endpoint_is_not_forced_insecure(monkeypatch):
    captured = {}

    class FakeExporter:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.delenv("OTEL_TRACES_EXPORTER", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://collector.example:4317")
    monkeypatch.setattr(observability, "OTLPSpanExporter", FakeExporter)
    assert isinstance(observability.build_span_exporter(), FakeExporter)
    assert "insecure" not in captured


def test_traces_exporter_none_disables_export(monkeypatch):
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "none")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")
    assert observability.build_span_exporter() is None


def test_search_span_does_not_record_query_text(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(boe, "tracer", provider.get_tracer("test"))

    secret = "contrato de Juan Pérez con DNI 12345678Z"
    boe.search_boedoc(secret)

    (span,) = exporter.get_finished_spans()
    assert span.name == "boe.search"
    values = [str(v) for v in span.attributes.values()]
    assert all("12345678Z" not in v and "Juan" not in v for v in values)
    assert span.attributes["boe.query.length"] == len(secret)


def test_invalid_input_does_not_copy_query_into_trace(monkeypatch):
    """El mensaje de una ValidationError repite el valor recibido: con
    `record_exception` la consulta (y sus datos personales) llegaba a la traza."""
    from fastapi.testclient import TestClient

    from app import main

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(main, "tracer", provider.get_tracer("test"))
    monkeypatch.setenv("MCP_API_KEY", "secret")
    monkeypatch.setenv("APP_ENV", "prod")

    secret = "contrato de Juan Pérez con DNI 12345678Z " * 30  # > 1000 caracteres
    for entrada in ({"query": secret}, {"query": {"nombre": "Juan Pérez", "dni": "12345678Z"}}):
        payload = {
            "jsonrpc": "2.0", "id": 1, "method": "tool.invoke",
            "params": {"tool": "search_boedoc", "input": entrada},
        }
        r = TestClient(main.app).post(
            "/mcp/tool.invoke", json=payload, headers={"x-api-key": "secret"}
        )
        assert r.json()["error"]["code"] == -32602  # el cliente sí ve su propio error

    spans = [s for s in exporter.get_finished_spans() if s.name == "mcp.tool.invoke"]
    assert len(spans) == 2
    for span in spans:
        volcado = [str(v) for v in span.attributes.values()]
        volcado += [str(v) for event in span.events for v in event.attributes.values()]
        volcado.append(str(span.status.description))
        assert all("12345678Z" not in v and "Juan" not in v for v in volcado), volcado
        assert span.attributes["error.type"] == "ValidationError"
    assert spans[0].attributes["mcp.input.errors"] == ("query:string_too_long",)
    assert spans[1].attributes["mcp.input.errors"] == ("query:string_type",)
