import { useCallback, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router";

import {
  buildCompany,
  type Company,
  type CompanyNotes,
  deleteCompany,
  explainError,
  fetchCompany,
  isNotFound,
  saveNotes,
  workbookLink,
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, decimal, dollars, money, signedPercent, times } from "../format";
import { JobStatus } from "../JobStatus";
import { Stat, toneOf } from "../parts";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { Filings } from "./Filings";
import { Financials } from "./Financials";
import { Notes } from "./Notes";
import { RatingBadge } from "./Rating";
import { Report } from "./Report";
import { Street } from "./Street";
import { Valuation } from "./Valuation";

const TABS = [
  ["", "Report"],
  ["valuation", "Valuation"],
  ["street", "Street and sentiment"],
  ["financials", "Financials"],
  ["filings", "Filings"],
  ["notes", "Notes"],
] as const;

export function CompanyPage() {
  const { ticker = "" } = useParams();
  // A different company starts afresh, without anything typed for the last one.
  return <Loader key={ticker} ticker={ticker} />;
}

function Loader({ ticker }: { ticker: string }) {
  const [version, setVersion] = useState(0);
  // A new function makes useLoad fetch again once the report exists.
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchCompany(ticker, signal), [ticker, version]));
  if (state.kind === "loading") return <p className="quiet">Loading report…</p>;
  if (state.kind === "failed") {
    if (isNotFound(state.error)) return <NoReport ticker={ticker} onBuilt={() => setVersion((old) => old + 1)} />;
    return (
      <>
        <h1>Can't load this report</h1>
        <p className="lede">
          <Link to="/research">All reports</Link>
        </p>
      </>
    );
  }
  return <CompanyView loaded={state.data} />;
}

/** The search box leads to companies that may not have a report yet. */
function NoReport({ ticker, onBuilt }: { ticker: string; onBuilt: () => void }) {
  const run = useJob();
  return (
    <>
      <h1>No report on {ticker} yet</h1>
      <p className="lede">It takes a minute or so, because it also downloads similar companies.</p>
      <div className="actions spaced">
        <button
          type="button"
          className="button primary"
          disabled={run.busy}
          onClick={() => void run.start(() => buildCompany(ticker), onBuilt)}
        >
          Create report
        </button>
        <Link to="/research">All reports</Link>
      </div>
      <JobStatus run={run} />
    </>
  );
}

/** What the tabs share. */
export interface TabProps {
  company: Company;
  /** Build the report again, with other peers or with fund holdings. */
  rebuild: (options?: { peers?: string[]; holdings?: boolean }) => void;
  busy: boolean;
  save: (changes: Partial<CompanyNotes>) => Promise<void>;
}

function CompanyView({ loaded }: { loaded: Company }) {
  const [company, setCompany] = useState(loaded);
  const [problem, setProblem] = useState<string | null>(null);
  const navigate = useNavigate();
  const run = useJob();
  const { tab = "" } = useParams();
  const { ticker, snapshot, street } = company;
  const rating = company.rating?.reason === null ? company.rating : null;

  const rebuild: TabProps["rebuild"] = (options) => {
    setProblem(null);
    void run.start(
      () => buildCompany(ticker, options),
      () => fetchCompany(ticker).then(setCompany, (error: unknown) => setProblem(explainError(error))),
    );
  };
  const save: TabProps["save"] = async (changes) => {
    const { thesis, catalysts, risks, assumptions } = { ...company.notes, ...changes };
    const notes = await saveNotes(ticker, { thesis, catalysts, risks, assumptions });
    setCompany((current) => ({ ...current, notes }));
  };
  const shared: TabProps = { company, rebuild, busy: run.busy, save };

  return (
    <article className="report">
      <header className="quote">
        <div className="section-head">
          <div>
            <p className="crumb">
              <Link to="/research">Research</Link>
            </p>
            <h1>
              {company.name} <span className="quiet">{ticker}</span>
            </h1>
            <p className="quiet">{[snapshot.sector, snapshot.industry, snapshot.exchange].filter(Boolean).join(", ")}</p>
          </div>
          <div className="actions">
            <button type="button" className="button" onClick={() => rebuild()} disabled={run.busy}>
              Refresh
            </button>
            <a className="button primary" href={workbookLink(ticker)} download>
              Export to Excel
            </a>
            <DeleteButton
              name={`report on ${ticker}`}
              onDelete={() => deleteCompany(ticker)}
              onDeleted={() => navigate("/research")}
            />
          </div>
        </div>
        <p className="hero">
          {dollars(snapshot.price, 2)} {rating && <RatingBadge rating={rating.rating} />}
        </p>
        <p className="hero-detail">
          <strong className={toneOf(snapshot.return_year)}>{signedPercent(snapshot.return_year)}</strong> over the past
          year with dividends. SPY returned {signedPercent(snapshot.market_return_year)}. Close of{" "}
          {day(snapshot.price_date)}.
        </p>
        {rating && (
          <dl className="stats">
            <Stat name="12-month target" value={dollars(rating.target)}>
              Estimates {dollars(rating.low)} to {dollars(rating.high)}
            </Stat>
            <Stat name="Upside" value={signedPercent(rating.upside, 0)} tone={toneOf(rating.upside)}>
              {signedPercent(rating.expected_return, 0)} with dividends
            </Stat>
            <Stat name="Rating score" value={decimal(rating.score, 1)}>
              Out of 100
            </Stat>
            <Stat name="Wall Street target" value={street?.target ? dollars(street.target) : "–"}>
              {street?.target ? `Average of ${street.analysts}` : "No analysts listed"}
            </Stat>
            <Stat name="Market value" value={money(snapshot.multiples.market_cap)} />
            <Stat name="P/E" value={times(snapshot.multiples.pe)} />
          </dl>
        )}
        <JobStatus run={run} />
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
      </header>

      <nav className="tabs" aria-label="Report">
        {TABS.map(([path, name]) => (
          <NavLink key={name} to={`/research/${ticker}${path && `/${path}`}`} end>
            {name}
          </NavLink>
        ))}
      </nav>

      {tab === "" && <Report {...shared} />}
      {tab === "valuation" && <Valuation {...shared} />}
      {tab === "street" && <Street {...shared} />}
      {tab === "financials" && <Financials company={company} />}
      {tab === "filings" && <Filings {...shared} />}
      {/* Only hidden, so that unsaved text survives a look at another tab. */}
      <div hidden={tab !== "notes"}>
        <Notes {...shared} />
      </div>
      {!TABS.some(([path]) => path === tab) && <p className="note">There is no such part of the report.</p>}
      <p className="note">
        Made on {day(company.created)} from public data by fixed rules. AI only reads the news and writes the reasons. This isn't investment
        advice. On past data, the rating described companies but didn't predict their returns.
      </p>
    </article>
  );
}
