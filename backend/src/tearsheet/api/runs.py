"""Start, follow and cancel work: backtests, out-of-sample tests and downloads."""

import contextlib
import threading
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from tearsheet.analytics.report import summary
from tearsheet.api.deps import CurrentSettings, RunningJobs, Space
from tearsheet.api.strategies import Source
from tearsheet.backtests import Request, Workspace, read_request, run_backtest
from tearsheet.config import Settings
from tearsheet.daily import run_daily
from tearsheet.data.cache import Cache
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.update import Update, update_factors, update_fundamentals, update_prices
from tearsheet.data.yahoo import YahooPrices
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import CancelledError
from tearsheet.engine.runner import Limits
from tearsheet.forward import ForwardTests
from tearsheet.jobs import Job, Jobs, State
from tearsheet.validate import WalkForward, add_checks, add_out_of_sample

router = APIRouter()

_downloading = threading.Lock()  # One at a time, to stay within the SEC's rate limit.


class JobStatus(BaseModel):
    """A job as the browser sees it."""

    id: str
    kind: str
    state: State
    progress: str
    result: dict[str, Any]
    error: str | None
    error_line: int | None
    missing_tickers: tuple[str, ...]

    @classmethod
    def of(cls, job: Job) -> "JobStatus":
        """Copy a job's public fields. The state is read first, as it is written last."""
        state = job.state
        return cls(
            id=job.id,
            kind=job.kind,
            state=state,
            progress=job.progress,
            result=job.result,
            error=job.error,
            error_line=job.error_line,
            missing_tickers=job.missing_tickers,
        )


class CostSettings(BaseModel):
    """Trading costs. The defaults match the engine's."""

    spread_bps: float = Costs.spread_bps
    slippage_bps: float = Costs.slippage_bps
    impact: float = Costs.impact
    commission_per_share: float = Costs.commission_per_share
    commission_min: float = Costs.commission_min
    commission_rate: float = Costs.commission_rate
    borrow_rate: float = Costs.borrow_rate


class RunSettings(BaseModel):
    """Engine settings, in the same shape as reports store them."""

    initial_cash: float = BacktestConfig.initial_cash
    fill_at: Literal["open", "close"] = "open"
    delay: int = BacktestConfig.delay
    max_leverage: float = BacktestConfig.max_leverage
    whole_shares: bool = BacktestConfig.whole_shares
    delisting_recovery: float = BacktestConfig.delisting_recovery
    cash_interest: bool = BacktestConfig.cash_interest
    costs: CostSettings = CostSettings()

    def to_config(self) -> BacktestConfig:
        """Convert to the engine's settings, which also checks the values."""
        values = self.model_dump(exclude={"costs"})
        return BacktestConfig(**values, costs=Costs(**self.costs.model_dump()))


class Run(BaseModel):
    """A strategy to backtest and check."""

    source: Source
    settings: RunSettings = RunSettings()
    start: date | None = None
    end: date | None = None
    benchmark: str = "SPY"
    train_months: Annotated[int, Field(ge=1, le=240)] = WalkForward.train_months
    test_months: Annotated[int, Field(ge=1, le=120)] = WalkForward.test_months


class Download(BaseModel):
    """Tickers to download."""

    tickers: Annotated[list[str], Field(min_length=1, max_length=1000)]


@router.post("/runs", status_code=202)
def start_run(run: Run, space: Space, jobs: RunningJobs) -> JobStatus:
    """Run a strategy in the background."""
    try:
        request = Request(
            source=run.source,
            config=run.settings.to_config(),
            start=run.start,
            end=run.end,
            benchmark=normalise_ticker(run.benchmark),
        )
    except (ValueError, DataError) as error:
        raise HTTPException(400, str(error)) from error
    walk = WalkForward(run.train_months, run.test_months)

    return JobStatus.of(jobs.start("backtest", lambda job: _backtest(space, request, walk, job)))


def _backtest(space: Workspace, request: Request, walk: WalkForward, job: Job) -> dict[str, Any]:
    began = time.perf_counter()
    job.progress = "Running the backtest"
    report, result = run_backtest(space, request, Limits(cancel=job.cancel))
    job.progress = "Checking how robust it is"
    add_checks(space, request, report, walk, Limits(seconds=900, cancel=job.cancel))
    brief = summary(report)
    return {
        "report_id": space.reports.save(report, brief, result.trades),
        "summary": brief,
        "benchmark": report["benchmark"],
        "warnings": report["warnings"],
        "logs": result.logs,
        "seconds": time.perf_counter() - began,
    }


@router.post("/reports/{report_id}/out-of-sample", status_code=202)
def start_out_of_sample(report_id: str, space: Space, jobs: RunningJobs) -> JobStatus:
    """Run a saved backtest on the locked final period and add the result to its report."""
    report = space.reports.read(report_id)
    if report is None:
        raise HTTPException(404, "There is no report with this ID")

    def work(job: Job) -> dict[str, Any]:
        request = read_request(report, holdout=True)
        found, _ = run_backtest(space, request, Limits(cancel=job.cancel))
        # Read again, because another test may have been saved in the meantime.
        latest = space.reports.read(report_id) or report
        add_out_of_sample(space, latest, found)
        space.reports.update(report_id, latest, summary(latest))
        return {"report_id": report_id}

    return JobStatus.of(jobs.start("out-of-sample", work))


@router.get("/runs/{job_id}")
def get_run(job_id: str, jobs: RunningJobs) -> JobStatus:
    """Return how a job is going."""
    return JobStatus.of(_find(jobs, job_id))


@router.delete("/runs/{job_id}")
def cancel_run(job_id: str, jobs: RunningJobs) -> JobStatus:
    """Ask a job to stop."""
    job = _find(jobs, job_id)
    job.cancel.set()
    return JobStatus.of(job)


def _find(jobs: RunningJobs, job_id: str) -> Job:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "This run is unknown. The server may have restarted")
    return job


@router.get("/data")
def list_data(space: Space, settings: CurrentSettings) -> dict[str, Any]:
    """List downloaded tickers."""
    cache = space.cache
    companies = cache.read_companies()
    rows: list[dict[str, Any]] = cache.price_summary().to_dict("records")  # type: ignore[assignment]
    return {
        "sec_contact_set": bool(settings.sec_user_agent),
        "tickers": [
            {
                "ticker": row["ticker"],
                "first": row["first"].date(),
                "last": row["last"].date(),
                "days": row["bars"],
                "financials": row["ticker"] in companies
                and cache.has_facts(companies[row["ticker"]]),
            }
            for row in rows
        ],
    }


@router.post("/data", status_code=202)
def start_download(
    download: Download, space: Space, settings: CurrentSettings, jobs: RunningJobs
) -> JobStatus:
    """Download or refresh prices, SEC financials and factors in the background."""
    try:
        tickers = list(dict.fromkeys(normalise_ticker(name) for name in download.tickers))
    except DataError as error:
        raise HTTPException(400, str(error)) from error
    agent = settings.sec_user_agent

    def work(job: Job) -> dict[str, Any]:
        with turn(job):
            return {"updates": _download(space.cache, tickers, agent, job)}

    return JobStatus.of(jobs.start("download", work))


def start_daily(
    space: Workspace,
    settings: Settings,
    jobs: Jobs,
    deploy: str | None = None,
) -> JobStatus:
    """Run the daily routine in the background, or start a forward test of a saved backtest."""

    def refresh(job: Job) -> list[Update]:
        def progress(message: str) -> None:
            job.progress = message

        agent = settings.sec_user_agent
        return run_daily(space, YahooPrices(), agent, progress=progress, cancel=job.cancel)

    def work(job: Job) -> dict[str, Any]:
        with turn(job):
            if deploy is None:
                return {"updates": refresh(job)}
            tests = ForwardTests(space)
            tickers = tests.tickers_for(space.reports, deploy)
            for update in _download(space.cache, tickers, settings.sec_user_agent, job):
                if update.kind == "prices" and not update.ok:
                    raise DataError(update.message)
            job.progress = "First decision"
            test_id = tests.deploy(space.reports, deploy, datetime.now(UTC))
            tests.update(test_id, datetime.now(UTC), Limits(cancel=job.cancel))
            return {"forward_id": test_id}

    return JobStatus.of(jobs.start("daily", work))


@contextlib.contextmanager
def turn(job: Job) -> Iterator[None]:
    """Wait for other downloads to finish, then keep others waiting."""
    while not _downloading.acquire(timeout=0.5):
        job.progress = "Waiting for another download to finish"
        if job.cancel.is_set():
            raise CancelledError("Cancelled")
    try:
        yield
    finally:
        _downloading.release()


def _download(cache: Cache, tickers: list[str], agent: str | None, job: Job) -> list[Update]:
    prices = YahooPrices()
    updates: list[Update] = []
    for number, ticker in enumerate(tickers, 1):
        if job.cancel.is_set():
            raise CancelledError("Cancelled")
        job.progress = f"Prices for {ticker} ({number} of {len(tickers)})"
        updates += update_prices(cache, prices, [ticker])
    job.progress = "Factor returns"
    updates.append(update_factors(cache))
    if agent:
        job.progress = "Financials from the SEC"
        try:
            updates += update_fundamentals(cache, EdgarClient(agent), tickers)
        except DataError as error:
            updates.append(Update("-", "financials", False, str(error)))
    return updates
