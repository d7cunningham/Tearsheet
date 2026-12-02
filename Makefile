.PHONY: setup api web check up

setup: ## Install backend and frontend dependencies
	cd backend && uv sync
	cd frontend && npm ci

api: ## Run the API with reload on http://localhost:8000
	cd backend && uv run $(if $(wildcard .env),--env-file ../.env) uvicorn --factory tearsheet.api.app:create_app --reload --reload-dir src

web: ## Run the frontend with reload on http://localhost:5173
	cd frontend && npm run dev

check: ## Run everything CI runs, except the Docker build
	cd backend && uv run ruff format --check && uv run ruff check && uv run mypy && uv run pytest
	cd frontend && npm run lint && npm test && npm run build

up: ## Build and run the whole app in Docker on http://localhost:8080
	docker compose up --build
