"""Hold SPY while it trades above its 200-day average, otherwise hold cash."""

import pandas as pd

from tearsheet.engine.strategy import SignalData, SignalStrategy


class TrendSpy(SignalStrategy):
    universe = ["SPY"]
    warmup = 250

    window = 200
    grid = {"window": [50, 100, 150, 200, 250]}

    def signals(self, data: SignalData) -> pd.DataFrame:
        close = data.close
        return (close > close.rolling(self.window).mean()).astype(float)
