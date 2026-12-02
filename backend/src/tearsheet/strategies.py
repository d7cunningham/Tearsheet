"""Strategy files on disk, as edited in the browser.

The folder is an ordinary directory of Python files, so they can also be edited elsewhere. A
save names the version it was based on and is refused if the file has changed since.
"""

import ast
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_NAME = re.compile(r"[a-z][a-z0-9_]{0,47}")


class StrategyFileError(Exception):
    """A strategy file can't be read or saved."""


class StrategyConflictError(StrategyFileError):
    """The file isn't in the state the save expected."""


@dataclass(frozen=True)
class StrategyFile:
    """One file. `version` identifies its exact contents."""

    name: str
    source: str
    version: str


@dataclass(frozen=True)
class StrategyEntry:
    """A line in the list of strategies."""

    name: str
    summary: str
    modified: str
    version: str


class StrategyFiles:
    """Reads and writes the strategies folder."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def list(self) -> list[StrategyEntry]:
        """List the strategies by name."""
        paths = [p for p in self._folder.glob("*.py") if _NAME.fullmatch(p.stem) and p.is_file()]
        return [
            StrategyEntry(
                name=path.stem,
                summary=_summary(path.read_text(encoding="utf-8", errors="replace")),
                modified=datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                version=_version(path.read_bytes()),
            )
            for path in sorted(paths)
        ]

    def read(self, name: str) -> StrategyFile | None:
        """Return a strategy, or None if there is none with this name."""
        path = self._path(name)
        if not path.is_file():
            return None
        content = path.read_bytes()
        return StrategyFile(name, content.decode("utf-8", errors="replace"), _version(content))

    def save(self, name: str, source: str, based_on: str | None) -> StrategyFile:
        """Write a strategy. `based_on` is the version being replaced, or None to create one."""
        path = self._path(name)
        existing = self.read(name)
        if (existing.version if existing else None) != based_on:
            raise StrategyConflictError(
                f"A strategy called {name} already exists"
                if based_on is None
                else f"{name}.py has been changed or deleted outside this page"
            )
        content = source.encode("utf-8")
        self._folder.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self._folder, suffix=".tmp")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(content)
            # Temporary files are private, which would hide the strategy from other users.
            Path(temporary).chmod(path.stat().st_mode if existing else 0o644)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return StrategyFile(name, source, _version(content))

    def delete(self, name: str, version: str) -> bool:
        """Delete a strategy for good, if it is still at this version.

        Returns whether there was one.
        """
        existing = self.read(name)
        if existing is None:
            return False
        if existing.version != version:
            raise StrategyConflictError(
                f"{name}.py has changed since this page was loaded. Reload to see the latest"
            )
        self._path(name).unlink()
        return True

    def _path(self, name: str) -> Path:
        if not _NAME.fullmatch(name):
            raise StrategyFileError(
                "Names start with a lowercase letter, followed by up to 47 lowercase letters, "
                "digits or underscores"
            )
        return self._folder / f"{name}.py"


def _version(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _summary(source: str) -> str:
    """Return the first paragraph of the file's docstring."""
    try:
        text = ast.get_docstring(ast.parse(source)) or ""
    except (SyntaxError, ValueError):
        return ""
    return " ".join(text.split("\n\n")[0].split())
