"""FastAPI application factory."""

import logging
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI
from pydantic import BaseModel

from tearsheet import __version__
from tearsheet.config import Settings, get_settings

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
