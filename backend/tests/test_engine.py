"""Engine correctness, against hand-computed results wherever possible."""

from typing import Literal

import numpy as np
import pandas as pd
import pytest

from tearsheet.engine.backtest import decision_bars, run, run_weights
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import StrategyError
from tearsheet.engine.strategy import BarData, Portfolio, Strategy
from tests.markets import make_market, random_market

FREE = BacktestConfig(initial_cash=1000, costs=Costs.zero())


def config(**changes: object) -> BacktestConfig:
    return BacktestConfig(**({"initial_cash": 1000, "costs": Costs.zero()} | changes))  # type: ignore[arg-type]


class BuyAndHold(Strategy):
    """Put everything in A on the first bar and never trade again."""

    def initialize(self) -> None:
        self.bought = False

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        if not self.bought:
            portfolio.set_weights({"A": 1.0})
            self.bought = True


# Timing


def test_orders_fill_at_the_next_open() -> None:
    market = make_market(close=[[10], [12], [15]], open_=[[9], [11], [14]])
    result = run(BuyAndHold, market, FREE)

    # Decided at the first close, filled at the second open of 11: 1000 / 11 shares.
    assert result.equity.tolist() == pytest.approx([1000, 1000 / 11 * 12, 1000 / 11 * 15])
    assert result.trades["date"].tolist() == [pd.Timestamp(market.dates[1])]
    assert result.trades["price"].tolist() == [11]


def test_orders_can_fill_at_the_next_close() -> None:
    market = make_market(close=[[10], [12], [15]], open_=[[9], [11], [14]])
    result = run(BuyAndHold, market, config(fill_at="close"))
    assert result.equity.tolist() == pytest.approx([1000, 1000, 1000 / 12 * 15])


def test_delay_postpones_fills() -> None:
    market = make_market(close=[[10], [11], [12], [13]])
    event = run(BuyAndHold, market, config(delay=2))
    vector = run_weights(np.ones((4, 1)), market, config(delay=2), "on_change")
    assert event.trades["price"].tolist() == [12]
    np.testing.assert_allclose(event.equity, vector.equity)


def test_same_bar_execution_is_impossible() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        BacktestConfig(delay=0)


# Buy and hold matches the benchmark


def test_buy_and_hold_matches_price_return() -> None:
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, (500, 1)), axis=0))
    market = make_market(close)
    result = run(BuyAndHold, market, FREE)
    assert result.equity[-1] / 1000 == pytest.approx(close[-1, 0] / close[1, 0])


def test_split_does_not_change_value() -> None:
    market = make_market(close=[[100], [100], [50], [55]], split={(2, 0): 2.0})
    result = run(BuyAndHold, market, FREE)
    assert result.positions[:, 0].tolist() == pytest.approx([0, 10, 20, 20])
    assert result.equity.tolist() == pytest.approx([1000, 1000, 1000, 1100])


def test_dividend_is_paid_in_cash_on_post_split_shares() -> None:
    market = make_market(close=[[100], [100], [49]], split={(2, 0): 2.0}, dividend={(2, 0): 1.0})
    result = run(BuyAndHold, market, FREE)
    assert result.cash[-1] == pytest.approx(20)
    assert result.equity[-1] == pytest.approx(1000)


def test_buyer_on_the_ex_date_gets_no_dividend() -> None:
    market = make_market(close=[[100], [99]], dividend={(1, 0): 1.0})
    result = run(BuyAndHold, market, FREE)
    assert result.equity[-1] == pytest.approx(1000)
    assert result.cash[-1] == pytest.approx(0)


def test_reinvested_dividends_match_the_total_return_index() -> None:
    # The price falls by exactly the dividend, so total return is the same as no dividend.
    market = make_market(close=[[100], [100], [98], [98]], dividend={(2, 0): 2.0})
    result = run_weights(np.ones((4, 1)), market, FREE, "daily")
    index = (market.last_close * market.return_factor)[:, 0]
    assert result.equity[-1] / result.equity[1] == pytest.approx(index[-1] / index[1])


def test_short_pays_dividends_and_borrow_fees() -> None:
    market = make_market(close=[[100], [100], [100]], dividend={(2, 0): 1.0})
    weights = np.full((3, 1), -1.0)
    result = run_weights(weights, market, config(costs=Costs(0, 0, borrow_rate=0.252)), "on_change")
    # Short 10 shares. Fee per day: 0.1% of $1,000 = $1. Dividend: 10 x $1.
    assert result.equity.tolist() == pytest.approx([1000, 999, 988])
    assert result.financing == pytest.approx(2)


# Costs


def test_spread_and_slippage_are_charged_both_ways() -> None:
    market = make_market(close=[[100]] * 4)
    costs = Costs(spread_bps=100, slippage_bps=50, borrow_rate=0)  # 0.5% + 0.5% per trade.
    weights = np.array([[0.5], [0.0], [0.0], [0.0]])
    result = run_weights(weights, market, config(costs=costs), "on_change")
    # Buy 5 shares at 101, sell 5 at 99.
    assert result.trades["shares"].tolist() == pytest.approx([5, -5])
    assert result.trades["price"].tolist() == pytest.approx([101, 99])
    assert result.trades["cost"].tolist() == pytest.approx([5, 5])
    assert result.equity[-1] == pytest.approx(990)


def test_commissions() -> None:
    market = make_market(close=[[100], [100]])
    weights = np.full((2, 1), 0.5)

    def fee(**rates: float) -> float:
        costs = Costs(0, 0, borrow_rate=0, **rates)
        result = run_weights(weights, market, config(costs=costs), "on_change")
        assert result.equity[-1] == pytest.approx(1000 - result.trades["commission"].sum())
        return float(result.trades["commission"].iloc[0])

    assert fee(commission_per_share=0.01) == pytest.approx(0.05)
    assert fee(commission_rate=0.001) == pytest.approx(0.5)
    assert fee(commission_per_share=0.01, commission_min=1.0) == pytest.approx(1.0)


def test_market_impact_grows_with_order_size() -> None:
    market = make_market(close=[[100], [100]], volume=500)
    costs = Costs(0, 0, impact=0.1, borrow_rate=0)
    result = run_weights(np.full((2, 1), 0.5), market, config(costs=costs), "on_change")
    # 5 shares of 500 is 1% of volume: 0.1 x sqrt(0.01) = 1%.
    assert result.trades["price"].iloc[0] == pytest.approx(101)


def test_fully_invested_buy_shrinks_to_cover_costs() -> None:
    market = make_market(close=[[100], [100]])
    costs = Costs(spread_bps=200, slippage_bps=0, borrow_rate=0)
    result = run_weights(np.ones((2, 1)), market, config(costs=costs), "on_change")
    # 1000 buys 1000 / 101 shares at 101. Cash never goes negative.
    assert result.positions[-1, 0] == pytest.approx(1000 / 101)
    assert result.cash[-1] == pytest.approx(0, abs=1e-5)


def test_higher_costs_never_help() -> None:
    market = random_market(3)
    weights = np.random.default_rng(3).dirichlet(np.ones(4), 300)
    finals = [
        run_weights(weights, market, config(costs=Costs(bps, 0))).equity[-1]
        for bps in (0, 5, 20, 50)
    ]
    assert finals == sorted(finals, reverse=True)


# Portfolio rules


def test_whole_shares() -> None:
    market = make_market(close=[[300], [300]])
    result = run(BuyAndHold, market, config(whole_shares=True))
    assert result.positions[-1, 0] == 3
    assert result.cash[-1] == pytest.approx(100)


def test_leverage_above_the_limit_is_rejected() -> None:
    market = make_market(close=[[10, 10]] * 3)
    with pytest.raises(StrategyError, match="above max_leverage"):
        run_weights(np.full((3, 2), 0.6), market, FREE)

    class Greedy(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.set_weights({"A": 0.6, "B": 0.6})

    with pytest.raises(StrategyError, match="above max_leverage"):
        run(Greedy, market, FREE)


@pytest.mark.parametrize(("shares", "expected"), [(1e6, 100), (-1e6, -100), (7, 7)])
def test_share_orders_are_limited_by_buying_power(shares: float, expected: float) -> None:
    class Order(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            if not portfolio.positions:
                portfolio.order("A", shares)

    result = run(Order, make_market(close=[[10], [10]]), FREE)
    assert result.positions[-1, 0] == pytest.approx(expected)


def test_share_order_is_adjusted_for_an_overnight_split() -> None:
    class Order(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            if not portfolio.positions:
                portfolio.order("A", 3)

    result = run(Order, make_market(close=[[100], [50]], split={(1, 0): 2.0}), FREE)
    assert result.positions[-1, 0] == pytest.approx(6)


def test_sales_fund_purchases_on_the_same_bar() -> None:
    market = make_market(close=[[10, 20]] * 4)
    weights = np.array([[1.0, 0.0], [0.0, 1.0], [0.0, 1.0], [0.0, 1.0]])
    result = run_weights(weights, market, FREE, "on_change")
    assert result.positions[-1].tolist() == pytest.approx([0, 50])


def test_losing_everything_stops_trading() -> None:
    market = make_market(close=[[10], [10], [25], [10]])
    result = run_weights(np.full((4, 1), -1.0), market, FREE, "on_change")
    assert result.equity.tolist() == pytest.approx([1000, 1000, 0, 0])
    assert "lost all its money" in result.warnings[0]


# Missing data


def test_delisted_position_is_closed_at_the_last_price() -> None:
    market = make_market(close=[[10, 5], [10, 5], [8, 5], [np.nan, 5], [np.nan, 5]])
    result = run(BuyAndHold, market, config(delisting_recovery=0.5))
    assert result.equity.tolist() == pytest.approx([1000, 1000, 800, 400, 400])
    assert result.trades["reason"].tolist() == ["order", "delisted"]
    assert "A has no prices from" in result.warnings[0]


def test_position_keeps_its_last_price_through_a_gap() -> None:
    market = make_market(close=[[10], [10], [np.nan], [12]])
    result = run(BuyAndHold, market, FREE)
    assert result.equity.tolist() == pytest.approx([1000, 1000, 1000, 1200])


def test_order_without_a_price_is_dropped_with_a_warning() -> None:
    market = make_market(close=[[10], [np.nan], [12]])
    result = run(BuyAndHold, market, FREE)
    assert result.trades.empty
    assert "1 order(s) dropped" in result.warnings[0]


# Schedules


def test_periods_start_on_their_first_trading_day() -> None:
    dates = np.array(
        ["2024-01-30", "2024-01-31", "2024-02-02", "2024-02-05", "2024-02-06"],
        dtype="datetime64[D]",
    )
    assert decision_bars(dates, "monthly", 0).tolist() == [True, False, True, False, False]
    assert decision_bars(dates, "weekly", 0).tolist() == [True, False, False, True, False]


@pytest.mark.parametrize("schedule", ["daily", "weekly", "monthly"])
def test_schedule_does_not_depend_on_later_dates(
    schedule: Literal["daily", "weekly", "monthly"],
) -> None:
    dates = random_market(0).dates
    full = decision_bars(dates, schedule, 0)
    for cut in range(1, len(dates)):
        assert (decision_bars(dates[:cut], schedule, 0) == full[:cut]).all()


def test_warmup_bars_are_visible_but_not_traded() -> None:
    seen: list[int] = []

    class Look(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            seen.append(len(data.history("close", 100)))

    result = run(Look, make_market(close=[[10]] * 5, first_bar=3), FREE)
    assert seen == [4, 5]
    assert len(result.equity) == 2


def test_orders_on_the_last_bar_are_reported() -> None:
    result = run(BuyAndHold, make_market(close=[[10]]), FREE)
    assert result.open_orders == {"A": "move to 100.0% of the account"}
    assert result.trades.empty


def test_idle_cash_earns_interest() -> None:
    market = make_market(close=[[10], [10], [10], [10]], cash_rate=0.01)
    idle = run_weights(np.zeros((4, 1)), market, FREE)
    assert idle.equity.tolist() == pytest.approx([1000, 1010, 1010 * 1.01, 1010 * 1.01**2])
    assert idle.interest == pytest.approx(idle.equity[-1] - 1000)
    # Half is invested at the second bar's open, so only the other half earns from then on.
    half = run_weights(np.full((4, 1), 0.5), market, FREE, "on_change")
    assert half.equity.tolist() == pytest.approx([1000, 1010, 1015.05, 505 + 505 * 1.01**2])
    assert run_weights(np.zeros((4, 1)), market, config(cash_interest=False)).interest == 0


def test_money_from_short_sales_earns_no_interest() -> None:
    market = make_market(close=[[10], [10], [10]], cash_rate=0.01)
    result = run_weights(np.full((3, 1), -1.0), market, FREE, "on_change")
    assert result.cash[1] == pytest.approx(2020)
    assert result.equity.tolist() == pytest.approx([1000, 1010, 1020.1])


# Warnings about results that can't be trusted


def test_orders_that_are_large_for_the_market_are_flagged() -> None:
    """1,000 dollars buys 100 shares."""
    close = [[10], [10], [10]]
    (warning,) = run(BuyAndHold, make_market(close, volume=1500), FREE).warnings
    assert warning.startswith("1 of 1 orders were for more than 5% of the shares traded")
    assert run(BuyAndHold, make_market(close, volume=2500), FREE).warnings == ()


@pytest.mark.parametrize(
    ("close", "flagged"),
    [
        ([10, 10, 18, 10, 10], ["+80% on 2024-01-03 and went back"]),
        ([10, 10, 10, 40, 40], ["+300% on 2024-01-04, while"]),
        ([10, 10, 5, 5, 5], []),  # Bad news, but believable.
        ([10, 40, 40, 40, 40], []),  # Before it was bought.
    ],
)
def test_price_moves_that_look_like_mistakes_are_flagged(
    close: list[float], flagged: list[str]
) -> None:
    warnings = run(BuyAndHold, make_market([[price] for price in close]), FREE).warnings
    assert len(warnings) == len(flagged)
    assert all(part in warning for part, warning in zip(flagged, warnings, strict=True))


def test_a_split_is_not_a_mistake() -> None:
    market = make_market([[100], [100], [10], [10]], split={(2, 0): 10.0})
    assert run(BuyAndHold, market, FREE).warnings == ()


# Both strategy styles agree


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("schedule", ["daily", "weekly", "monthly"])
def test_event_and_vectorized_paths_agree(
    seed: int, schedule: Literal["daily", "weekly", "monthly"]
) -> None:
    market = random_market(seed, first_bar=10)
    rng = np.random.default_rng(seed)
    targets = rng.dirichlet(np.ones(4), len(market.dates)) * rng.choice([-1, 1], (300, 4))
    rows = {pd.Timestamp(day): row for day, row in zip(market.dates, targets, strict=True)}

    class Replay(Strategy):
        def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
            portfolio.set_weights(dict(zip(data.tickers, rows[data.date], strict=True)))

    Replay.schedule = schedule
    settings = config(costs=Costs(5, 2, 0.1, 0.005, 1.0, 0.0001, 0.05), initial_cash=1e6)
    event = run(Replay, market, settings)
    vector = run_weights(targets, market, settings, schedule)

    np.testing.assert_allclose(event.equity, vector.equity, rtol=1e-12)
    np.testing.assert_allclose(event.positions, vector.positions, rtol=1e-12)
    pd.testing.assert_frame_equal(event.trades, vector.trades)
    assert event.financing == pytest.approx(vector.financing)
    assert event.interest == pytest.approx(vector.interest)


@pytest.mark.parametrize("seed", range(5))
def test_every_dollar_is_accounted_for(seed: int) -> None:
    """Recompute cash from the trade list alone and compare with the engine's account."""
    market = random_market(seed)
    rng = np.random.default_rng(seed)
    targets = rng.dirichlet(np.ones(4), 300) * rng.choice([-1, 1], (300, 4))
    settings = config(costs=Costs(5, 2, 0.1, 0.005, 1.0), initial_cash=1e6)
    result = run_weights(targets, market, settings)

    trades = result.trades
    cash = 1e6 - (trades["shares"] * trades["price"] + trades["commission"]).sum()
    before_open = np.vstack([np.zeros(4), result.positions[:-1]]) * market.split
    cash += (before_open * market.dividend).sum() - result.financing + result.interest
    assert result.interest > 0
    assert result.cash[-1] == pytest.approx(cash)

    value = (result.positions * market.close).sum(axis=1)
    np.testing.assert_allclose(result.equity, result.cash + value)
    gross = np.abs(result.positions * market.close).sum(axis=1) / result.equity
    assert gross.max() < 1.1  # Within the limit when trading, plus one day's drift.


def test_invalid_orders_are_rejected() -> None:
    def attempt(weights: dict[str, float]) -> None:
        class Bad(Strategy):
            def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
                portfolio.set_weights(weights)

        run(Bad, make_market(close=[[10]] * 2), FREE)

    with pytest.raises(StrategyError, match="not in the strategy's universe"):
        attempt({"ZZZ": 1.0})
    with pytest.raises(StrategyError, match="not a finite number"):
        attempt({"A": float("nan")})


# Limits under stress


@pytest.mark.parametrize("impact", [0.5, 5.0, 50.0])
@pytest.mark.parametrize("leverage", [1.0, 2.0])
def test_leverage_limit_holds_even_with_extreme_costs(impact: float, leverage: float) -> None:
    """Huge orders in a thin market: costs feed back into how much can be bought."""
    market = make_market(close=[[10, 20]] * 3, volume=200)
    settings = config(max_leverage=leverage, costs=Costs(100, 100, impact, borrow_rate=0))
    weights = np.full((3, 2), leverage / 2)
    result = run_weights(weights, market, settings, "on_change")
    gross = np.abs(result.positions * market.close).sum(axis=1)
    assert (gross <= leverage * result.equity * (1 + 1e-6)).all()
    assert (result.equity > 0).all()


def test_borrowed_cash_pays_interest() -> None:
    market = make_market(close=[[100], [100], [100]])
    settings = config(max_leverage=2.0, costs=Costs(0, 0, borrow_rate=0.252))
    result = run_weights(np.full((3, 1), 2.0), market, settings, "on_change")
    # $1,000 borrowed at 0.1% a day, then interest on the interest.
    assert result.equity.tolist() == pytest.approx([1000, 999, 997.999])


def test_flipping_from_long_to_short() -> None:
    market = make_market(close=[[100]] * 4)
    weights = np.array([[1.0], [-1.0], [-1.0], [-1.0]])
    result = run_weights(weights, market, FREE, "on_change")
    assert result.positions[:, 0].tolist() == pytest.approx([0, 10, -10, -10])
    assert result.equity[-1] == pytest.approx(1000)


def test_short_gains_when_the_price_falls() -> None:
    market = make_market(close=[[100], [100], [80]])
    result = run_weights(np.full((3, 1), -0.5), market, FREE, "on_change")
    assert result.equity[-1] == pytest.approx(1100)


def test_delisted_short_is_bought_back_at_the_full_last_price() -> None:
    market = make_market(close=[[10, 1], [10, 1], [np.nan, 1]])
    weights = np.array([[-1.0, 0.0]] * 3)
    result = run_weights(weights, market, config(delisting_recovery=0.0), "on_change")
    assert result.equity[-1] == pytest.approx(1000)


def test_empty_portfolio_stays_flat() -> None:
    result = run_weights(np.zeros((300, 4)), random_market(1), config(cash_interest=False))
    assert (result.equity == 1000).all()
    assert result.trades.empty


def test_results_scale_with_capital_when_costs_are_proportional() -> None:
    market, weights = random_market(6), np.full((300, 4), 0.25)
    small = run_weights(weights, market, config(initial_cash=1e4))
    large = run_weights(weights, market, config(initial_cash=1e8))
    np.testing.assert_allclose(large.equity, small.equity * 1e4, rtol=1e-6)


def test_runs_are_deterministic() -> None:
    market, weights = random_market(6), np.full((300, 4), 0.25)
    first, second = (run_weights(weights, market, config()) for _ in range(2))
    np.testing.assert_array_equal(first.equity, second.equity)
