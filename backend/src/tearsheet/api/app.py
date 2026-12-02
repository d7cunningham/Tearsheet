"""FastAPI application factory."""

import logging
import os
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from tearsheet import __version__
from tearsheet.config import Settings, get_settings
from tearsheet.reports import ReportStore

router = APIRouter(prefix="/api")


class Health(BaseModel):
    """Service status shown in the app shell."""

    status: Literal["ok", "degraded"]
    version: str
    storage_writable: bool


@router.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> Health:
    """Report whether the service is up and can write to its storage directory."""
    writable = settings.storage_dir.is_dir() and os.access(settings.storage_dir, os.W_OK)
    return Health(
        status="ok" if writable else "degraded",
        version=__version__,
        storage_writable=writable,
    )


def _reports(settings: Annotated[Settings, Depends(get_settings)]) -> ReportStore:
    return ReportStore(settings.storage_dir)


Reports = Annotated[ReportStore, Depends(_reports)]


@router.get("/reports")
def list_reports(reports: Reports) -> list[dict[str, Any]]:
    """List saved strategy reports, newest first."""
    return reports.list()


@router.get("/reports/{report_id}")
def get_report(report_id: str, reports: Reports) -> FileResponse:
    """Return one full report."""
    return _file(reports, report_id, "report.json")


@router.get("/reports/{report_id}/trades.csv")
def get_trades(report_id: str, reports: Reports) -> FileResponse:
    """Download every trade in a report."""
    return _file(reports, report_id, "trades.csv")


def _file(reports: ReportStore, report_id: str, name: str) -> FileResponse:
    path = reports.path(report_id, name)
    if path is None:
        raise HTTPException(404, "There is no report with this ID")
    return FileResponse(path)


def create_app() -> FastAPI:
    """Build the application."""
    logging.basicConfig(level=get_settings().log_level)
    app = FastAPI(
        title="Tearsheet",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.include_router(router)
    return app
