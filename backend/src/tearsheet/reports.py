"""Saved strategy reports.

Each report is a folder holding `report.json`, a small `summary.json` for lists, and every
trade in `trades.csv`.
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

from tearsheet.analytics.report import summary

_ID = re.compile(r"\d{8}-\d{6}-[a-z0-9-]{1,48}-[0-9a-f]{4}")


class ReportStore:
    """Reads and writes reports under the storage directory."""

    def __init__(self, storage: Path) -> None:
        self._root = storage / "reports"

    def save(self, report: dict[str, Any], trades: pd.DataFrame) -> str:
        """Save a report and return its ID."""
        words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", report["name"]).lower()
        slug = re.sub(r"[^a-z0-9]+", "-", words).strip("-")[:48] or "strategy"
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        report_id = f"{stamp}-{slug}-{secrets.token_hex(2)}"

        # Written under a name that isn't a valid ID, so a half-written report is never listed.
        partial = self._root / f".{report_id}"
        partial.mkdir(parents=True)
        try:
            for name, content in (("report", report), ("summary", summary(report))):
                text = json.dumps(content, allow_nan=False, separators=(",", ":"))
                (partial / f"{name}.json").write_text(text, encoding="utf-8")
            trades.to_csv(partial / "trades.csv", index=False)
            os.replace(partial, self._root / report_id)
        finally:
            shutil.rmtree(partial, ignore_errors=True)
        return report_id

    def list(self) -> list[dict[str, Any]]:
        """Return the summary of every report, newest first."""
        if not self._root.exists():
            return []
        folders = sorted((f for f in self._root.iterdir() if _ID.fullmatch(f.name)), reverse=True)
        return [
            {"id": folder.name} | json.loads((folder / "summary.json").read_text(encoding="utf-8"))
            for folder in folders
        ]

    def path(self, report_id: str, name: str) -> Path | None:
        """Return the path of one file in a report, or None if there is no such report."""
        if not _ID.fullmatch(report_id):
            return None
        path = self._root / report_id / name
        return path if path.is_file() else None
