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


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Cache]:
    monkeypatch.setenv("TEARSHEET_STORAGE_DIR", str(tmp_path))
    monkeypatch.delenv("TEARSHEET_SEC_USER_AGENT", raising=False)
    get_settings.cache_clear()
    cache = Cache(tmp_path)
    for ticker, growth in (("AAA", 0.001), ("BBB", 0.0)):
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
    assert "CheapOnly, 2024-01-15 to" in output
    assert "BBB" in output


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
    assert main(["data", "update", "NEW"]) == 0
    assert "Skipped SEC financials" in capsys.readouterr().out
    assert cache.has_prices("NEW")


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
    facts = cache.read_facts(2, ["NetIncomeLoss", "EntityCommonStockSharesOutstanding"])
    cache.write_facts(2, facts[facts["tag"] != "NetIncomeLoss"])
    path = tmp_path / "cheap.py"
    path.write_text(STRATEGY, encoding="utf-8")
    assert main(["backtest", str(path), "--start", "2024-03-01"]) == 0
    output = capsys.readouterr().out
    assert "BBB has no net_income on 100% of its trading days" in output
    assert "AAA has no" not in output
