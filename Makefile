# Recipes are single plain commands so they run the same under sh and cmd.exe.
.PHONY: check test-all lint typecheck test format

check: lint typecheck test

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

# Fast suite: no slow tests, never live tests.
test:
	uv run pytest -q -m "not slow and not live"

# Full offline suite: everything except live tests.
test-all: lint typecheck
	uv run pytest -q -m "not live"

format:
	uv run ruff format .
	uv run ruff check --fix .
