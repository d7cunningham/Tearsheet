"""The list of saved backtests."""

from typing import Any

from tearsheet.analytics.report import summary
from tearsheet.backtests import Workspace
from tearsheet.research_log import result_version


def list_results(space: Workspace) -> list[dict[str, Any]]:
    """Return backtests, newest first.

    `version` is the same for results that came from the same logic and settings. A backtest from
    before the holdout existed may have used it, which `saw_holdout` points out. Out-of-sample tests
    used to be saved as separate reports, and those are left out.
    """
    lock = space.holdout_start.isoformat()
    rows = []
    for row in space.reports.list():
        if row["start"] >= lock:  # Only an out-of-sample test can start this late.
            continue
        if row.get("version") is None:
            report = space.reports.read(row["id"])
            if report is None:
                continue
            version = result_version(report["source"], report["settings"])
            row |= summary(report | {"version": version})
        rows.append(row | {"saw_holdout": row["end"] >= lock})
    return sorted(rows, key=lambda row: (row["created"], row["id"]), reverse=True)
