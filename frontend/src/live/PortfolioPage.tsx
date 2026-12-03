import { type FormEvent, useCallback, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  addTrade,
  deletePortfolio,
  explainError,
  fetchPortfolio,
  isNotDownloaded,
  isNotFound,
  type PaperPortfolio,
  removeTrade,
  startDownload,
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, dollars, percent, shares, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { ReportBody } from "../report/ReportPage";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function PortfolioPage() {
  const { id = "" } = useParams();
  const state = useLoad(useCallback((signal: AbortSignal) => fetchPortfolio(id, signal), [id]));
  const [changed, setChanged] = useState<PaperPortfolio | null>(null);
  const navigate = useNavigate();
  if (state.kind === "loading") return <p className="quiet">Loading portfolio…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Portfolio not found" : "Can't load this portfolio"}</h1>
        <p className="lede">
          <Link to="/portfolios">All portfolios</Link>
        </p>
      </>
    );
  }
  const portfolio = changed?.id === id ? changed : state.data;
  return (
    <article className="report">
      <header>
        <p className="crumb">
          <Link to="/portfolios">Paper portfolios</Link>
        </p>
        <h1>{portfolio.name}</h1>
        <p className="quiet">Valued at the close of {day(portfolio.as_of)}</p>
        <p className="hero">{dollars(portfolio.equity)}</p>
        <p className="hero-detail">
          <strong className={portfolio.total_return < 0 ? "loss" : "gain"}>
            {signedPercent(portfolio.total_return, 2)}
          </strong>{" "}
          from {dollars(portfolio.initial_cash)}, with {dollars(portfolio.cash)} in cash.
        </p>
      </header>
      <section>
        <h2>New trade</h2>
        <TradeForm portfolio={portfolio} onChange={setChanged} />
      </section>
      <Holdings portfolio={portfolio} />
      <TradeList portfolio={portfolio} onChange={setChanged} />
      {portfolio.report && portfolio.report.activity.trades > 0 && <ReportBody report={portfolio.report} />}
      <section>
        <h2>Delete portfolio</h2>
        <p className="spaced">
          <DeleteButton
            name={`portfolio ${portfolio.name}`}
            onDelete={() => deletePortfolio(id)}
            onDeleted={() => navigate("/portfolios")}
          />
        </p>
      </section>
    </article>
  );
}

interface Props {
  portfolio: PaperPortfolio;
  onChange: (portfolio: PaperPortfolio) => void;
}

function TradeForm({ portfolio, onChange }: Props) {
  const run = useJob();
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [ticker, setTicker] = useState("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(retry = true) {
    setError(null);
    try {
      onChange(await addTrade(portfolio.id, ticker, Number(amount) * (side === "sell" ? -1 : 1), date || null));
      setTicker("");
      setAmount("");
    } catch (problem) {
      // Held tickers are refreshed too, so that all of them end on the same day.
      const tickers = [ticker, portfolio.benchmark, ...portfolio.holdings.map((h) => h.ticker)];
      if (retry && isNotDownloaded(problem)) void run.start(() => startDownload(tickers), () => void submit(false));
      else setError(explainError(problem));
    }
  }

  return (
    <>
      <form
        className="form inline tight"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          void submit();
        }}
      >
        <div className="toggle" role="group" aria-label="Side">
          {(["buy", "sell"] as const).map((option) => (
            <button key={option} type="button" aria-pressed={side === option} onClick={() => setSide(option)}>
              {option === "buy" ? "Buy" : "Sell"}
            </button>
          ))}
        </div>
        <label className="narrow">
          Ticker
          <input value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} required autoComplete="off" />
        </label>
        <label className="narrow">
          Shares
          <input type="number" min="0" step="any" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        </label>
        <label className="narrow">
          Past date, optional
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <button type="submit" className="button primary" disabled={run.busy}>
          {side === "buy" ? "Buy" : "Sell"}
        </button>
      </form>
      <p className="note">
        {date
          ? "This fills at that day's open and is marked as backdated, because it uses hindsight."
          : "This fills at the next market open, so its price isn't known yet."}
      </p>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <JobStatus run={run} />
    </>
  );
}

function Holdings({ portfolio }: { portfolio: PaperPortfolio }) {
  return (
    <section>
      <h2>Holdings</h2>
      {portfolio.holdings.length === 0 ? (
        <p className="note">Only cash so far.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Ticker</th>
                {["Shares", "Price", "Value", "Share of account", "Profit"].map((name) => (
                  <th key={name} scope="col" className="number">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {portfolio.holdings.map((row) => (
                <tr key={row.ticker}>
                  <th scope="row">{row.ticker}</th>
                  <td className="number">{shares(row.shares)}</td>
                  <td className="number">{dollars(row.price, 2)}</td>
                  <td className="number">{dollars(row.value)}</td>
                  <td className="number">{percent(row.weight)}</td>
                  <td className="number">{row.profit === null ? "–" : dollars(row.profit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function TradeList({ portfolio, onChange }: Props) {
  if (portfolio.trades.length === 0) return null;
  return (
    <section>
      <h2>Your trades</h2>
      <div className="scroll tall">
        <table>
          <thead>
            <tr>
              <th scope="col">Trade</th>
              <th scope="col">Filled</th>
              <th scope="col" className="number">
                Opening price
              </th>
              <th scope="col">
                <span className="sr-only">Delete</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {portfolio.trades.map((trade) => {
              const name = `${trade.shares > 0 ? "Buy" : "Sell"} ${shares(Math.abs(trade.shares))} ${trade.ticker}`;
              return (
                <tr key={trade.id}>
                  <th scope="row">{name}</th>
                  <td>
                    {trade.filled ? day(trade.filled) : "At the next open"}
                    {trade.backdated && <span className="quiet"> (backdated)</span>}
                    {trade.part < 1 && (
                      <span className="quiet">
                        {" "}
                        ({percent(trade.part, 0)} filled, {trade.shares > 0 ? "cash" : "shares"} ran out)
                      </span>
                    )}
                  </td>
                  <td className="number">{trade.price === null ? "–" : dollars(trade.price, 2)}</td>
                  <td className="number">
                    <DeleteButton
                      name={name}
                      onDelete={async () => onChange(await removeTrade(portfolio.id, trade.id))}
                      onDeleted={() => undefined}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
