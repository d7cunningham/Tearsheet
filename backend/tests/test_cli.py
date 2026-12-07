"""The command line, end to end on a synthetic cache."""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tearsheet.cli import main
from tearsheet.config import get_settings
from tearsheet.data.cache import Cache
from tearsheet.data.errors import ProviderError
from tearsheet.data.loader import load_market
from tearsheet.data.yahoo import YahooPrices
from tearsheet.reports import ReportStore
from tests.test_factors import random_factors
from tests.test_prices import price_frame

STRATEGY = """
from tearsheet.engine.strategy import Strategy

class CheapOnly(Strategy):
    universe = ["AAA", "BBB"]
    fundamentals = ["net_income", "market_cap"]
    warmup = 10

    def on_bar(self, data, portfolio):
        value = data.current("net_income") / data.current("market_cap")
        portfolio.set_weights({t: 0.5 for t in value.dropna().index})
"""


def random_factors_file() -> pd.DataFrame:
    return random_factors().rename_axis("date").reset_index()


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Cache]:
    monkeypatch.setenv("TEARSHEET_STORAGE_DIR", str(tmp_path))
    monkeypatch.delenv("TEARSHEET_SEC_USER_AGENT", raising=False)
    get_settings.cache_clear()
    cache = Cache(tmp_path)
    for ticker, growth in (("AAA", 0.001), ("BBB", 0.0), ("SPY", 0.0005)):
        closes = (100 * np.exp(growth * np.arange(200))).tolist()
        cache.write_prices(ticker, price_frame(closes))
    cache.write_companies({"AAA": 1, "BBB": 2})
    facts = pd.DataFrame(
        {
            "tag": ["NetIncomeLoss", "EntityCommonStockSharesOutstanding"],
            "unit": ["USD", "shares"],
            "start": [pd.Timestamp("2023-01-01"), pd.NaT],
            "end": pd.to_datetime(["2023-12-31", "2024-01-31"]),
            "value": [1e6, 1e5],
            "filed": pd.to_datetime(["2024-02-15", "2024-02-15"]),
        }
    )
    cache.write_facts(1, facts)
    cache.write_facts(2, facts)
    yield cache
    get_settings.cache_clear()


def test_backtest(cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    assert main(["backtest", str(path), "--benchmark", "BBB"]) == 0
    output = capsys.readouterr().out
    assert "CheapOnly, 2024-02-16 to" in output
    assert "BBB" in output
    assert len(ReportStore(tmp_path).list()) == 1
    assert main(["backtest", str(path), "--no-save"]) == 0
    assert len(ReportStore(tmp_path).list()) == 1


def test_market_uses_fundamentals_only_after_filing(cache: Cache) -> None:
    market = load_market(cache, ["AAA"], fundamentals=["net_income", "market_cap"])
    known = market.dates > np.datetime64("2024-02-15")
    assert np.isnan(market.extra["net_income"][~known]).all()
    assert (market.extra["net_income"][known] == 1e6).all()
    np.testing.assert_allclose(market.extra["market_cap"][known], market.close[known] * 1e5)


def test_status_and_financials(cache: Cache, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["data", "status"]) == 0
    assert main(["financials", "aaa", "--as-of", "2024-03-01"]) == 0
    output = capsys.readouterr().out
    assert "net_income" in output
    assert "market_cap" in output


def test_errors_are_readable(cache: Cache, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["financials", "ZZZ"]) == 1
    assert "Run: tearsheet data update ZZZ" in capsys.readouterr().err


def test_update_without_an_sec_contact(
    cache: Cache, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(YahooPrices, "fetch", lambda _, ticker: price_frame([1, 2, 3]))
    monkeypatch.setattr("tearsheet.data.update.fetch_factors", random_factors_file)
    assert main(["data", "update", "NEW"]) == 0
    assert "Skipped SEC financials" in capsys.readouterr().out
    assert cache.has_prices("NEW")
    assert cache.read_factors() is not None


def test_failed_update_sets_the_exit_code(
    cache: Cache, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(_: YahooPrices, ticker: str) -> pd.DataFrame:
        raise ProviderError("Yahoo is down")

    monkeypatch.setattr(YahooPrices, "fetch", fail)
    assert main(["data", "update", "NEW", "--prices-only"]) == 1
    assert "Yahoo is down" in capsys.readouterr().out


def test_status_with_an_empty_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TEARSHEET_STORAGE_DIR", str(tmp_path / "empty"))
    get_settings.cache_clear()
    assert main(["data", "status"]) == 0
    assert "Nothing cached yet" in capsys.readouterr().out
    get_settings.cache_clear()


def test_backtest_shows_orders_warnings_and_output(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache.write_prices("GONE", price_frame([10.0] * 50))
    path = tmp_path / "s.py"
    path.write_text(
        "from tearsheet.engine.strategy import Strategy\n"
        "class S(Strategy):\n"
        "    universe = ['AAA', 'GONE']\n"
        "    def on_bar(self, data, portfolio):\n"
        "        print('thinking')\n"
        "        portfolio.set_weights({t: 0.5 for t in self.universe})\n",
        encoding="utf-8",
    )
    assert main(["backtest", str(path)]) == 0
    output = capsys.readouterr().out
    for expected in ("Orders for the next bar", "GONE has no prices from", "thinking"):
        assert expected in output


def test_broken_strategy_exits_cleanly(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "broken.py"
    path.write_text("nonsense(", encoding="utf-8")
    assert main(["backtest", str(path)]) == 1
    assert "SyntaxError" in capsys.readouterr().err
    assert main(["backtest", str(tmp_path / "missing.py")]) == 1


def test_backtest_warns_about_missing_financials(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    # A company that never reports one item is normal, and isn't mentioned.
    facts = cache.read_facts(2, ["NetIncomeLoss", "EntityCommonStockSharesOutstanding"])
    cache.write_facts(2, facts[facts["tag"] != "NetIncomeLoss"])
    assert main(["backtest", str(path), "--start", "2024-03-01"]) == 0
    assert "No financials" not in capsys.readouterr().out
    # One with none at all is.
    cache.write_facts(2, facts[facts["tag"] == "Revenues"])
    assert main(["backtest", str(path), "--start", "2024-03-01"]) == 0
    assert "No financials on many trading days for BBB (100%)." in capsys.readouterr().out


def test_a_comparison_that_isnt_downloaded_is_asked_for(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    assert main(["backtest", str(path), "--benchmark", "RSP"]) == 1
    assert "The comparison, RSP, isn't downloaded yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("start", "bars", "reason"),
    [("2024-06-03", 200, "only start on 2024-06-03"), ("2024-01-01", 150, "end on 2024-07-26")],
)
def test_partial_benchmark_is_left_out(
    cache: Cache,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    start: str,
    bars: int,
    reason: str,
) -> None:
    (tmp_path / "prices" / "SPY.parquet").unlink()  # The fixture's full history.
    cache.write_prices("SPY", price_frame([10.0] * bars, start=start))
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    assert main(["backtest", str(path)]) == 0
    assert f"No SPY comparison, as its prices {reason}" in capsys.readouterr().out


def test_stopping_early_is_explained(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache.write_prices("AAA", price_frame([100.0] * 203))
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    assert main(["backtest", str(path)]) == 0
    assert "Stopped on 2024-10-04, the last day with prices for BBB." in capsys.readouterr().out


def test_validate_and_holdout(
    cache: Cache, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    closes = 100 * np.exp(np.random.default_rng(0).normal(0.0003, 0.01, 1000).cumsum())
    cache.write_prices("LONG", price_frame(closes.tolist(), start="2022-01-03"))
    path = tmp_path / "s.py"
    path.write_text(
        "from tearsheet.engine.strategy import Strategy\n"
        "class S(Strategy):\n"
        "    universe = ['LONG']\n"
        "    size = 0.5\n"
        "    grid = {'size': [0.5, 1.0]}\n"
        "    def on_bar(self, data, portfolio):\n"
        "        portfolio.set_weights({'LONG': self.size})\n",
        encoding="utf-8",
    )
    options = ["--benchmark", "LONG", "--train-months", "12"]
    assert main(["validate", str(path), *options]) == 0
    output = capsys.readouterr().out
    assert "S, 2022-01-03 to 2024-12-31" in output
    assert "the 2 version(s) tried" in output
    assert main(["backtest", str(path), *options[:2]]) == 0
    (saved,) = ReportStore(tmp_path).list()
    report = ReportStore(tmp_path).read(saved["id"])
    assert report is not None
    assert len(report["robustness"]["variants"]) == 2

    assert main(["backtest", str(path), "--holdout"]) == 0
    output = capsys.readouterr().out
    assert "S, 2025-01-01 to" in output
    assert "first out-of-sample test of S" in output
