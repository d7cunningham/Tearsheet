"""Forward tests."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tearsheet.api.deps import CurrentSettings, RunningJobs, Space
from tearsheet.api.runs import JobStatus, start_daily
from tearsheet.forward import ForwardTests
from tearsheet.ledger import TamperedError

router = APIRouter()


class Deployment(BaseModel):
    """The saved backtest whose code and settings to freeze."""

    report_id: str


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
    if space.reports.path(deployment.report_id, "report.json") is None:
        raise HTTPException(404, "There is no report with this ID")
    return start_daily(space, settings, jobs, deploy=deployment.report_id)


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
