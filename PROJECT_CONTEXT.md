# Project Context: Personal Quant & Equity Research Platform

> This document describes what I want to build. Read it fully before writing code, and treat it as the source of truth for scope, priorities and design decisions. Ask me before deviating from it.

---

## 1. Background and purpose

- I am a **Computer Science major** applying for **finance internships** (quant and/or equity research).
- This is a **personal portfolio project** for my resume and GitHub. It must show **engineering quality** (CS) *and* **finance understanding** (quant + ER).
- I find QuantConnect **slow and janky** when backtesting. Speed and a clean UX are core goals.
- I have already built a long-only, monthly-rebalanced factor model with ML-weighted factors in QuantConnect. **This project must not just repeat that.** The research side should feel like real equity research, not another factor algorithm.

### Usage model
- **Private, single user (me)** for now. It runs locally or on a cheap server. However, I want to eventually host it as a website so recruiters and hirers can view it, i have experience with vercel and supabase.
- I might share it with a **trusted friend** later, so the design should allow that without a rewrite (see §9).
- The audience for the finished project is **recruiters and interviewers**. They will read the README, look at screenshots, and ask me about it, so clarity and defensibility matter more than feature count.
- I want it to look very good, very finance and quant esque, think robinhood desktop to an extent? 

---

## 2. The product: two connected sides

### Side A: Backtesting and forward-testing engine (quant side)
A fast, robust, bias-aware engine for writing short and medium-length trading strategies in Python. It must handle both:
- **Short-term / signal-based strategies** (daily, possibly intraday later)
- **Long-term periodic rebalancing strategies** (e.g. monthly portfolios)

It also includes **forward testing** (live paper trading on new data) and **paper portfolios** that I manage by hand.

### Side B: Stock research report generator (equity research side)
I input a **ticker** (later: a **sector**), and it produces a structured research report: valuation, business breakdown, filing analysis, sentiment, and a transparent **investibility score** with short rule-based reasons for and against.

### How they connect (important)
The investibility score is kinda a stock-selection rule, so **Side A must be able to backtest Side B's score**. For example: "Did stocks in the top score quintile outperform over the last 10 years?" This link is a key part of the project story. The score and each of its components must therefore be computable **point-in-time** (using only data available at each historical date).

---

## 3. Hard constraints

1. **Free data only.** No paid data subscriptions.
2. **No AI/LLMs in the core report or score.** Everything in the score and main report must be deterministic, reproducible code. Classic non-LLM text methods (dictionary word counts, VADER, text diffing) **are allowed**.
3. **An optional AI section** may be added **last**, clearly separated (see §6.7).
4. **US stocks first.** Free fundamentals outside the US are poor, so treat other markets as out of scope initially.
5. **Run in Docker from the start**, so it is portable and easy to share later.
6. **Cache all external data locally.** Free APIs have rate limits, and backtesting the score needs stored history.

---

## 4. Suggested tech stack (open to better suggestions, but justify changes)

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI |
| Numerical / data | NumPy, pandas and/or Polars; Numba for hot loops (Rust via PyO3 is an optional later step) |
| Local data store | Parquet files + DuckDB for price/fundamental history; Postgres or SQLite for app state (portfolios, logs, runs) |
| Scheduler | APScheduler or cron, for daily data updates and forward-test runs |
| Frontend | React + TypeScript, Monaco editor for writing strategies, a charting library (e.g. Lightweight Charts, Plotly or Recharts) |
| Infra | Docker + docker-compose, GitHub Actions CI |
| Testing | pytest |

Prefer existing well-tested libraries where they help, but the **core backtest engine should be my own code**. The speed and correctness claims are part of the project's value.

---

## 5. Side A: Backtester details

### 5.1 Strategy API
- Strategies are Python files/classes written in an in-browser editor (Monaco) and also loadable from disk.
- Provide a simple, clean API, e.g. `initialize()`, `on_bar(data, portfolio)` for event-driven strategies, and a vectorized mode (`signals = f(prices)`) for simple strategies.
- Support scheduled rebalancing (daily, weekly, monthly) and arbitrary universes of tickers.

### 5.2 Performance (headline feature)
- Two execution paths: a **vectorized engine** for simple signal strategies and an **event-driven engine** (Numba-accelerated) for complex logic.
- Data is loaded from the local cache. **No network calls during a backtest.**
- Include a **benchmark script** comparing runtime against at least one other open-source engine (e.g. backtrader) on identical strategies and data. Record the results in the README with exact numbers.

### 5.3 Bias prevention and realism (non-negotiable)
- **No look-ahead bias:** signals computed on bar *t* can only execute at bar *t+1* (or a configurable later fill). Enforce this structurally, not by convention.
- **Survivorship bias:** support delisted tickers where free data allows. Clearly document the limitation where it doesn't.
- **Point-in-time fundamentals:** use filing dates, not period-end dates, when fundamentals become "known".
- **Costs:** configurable commissions, bid-ask spread and slippage models.
- Handle **dividends and splits** correctly (adjusted vs unadjusted prices, used appropriately).

### 5.4 Validation tools
- **Walk-forward analysis** (rolling train/test windows)
- **Holdout period:** a locked final period that can only be evaluated deliberately, with a warning/log when it is used
- **Monte Carlo / bootstrap** of returns or trades, to show the range of outcomes
- **Deflated Sharpe ratio**, to correct for the number of strategy variants tried (track how many variants were run)

### 5.5 Results tearsheet (auto-generated per run)
- Equity curve, drawdown chart, monthly returns heatmap
- Metrics: CAGR, volatility, Sharpe, Sortino, max drawdown, Calmar, beta, turnover, win rate, exposure
- **Factor attribution:** regression on Fama-French factors (market, size, value, profitability, investment) + momentum, using the free Ken French data library. Show alpha and factor loadings.
- Comparison against a benchmark (e.g. SPY)

### 5.6 Forward testing (tamper-proof)
- "Deploy" a strategy to forward test: **freeze its code** (store a content hash and a copy) and start logging.
- A scheduled job runs it on each new bar and **logs signals/trades with timestamps before** the next prices are known.
- The log is **append-only** (hash-chained entries, so any edit is detectable).
- Show forward-test performance alongside the original backtest, to compare expected vs realised results.

### 5.7 Paper portfolios
- Manually create portfolios, add/remove positions, and track value over time, marked to market daily.
- The same metrics and tearsheet as for backtests.

---

## 6. Side B: Research report details

The report should read like an **equity research packet**, not a list of numbers. Its structure:

### 6.1 Snapshot
Price, market cap, sector/industry, 52-week range, key multiples, and the investibility score with its sub-scores.

### 6.2 Valuation
- **DCF model** pre-filled from EDGAR financials, with **user-adjustable assumptions** (revenue growth, margins, capex, WACC, terminal growth). Output a fair-value **range**.
- **Comparable companies table:** closest peers (same industry/SIC, similar size) on EV/EBITDA, P/E, P/S, growth and margins, with the implied price from peer multiples.
- **Bull / base / bear scenarios** with an implied price for each vs the current price.

### 6.3 Business breakdown
- Revenue by **segment** and **geography** over time (from XBRL where available)
- Margin trends, cash conversion, capital allocation (buybacks, dividends, capex, M&A)

### 6.4 Filing analysis (deterministic text work)
- **10-K / 10-Q text diffs:** compare Risk Factors and MD&A with the prior filing and highlight new, removed and changed passages. (Reference: Cohen, Malloy & Nguyen, "Lazy Prices".)
- **Insider transactions** from Form 4 filings (net buying/selling, notable trades)
- **Institutional ownership changes** from 13F filings
- **Recent material events** from 8-K filings
- **Earnings quality flags:** cash flow vs net income divergence, rising receivables/inventory vs sales, recurring "one-time" charges, accruals ratio

### 6.5 Sentiment (separate section, non-LLM)
**a) Filing tone (applies to all companies)**
- Use the **Loughran-McDonald** finance dictionary to measure the share of negative, positive, uncertain and litigious words in 10-K/10-Q filings.
- Track **changes over time**, e.g. "uncertainty language up 40% vs last year".

**b) Consumer sentiment (consumer-facing companies only, EXPERIMENTAL)**
- **Google Trends** (`pytrends`): search interest in the brand/products, measured as a year-over-year change
- **Wikipedia page views** (official free API): public attention
- **Reddit** product/brand subreddits scored with **VADER** (check current API terms and rate limits)
- **University of Michigan Consumer Sentiment** (via FRED): macro context for consumer sectors only
- Applies **only to consumer-facing sectors** (consumer discretionary/staples, some communication services). For other sectors this component is excluded from the score.
- Keep **investor sentiment** (e.g. r/wallstreetbets, StockTwits) **separate** from consumer sentiment if it is ever added.
- ⚠️ **This component may be noisy or uninformative.** Build it behind a toggle, and test its value with the backtester (score with vs without it) before giving it real weight.

### 6.6 Investibility score
- Built from transparent components: **valuation, quality, growth, momentum, financial health, sentiment** (filing tone + consumer sentiment where applicable).
- Each metric is scored as a **percentile within its sector/industry**, not against all stocks.
- **Show every sub-score and weight.** No black box.
- Generate **rule-based reasons** from templates filled with real numbers, e.g. "ROE in top 15% of sector", "Debt/equity rising 3 years in a row", "Uncertainty language in 10-K up 40% YoY".
- Wording: "ranks attractively/unattractively vs peers". **Never** "you should buy/sell".
- Must be computable **point-in-time** so Side A can backtest it (§2).

### 6.7 AI context (OPTIONAL, BUILD LAST)
- A clearly labelled section titled e.g. "AI context (unverified)", with a generation date
- Narrow tasks only: summarise recent news (last 90 days), main competitors and recent moves, management guidance commentary
- **Every claim must cite a source**; anything without a source is dropped
- **No score, no verdict, no influence on the investibility score**
- Cache each generated section so the report doesn't change on reload

### 6.8 My thesis
An editable section where **I write** the investment thesis, catalysts and what would prove me wrong. The tool gathers and structures; the conclusion is mine.

### 6.9 Sector reports (later)
Score distribution, top/bottom ranked names, sector medians for key metrics, and sector-level consumer sentiment where relevant.

### 6.10 Export
Export a report to PDF/HTML.

---

## 7. Free data sources

| Source | Use | Notes |
|---|---|---|
| **SEC EDGAR** (XBRL `companyfacts`, `submissions`, full-text filings) | Fundamentals, 10-K/10-Q text, Form 4, 13F, 8-K | Official and free. Requires a descriptive `User-Agent` header and respect for rate limits (~10 req/s). Primary fundamentals source. |
| **yfinance** | Daily prices, dividends, splits | Unofficial and can break. Wrap it behind an interface so the source can be swapped. |
| **FRED** | Risk-free rate, macro data, UMich consumer sentiment | Free API key |
| **Ken French Data Library** | Fama-French factors | For factor attribution |
| **Loughran-McDonald dictionary** | Filing tone | Free word lists |
| **Google Trends** (`pytrends`) | Consumer search interest | Unofficial; can rate-limit |
| **Wikimedia pageviews API** | Attention proxy | Official and free |
| **Reddit API** | Consumer posts | Check current terms |

All data access goes through a **data layer with a provider interface + local cache**, so any source can be replaced without touching strategy or report code.

---

## 8. Build order (phases)

Each phase should leave the project in a working, demo-able state.

1. **Project skeleton:** repo structure, Docker, CI, pytest, README stub
2. **Data layer:** price + EDGAR fundamentals ingestion, Parquet/DuckDB cache, point-in-time fundamentals
3. **Backtester core:** vectorized + event-driven engines, costs, look-ahead protection, correctness tests
4. **Tearsheet + benchmarks:** metrics, charts, factor attribution, speed benchmark vs backtrader
5. **Web UI for Side A:** strategy editor, run backtests, view results
6. **Validation tools:** walk-forward, holdout, Monte Carlo, deflated Sharpe
7. **Forward testing + paper portfolios:** frozen code, append-only hash-chained log, scheduler
8. **Report v1:** snapshot, valuation (DCF, comps, scenarios), business breakdown
9. **Filing analysis:** text diffs, Form 4, 13F, 8-K, earnings quality flags
10. **Sentiment:** Loughran-McDonald filing tone, then experimental consumer sentiment behind a toggle
11. **Investibility score** + rule-based reasons, **then backtest the score with Side A** (with/without consumer sentiment)
12. **Sector reports + export**
13. **(Optional) AI context section**
14. **Polish:** README with architecture diagram, benchmarks, screenshots; short write-ups of research findings

---

## 9. Sharing later (design for it now, don't build it yet)

- Keep secrets (API keys) in environment variables, **never** in the strategy execution directory.
- Execute user strategies in a **separate process** with a time limit and memory cap from the start.
- If shared with others later: run each strategy in a throwaway container with no network access and a read-only filesystem (e.g. gVisor/Firecracker for stronger isolation), and add basic auth.

---

## 10. Testing and quality expectations

- **Correctness tests for the engine:** buy-and-hold must match the benchmark's total return; known toy strategies must produce hand-computed results; tests that look-ahead is impossible; tests that costs are applied correctly.
- Tests for DCF maths, percentile scoring and point-in-time data lookups
- Type hints throughout, linting (ruff), formatting (black or ruff format)
- Clear module boundaries: `data/`, `engine/`, `analytics/`, `research/`, `api/`, `frontend/`
- Write short docstrings and keep a `docs/` folder with design decisions (why choices were made). These help in interviews.

---

## 11. Out of scope (for now)

- Real-money trading or broker integration
- Paid data feeds
- Non-US markets
- Multi-user accounts, billing, public deployment
- AI anywhere in the score or core report

---

## 12. Final deliverables (what "done" looks like)

- A working local web app (Docker) covering both sides
- A README with an architecture diagram, **speed benchmarks with numbers**, screenshots, and known limitations
- **2–3 short research write-ups that I write myself** using the platform (e.g. "Does the investibility score predict returns?", "Is consumer sentiment informative?", one single-stock pitch)
- A clean commit history and passing CI

**Start with Phase 1. Propose the repo structure and confirm it with me before writing large amounts of code.**
