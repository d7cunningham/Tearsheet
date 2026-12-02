"""Companies whose SEC history is split across several company numbers (CIKs).

When a company reorganises under a new parent, the SEC gives the new entity its own number and
points the ticker at it. Years of filings stay under the old number. The SEC publishes no
machine-readable link between the two, so known cases are listed here. Each was checked on
2026-12-02: the old entity's filings stop where the new one's start.
"""

import pandas as pd

# Current company number: earlier numbers, most recent first.
PREDECESSORS: dict[int, tuple[int, ...]] = {
    2115436: (34088,),  # ExxonMobil Holdings, from Exxon Mobil Corp, 2026
    2012383: (1364742,),  # BlackRock, 2024
    1744489: (1001039,),  # Walt Disney, 2019
    1739940: (701221,),  # Cigna, 2018
    1730168: (1649338, 1441634),  # Broadcom Inc, from Broadcom Ltd, 2018, and Avago, 2016
    1652044: (1288776,),  # Alphabet, from Google, 2015
    1613103: (64670,),  # Medtronic plc, from Medtronic Inc, 2015
}


def join_histories(histories: list[pd.DataFrame]) -> pd.DataFrame:
    """Combine one company's facts, given newest entity first.

    An old entity can keep filing as a subsidiary, so its facts only count until the day its
    successor first filed.
    """
    joined = histories[0]
    for earlier in histories[1:]:
        before = earlier[earlier["filed"] < joined["filed"].min()]
        joined = pd.concat([before, joined], ignore_index=True)
    return joined
