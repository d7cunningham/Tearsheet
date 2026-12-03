"""Public attention to consumer companies. Experimental.

How often a company's Wikipedia article is read says something about public interest in it, though
not whether that interest is friendly. It is only used for companies that sell to consumers.
"""

from datetime import date

import pandas as pd

from tearsheet.data.wikimedia import WikimediaClient

VIEWS = "score/views"

_MONTHS = 3
_LEAST_VIEWS = 1_000
_PUBLISHED_AFTER = pd.Timedelta(days=5)


def views_frame(ticker: str, article: str, views: pd.Series) -> pd.DataFrame:
    """Lay out one article's monthly views as rows."""
    return pd.DataFrame(
        {
            "ticker": ticker,
            "article": article,
            "month": pd.DatetimeIndex(views.index).as_unit("s"),
            "views": views.to_numpy(),
        }
    )


def attention_change(views: pd.Series, as_of: date) -> float | None:
    """Return the change in views over the latest three months against a year earlier.

    `views` is indexed by the first day of each month. The same months are compared, because many
    articles have seasons. A month counts once it has been over for a few days.
    """
    known = pd.Timestamp(as_of) - _PUBLISHED_AFTER
    last = known.to_period("M") - 1
    table = pd.Series(views.to_numpy(), index=pd.DatetimeIndex(views.index).to_period("M"))
    recent = table.reindex([last - i for i in range(_MONTHS)])
    before = table.reindex([last - 12 - i for i in range(_MONTHS)])
    if recent.isna().any() or before.isna().any() or before.min() < _LEAST_VIEWS:
        return None  # Too few readers, or the article had another title.
    return float(recent.sum() / before.sum() - 1)


def fetch_views(client: WikimediaClient, article: str, today: date) -> pd.Series:
    """Return an article's monthly views, oldest first."""
    views = client.views(article, today)
    return pd.Series(
        list(views.values()), index=pd.to_datetime(list(views)), dtype=float
    ).sort_index()
