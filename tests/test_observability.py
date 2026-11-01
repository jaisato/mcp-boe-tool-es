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
