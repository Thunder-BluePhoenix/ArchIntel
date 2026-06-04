# ArchIntel — developer make targets (see docs/23-getting-started.md §23.7)
.DEFAULT_GOAL := help
VENV := .venv
PY := $(VENV)/bin/python
PIP := uv pip
BACKEND_PORT ?= 8000

.PHONY: help setup backend index test test-backend test-unit test-integration eval lint typecheck tracker clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-18s\033[0m %s\n",$$1,$$2}'

setup: ## Create venv + install backend (editable, with dev extras)
	uv venv $(VENV)
	$(PIP) install -e "backend[dev]"
	@test -f .env || cp .env.example .env
	@echo "Setup complete. Set ANTHROPIC_API_KEY in .env, then: make backend"

backend: ## Run the FastAPI backend with reload on $(BACKEND_PORT)
	$(VENV)/bin/uvicorn archintel.main:app --reload --port $(BACKEND_PORT) --app-dir backend

index: ## Index a repo: make index REPO=https://github.com/pallets/flask
	@test -n "$(REPO)" || { echo "usage: make index REPO=<url-or-path>"; exit 2; }
	curl -s -X POST localhost:$(BACKEND_PORT)/api/v1/index-repo \
		-H 'content-type: application/json' -d '{"repo_url":"$(REPO)"}'

test: test-backend ## Run all tests

test-backend: ## Run the backend test suite (writes .report.json)
	cd backend && ../$(VENV)/bin/pytest --json-report --json-report-file=../.report.json

test-unit: ## Run unit tests only
	cd backend && ../$(VENV)/bin/pytest tests/unit

test-integration: ## Run integration tests only
	cd backend && ../$(VENV)/bin/pytest tests/integration

eval: ## Run the eval framework (doc 11) — placeholder until Phase 1/3
	@echo "eval harness lands in Phase 1/3 (scripts/eval_*.py)"

lint: ## Lint Python
	$(VENV)/bin/ruff check backend

typecheck: ## Type-check the core engine
	$(VENV)/bin/mypy backend/archintel/core

tracker: ## Refresh the auto-generated block of the phase tracker
	$(PY) scripts/tracker.py

clean: ## Remove caches and local embedded state
	rm -rf .pytest_cache .ruff_cache .mypy_cache .report.json
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
