export const TEMPLATES = {
  rebalance: {
    label: "Rebalance on a schedule",
    detail: "Decides day by day, week by week or month by month. Can use the current portfolio.",
    source: `"""Describe the idea here."""

from tearsheet.engine.strategy import BarData, Portfolio, Strategy


class NAME(Strategy):
    universe = ["SPY", "TLT"]
    schedule = "monthly"
    warmup = 252

    lookback = 126
    grid = {"lookback": [63, 126, 252]}

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        close = data.history("close", self.lookback + 1)
        momentum = close.iloc[-1] / close.iloc[0] - 1
        portfolio.set_weights({momentum.idxmax(): 1.0})
`,
  },
  signal: {
    label: "Follow a signal",
    detail: "Works out every day's target weights in one go. Faster, for simple rules.",
    source: `"""Describe the idea here."""

import pandas as pd

from tearsheet.engine.strategy import SignalData, SignalStrategy


class NAME(SignalStrategy):
    universe = ["SPY"]
    warmup = 200

    window = 200
    grid = {"window": [50, 100, 150, 200]}

    def signals(self, data: SignalData) -> pd.DataFrame:
        close = data.close
        return (close > close.rolling(self.window).mean()).astype(float)
`,
  },
};

export type Template = keyof typeof TEMPLATES;

/** "my_idea" becomes "MyIdea". */
export function className(file: string): string {
  return file
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join("");
}

/** "My idea!" becomes "my_idea", as file names only allow a few characters. */
export function fileName(title: string): string {
  return title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^[^a-z]+|_+$/g, "")
    .slice(0, 48);
}

export const fillTemplate = (template: Template, file: string) =>
  TEMPLATES[template].source.replace("NAME", className(file));
