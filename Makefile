.PHONY: up down test migrate

up:
	docker compose up --build

down:
	docker compose down

test:
	python -m pytest -q

migrate:
	python -m alembic upgrade head
