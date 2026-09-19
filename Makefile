.PHONY: up down test smoke logs
up:
	docker compose up -d --build
up-obs:
	docker compose --profile observability up -d --build
down:
	docker compose --profile observability down -v
test:
	docker compose run --rm api pytest -q
smoke:
	python tests/smoke_tool_invoke.py
logs:
	docker compose logs -f api
