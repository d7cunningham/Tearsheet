"""What the routes depend on."""

from typing import Annotated

from fastapi import Depends, Request

from tearsheet.backtests import Workspace
from tearsheet.config import Settings, get_settings
from tearsheet.jobs import Jobs
from tearsheet.strategies import StrategyFiles

CurrentSettings = Annotated[Settings, Depends(get_settings)]


def _space(settings: CurrentSettings) -> Workspace:
    return Workspace(settings.storage_dir, settings.holdout_start)


def _files(settings: CurrentSettings) -> StrategyFiles:
    return StrategyFiles(settings.strategies_dir)


def _jobs(request: Request) -> Jobs:
    jobs: Jobs = request.app.state.jobs
    return jobs


Space = Annotated[Workspace, Depends(_space)]
Files = Annotated[StrategyFiles, Depends(_files)]
RunningJobs = Annotated[Jobs, Depends(_jobs)]
