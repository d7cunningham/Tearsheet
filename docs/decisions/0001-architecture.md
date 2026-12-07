# 1. Architecture and stack

Status: accepted, 2026-12-02

## Decisions

**One Python package with strict module boundaries.** `data`, `engine`, `analytics`, `research` and `api` are subpackages of `tearsheet`. Separate services would add deployment work without helping a single-user app.

**The engine cannot reach external data.** It receives data already loaded from the local cache. This keeps backtests fast and reproducible. `backend/tests/test_architecture.py` parses the engine's imports and fails the build if it depends on the data layer or a networking library. The check covers direct imports only, so it guards against mistakes, not hostile code. Isolating strategy code is a separate concern, handled by running it in its own process.

**Parquet and DuckDB for market data, SQLite for app state.** Price and fundamental history is append-heavy and read by column, which suits Parquet. Portfolios, runs and logs are small and relational. SQLite will be accessed through SQLAlchemy to keep a later move to Postgres manageable. Each dependency is added in the phase that first needs it.

**Python 3.13, not the newest release.** Numerical libraries, Numba in particular, tend to support new Python versions late.

**Settings come from environment variables only.** A strategy process can then be started with a clean environment and see no secrets.

**Saved results must be viewable without the backend.** A public, read-only demo is planned. Backtest results and reports will therefore be stored as self-contained files that the frontend can render directly.
