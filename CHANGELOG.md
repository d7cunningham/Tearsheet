# Changelog

What was added in each phase, newest first. The reasons behind major choices are in
[docs/decisions](docs/decisions).

## Progress

| Phase | Scope | Status |
|---|---|---|
| 1 | Project skeleton | Done, 2026-12-02 |
| 2 | Data layer: prices, SEC fundamentals, local cache | Not started |
| 3 | Backtester core | Not started |
| 4 | Strategy report and speed benchmarks | Not started |
| 5 | Web UI for backtesting | Not started |
| 6 | Validation tools | Not started |
| 7 | Forward testing and paper portfolios | Not started |
| 8 | Company report v1: valuation and business breakdown | Not started |
| 9 | Filing analysis | Not started |
| 10 | Sentiment | Not started |
| 11 | Investibility score, and a backtest of it | Not started |
| 12 | Sector reports and export | Not started |
| 13 | AI context section (optional) | Not started |
| 14 | Polish and research write-ups | Not started |

## Phase 1: Project skeleton (2026-12-02)

The app starts, the frontend talks to the backend, and automated checks are in place.
There are no finance features yet.

### Added

**Backend** (`backend/`)
- A FastAPI app with one endpoint, `/api/health`. It reports the version and whether the
  storage folder is writable. Interactive API docs are at `/api/docs`.
- Settings read from `TEARSHEET_*` environment variables (`config.py`).
- Empty `data`, `engine`, `analytics` and `research` modules, ready for later phases.

**Frontend** (`frontend/`)
- A dark home page in React and TypeScript, with a sidebar and a list of planned features.
  Links to unbuilt features are greyed out.
- A connection status that checks the backend every 15 seconds.

**Tests and checks**
- 12 backend tests. Two cover the health check. Ten cover the rule that the engine cannot
  directly import the data layer or common networking libraries, including tests of the
  checker itself.
- 3 frontend tests covering the connected, storage problem and offline states.
- Linting for both sides, plus formatting and strict type checks for Python and type checks
  for TypeScript.
- A GitHub Actions workflow that runs all of these and starts the Docker app.

**Running it**
- Docker setup: `docker compose up --build` serves the app at `http://localhost:8080`,
  reachable only from the same computer.
- `Makefile` shortcuts: `make setup`, `make api`, `make web`, `make check` and `make up`.
- `.env.example`, a template for private settings. The real `.env` is ignored by git.

**Docs and folders**
- `README.md`, this changelog and the first decision record,
  `docs/decisions/0001-architecture.md`.
- Placeholder folders: `strategies/`, `benchmarks/` and `storage/` (local data, ignored by
  git).

### Not yet verified
- The GitHub Actions workflow has not run, because the repository is not on GitHub yet.
