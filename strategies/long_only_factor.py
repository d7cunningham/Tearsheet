"""A port of the long-only factor model built on QuantConnect (LongOnlyFactorModel, v3).

Each month it scores the S&P 500 members of that day on four factors, predicts each one's return
relative to the others with a ridge regression, and sizes the 50 best with an optimizer that caps
each holding at 3% and the portfolio's beta at 1.25.

Differences from the QuantConnect version, because only free data is available:

- It picks from the S&P 500 of each month instead of the 2,000 largest US stocks, so it holds
  large companies rather than small and mid-sized ones. Prices are missing for 129 of the 750
  companies that were members since 2015, mostly ones that were taken over, so some
  survivorship bias remains.
- Value uses trailing earnings (net income over market value) instead of analysts' forward
  earnings, and earnings growth is net income per share against a year earlier.
- Financials come from SEC filings, each usable from the day after it was filed.
- The regression and the optimizer are written out in numpy, since scikit-learn and CVXPY are
  not installed. They give the same answers.
"""

import numpy as np
import numpy.typing as npt
import pandas as pd

from tearsheet.engine.strategy import BarData, Portfolio, Strategy

Vector = npt.NDArray[np.float64]

# Every company in the S&P 500 at some point since 2015 with prices and SEC financials stored.
# Membership on each day comes from the field sp500_member, so none is picked before it joined.
SP500 = """
    A AA AAL AAP AAPL ABBV ABNB ABT ACGL ACN ADBE ADI ADM ADP ADSK ADT AEE AEP AES AFL AIG AIV
    AIZ AJG AKAM ALB ALGN ALK ALL ALLE AMAT AMCR AMD AME AMG AMGN AMP AMT AMTM AMZN AN ANET AON
    AOS APA APC APD APH APO APP APTV ARE ARES ATI ATO AVGO AVY AWK AXON AXP AYI AZO BA BAC BALL
    BAX BBWI BBY BDX BE BEN BF-B BG BHF BIIB BIO BKNG BKR BLDR BLK BMY BNY BR BRK-B BRO BSX BWA
    BX BXP C CAG CAH CARR CASY CAT CB CBOE CBRE CCI CCL CDNS CDW CE CEG CF CFG CHD CHRW CHTR CI
    CIEN CINF CL CLX CMCSA CME CMG CMI CMS CNC CNP CNX COF COHR COIN COO COP COR COST COTY CPAY
    CPB CPRI CPRT CPT CRH CRL CRM CRWD CSCO CSGP CSX CTAS CTSH CTVA CVNA CVS CVX D DAL DASH DD
    DDOG DE DECK DELL DG DGX DHI DHR DIS DLR DLTR DOC DOV DOW DPZ DRI DTE DUK DVA DVN DXC DXCM
    EBAY ECHO ECL ED EFX EG EIX EL ELV EME EMN EMR ENPH EOG EPAM EQIX EQT ERIE ES ESS ETN ETR
    ETSY EVRG EW EXC EXE EXPD EXPE EXR F FANG FAST FCX FDS FDX FDXF FE FERG FFIV FICO FIS FISV
    FITB FIX FLEX FLR FLS FMC FOSL FOX FOXA FRT FSLR FTI FTNT FTV GD GDDY GE GEHC GEN GEV GILD
    GIS GL GLW GM GME GNRC GNW GOOG GOOGL GPC GPN GRMN GS GWW HAL HAS HBAN HCA HD HIG HII HLT
    HOG HON HONA HOOD HP HPE HPQ HRB HRL HSIC HST HSY HUBB HUM HWM IBKR IBM ICE IDXX IEX IFF
    ILMN INCY INTC INTU INVH IP IPGP IQV IR IRM ISRG IT ITW IVZ J JBHT JBL JCI JEF JKHY JNJ JPM
    KDP KEY KEYS KHC KIM KKR KLAC KMB KMI KMX KO KR KSS L LDOS LEN LH LHX LII LIN LITE LKQ LLY
    LMT LNC LNT LOW LRCX LULU LUMN LUV LVS LW LYB LYV M MA MAA MAC MAR MAS MAT MBC MCD MCHP MCK
    MCO MDLZ MDT MET META MGM MHK MKC MKTX MLM MMM MNST MO MOH MOS MPC MPWR MRK MRNA MRSH MRVL
    MS MSCI MSFT MSI MTB MTCH MTD MU MUR NAVI NBR NCLH NDAQ NDSN NE NEE NEM NFLX NI NKE NKTR NOC
    NOV NOW NRG NSC NTAP NTRS NUE NVDA NVR NWL NWS NWSA NXPI O ODFL OGN OI OKE OKTA OMC ON ORCL
    ORLY OTIS OXY P PANW PAYC PAYX PBI PCAR PCG PEG PENN PEP PFE PFG PG PGR PH PHM PKG PLD PLTR
    PM PNC PNR PNW PODD POM POOL PPG PPL PRGO PRU PSA PSX PTC PVH PWR PYPL Q QCOM R RCL RDDT REG
    REGN RF RHI RIG RJF RL RMD ROK ROL ROP ROST RRC RSG RTX RVTY SBAC SBUX SCHW SE SEDG SHW SIG
    SJM SKYD SLB SLG SMCI SNA SNDK SNPS SO SOLS SOLV SPG SPGI SRE STE STI STLD STT STX STZ SW
    SWK SWKS SYF SYK SYY T TAP TDC TDG TDY TE TECH TEL TER TFC TFX TGT THC TJX TKO TMO TMUS TPL
    TPR TRGP TRIP TRMB TROW TRV TSCO TSLA TSN TT TTD TTWO TWLO TXN TXT TYL UA UAA UAL UBER UDR
    UHS ULTA UNH UNM UNP UPS URBN URI USB V VEEV VFC VICI VLO VLTO VMC VMRK VNO VNT VRSK VRSN
    VRT VRTX VST VTR VTRS VYLR VZ WAB WAT WDAY WDC WEC WELL WFC WHR WM WMB WMT WRB WSM WST WTW
    WU WY WYNN XEL XOM XRAY XRX XYL XYZ YUM ZBH ZBRA ZION ZTS
""".split()


class LongOnlyFactorModel(Strategy):
    universe = ["SPY", *SP500]
    fundamentals = [
        "sp500_member", "market_cap", "shares_outstanding", "net_income", "revenue",
        "operating_cash_flow", "capex",
    ]  # fmt: skip
    schedule = "monthly"
    warmup = 262

    name_cap = 0.03  # Largest weight in one company.
    beta_cap = 1.25  # Largest beta of the portfolio. It never relaxes.
    risk_aversion = 1.0  # How strongly calmer companies get more weight.
    candidates = 50  # Companies passed to the optimizer.
    ridge_alpha = 100.0
    label_lag = 2  # Months between the scores and the return they are trained on.
    max_rows = 1200  # Training rows kept, the newest first.
    grid = {"risk_aversion": [0.5, 1.0, 2.0], "name_cap": [0.03, 0.05]}

    lookback = 252
    idio_window = 60
    min_rows = 200

    def initialize(self) -> None:
        self.train_x: list[Vector] = []
        self.train_y: list[float] = []
        self.snaps: list[tuple[pd.Timestamp, dict[str, Vector]]] = []

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        min_names = self.candidates // 2
        close = data.history("close", self.lookback + 10).ffill()
        now = data.current
        price, volume = now("close"), now("volume")
        listed = (
            (now("sp500_member") > 0)
            & (price > 5)
            & (price * volume > 1e6)
            & (now("market_cap") > 0)
            & close.notna().all()
        )
        names = [t for t in close.columns[listed.to_numpy()] if t != "SPY"]
        if len(names) < min_names:
            return

        p = close[names].to_numpy()
        spy = close["SPY"].to_numpy()
        stock_ret = p[-self.idio_window :] / p[-self.idio_window - 1 : -1] - 1
        market_ret = spy[-self.idio_window :] / spy[-self.idio_window - 1 : -1] - 1
        beta, idio_vol, variance = _capm(stock_ret, market_ret)

        def item(name: str) -> Vector:
            return now(name)[names].to_numpy()

        cap, net_income = item("market_cap"), item("net_income")
        year_ago = data.array("net_income", self.lookback + 1)[0]
        shares_ago = data.array("shares_outstanding", self.lookback + 1)[0]
        column = [data.tickers.index(t) for t in names]
        eps_now = net_income / item("shares_outstanding")
        eps_ago = (year_ago / shares_ago)[column]
        with np.errstate(divide="ignore", invalid="ignore"):
            raw = np.column_stack(
                [
                    p[-21] / p[-252] - 1,
                    np.where(net_income > 0, net_income / cap, np.nan),
                    (item("operating_cash_flow") - item("capex")) / cap,
                    (eps_now - eps_ago) / np.abs(eps_ago),
                    -idio_vol,
                ]
            )
            fcf_yield, margin = raw[:, 2], net_income / item("revenue")
        junk = ~((fcf_yield > 0) | (margin > 0))  # Losing money on both a cash and accrual basis.

        raw[~np.isfinite(raw)] = np.nan
        z = np.nan_to_num((raw - np.nanmean(raw, axis=0)) / (np.nanstd(raw, axis=0) + 1e-9))
        z = np.column_stack([z[:, 0], (z[:, 1] + z[:, 2]) / 2, z[:, 3], z[:, 4]])
        scores = dict(zip(names, z, strict=True))

        self._learn(close, scores)
        if len(self.train_x) >= self.min_rows:
            coef, intercept = _ridge(
                np.array(self.train_x), np.array(self.train_y), self.ridge_alpha
            )
            alpha = z @ coef + intercept
        else:
            alpha = z.mean(axis=1)
        self.snaps = [*self.snaps, (data.date, scores)][-(self.label_lag + 1) :]

        eligible = np.flatnonzero(~junk)
        if len(eligible) < min_names:
            return
        best = eligible[np.argsort(-alpha[eligible], kind="stable")][: self.candidates]
        weights = _optimize(
            alpha[best], beta[best], variance[best], self.name_cap, self.beta_cap,
            self.risk_aversion,
        )  # fmt: skip
        if weights is None:  # The beta cap can't be met: hold the best low-beta ones equally.
            calm = best[beta[best] <= self.beta_cap]
            best = calm if len(calm) >= 10 else best
            weights = np.full(len(best), 1 / len(best))
        portfolio.set_weights(
            {names[i]: w for i, w in zip(best, weights, strict=True) if abs(w) > 1e-4}
        )

    def _learn(self, close: pd.DataFrame, scores: dict[str, Vector]) -> None:
        """Pair the scores from `label_lag` months ago with each company's return since."""
        if len(self.snaps) < self.label_lag:
            return
        then, past = self.snaps[-self.label_lag]
        known = [t for t in past if t in scores]
        returns = close.loc[then:, known].iloc[[0, -1]].to_numpy()
        relative = returns[1] / returns[0] - 1
        relative -= relative.mean()  # Most of a return is the market. Keep only the spread.
        clip = 2 * relative.std() if len(relative) > 1 else np.inf
        self.train_x += [past[t] for t in known]
        self.train_y += np.clip(relative, -clip, clip).tolist()
        self.train_x, self.train_y = self.train_x[-self.max_rows :], self.train_y[-self.max_rows :]


def _capm(stock: Vector, market: Vector) -> tuple[Vector, Vector, Vector]:
    """Regress each column on the market. Returns beta, residual volatility and variance."""
    m = market - market.mean()
    s = stock - stock.mean(axis=0)
    beta = m @ s / (m @ m)
    residuals = s - np.outer(m, beta)
    return beta, residuals.std(axis=0), stock.var(axis=0)


def _ridge(x: Vector, y: Vector, penalty: float) -> tuple[Vector, float]:
    """Fit a ridge regression with an intercept, as scikit-learn's Ridge does."""
    x_mean, y_mean = x.mean(axis=0), y.mean()
    centred = x - x_mean
    coef = np.linalg.solve(
        centred.T @ centred + penalty * np.eye(x.shape[1]), centred.T @ (y - y_mean)
    )
    return coef, float(y_mean - x_mean @ coef)


def _optimize(
    alpha: Vector, beta: Vector, var: Vector, cap: float, beta_cap: float, risk_aversion: float
) -> Vector | None:
    """Maximise alpha·w - risk_aversion·Σ var·w² with weights from 0 to `cap` that add up to 1
    and a beta of at most `beta_cap`. Returns None if no weights meet the limits.

    The answer is w = clip((alpha - mu - nu·beta) / (2·risk_aversion·var), 0, cap), with mu
    chosen so the weights add up to 1 and nu, the price of the beta cap, as small as allowed.
    """
    if len(alpha) * cap < 1:
        return None
    lowest = np.sort(beta)
    full = int(1 / cap)
    least_beta = cap * lowest[:full].sum() + (1 - cap * full) * lowest[min(full, len(beta) - 1)]
    if least_beta > beta_cap + 1e-9:
        return None
    scale = np.maximum(2 * risk_aversion * var / (var.mean() + 1e-12), 1e-12)

    def weights(nu: float) -> Vector:
        score = alpha - nu * beta
        low, high = score.min() - cap * scale.max(), score.max()
        for _ in range(100):
            mu = (low + high) / 2
            if np.clip((score - mu) / scale, 0, cap).sum() > 1:
                low = mu
            else:
                high = mu
        w: Vector = np.clip((score - (low + high) / 2) / scale, 0, cap)
        return w / w.sum()

    w = weights(0.0)
    if beta @ w <= beta_cap:
        return w
    low, high = 0.0, 1.0
    while beta @ weights(high) > beta_cap:
        high *= 2
    for _ in range(100):
        nu = (low + high) / 2
        low, high = (nu, high) if beta @ weights(nu) > beta_cap else (low, nu)
    return weights(high)
