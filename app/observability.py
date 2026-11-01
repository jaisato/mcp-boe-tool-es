import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from prometheus_client import Counter, Histogram

TOOL_INVOCATIONS = Counter("mcp_tool_invocations_total", "Total de invocaciones MCP", ["tool", "status"])
TOOL_LATENCY = Histogram("mcp_tool_latency_seconds", "Latencia de tools MCP", ["tool"])


def build_span_exporter():
    """Elige el exportador según la configuración estándar de OpenTelemetry.

    - ``OTEL_TRACES_EXPORTER=none`` desactiva la exportación (tests, entornos sin collector).
    - Con ``OTEL_EXPORTER_OTLP_ENDPOINT`` se usa OTLP/gRPC **sin forzar** ``insecure``:
      el propio exportador decide por el esquema (``http://`` en claro, ``https://`` con
      TLS) y por ``OTEL_EXPORTER_OTLP[_TRACES]_INSECURE``. Antes se pasaba
      ``insecure=True`` siempre, y un endpoint ``https://`` remoto recibía las trazas
      en claro.
    - Sin endpoint, consola (desarrollo).
    """
    if os.getenv("OTEL_TRACES_EXPORTER", "").strip().lower() == "none":
        return None
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        return OTLPSpanExporter(endpoint=endpoint)
    return ConsoleSpanExporter()


def setup_otel(app):
    resource = Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "mcp-boe-tool-es")})
    provider = TracerProvider(resource=resource)
    exporter = build_span_exporter()
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
    return trace.get_tracer(__name__)
