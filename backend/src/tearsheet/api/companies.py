"""Company reports."""

import contextlib
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from tearsheet.api.deps import CurrentSettings, RunningJobs, Space
from tearsheet.api.runs import JobStatus, turn
from tearsheet.data.claude import Claude
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.listings import Listing, find_companies, resolve_ticker, update_listings
from tearsheet.data.street import YahooStreet
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.yahoo import YahooPrices
from tearsheet.desk import MOST_PEERS, ResearchDesk, Sources
from tearsheet.jobs import Job
from tearsheet.research.workbook import build_workbook, workbook_name

router = APIRouter(prefix="/companies")

_Text = Annotated[str, Field(max_length=20_000)]


class ReportRequest(BaseModel):
    """The report to build or refresh.

    `ticker` can also be a company's name. `peers` sets the comparable companies. An empty list
    chooses them automatically, and leaving it out keeps the current choice.
    """

    ticker: Annotated[str, Field(max_length=200)]
    peers: Annotated[list[str], Field(max_length=MOST_PEERS)] | None = None
    holdings: bool = False


class ModelAssumptions(BaseModel):
    """What the cash flow model depends on, as fractions except for the exit multiple."""

    first_growth: float
    second_growth: float
    growth: float
    terminal_growth: float
    margin: float
    tax_rate: float
    wacc: float
    capex: float
    depreciation: float
    working_capital: float
    exit_multiple: float


class NewNotes(BaseModel):
    """The user's thesis, and their version of the cash flow model if they have one."""

    thesis: _Text = ""
    catalysts: _Text = ""
    risks: _Text = ""
    assumptions: ModelAssumptions | None = None


@router.get("")
def list_companies(space: Space) -> list[dict[str, Any]]:
    """List company reports."""
    return ResearchDesk(space.storage).all()


@router.post("", status_code=202)
def build_report(
    request: ReportRequest, space: Space, settings: CurrentSettings, jobs: RunningJobs
) -> JobStatus:
    """Download what a report needs and build it in the background."""
    try:
        ticker = resolve_ticker(space.cache, request.ticker)
        peers = request.peers and [normalise_ticker(peer) for peer in request.peers]
        client = EdgarClient(settings.sec_user_agent)
    except DataError as error:
        raise HTTPException(400, str(error)) from error
    key = settings.anthropic_api_key

    def work(job: Job) -> dict[str, Any]:
        def progress(message: str) -> None:
            job.progress = message

        sources = Sources(
            prices=YahooPrices(),
            sec=client,
            street=YahooStreet(),
            claude=Claude(key.get_secret_value(), settings.ai_model) if key else None,
            progress=progress,
            cancel=job.cancel,
        )
        with turn(job):
            ResearchDesk(space.storage).refresh(ticker, sources, peers, request.holdings)
        return {"ticker": ticker}

    return JobStatus.of(jobs.start("company", work))


@router.get("/search")
def search_companies(
    q: Annotated[str, Query(max_length=200)], space: Space, settings: CurrentSettings
) -> list[Listing]:
    """Find listed companies by name or ticker, allowing for typing mistakes."""
    # An old list still works, and without one a ticker can be typed in full.
    with contextlib.suppress(DataError):
        update_listings(space.cache, EdgarClient(settings.sec_user_agent))
    return find_companies(space.cache, q)


@router.get("/{ticker}")
def get_company(ticker: str, space: Space) -> dict[str, Any]:
    """Return one report."""
    return _find(space, ticker).read(ticker)


@router.get("/{ticker}/workbook")
def export_company(ticker: str, space: Space) -> Response:
    """Return one report as an Excel workbook with working formulas."""
    report = _find(space, ticker).read(ticker)
    name = workbook_name(report)
    return Response(
        build_workbook(report),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.delete("/{ticker}", status_code=204)
def delete_company(ticker: str, space: Space) -> None:
    """Delete a report and the notes on it."""
    _find(space, ticker).delete(ticker)


@router.post("/{ticker}/valuation")
def value_company(ticker: str, assumptions: ModelAssumptions, space: Space) -> dict[str, Any]:
    """Run the cash flow model under other assumptions, without saving them."""
    desk = _find(space, ticker)
    try:
        return desk.value(ticker, assumptions.model_dump())
    except DataError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/{ticker}/notes")
def save_notes(ticker: str, notes: NewNotes, space: Space) -> dict[str, Any]:
    """Save the user's notes."""
    desk = _find(space, ticker)
    chosen = notes.assumptions.model_dump() if notes.assumptions else None
    try:
        saved = desk.annotate(ticker, notes.thesis, notes.catalysts, notes.risks, chosen)
    except DataError as error:
        raise HTTPException(400, str(error)) from error
    return asdict(saved)


def _find(space: Space, ticker: str) -> ResearchDesk:
    desk = ResearchDesk(space.storage)
    try:
        found = desk.exists(ticker)
    except DataError as error:
        raise HTTPException(404, str(error)) from error
    if not found:
        raise HTTPException(404, f"There is no report on {ticker}")
    return desk
