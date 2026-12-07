"""Daily factor returns from the Ken French data library."""

import io
import zipfile

import httpx2
import pandas as pd

from tearsheet.data.errors import ProviderError

BASE_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
DAILY_FILE = "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip"
MONTHLY_FILE = "F-F_Research_Data_5_Factors_2x3_CSV.zip"
MOMENTUM_FILE = "F-F_Momentum_Factor_daily_CSV.zip"

FACTOR_COLUMNS = ["market", "size", "value", "profitability", "investment", "momentum"]
_NAMES = {
    "Mkt-RF": "market",
    "SMB": "size",
    "HML": "value",
    "RMW": "profitability",
    "CMA": "investment",
    "Mom": "momentum",
    "RF": "risk_free",
}


def fetch_factors(transport: httpx2.BaseTransport | None = None) -> pd.DataFrame:
    """Download the five factors, momentum and the risk-free rate.

    Returns fractions, so 0.01 is 1%, with a `date` column. `market` is already in excess of
    the risk-free rate.
    """
    with httpx2.Client(
        base_url=BASE_URL, timeout=60, transport=transport, follow_redirects=True
    ) as http:
        daily, monthly, momentum = (
            parse_table(_download(http, name)) for name in (DAILY_FILE, MONTHLY_FILE, MOMENTUM_FILE)
        )
    factors = daily.drop(columns="risk_free").join(momentum, how="inner").dropna()
    factors["risk_free"] = spread_monthly_rate(
        monthly["risk_free"], pd.DatetimeIndex(factors.index)
    )
    return factors.rename_axis("date").reset_index()


def risk_free_rate(factors: pd.DataFrame | None, dates: pd.DatetimeIndex) -> pd.Series:
    """Return the risk-free return for each date, or zero without factor data.

    The library is published a month or two late, so the last known rate is carried forward.
    """
    if factors is None:
        return pd.Series(0.0, index=dates)
    return factors["risk_free"].reindex(dates, method="ffill").fillna(0.0)


def spread_monthly_rate(monthly: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """Turn monthly rates into daily ones that compound to the same total.

    The daily file has its own rate, but rounded to 0.01% a day, which can be wrong by more
    than 1% a year.
    """
    month = days.to_period("M")
    rate = pd.Series(monthly.to_numpy(), index=pd.DatetimeIndex(monthly.index).to_period("M"))
    count = pd.Series(1, index=month).groupby(level=0).transform("size").to_numpy()
    values = (1 + rate.reindex(month).to_numpy()) ** (1 / count) - 1
    return pd.Series(values, index=days).ffill()


def _download(http: httpx2.Client, name: str) -> str:
    try:
        response = http.get(name)
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            return archive.read(archive.namelist()[0]).decode("latin-1")
    except (httpx2.HTTPError, zipfile.BadZipFile, IndexError) as error:
        raise ProviderError(f"Couldn't download factor data: {name} ({error})") from error


def parse_table(text: str) -> pd.DataFrame:
    """Read the first table in a Ken French file.

    The files have free text before the table and, for monthly data, an annual table after it.
    """
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if line.startswith(",")), None)
    if header is None:
        raise ProviderError("The factor file has an unexpected format")
    rows = [lines[header]]
    for line in lines[header + 1 :]:
        if not line.split(",")[0].strip().isdigit():
            break
        rows.append(line)
    table = pd.read_csv(io.StringIO("\n".join(rows)), index_col=0, skipinitialspace=True)
    stamps = table.index.astype(str)
    pattern = "%Y%m%d" if len(stamps[0]) == 8 else "%Y%m"
    table.index = pd.to_datetime(stamps, format=pattern).astype("datetime64[s]")
    table = table.rename(columns=lambda name: _NAMES.get(name.strip(), name.strip()))
    return table.where(table > -99) / 100  # -99.99 and -999 mean missing.
