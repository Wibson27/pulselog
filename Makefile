.PHONY: up down build migrate test lint

up:
	docker compose up -d

down:
	docker compose down

build:
	docker compose build

migrate:
	docker compose exec gateway alembic upgrade head

test:
	docker compose exec gateway pytest tests/unit -v --tb=short

lint:
	ruff check shared/ gateway/ collector/ processor/ query/ tests/
	ruff format --check shared/ gateway/ collector/ processor/ query/ tests/

logs:
	docker compose logs -f gateway collector processor query
