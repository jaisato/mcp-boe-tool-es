.PHONY: up up-obs down test smoke logs
up:
	docker compose up -d --build
up-obs:
	docker compose --profile observability up -d --build
down:
	docker compose --profile observability down -v
# La imagen no lleva tests/ ni otel/ (.dockerignore), así que se montan en solo
# lectura (tests/test_collector_config.py lee otel/collector.yaml).
# -o pythonpath=. igual que en CI (si no, `import app` falla al recolectar);
# sin exportar trazas (.env apunta al collector, que solo va con up-obs) y sin
# caché de pytest (el usuario de la imagen no puede escribir en /app).
test:
	docker compose run --rm --no-deps -v "$(CURDIR)/tests:/app/tests:ro" \
		-v "$(CURDIR)/otel:/app/otel:ro" \
		-e OTEL_TRACES_EXPORTER=none api pytest -o pythonpath=. -q -p no:cacheprovider tests
smoke:
	python tests/smoke_tool_invoke.py
logs:
	docker compose logs -f api
