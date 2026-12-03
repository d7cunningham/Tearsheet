"""FastAPI application factory."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from tearsheet import __version__
from tearsheet.api import companies, live, reports, runs, strategies
from tearsheet.api.deps import CurrentSettings
from tearsheet.api.guard import guard
from tearsheet.backtests import Workspace
from tearsheet.config import get_settings
from tearsheet.daily import Scheduler, is_behind
from tearsheet.jobs import Jobs

router = APIRouter()


class Health(BaseModel):
    """Service status shown in the app shell."""

    status: Literal["ok", "degraded"]
    version: str
    storage_writable: bool


@router.get("/health")
def health(settings: CurrentSettings) -> Health:
    """Report whether the service is up and can write to its storage directory."""
    writable = settings.storage_dir.is_dir() and os.access(settings.storage_dir, os.W_OK)
    return Health(
        status="ok" if writable else "degraded",
        version=__version__,
        storage_writable=writable,
    )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    space = Workspace(settings.storage_dir, settings.holdout_start)
    jobs: Jobs = app.state.jobs
    scheduler = Scheduler(
        behind=lambda now: is_behind(space, now),
        start=lambda: runs.start_daily(space, settings, jobs),
    )
    if settings.scheduler:
        scheduler.begin()
    yield
    if settings.scheduler:
        scheduler.close()
    jobs.close()


def create_app() -> FastAPI:
    """Build the application."""
    logging.basicConfig(level=get_settings().log_level)
    app = FastAPI(
        title="Tearsheet",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    app.state.jobs = Jobs()
    app.middleware("http")(guard)
    for routes in (
        router,
        strategies.router,
        runs.router,
        reports.router,
        live.router,
        companies.router,
    ):
        app.include_router(routes, prefix="/api")
    return app
