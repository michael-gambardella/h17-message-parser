.PHONY: help install dev-install db-up db-down db-init test test-cov lint clean

PYTHON  := python
PIP     := pip
PYTEST  := pytest
COMPOSE := docker compose

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install:  ## Install runtime dependencies
	$(PIP) install -e .

dev-install:  ## Install runtime + dev dependencies
	$(PIP) install -e ".[dev]"

db-up:  ## Start PostgreSQL via Docker Compose
	$(COMPOSE) up -d postgres
	@echo "Waiting for Postgres to be ready..."
	@$(COMPOSE) exec postgres sh -c 'until pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB; do sleep 1; done'

db-down:  ## Stop and remove containers (data preserved in volume)
	$(COMPOSE) down

db-reset:  ## Destroy all data and recreate the database
	$(COMPOSE) down -v
	$(COMPOSE) up -d postgres

db-init:  ## Apply SQL schema (idempotent)
	$(COMPOSE) exec -T postgres psql -U hl7user -d hl7db < scripts/init_db.sql

test:  ## Run full pytest suite
	$(PYTEST)

test-cov:  ## Run tests with HTML coverage report
	$(PYTEST) --cov-report=html
	@echo "Coverage report: htmlcov/index.html"

clean:  ## Remove build artefacts and cache
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "htmlcov"       -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf dist/ build/ *.egg-info/
