.PHONY: setup data backtest validate benchmark api web check coverage up

ENV_FILE = $(if $(wildcard .env),--env-file ../.env)

setup: ## Install backend and frontend dependencies
	cd backend && uv sync
	cd frontend && npm ci

data: ## Download data, e.g. make data TICKERS="SPY AAPL"
	cd backend && uv run $(ENV_FILE) tearsheet data update $(TICKERS)

backtest: ## Run a strategy, e.g. make backtest STRATEGY=sector_momentum ARGS="--start 2010-01-01"
	cd backend && uv run $(ENV_FILE) tearsheet backtest ../strategies/$(STRATEGY).py $(ARGS)

validate: ## Print only the robustness checks, e.g. make validate STRATEGY=sector_momentum
	cd backend && uv run $(ENV_FILE) tearsheet validate ../strategies/$(STRATEGY).py $(ARGS)

benchmark: ## Compare speed and results with backtrader (takes a few minutes)
	cd backend && uv run --group benchmark python ../benchmarks/compare.py

api: ## Run the API with reload on http://localhost:8000
	cd backend && uv run $(ENV_FILE) uvicorn --factory tearsheet.api.app:create_app --reload --reload-dir src

web: ## Run the frontend with reload on http://localhost:5173
	cd frontend && npm run dev

check: ## Run everything CI runs, except the Docker build
	cd backend && uv run ruff format --check && uv run ruff check && uv run mypy && uv run pytest
	cd frontend && npm run lint && npm test && npm run build

coverage: ## Show which backend lines the tests don't reach
	cd backend && NUMBA_DISABLE_JIT=1 uv run pytest -q --cov=tearsheet --cov-branch --cov-report=term-missing:skip-covered

up: ## Build and run the whole app in Docker on http://localhost:8080
	docker compose up --build
