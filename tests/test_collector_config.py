from pathlib import Path

import yaml

COLLECTOR = Path(__file__).resolve().parents[1] / "otel" / "collector.yaml"


def test_otlp_receivers_listen_on_all_interfaces():
    """Desde la 0.104 el collector escucha por defecto en `localhost`, así que sin
    endpoint explícito la API (otro contenedor) no podía enviarle trazas."""
    config = yaml.safe_load(COLLECTOR.read_text(encoding="utf-8"))
    protocols = config["receivers"]["otlp"]["protocols"]
    assert set(protocols) == {"grpc", "http"}
    assert protocols["grpc"]["endpoint"] == "0.0.0.0:4317"
    assert protocols["http"]["endpoint"] == "0.0.0.0:4318"
