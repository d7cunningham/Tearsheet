/** The strategy API, shown beside the editor and offered as completions. */

export interface Entry {
  code: string;
  meaning: string;
}

interface Group {
  title: string;
  /** Names these are called on, for completions. */
  on: string[];
  entries: Entry[];
}

export const REFERENCE: Group[] = [
  {
    title: "Class settings",
    on: [],
    entries: [
      { code: 'universe = ["SPY"]', meaning: "Tickers it can trade" },
      { code: 'schedule = "monthly"', meaning: "Or daily, weekly" },
      { code: "warmup = 200", meaning: "Days of history needed first" },
      { code: 'fundamentals = ["net_income"]', meaning: "SEC data, as known on each day" },
      { code: 'universe = ["sp500"]', meaning: "The S&P 500 as it was on each day, via sp500_member" },
      { code: 'fundamentals = ["sp500_member"]', meaning: "1 on days a ticker was in the S&P 500, else 0" },
      { code: 'grid = {"window": [50, 100]}', meaning: "Values the walk-forward analysis chooses from" },
    ],
  },
  {
    title: "data",
    on: ["data"],
    entries: [
      { code: 'history("close", 200)', meaning: "Last 200 days, one column per ticker" },
      { code: 'current("close")', meaning: "Latest value for each ticker" },
      { code: "tickers", meaning: "The universe" },
      { code: "date", meaning: "Today" },
      { code: "close", meaning: "All closes (SignalStrategy only)" },
      { code: 'field("volume")', meaning: "All values of a field (SignalStrategy only)" },
    ],
  },
  {
    title: "portfolio",
    on: ["portfolio"],
    entries: [
      { code: 'set_weights({"SPY": 1.0})', meaning: "Rebalance everything. Others are sold" },
      { code: 'set_weight("SPY", 0.5)', meaning: "Change one position" },
      { code: 'order("SPY", 10)', meaning: "Buy shares, or sell if negative" },
      { code: 'close("SPY")', meaning: "Sell the whole position" },
      { code: "positions", meaning: "Shares held, by ticker" },
      { code: "weights", meaning: "Share of the account, by ticker" },
      { code: "equity", meaning: "Account value" },
      { code: "cash", meaning: "Uninvested money" },
    ],
  },
];
