# ArchIntel — developer make targets (see docs/23-getting-started.md §23.7)
.DEFAULT_GOAL := help
VENV := .venv
PY := $(VENV)/bin/python
PIP := uv pip
BACKEND_PORT ?= 8000

.PHONY: help setup hooks backend index web extension cli stack stack-local down \
        test test-backend test-cli test-unit test-integration eval bench \
        lint format typecheck layercheck migrate gen-types build docker-build tracker clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n",$$1,$$2}'

# ── setup ──
setup: ## Create venv + install backend (editable, with dev extras)
	uv venv $(VENV)
	$(PIP) install -e "backend[dev]"
	@test -f .env || cp .env.example .env
	@echo "Setup complete. Set ANTHROPIC_API_KEY (or GROQ_API_KEY) in .env, then: make backend"

hooks: ## Install git pre-commit hooks (ruff lint+format on commit)
	@mkdir -p .git/hooks
	@printf '#!/bin/sh\n$(VENV)/bin/ruff check backend && $(VENV)/bin/ruff format --check backend\n' > .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit
	@echo "Installed .git/hooks/pre-commit"

# ── dev ──
backend: ## Run the FastAPI backend with reload on $(BACKEND_PORT)
	$(VENV)/bin/uvicorn archintel.main:app --reload --port $(BACKEND_PORT) --app-dir backend

index: ## Index a repo: make index REPO=https://github.com/pallets/flask
	@test -n "$(REPO)" || { echo "usage: make index REPO=<url-or-path>"; exit 2; }
	curl -s -X POST localhost:$(BACKEND_PORT)/api/v1/index-repo \
		-H 'content-type: application/json' -d '{"repo_url":"$(REPO)"}'

web: ## Run the Next.js dev server (Phase 2)
	@test -d web && cd web && pnpm dev || echo "web/ lands in Phase 2"

extension: ## Build the Chrome extension (MV3) → extension/dist
	cd extension && npm install && npm run build
	@echo "Load unpacked: chrome://extensions → Developer mode → Load unpacked → extension/dist"

cli: ## Install the CLI (editable) into the venv → `archintel`
	$(PIP) install -e cli/
	@echo "Try: archintel index <url-or-path>  ·  archintel chat <repo> \"…\"  (add --api URL for server mode)"

stack: ## docker compose up -d (backend + embedded Chroma)
	docker compose up -d

stack-local: ## docker compose up with the local Ollama profile (Phase 7)
	docker compose --profile server up -d

down: ## docker compose down
	docker compose down

# ── test ──
test: test-backend ## Run all tests

test-backend: ## Run the backend test suite (writes .report.json)
	cd backend && ../$(VENV)/bin/pytest --json-report --json-report-file=../.report.json

test-cli: ## Run the CLI unit tests
	$(VENV)/bin/pytest cli/tests -q

test-unit: ## Run unit tests only
	cd backend && ../$(VENV)/bin/pytest tests/unit

test-integration: ## Run integration tests only
	cd backend && ../$(VENV)/bin/pytest tests/integration

eval: ## Run the gap-detector eval harness (doc 11 §11.5)
	$(PY) scripts/eval_gaps.py

bench: ## Run performance benchmarks (doc 27) — lands in Phase 1/3
	@echo "bench harness lands in Phase 1/3 (scripts/bench_*.py)"

# ── tools ──
lint: ## Lint Python (ruff)
	$(VENV)/bin/ruff check backend

format: ## Format Python (ruff format)
	$(VENV)/bin/ruff format backend

typecheck: ## Type-check the core engine (mypy)
	$(VENV)/bin/mypy --config-file backend/pyproject.toml backend/archintel/core

layercheck: ## Enforce the layering rule (import-linter): core/ is framework-free
	cd backend && ../$(VENV)/bin/lint-imports

migrate: ## Apply DB migrations (alembic upgrade head)
	cd backend && ../$(VENV)/bin/alembic upgrade head

gen-types: ## Regenerate OpenAPI + shared TS types (Phase 2)
	@test -f scripts/gen_types.py && $(PY) scripts/gen_types.py || echo "gen_types.py lands in Phase 2"

build: ## Production build of web + extension (Phase 2/5)
	@echo "web/extension production build lands in Phase 2/5"

docker-build: ## Build the backend Docker image
	docker build -f backend/Dockerfile -t archintel-backend .

tracker: ## Refresh the auto-generated block of the phase tracker
	$(PY) scripts/tracker.py

clean: ## Remove caches and local embedded state
	rm -rf .pytest_cache .ruff_cache .mypy_cache .report.json
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
