# Demo A · Servidor MCP BOE en español

Servidor FastAPI que expone una herramienta tipo MCP/JSON-RPC llamada `search_boedoc`. Es una demo autocontenida para entrevistas: busca en un pequeño corpus BOE de ejemplo, normaliza `boe_id`, segmenta texto y devuelve `chunk_sha256` para trazabilidad.

## Qué incluye

- API FastAPI con endpoints `/mcp/tool.invoke`, `/healthz`, `/metrics`.
- Herramienta `search_boedoc(query, lang="es")`.
- Manifest MCP en `manifests/mcp.json`.
- Observabilidad: Prometheus metrics + trazas OpenTelemetry vía OTLP/Collector.
- Tests unitarios y smoke tests.
- Docker Compose para WSL2 Ubuntu.
- Compose de producción básico con variables y healthcheck.

## Estructura

```text
app/
  main.py              # API JSON-RPC/MCP
  tools/boe.py         # Tool de búsqueda BOE
  observability.py     # Prometheus + OTEL
  models.py            # Schemas Pydantic
  data/boe_samples.json
manifests/mcp.json
tests/
ci/docker-compose.boe.yml
otel/collector.yaml
Dockerfile
docker-compose.yml
docker-compose.prod.yml
Makefile
```

## Requisitos

- Docker Desktop con integración WSL2 o Docker Engine en Ubuntu WSL2.
- `make` opcional.

## Arranque local

```bash
cp .env.example .env
make up
make smoke
```

Equivalente sin `make`:

```bash
docker compose up -d --build
curl -s -X POST http://localhost:8000/mcp/tool.invoke \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":"1","method":"tool.invoke","params":{"tool":"search_boedoc","input":{"query":"contrato administrativo","lang":"es"}}}' | jq
```

La respuesta debe contener `boe_id` y `chunks[*].chunk_sha256`.

## Ejecutar tests

```bash
make test
```

## Endpoints

### `POST /mcp/tool.invoke`

Payload:

```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "method": "tool.invoke",
  "params": {
    "tool": "search_boedoc",
    "input": {"query": "contrato administrativo", "lang": "es"}
  }
}
```

### Servidor MCP oficial (stdio)

`app/mcp_server.py` expone la misma herramienta `search_boedoc` con el SDK oficial
de MCP (FastMCP) por stdio, para clientes MCP locales (Claude Desktop, IDEs,
inspector):

```bash
python -m app.mcp_server                                   # desde la raíz del repo
docker compose run --rm -T --no-deps api python -m app.mcp_server   # con la imagen
```

Valida la entrada igual que el endpoint HTTP (`query` ≤ 1000 caracteres,
`lang="es"`, `limit` 1–50). No pasa por `X-API-Key`: es un proceso local del
propio cliente y no escucha en ningún puerto.

### `GET /metrics`

Métricas Prometheus.

### `GET /healthz`

Healthcheck.

## Observabilidad

Levanta Prometheus, Grafana y OTEL Collector:

```bash
docker compose --profile observability up -d --build
```

URLs locales:

- API: `http://localhost:8000`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (`admin/admin`)

El servicio exporta:

- contador `mcp_tool_invocations_total`
- histograma `mcp_tool_latency_seconds`
- spans OTEL: `mcp.tool.invoke` y `boe.search` (con la longitud de la consulta, no su texto)

## Despliegue producción Docker

```bash
cp .env.example .env.prod
# obligatorio: sustituir MCP_API_KEY=dev-key por una clave larga y aleatoria,
# p. ej. la salida de `openssl rand -hex 32`
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

`docker-compose.prod.yml` fija `APP_ENV=prod` aunque `.env.prod` diga otra cosa: fuera de `local` toda petición sin la cabecera `X-API-Key` correcta recibe 401, y si falta `MCP_API_KEY`, o sigue siendo la de ejemplo (`dev-key`, pública en el repositorio), la API responde 503 en vez de quedar abierta.

Para un VPS barato, sitúa Nginx/Caddy delante y expón únicamente `8000` internamente. Recomendado: TLS en proxy y firewall.

## Seguridad y límites

- La demo no descarga BOE real; usa corpus local permisivo de ejemplo para reproducibilidad.
- En producción, añade rate limiting en el proxy y autenticación fuerte.
- Las peticiones de más de 64 KiB reciben 413 sin que se lea el cuerpo entero (una válida ocupa ~1 KB): el JSON se parsea antes de comprobar `X-API-Key`, así que el tope protege también frente a clientes sin clave.
- El cuerpo es JSON estricto (RFC 8259): `NaN`, `Infinity`, los números que desbordan el float (`1e999`) y los escapes `\ud800` sin pareja reciben 422 `json_invalid`, como un JSON mal formado, en cualquier nivel del documento.
- El hashing SHA-256 es por chunk de texto normalizado.

## Licencia

[MIT](LICENSE).
