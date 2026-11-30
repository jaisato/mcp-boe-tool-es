import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from opentelemetry import trace

DATA = Path(__file__).resolve().parents[1] / "data" / "boe_samples.json"
tracer = trace.get_tracer(__name__)


class InvalidToolInput(ValueError):
    """Entrada fuera de lo que admite la tool: es un error del cliente.

    Es la única ValueError que los dos servidores devuelven tal cual. Antes
    capturaban cualquier ValueError/TypeError, y un fallo interno que hereda de
    ellas (el JSONDecodeError o UnicodeDecodeError de un corpus corrupto, un
    TypeError de un documento sin título) salía como "invalid params" con su texto.
    """


def normalize_boe_id(raw: str) -> str:
    m = re.search(r"BOE[- ]([A-Z])[- ](\d{4})[- ](\d+)", raw.upper())
    if not m:
        return raw.strip().upper()
    return f"BOE-{m.group(1)}-{m.group(2)}-{int(m.group(3))}"

def chunk_hash(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip()).lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    # El corpus es estático y va dentro de la imagen: se lee y parsea una sola vez
    # en vez de en cada invocación. Tupla para que nadie mute la copia compartida.
    return tuple(json.loads(DATA.read_text(encoding="utf-8")))

def _score(query: str, doc: dict) -> int:
    terms = [t for t in re.findall(r"\w+", query.lower()) if len(t) > 2]
    text = (doc["title"] + " " + doc["text"]).lower()
    return sum(text.count(t) for t in terms)

def _chunks(text: str):
    parts = re.split(r"(?=Artículo \d+\.)|(?=Disposición )", text)
    return [p.strip() for p in parts if p.strip()]

def search_boedoc(query: str, lang: str = "es", limit: int = 5):
    if limit < 1:
        raise InvalidToolInput("limit debe ser positivo")
    if limit > 50:
        raise InvalidToolInput("limit no puede superar 50")
    if lang != "es":
        raise InvalidToolInput("Esta demo solo soporta lang='es'")
    with tracer.start_as_current_span("boe.search") as span:
        # El texto de la consulta lo escribe el usuario y puede contener datos
        # personales (nombres, DNI...): a la traza solo va su longitud.
        span.set_attribute("boe.query.length", len(query))
        docs = _load()
        ranked = sorted(((d, _score(query, d)) for d in docs), key=lambda x: x[1], reverse=True)
        results = []
        for doc, score in ranked[:limit]:
            if score <= 0 and query.strip():
                continue
            chunks = [{"chunk_sha256": chunk_hash(c), "text_preview": c[:350]} for c in _chunks(doc["text"])[:4]]
            results.append({
                "boe_id": normalize_boe_id(doc["boe_id"]),
                "title": doc["title"],
                "url": doc["url"],
                "score": score,
                "chunks": chunks,
            })
        span.set_attribute("results", len(results))
        return results
