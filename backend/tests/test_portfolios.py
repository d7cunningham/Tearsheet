"""Paper portfolios."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.errors import NotCachedError
from tearsheet.portfolios import PortfolioError, Portfolios
from tests.test_prices import price_frame

NOON = datetime(2024, 1, 10, 17, tzinfo=UTC)  # Wednesday 10 January, during trading.


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    write(tmp_path, 7)  # Up to Tuesday 9 January.
    return tmp_path


def write(storage: Path, days: int) -> None:
    flat = price_frame([100.0] * days)
    split = price_frame([50.0] * days)
    split.loc[split["date"] >= "2024-01-11", "split"] = (
        [2.0] + [1.0] * (days - 9) if days > 8 else 1
    )
    for ticker, frame in (("SPY", flat), ("AAA", split)):
        Cache(storage).write_prices(ticker, frame)


def test_fills_at_the_next_open_and_follows_the_price(storage: Path) -> None:
    portfolios = Portfolios(storage)
    portfolio = portfolios.create("  My  ideas ", 10_000, "spy", NOON)
    portfolio = portfolios.trade(portfolio.id, "aaa", 10, None, NOON)
    view = portfolios.view(portfolio)
    assert view["name"] == "My ideas"
    assert view["holdings"] == []
    assert view["trades"][0]["filled"] is None
    assert view["report"] is None

    write(storage, 10)
    view = portfolios.view(portfolios.read(portfolio.id))
    # Entered on the 10th, so it filled on the 11th, when a 2-for-1 split took effect.
    assert view["trades"][0]["filled"] == "2024-01-11"
    assert view["holdings"][0]["shares"] == pytest.approx(20)
    assert view["equity"] == pytest.approx(10_000, rel=1e-4)
    assert view["cash"] + view["holdings"][0]["value"] == pytest.approx(view["equity"])
    assert view["report"]["activity"]["trades"] == 1


def test_backdated_trades_fill_on_their_day_and_are_marked(storage: Path) -> None:
    portfolios = Portfolios(storage)
    portfolio = portfolios.create("Past", 10_000, "SPY", NOON)
    portfolio = portfolios.trade(portfolio.id, "AAA", 10, date(2024, 1, 6), NOON)  # A Saturday.
    trade = portfolios.view(portfolio)["trades"][0]
    assert (trade["filled"], trade["backdated"], trade["price"]) == ("2024-01-08", True, 50)
    # Buying and selling on one day cancels out, which is still two trades.
    portfolio = portfolios.trade(portfolio.id, "AAA", 5, date(2024, 1, 9), NOON)
    portfolio = portfolios.trade(portfolio.id, "AAA", -5, date(2024, 1, 9), NOON)
    assert len(portfolios.view(portfolio)["trades"]) == 3


def test_impossible_trades_are_refused_and_not_saved(storage: Path) -> None:
    portfolios = Portfolios(storage)
    portfolio = portfolios.create("Limits", 1_000, "SPY", NOON)
    past = date(2024, 1, 8)
    portfolio = portfolios.trade(portfolio.id, "AAA", 10, past, NOON)
    for ticker, shares, day, message in [
        ("AAA", -11, date(2024, 1, 9), "more AAA than you hold"),
        ("AAA", -11, None, "You hold 10 AAA"),
        ("AAA", -5, date(2024, 1, 4), "more AAA than you hold"),
        ("SPY", 6, date(2024, 1, 9), "enough cash"),
        ("SPY", 6, None, "more than you have in cash"),
        ("SPY", 0, None, "number of shares"),
        ("SPY", float("nan"), None, "number of shares"),
        ("SPY", 1, date(2024, 1, 11), "future"),
        ("SPY", 1, date(2023, 1, 11), "only has prices from"),
    ]:
        with pytest.raises(PortfolioError, match=message):
            portfolios.trade(portfolio.id, ticker, shares, day, NOON)
    with pytest.raises(NotCachedError):
        portfolios.trade(portfolio.id, "NEW", 1, None, NOON)
    assert portfolios.read(portfolio.id) == portfolio


def test_removing_trades_and_portfolios(storage: Path) -> None:
    portfolios = Portfolios(storage)
    portfolio = portfolios.create("Edit", 10_000, "SPY", NOON)
    portfolio = portfolios.trade(portfolio.id, "AAA", 10, date(2024, 1, 4), NOON)
    portfolio = portfolios.trade(portfolio.id, "AAA", -10, date(2024, 1, 5), NOON)
    with pytest.raises(PortfolioError, match="more AAA than you hold"):
        portfolios.remove_trade(portfolio.id, portfolio.trades[0].id)
    portfolio = portfolios.remove_trade(portfolio.id, portfolio.trades[1].id)
    assert portfolios.summary(portfolio)["positions"] == 1
    portfolios.delete(portfolio.id)
    assert portfolios.all() == []
    with pytest.raises(PortfolioError):
        portfolios.read("../companies")


def test_an_order_cut_short_by_a_price_jump_does_not_block_later_trades(tmp_path: Path) -> None:
    cache, portfolios = Cache(tmp_path), Portfolios(tmp_path)

    def store(prices: list[float]) -> None:
        cache.write_prices("SPY", price_frame([100.0] * len(prices)))
        cache.write_prices("AAA", price_frame(prices))

    store([100.0] * 7)
    portfolio = portfolios.create("Gap", 10_000, "SPY", NOON)
    portfolios.trade(portfolio.id, "AAA", 99, None, NOON)
    store([100.0] * 8 + [110.0] * 2)
    later = datetime(2024, 1, 13, 17, tzinfo=UTC)
    view = portfolios.view(portfolios.read(portfolio.id))
    assert view["trades"][0]["part"] == pytest.approx(10_000 / 110 / 99, rel=1e-3)

    with pytest.raises(PortfolioError, match="more than you have in cash"):
        portfolios.trade(portfolio.id, "AAA", 5, None, later)
    sold = portfolios.trade(portfolio.id, "AAA", -10, None, later)
    portfolios.remove_trade(portfolio.id, sold.trades[-1].id)
