"""Saved backtest and validation reports."""

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from tearsheet.api.deps import Space
from tearsheet.reports import ReportStore
from tearsheet.results import list_results

router = APIRouter()


@router.get("/results")
def get_results(space: Space) -> list[dict[str, Any]]:
    """List every backtest, validation and holdout test, newest first."""
    return list_results(space)


@router.get("/reports/{report_id}")
def get_report(report_id: str, space: Space) -> FileResponse:
    """Return one full report."""
    return _file(space.reports, report_id, "report.json")


@router.get("/reports/{report_id}/trades.csv")
def get_trades(report_id: str, space: Space) -> FileResponse:
    """Download every trade in a report."""
    return _file(space.reports, report_id, "trades.csv")


@router.delete("/reports/{report_id}", status_code=204)
def delete_report(report_id: str, space: Space) -> None:
    """Delete a report. What was tried stays in the research log."""
    _delete(space.reports, report_id)


@router.get("/validations/{report_id}")
def get_validation(report_id: str, space: Space) -> FileResponse:
    """Return one full validation report."""
    return _file(space.validations, report_id, "report.json")


@router.delete("/validations/{report_id}", status_code=204)
def delete_validation(report_id: str, space: Space) -> None:
    """Delete a validation report. What was tried stays in the research log."""
    _delete(space.validations, report_id)


@router.get("/holdout")
def get_holdout(space: Space) -> dict[str, Any]:
    """Return when the holdout starts and every time it has been used, newest first."""
    return {"start": space.holdout_start, "uses": space.log.holdout_uses()[::-1]}


def _delete(reports: ReportStore, report_id: str) -> None:
    if not reports.delete(report_id):
        raise HTTPException(404, "There is no report with this ID")


def _file(reports: ReportStore, report_id: str, name: str) -> FileResponse:
    path = reports.path(report_id, name)
    if path is None:
        raise HTTPException(404, "There is no report with this ID")
    return FileResponse(path)
