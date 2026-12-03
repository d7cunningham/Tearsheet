"""The daily routine: fetch new prices, then let every forward test decide.

It runs while the app is running, on a thread that looks every few minutes for something to do.
There is nothing to configure and nothing is lost if the computer was off: the next start catches
up, and late decisions are treated as late.
"""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from tearsheet.backtests import Workspace
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.prices import PriceProvider, last_complete_day
from tearsheet.data.update import Update, update_factors, update_fundamentals, update_prices
from tearsheet.engine.errors import CancelledError, EngineError
from tearsheet.engine.runner import Limits
from tearsheet.forward import ForwardTests
from tearsheet.ledger import TamperedError
from tearsheet.portfolios import Portfolios

logger = logging.getLogger(__name__)

_LOOK_EVERY = 300.0
_RETRY_AFTER = timedelta(hours=1)
_FACTORS_AFTER = timedelta(days=7)
_SATURDAY = 5


def latest_session(now: datetime) -> date:
    """Return the latest weekday whose trading is over. It may have been a holiday."""
    day = last_complete_day(now)
    while day.weekday() >= _SATURDAY:
        day -= timedelta(days=1)
    return day


def needed_tickers(space: Workspace) -> list[str]:
    """Return every ticker that a running forward test or a portfolio depends on."""
    tests = [ticker for test in ForwardTests(space).active_tests() for ticker in test.tickers]
    held = [ticker for p in Portfolios(space.storage).all() for ticker in p.tickers]
    return sorted({*tests, *held})


def is_behind(space: Workspace, now: datetime) -> bool:
    """Whether there could be new prices, or new days to decide on."""
    last = space.cache.price_summary().set_index("ticker")["last"]
    session = latest_session(now)
    if any(t not in last or last[t].date() < session for t in needed_tickers(space)):
        return True
    return any(
        not test.days or date.fromisoformat(test.days[-1]["day"]) < session
        for test in ForwardTests(space).active_tests()
    )


def run_daily(
    space: Workspace,
    provider: PriceProvider,
    sec_agent: str | None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    progress: Callable[[str], None] = lambda _: None,
    cancel: threading.Event | None = None,
) -> list[Update]:
    """Bring prices up to date and log what every running forward test decides."""

    def check() -> None:
        if cancel is not None and cancel.is_set():
            raise CancelledError("Cancelled")

    cache, tests = space.cache, ForwardTests(space)
    updates: list[Update] = []
    last, session = space.cache.price_summary().set_index("ticker")["last"], latest_session(now())
    tickers = [t for t in needed_tickers(space) if t not in last or last[t].date() < session]
    for number, ticker in enumerate(tickers, 1):
        check()
        progress(f"Prices for {ticker} ({number} of {len(tickers)})")
        updates += update_prices(cache, provider, [ticker])
    factors = space.storage / "factors.parquet"
    age = now().timestamp() - factors.stat().st_mtime if factors.exists() else float("inf")
    if age > _FACTORS_AFTER.total_seconds():
        progress("Factor returns")
        updates.append(update_factors(cache))
    companies = {t for test in tests.active_tests() if test.start["fundamentals"]
                 for t in test.start["universe"]}  # fmt: skip
    if companies and sec_agent:
        check()
        progress("Financials from the SEC")
        try:
            updates += update_fundamentals(cache, EdgarClient(sec_agent), sorted(companies))
        except DataError as error:
            updates.append(Update("-", "financials", False, str(error)))
    for test in tests.active_tests():
        check()
        name = test.start["name"]
        progress(f"Decisions of {name}")
        try:
            added = tests.update(test.id, now(), Limits(cancel=cancel))
            updates.append(Update(name, "forward test", True, f"{added} new day(s)"))
        except CancelledError:
            raise
        except (DataError, EngineError, TamperedError) as error:
            updates.append(Update(name, "forward test", False, str(error)))
    return updates


class Scheduler:
    """Starts the daily routine whenever there is something to do."""

    def __init__(self, behind: Callable[[datetime], bool], start: Callable[[], object]) -> None:
        self._behind = behind
        self._start = start
        self._stop = threading.Event()
        self._last: tuple[date, datetime] | None = None
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)

    def begin(self) -> None:
        """Start looking for work."""
        self._thread.start()

    def close(self) -> None:
        """Stop looking for work."""
        self._stop.set()
        self._thread.join()

    def look(self, now: datetime) -> bool:
        """Start the routine if it is due. After a try without success it waits an hour."""
        session = latest_session(now)
        if self._last and self._last[0] == session and now - self._last[1] < _RETRY_AFTER:
            return False
        if not self._behind(now):
            return False
        self._last = (session, now)
        self._start()
        return True

    def _loop(self) -> None:
        while True:
            try:
                self.look(datetime.now(UTC))
            except Exception:
                logger.exception("The daily routine couldn't start")
            if self._stop.wait(_LOOK_EVERY):
                return
