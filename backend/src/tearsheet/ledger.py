"""An append-only log in which any later edit shows.

Each entry holds a hash of its own contents and of the entry before it. Changing, removing or
reordering anything breaks every hash from there on. Someone could still rewrite the whole file,
so the latest hash only proves something once it is known elsewhere, for example in a git commit.
"""

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

_START = "0" * 64


class TamperedError(Exception):
    """The log isn't as it was written."""


class Ledger:
    """One log file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> list[dict[str, Any]]:
        """Return every entry, oldest first, after checking that none has changed."""
        if not self._path.exists():
            return []
        entries: list[dict[str, Any]] = []
        previous = _START
        for number, line in enumerate(self._path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                entry = json.loads(line)
                intact = entry["previous"] == previous and entry["hash"] == _hash(entry)
            except (ValueError, KeyError, TypeError):
                intact = False
            if not intact:
                raise TamperedError(f"Entry {number} of the log was changed after it was written")
            previous = entry["hash"]
            entries.append(entry)
        return entries

    def append(self, kind: str, now: datetime, **details: object) -> dict[str, Any]:
        """Add an entry. It is on disk when this returns."""
        entries = self.read()
        entry: dict[str, Any] = {
            "kind": kind,
            "time": now.isoformat(timespec="seconds"),
            **details,
            "previous": entries[-1]["hash"] if entries else _START,
        }
        entry["hash"] = _hash(entry)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, allow_nan=False, separators=(",", ":")) + "\n")
            file.flush()
            os.fsync(file.fileno())
        return entry


def _hash(entry: dict[str, Any]) -> str:
    contents = {key: value for key, value in entry.items() if key != "hash"}
    text = json.dumps(contents, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()
