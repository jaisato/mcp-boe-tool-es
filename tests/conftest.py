import os

import pytest

# Los tests no tienen collector: sin esto el ConsoleSpanExporter escribe en un
# stdout ya cerrado al terminar pytest y ensucia la salida con trazas de error.
os.environ.setdefault("OTEL_TRACES_EXPORTER", "none")


@pytest.fixture
def corrupt_corpus(tmp_path, monkeypatch):
    """Corpus con JSON inválido: `json.loads` lanza JSONDecodeError (un ValueError)."""
    from app.tools import boe

    path = tmp_path / "boe_samples.json"
    path.write_text('{"boe_id": "BOE-A-2017-12902", sin comillas}', encoding="utf-8")
    monkeypatch.setattr(boe, "DATA", path)
    boe._load.cache_clear()
    yield
    # Antes de que monkeypatch restaure DATA: la siguiente lectura usa el corpus real.
    boe._load.cache_clear()
