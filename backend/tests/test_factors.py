"""Factor data and attribution."""

import io
import zipfile

import httpx2
import numpy as np
import pandas as pd
import pytest

from tearsheet.analytics.attribution import FACTORS, attribute, regress
from tearsheet.data import factors as source
from tearsheet.data.errors import ProviderError

DAILY = """Made from the 202402 database.

,Mkt-RF,SMB,HML,RMW,CMA,RF
20240131,   1.00,    0.10,   -0.20,    0.30,   -0.40,    0.02
20240201,  -2.00,    0.00,    0.00,    0.00,    0.00,    0.02
20240202,   0.50,    0.00,    0.00,    0.00,    0.00,    0.02

Copyright 2024
"""
MONTHLY = """Text

,Mkt-RF,SMB,HML,RMW,CMA,RF
202401,   1.00,    0.10,   -0.20,    0.30,   -0.40,    0.47
202402,   1.00,    0.10,   -0.20,    0.30,   -0.40,    0.42

 Annual Factors: January-December
,Mkt-RF,SMB,HML,RMW,CMA,RF
  2024,   9.00,    9.00,    9.00,    9.00,    9.00,    9.00
"""
MOMENTUM = """Text

,Mom
20240131,   0.70
20240201,  -99.99
20240202,   0.80
"""


def server(request: httpx2.Request) -> httpx2.Response:
    texts = {
        source.DAILY_FILE: DAILY, source.MONTHLY_FILE: MONTHLY, source.MOMENTUM_FILE: MOMENTUM
    }  # fmt: skip
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("table.csv", texts[request.url.path.rsplit("/", 1)[-1]])
    return httpx2.Response(200, content=buffer.getvalue())


def test_fetch_reads_the_tables_and_drops_missing_days() -> None:
    frame = source.fetch_factors(httpx2.MockTransport(server))
    assert frame["date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-31", "2024-02-02"]
    assert frame["market"].tolist() == pytest.approx([0.01, 0.005])
    assert frame["momentum"].tolist() == pytest.approx([0.007, 0.008])


def test_daily_risk_free_rates_compound_to_the_monthly_rate() -> None:
    days = pd.bdate_range("2024-01-01", "2024-03-15")
    months = pd.DatetimeIndex(["2024-01-01", "2024-02-01"])
    rates = source.spread_monthly_rate(pd.Series([0.0047, 0.0042], index=months), days)
    assert (1 + rates["2024-01"]).prod() - 1 == pytest.approx(0.0047)
    assert (1 + rates["2024-02"]).prod() - 1 == pytest.approx(0.0042)
    assert rates.iloc[-1] == rates["2024-02"].iloc[-1]  # March isn't published yet.


@pytest.mark.parametrize("response", [httpx2.Response(500), httpx2.Response(200, text="<html>")])
def test_download_problems_are_reported(response: httpx2.Response) -> None:
    with pytest.raises(ProviderError, match="factor data"):
        source.fetch_factors(httpx2.MockTransport(lambda _: response))


def random_factors(days: int = 2000) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    frame = pd.DataFrame(
        rng.normal(0, 0.01, (days, 6)),
        columns=list(FACTORS),
        index=pd.bdate_range("2010-01-01", periods=days),
    )
    return frame.assign(risk_free=0.0001)


def test_attribution_recovers_known_exposures() -> None:
    factors = random_factors()
    noise = np.random.default_rng(1).normal(0, 0.001, len(factors))
    returns = 0.0002 + 0.9 * factors["market"] - 0.4 * factors["momentum"] + noise
    found = attribute(returns + factors["risk_free"], factors)
    assert found is not None
    loadings = {item.name: item.value for item in found.loadings}
    assert loadings["market"] == pytest.approx(0.9, abs=0.01)
    assert loadings["momentum"] == pytest.approx(-0.4, abs=0.01)
    assert loadings["value"] == pytest.approx(0, abs=0.01)
    assert found.alpha.value == pytest.approx(0.0002 * 252, abs=0.015)
    assert found.r_squared > 0.95


def test_attribution_uses_only_days_with_factor_data() -> None:
    factors = random_factors(300)
    returns = factors["market"].reindex(pd.bdate_range("2010-01-01", periods=400)).fillna(0.5)
    found = attribute(returns, factors)
    assert found is not None
    assert (found.days, found.end) == (300, factors.index[-1].date())


def test_attribution_needs_enough_varying_data() -> None:
    factors = random_factors(300)
    assert attribute(factors["market"].iloc[:100], factors) is None
    assert attribute(factors["market"] * 0, factors) is None


EXPECTED = (
    [0.650442331, 0.967996201, -1.97225335],
    [0.0775864987, 0.053086708, 0.0557863019],
    0.78587556,
)


def test_newey_west_matches_statsmodels() -> None:
    """Expected values come from statsmodels: OLS(y, x).fit(cov_type="HAC", use_correction=True)."""
    rng = np.random.default_rng(5)
    x = np.column_stack([np.ones(400), rng.normal(size=(400, 2))])
    noise = rng.normal(size=400)
    y = x @ [0.5, 1.0, -2.0] + noise + 0.6 * np.roll(noise, 1)
    coefficients, errors, r_squared = regress(y, x)
    np.testing.assert_allclose(coefficients, EXPECTED[0], rtol=1e-6)
    np.testing.assert_allclose(errors, EXPECTED[1], rtol=1e-6)
    assert r_squared == pytest.approx(EXPECTED[2])
