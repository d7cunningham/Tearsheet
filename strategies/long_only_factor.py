"""LongBiasedFactorModel, v3: a four-factor long-only equity strategy, ported from QuantConnect.

Pipeline: universe (S&P 500 of the day) -> 4 factor z-scores -> Ridge alpha forecast -> CVXPY QP
with 3 guardrails -> trade. The code follows the QuantConnect original (main.py) step by step, with
the same constants, names and fallbacks. Only the data calls are Tearsheet's.

Exposure config: edit the constants to change the book shape.
  Full long (current): LONG_TARGET=1.00, SHORT_TARGET=0.00
  130/30:              LONG_TARGET=1.30, SHORT_TARGET=0.30 (also raise max leverage in Settings)
The short sleeve and beta neutrality are wired but dormant while SHORT_TARGET == 0.

What differs from QuantConnect, because only free data is available:
- Universe: the S&P 500 of each day instead of the 2,000 largest US stocks, so it holds large
  companies rather than small and mid-sized ones. Free data lacks most companies that were taken
  over, so about one in six past members is left out and some survivorship bias remains.
- Value (PE): trailing earnings yield, net income / market value, instead of 1 / forward P/E.
  There are no free analyst forecasts.
- EPS growth: net income per share against a year earlier, instead of Morningstar's diluted EPS
  growth. FCF yield and net margin come from SEC filings, each usable the day after it was filed.
- Timing: QuantConnect trades 30 minutes after the first open of the month. Here the decision is
  made at the first close of the month and fills at the next open.
- Prices: history is rescaled on every bar, so the training label reads both prices from today's
  history instead of storing past prices (see _grow_training_set).
"""

import cvxpy as cp
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from tearsheet.engine.strategy import BarData, Portfolio, Strategy

SPY = "SPY"


class LongBiasedFactorModel(Strategy):
    # SPY is the market proxy for the CAPM regression. It is never traded.
    universe = [SPY, "sp500"]
    fundamentals = [
        "market_cap", "shares_outstanding", "net_income", "revenue", "operating_cash_flow", "capex",
    ]  # fmt: skip
    schedule = "monthly"
    warmup = 262  # lookback + 10, as the original's history call

    # ---- Exposure & risk configuration ------------------------------------
    LONG_TARGET = 1.00  # total weight allocated to long positions
    SHORT_TARGET = 0.00  # total weight allocated to shorts (0 == full long)
    BETA_NEUTRAL = False  # force net market beta to 0 (only valid once SHORT_TARGET > 0)
    NAME_CAP = 0.03  # max weight any single name may take (0.03 -> >=34 holdings)
    BETA_CAP = 1.25  # HARD max portfolio-weighted beta (does not relax; see optimize)
    RISK_AVERSION = 1.0  # inverse-vol sizing strength; var is normalized so this is ~O(1)
    DIAGNOSTIC = False  # print the original's per-month diagnostic line

    # Values the walk-forward analysis chooses from.
    grid = {"RISK_AVERSION": [0.5, 1.0, 2.0], "NAME_CAP": [0.03, 0.05]}

    def initialize(self) -> None:
        # Fixed alpha=100: CV is unreliable because rows within a month are correlated.
        self.model = Ridge(alpha=100.0)
        self.is_fit = False
        self.train_x: list[list[float]] = []  # feature rows
        self.train_y: list[float] = []  # realized forward returns
        # label_lag=2 -> ~2-month forward return label (slow factors need time to pay off).
        self.label_lag = 2
        self.snaps: list[dict] = []
        self.lookback = 252  # daily bars needed for 12-1 momentum
        self.idio_window = 60  # days for CAPM regression (beta + idio vol)
        self.n_candidates = 50  # top-N names passed to the optimizer

    # ======================================================================
    #  fundamental_selection: universe filter + fundamental capture
    # ======================================================================
    def fundamental_selection(self, data: BarData) -> dict[str, tuple[float, ...]]:
        """Members of the index on this day with price > 5, market cap > 0 and dollar volume >
        1e6. Returns {ticker: (fcf_yield, earnings_yield, eps_growth, net_margin)}."""
        now = data.current
        price, cap = now("close"), now("market_cap")
        ok = (now("sp500_member") > 0) & (price > 5) & (cap > 0) & (price * now("volume") > 1e6)
        names = [t for t in ok[ok].index if t != SPY]

        income = now("net_income")[names]
        shares = now("shares_outstanding")[names]
        # Net income per share a year ago, from the same window so splits line up.
        column = [data.tickers.index(t) for t in names]
        income_ago = data.array("net_income", self.lookback + 1)[0][column]
        shares_ago = data.array("shares_outstanding", self.lookback + 1)[0][column]
        with np.errstate(divide="ignore", invalid="ignore"):
            eps, eps_ago = income / shares, income_ago / shares_ago
            fcf_yield = (now("operating_cash_flow")[names] - now("capex")[names]) / cap[names]
            earnings_yield = income / cap[names]
            eps_growth = (eps - eps_ago) / np.abs(eps_ago)
            net_margin = income / now("revenue")[names]
        return {
            t: tuple(float(x) for x in row)
            for t, row in zip(
                names,
                np.column_stack([fcf_yield, earnings_yield, eps_growth, net_margin]),
                strict=True,
            )
        }

    # ======================================================================
    #  _features_for: 5 raw factor values + risk meta for one stock
    # ======================================================================
    def _features_for(self, sym, p, mkt_ret, fund_data):
        # p = this stock's daily closes (oldest->newest); mkt_ret = SPY's last 60 returns
        if len(p) < self.lookback:
            return None, "short_history"

        # FACTOR 1: Momentum, price ~1mo ago vs ~12mo ago (skips the noisy last month).
        momentum = p[-21] / p[-252] - 1.0
        if not np.isfinite(momentum):
            return None, "momentum_bad"
        if sym not in fund_data:
            return None, "no_fundamental"
        fcf_yield, earnings_yield, eps_growth, net_margin = fund_data[sym]

        # FACTOR 2: Value (PE), earnings yield (higher = cheaper). Loss-makers get NaN.
        value_pe = earnings_yield if np.isfinite(earnings_yield) and earnings_yield > 0 else np.nan
        # FACTOR 3: Value (FCF), free-cash-flow yield (higher = cheaper).
        value_fcf = fcf_yield
        # FACTOR 4: EPS growth. NaN -> z=0 (neutral).

        # SOFT QUALITY GATE: "junk" = loss-making on BOTH a cash and an accrual basis.
        cash_positive = np.isfinite(fcf_yield) and fcf_yield > 0
        accrual_positive = np.isfinite(net_margin) and net_margin > 0
        is_junk = not (cash_positive or accrual_positive)

        # BETA + IDIO VOL + TOTAL VAR from a 60-day CAPM regression vs SPY.
        stock_ret = np.diff(p[-self.idio_window - 1 :]) / p[-self.idio_window - 1 : -1]
        if len(stock_ret) != len(mkt_ret):
            return None, "len_mismatch"
        if np.var(mkt_ret) == 0:
            return None, "mkt_var0"
        beta, intercept = np.polyfit(mkt_ret, stock_ret, 1)
        if not np.isfinite(beta):
            return None, "beta_bad"
        residuals = stock_ret - (beta * mkt_ret + intercept)
        idio_vol = -float(np.std(residuals))  # negated: lower vol scores higher
        total_var = float(np.var(stock_ret))  # diagonal risk term for the QP

        meta = {"beta": float(beta), "var": total_var, "junk": bool(is_junk)}
        return [float(momentum), value_pe, value_fcf, eps_growth, idio_vol], meta

    # ======================================================================
    #  optimize: CVXPY QP; returns weight vector or None if infeasible.
    # ======================================================================
    def optimize(self, alpha, beta, var):
        n = len(alpha)
        wl = cp.Variable(n, nonneg=True)  # long weights, forced >= 0
        constraints = [cp.sum(wl) == self.LONG_TARGET, wl <= self.NAME_CAP]
        w = wl

        if self.SHORT_TARGET > 0:  # ---- dormant until shorts are enabled ----
            ws = cp.Variable(n, nonneg=True)
            w = wl - ws
            constraints += [cp.sum(ws) == self.SHORT_TARGET, ws <= self.NAME_CAP]
            if self.BETA_NEUTRAL:
                constraints.append(beta @ w == 0)

        # HARD beta cap (does not relax) and the inverse-vol risk penalty.
        constraints.append(beta @ w <= self.BETA_CAP)
        var_n = var / (float(np.mean(var)) + 1e-12)
        risk = cp.sum(cp.multiply(var_n, cp.square(w)))
        prob = cp.Problem(cp.Maximize(alpha @ w - self.RISK_AVERSION * risk), constraints)
        prob.solve()
        if w.value is not None and prob.status in ("optimal", "optimal_inaccurate"):
            return np.asarray(w.value).flatten()
        return None

    # ======================================================================
    #  rebalance: the core loop, run monthly
    # ======================================================================
    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        min_names = (self.n_candidates * 2 if self.SHORT_TARGET > 0 else self.n_candidates) // 2
        fund_data = self.fundamental_selection(data)
        if len(fund_data) < min_names:
            return

        # ffill sporadic gaps BEFORE dropping columns; names with leading NaNs are dropped.
        closes = data.history("close", self.lookback + 10)[[*fund_data, SPY]]
        closes = closes.ffill().dropna(axis=1)
        if SPY not in closes.columns:
            return
        spy_p = closes[SPY].to_numpy()
        mkt_ret = np.diff(spy_p[-self.idio_window - 1 :]) / spy_p[-self.idio_window - 1 : -1]

        reasons: dict[str, int] = {}
        raw, betas, varis, junk = {}, {}, {}, {}
        for sym in closes.columns:
            if sym == SPY:
                continue
            feats, meta = self._features_for(sym, closes[sym].to_numpy(), mkt_ret, fund_data)
            if feats is None:
                reasons[meta] = reasons.get(meta, 0) + 1
                continue
            raw[sym] = feats
            betas[sym], varis[sym], junk[sym] = meta["beta"], meta["var"], meta["junk"]

        if self.DIAGNOSTIC:
            print(
                f"DIAGNOSTIC {data.date:%Y-%m-%d} cols={closes.shape[1]} fund={len(fund_data)} "
                f"raw={len(raw)} junk={sum(junk.values())} reasons={reasons}"
            )
        if len(raw) < min_names:
            return

        # ---- Z-score globally; NaN fundamentals -> 0; average the two value cols ----
        names = list(raw)
        feat_mat = np.array([raw[s] for s in names])
        with np.errstate(invalid="ignore"):
            mu = np.nanmean(feat_mat, axis=0)
            sd = np.nanstd(feat_mat, axis=0) + 1e-9
        z = np.nan_to_num((feat_mat - mu) / sd, nan=0.0, posinf=0.0, neginf=0.0)
        z_value = (z[:, 1] + z[:, 2]) / 2.0
        z_final = np.column_stack([z[:, 0], z_value, z[:, 3], z[:, 4]])
        zscores = {s: list(z_final[i]) for i, s in enumerate(names)}

        self._grow_training_set(closes, zscores)

        # ---- Predict alpha: Ridge once trained, else equal-weight composite ----
        if len(self.train_x) >= 200:
            self.model.fit(np.array(self.train_x), np.array(self.train_y))
            self.is_fit = True
            alpha_all = dict(zip(names, self.model.predict(z_final), strict=True))
        else:
            alpha_all = {s: float(np.mean(zscores[s])) for s in names}

        self.snaps.append({"date": data.date, "z": zscores})
        self.snaps = self.snaps[-(self.label_lag + 1) :]

        # ---- Select candidates and optimize ----
        eligible = [s for s in names if not junk[s]]
        if len(eligible) < min_names:
            return  # junk-heavy month: hold current book
        ranked = sorted(eligible, key=lambda s: alpha_all[s], reverse=True)
        if self.SHORT_TARGET > 0:
            cands = ranked[: self.n_candidates] + ranked[-self.n_candidates :]
        else:
            cands = ranked[: self.n_candidates]
        a_vec = np.array([alpha_all[s] for s in cands])
        b_vec = np.array([betas[s] for s in cands])
        v_vec = np.array([varis[s] for s in cands])

        w = self.optimize(a_vec, b_vec, v_vec)
        if w is None:  # beta cap infeasible -> beta-filtered equal-weight
            longs = [s for s in ranked[: self.n_candidates] if betas[s] <= self.BETA_CAP]
            if len(longs) < 10:
                longs = ranked[: self.n_candidates]
            cands = longs
            w = np.array([self.LONG_TARGET / len(longs)] * len(longs))
            print(f"{data.date:%Y-%m-%d} optimizer infeasible -> equal-weight (n={len(longs)})")

        # set_weights sells anything no longer targeted, like liquidate + set_holdings.
        portfolio.set_weights({cands[i]: w[i] for i in range(len(cands)) if abs(w[i]) > 1e-4})

        # coefs order: [momentum, value_composite, eps_growth, idio_vol]
        if self.is_fit:
            print(f"{data.date:%Y-%m-%d} coefs={np.round(self.model.coef_, 4).tolist()}")

    def _grow_training_set(self, closes: pd.DataFrame, zscores: dict) -> None:
        """Pair the z-scores from label_lag rebalances ago with the return realized since.

        The original stores past prices. Here past prices are rescaled for dividends on every
        bar, so both prices are read from today's history instead.
        """
        if len(self.snaps) < self.label_lag:
            return
        past = self.snaps[-self.label_lag]
        known = [s for s in past["z"] if s in zscores]
        prices = closes.loc[past["date"] :, known]
        if prices.empty:
            return
        panel = prices.iloc[-1] / prices.iloc[0] - 1.0
        panel_mean = float(panel.mean())  # the period's market move
        rel = panel - panel_mean
        # Winsorize at ±2σ so extreme spreads don't dominate the fit.
        clip = 2.0 * float(rel.std(ddof=0)) if len(rel) > 1 else float("inf")
        for s, r in rel.items():
            self.train_x.append(past["z"][s])
            self.train_y.append(max(-clip, min(clip, float(r))))

        # As in the original: 50 names x 24 months. With ~450 names a month, this keeps under
        # three months of rows, not 24. Raise it to train on the longer window.
        max_obs = 50 * 24
        self.train_x = self.train_x[-max_obs:]
        self.train_y = self.train_y[-max_obs:]
