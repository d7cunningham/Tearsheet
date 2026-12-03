"""Saved reports.

Each report is a folder holding `report.json`, a small `summary.json` for lists, and every trade in
`trades.csv`.
"""

import json
import os
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from tearsheet.data.cache import write_bytes

_ID = re.compile(r"\d{8}-\d{6}-[a-z0-9-]{1,48}-[0-9a-f]{4}")


def new_id(name: str) -> str:
    """Make an ID that sorts by time and is safe as a file name."""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", name).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", words).strip("-")[:48].strip("-") or "untitled"
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{slug}-{secrets.token_hex(2)}"


def is_id(text: str) -> bool:
    """Whether this could have come from `new_id`."""
    return _ID.fullmatch(text) is not None


class ReportStore:
    """Reads and writes reports under the storage directory."""

    def __init__(self, storage: Path) -> None:
        self._root = storage / "reports"

    def save(
        self, report: dict[str, Any], summary: dict[str, Any], trades: pd.DataFrame | None = None
    ) -> str:
        """Save a report and return its ID."""
        report_id = new_id(report["name"])

        # Written under a name that isn't a valid ID, so a half-written report is never listed.
        partial = self._root / f".{report_id}"
        partial.mkdir(parents=True)
        try:
            _write(partial, report, summary)
            if trades is not None:
                trades.to_csv(partial / "trades.csv", index=False)
            os.replace(partial, self._root / report_id)
        finally:
            shutil.rmtree(partial, ignore_errors=True)
        return report_id

    def read(self, report_id: str) -> dict[str, Any] | None:
        """Return a report, or None if there is none with this ID."""
        path = self.path(report_id, "report.json")
        if path is None:
            return None
        report: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return report

    def update(self, report_id: str, report: dict[str, Any], summary: dict[str, Any]) -> None:
        """Replace a saved report, unless it was deleted in the meantime."""
        if self.path(report_id, "report.json") is not None:
            _write(self._root / report_id, report, summary)

    def list(self) -> list[dict[str, Any]]:
        """Return the summary of every report, newest first."""
        if not self._root.exists():
            return []
        folders = sorted((f for f in self._root.iterdir() if is_id(f.name)), reverse=True)
        return [
            {"id": folder.name} | json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            for folder in folders
        ]

    def delete(self, report_id: str) -> bool:
        """Delete a report for good. Returns whether there was one."""
        if not is_id(report_id) or not (self._root / report_id).is_dir():
            return False
        # Renamed first, so a half-deleted report is never listed.
        doomed = self._root / f".deleted-{report_id}"
        os.replace(self._root / report_id, doomed)
        shutil.rmtree(doomed)
        return True

    def path(self, report_id: str, name: str) -> Path | None:
        """Return the path of one file in a report, or None if there is no such report."""
        if not is_id(report_id):
            return None
        path = self._root / report_id / name
        return path if path.is_file() else None


def _write(folder: Path, report: dict[str, Any], summary: dict[str, Any]) -> None:
    for name, content in (("report", report), ("summary", summary)):
        text = json.dumps(content, allow_nan=False, separators=(",", ":"))
        write_bytes(folder / f"{name}.json", text.encode())
