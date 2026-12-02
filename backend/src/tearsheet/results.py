"""Every saved result in one list, so that related ones can be shown together."""

import json
from typing import Any

from tearsheet.analytics.report import summary as backtest_summary
from tearsheet.backtests import Workspace
from tearsheet.reports import ReportStore
from tearsheet.research_log import result_version
from tearsheet.validate import summary as validation_summary


def list_results(space: Workspace) -> list[dict[str, Any]]:
    """Return backtests, validations and holdout tests, newest first.

    `version` is the same for results that came from the same logic and settings. A backtest from
    before the holdout existed may have used it, which `saw_holdout` points out.
    """
    lock = space.holdout_start.isoformat()
    rows = []
    for row in space.reports.list():
        if row.get("version") is None:
            report = _read(space.reports, row["id"])
            row |= backtest_summary(report | {"version": _version(report)})
        # Only a holdout run can start this late.
        kind = "holdout" if row["start"] >= lock else "backtest"
        rows.append(row | {"kind": kind, "saw_holdout": kind == "backtest" and row["end"] >= lock})
    for row in space.validations.list():
        if row.get("version") is None:
            report = _read(space.validations, row["id"])
            row |= validation_summary(report | {"version": _version(report)})
        rows.append(row | {"kind": "validation", "saw_holdout": False})
    return sorted(rows, key=lambda row: (row["created"], row["id"]), reverse=True)


def _read(reports: ReportStore, report_id: str) -> dict[str, Any]:
    """Load a full report. Only needed for those saved before versions were recorded."""
    path = reports.path(report_id, "report.json")
    if path is None:
        raise FileNotFoundError(f"{report_id} has no report.json")
    report: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return report


def _version(report: dict[str, Any]) -> str:
    return result_version(report["source"], report["settings"])
