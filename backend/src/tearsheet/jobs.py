"""Background jobs, so that a long run doesn't hold a web request open.

Jobs live in memory. Their results are saved as reports, so a restart only loses jobs that
were still running.
"""

import logging
import secrets
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal

from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.engine.errors import CancelledError, EngineError, StrategyError

logger = logging.getLogger(__name__)

_KEPT = 50

State = Literal["queued", "running", "done", "failed", "cancelled"]


@dataclass
class Job:
    """One run and its outcome."""

    id: str
    kind: str
    state: State = "queued"
    progress: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    error_line: int | None = None
    missing_tickers: tuple[str, ...] = ()
    cancel: threading.Event = field(default_factory=threading.Event)

    @property
    def finished(self) -> bool:
        """Whether the job has ended, for whatever reason."""
        return self.state not in ("queued", "running")


class Jobs:
    """Runs jobs on a few threads. Strategies themselves run in their own processes.

    Downloads wait for each other, and while they do each takes up a thread.
    """

    def __init__(self, workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="job")
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, work: Callable[[Job], dict[str, Any]]) -> Job:
        """Queue some work. It receives the job, to report progress and notice cancellation."""
        job = Job(secrets.token_hex(8), kind)
        with self._lock:
            finished = [old.id for old in self._jobs.values() if old.finished]
            for old in finished[: max(0, len(self._jobs) - _KEPT + 1)]:
                del self._jobs[old]
            self._jobs[job.id] = job
        self._pool.submit(_run, job, work)
        return job

    def get(self, job_id: str) -> Job | None:
        """Return a job, or None if it is unknown."""
        return self._jobs.get(job_id)

    def close(self) -> None:
        """Cancel everything and wait for it to stop."""
        for job in list(self._jobs.values()):
            job.cancel.set()
        self._pool.shutdown(wait=True)


def _run(job: Job, work: Callable[[Job], dict[str, Any]]) -> None:
    if job.cancel.is_set():
        job.state = "cancelled"
        return
    job.state = "running"
    try:
        job.result = work(job)
    except CancelledError:
        job.state = "cancelled"
        return
    except (DataError, EngineError, ValueError) as error:
        job.error = str(error)
        if isinstance(error, StrategyError):
            job.error_line = error.line
        if isinstance(error, NotCachedError):
            job.missing_tickers = error.tickers
    except Exception:
        logger.exception("Job %s failed", job.id)
        job.error = "Something went wrong in Tearsheet itself. The server log has the details."
    # Set last, so a reader never sees a finished job without its outcome.
    job.state = "failed" if job.error is not None else "done"
