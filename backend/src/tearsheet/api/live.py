"""Forward tests and paper portfolios."""

from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from tearsheet.api.deps import CurrentSettings, RunningJobs, Space
from tearsheet.api.runs import JobStatus, start_daily
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.forward import ForwardTests
from tearsheet.ledger import TamperedError
from tearsheet.portfolios import Portfolios

router = APIRouter()


class Deployment(BaseModel):
    """The saved report whose code and settings to freeze."""

    kind: Literal["backtest", "validation"]
    report_id: str


class NewPortfolio(BaseModel):
    """An empty portfolio."""

    name: str
    cash: Annotated[float, Field(gt=0, le=1e12)] = 100_000.0
    benchmark: str = "SPY"


class NewTrade(BaseModel):
    """Shares to buy, or to sell if negative. Without a day, the next market open."""

    ticker: str
    shares: float
    day: date | None = None


# Forward tests


@router.get("/forward")
def list_forward(space: Space) -> dict[str, Any]:
    """List forward tests, newest first, and those that were deleted."""
    tests = ForwardTests(space)
    ids = tests.ids()
    started = space.log.forward_tests()
    return {
        "tests": [tests.summary(test_id) for test_id in ids],
        "deleted": [row for row in reversed(started) if row["id"] not in ids],
    }


@router.post("/forward", status_code=202)
def start_forward(
    deployment: Deployment, space: Space, settings: CurrentSettings, jobs: RunningJobs
) -> JobStatus:
    """Freeze a strategy and log its first decision, after refreshing its data."""
    reports = space.reports if deployment.kind == "backtest" else space.validations
    path = reports.path(deployment.report_id, "report.json")
    if path is None:
        raise HTTPException(404, "There is no report with this ID")
    return start_daily(space, settings, jobs, deploy=(reports, deployment.report_id))


@router.post("/forward/update", status_code=202)
def update_forward(space: Space, settings: CurrentSettings, jobs: RunningJobs) -> JobStatus:
    """Run the daily routine now."""
    return start_daily(space, settings, jobs)


@router.get("/forward/{test_id}")
def get_forward(test_id: str, space: Space) -> dict[str, Any]:
    """Return one forward test."""
    return _find(space, test_id).view(test_id)


@router.post("/forward/{test_id}/stop")
def stop_forward(test_id: str, space: Space) -> dict[str, Any]:
    """End a test. It can't be started again."""
    tests = _find(space, test_id)
    try:
        tests.stop(test_id, datetime.now(UTC))
    except TamperedError as error:
        raise HTTPException(409, str(error)) from error
    return tests.summary(test_id)


@router.delete("/forward/{test_id}", status_code=204)
def delete_forward(test_id: str, space: Space) -> None:
    """Delete a test. The list keeps showing that it existed."""
    _find(space, test_id).delete(test_id)


def _find(space: Space, test_id: str) -> ForwardTests:
    tests = ForwardTests(space)
    if not tests.exists(test_id):
        raise HTTPException(404, "There is no forward test with this ID")
    return tests


# Paper portfolios


@router.get("/portfolios")
def list_portfolios(space: Space) -> list[dict[str, Any]]:
    """List portfolios, newest first."""
    portfolios = Portfolios(space.storage)
    return [portfolios.summary(portfolio) for portfolio in portfolios.all()]


@router.post("/portfolios", status_code=201)
def create_portfolio(new: NewPortfolio, space: Space) -> dict[str, Any]:
    """Open an empty portfolio."""
    try:
        portfolio = Portfolios(space.storage).create(
            new.name, new.cash, new.benchmark, datetime.now(UTC)
        )
    except (DataError, ValueError) as error:
        raise _refused(error) from error
    return {"id": portfolio.id}


@router.get("/portfolios/{portfolio_id}")
def get_portfolio(portfolio_id: str, space: Space) -> dict[str, Any]:
    """Return one portfolio with its history."""
    portfolios = Portfolios(space.storage)
    try:
        portfolio = portfolios.read(portfolio_id)
    except DataError as error:
        raise HTTPException(404, str(error)) from error
    return portfolios.view(portfolio)


@router.post("/portfolios/{portfolio_id}/trades", status_code=201)
def add_trade(portfolio_id: str, trade: NewTrade, space: Space) -> dict[str, Any]:
    """Enter a trade."""
    portfolios = Portfolios(space.storage)
    try:
        changed = portfolios.trade(
            portfolio_id, trade.ticker, trade.shares, trade.day, datetime.now(UTC)
        )
    except DataError as error:
        raise _refused(error) from error
    return portfolios.view(changed)


@router.delete("/portfolios/{portfolio_id}/trades/{trade_id}")
def remove_trade(portfolio_id: str, trade_id: str, space: Space) -> dict[str, Any]:
    """Take a trade back, as if it had never been entered."""
    portfolios = Portfolios(space.storage)
    try:
        changed = portfolios.remove_trade(portfolio_id, trade_id)
    except DataError as error:
        raise _refused(error) from error
    return portfolios.view(changed)


@router.delete("/portfolios/{portfolio_id}", status_code=204)
def delete_portfolio(portfolio_id: str, space: Space) -> None:
    """Delete a portfolio for good."""
    try:
        Portfolios(space.storage).delete(portfolio_id)
    except DataError as error:
        raise HTTPException(404, str(error)) from error


def _refused(error: Exception) -> HTTPException:
    """Use a separate status for missing prices, which the page can offer to download."""
    return HTTPException(424 if isinstance(error, NotCachedError) else 400, str(error))
