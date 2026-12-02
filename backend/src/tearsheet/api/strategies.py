"""Strategy files."""

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from tearsheet.api.deps import Files
from tearsheet.strategies import (
    StrategyConflictError,
    StrategyEntry,
    StrategyFile,
    StrategyFileError,
)

router = APIRouter(prefix="/strategies")

Source = Annotated[str, StringConstraints(max_length=200_000)]


class Save(BaseModel):
    """New contents for a file, and the version they replace. No version creates the file."""

    source: Source
    based_on: str | None = None


@router.get("")
def list_strategies(files: Files) -> list[StrategyEntry]:
    """List the strategies folder."""
    return files.list()


@router.get("/{name}")
def get_strategy(name: str, files: Files) -> StrategyFile:
    """Return one strategy's code."""
    try:
        found = files.read(name)
    except StrategyFileError:
        found = None
    if found is None:
        raise HTTPException(404, "There is no strategy with this name")
    return found


@router.put("/{name}")
def save_strategy(name: str, save: Save, files: Files) -> StrategyFile:
    """Create or update a strategy."""
    try:
        return files.save(name, save.source, save.based_on)
    except StrategyConflictError as error:
        raise HTTPException(409, str(error)) from error
    except StrategyFileError as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/{name}", status_code=204)
def delete_strategy(name: str, version: str, files: Files) -> None:
    """Delete a strategy file. Its saved reports keep their own copy of the code."""
    try:
        found = files.delete(name, version)
    except StrategyConflictError as error:
        raise HTTPException(409, str(error)) from error
    except StrategyFileError:
        found = False
    if not found:
        raise HTTPException(404, "There is no strategy with this name")
