.PHONY: setup lint format typecheck test check quickstart api requirements frontend

setup:  ## Install the locked environment (Python deps + dev tools)
	uv sync --locked

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy

test:
	uv run pytest --cov --cov-report=term

check: lint typecheck test  ## Everything CI runs for Python

quickstart: setup  ## Start both MCP servers over stdio and call a tool on each
	uv run python scripts/quickstart_demo.py

api:  ## Run the HTTP API + dashboard on http://127.0.0.1:8000
	uv run uvicorn synapse_x.api:app --reload

requirements:  ## Regenerate requirements.txt (used by the Vercel deployment) from uv.lock
	uv export --no-dev --no-hashes --no-header --no-emit-project --format requirements-txt -q -o requirements.txt

frontend:
	cd synapse-x-frontend && npm ci && npm run dev
