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
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, dollars, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { Business } from "./Business";
import { Filings } from "./Filings";
import { Summary } from "./Summary";
import { Thesis } from "./Thesis";
import { Valuation } from "./Valuation";

const TABS = ["summary", "valuation", "business", "filings", "thesis"] as const;

export function CompanyPage() {
  const { ticker = "" } = useParams();
  // A different company starts afresh, without anything typed for the last one.
  return <Loader key={ticker} ticker={ticker} />;
}

function Loader({ ticker }: { ticker: string }) {
  const state = useLoad(useCallback((signal: AbortSignal) => fetchCompany(ticker, signal), [ticker]));
  if (state.kind === "loading") return <p className="quiet">Loading report…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Report not found" : "Can't load this report"}</h1>
        <p className="lede">
          <Link to="/companies">All company reports</Link>
        </p>
      </>
    );
  }
  return <CompanyView loaded={state.data} />;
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
  const { tab = "summary" } = useParams();
  const { ticker, snapshot } = company;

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
      <header>
        <p className="crumb">
          <Link to="/companies">Company reports</Link>
        </p>
        <div className="section-head">
          <h1>
            {company.name} <span className="quiet">{ticker}</span>
          </h1>
          <div className="actions">
            <button type="button" className="button" onClick={() => rebuild()} disabled={run.busy}>
              Refresh
            </button>
            <DeleteButton
              name={`report on ${ticker}`}
              onDelete={() => deleteCompany(ticker)}
              onDeleted={() => navigate("/companies")}
            />
          </div>
        </div>
        <p className="quiet">
          {[snapshot.sector, snapshot.industry, snapshot.exchange].filter(Boolean).join(", ")}
        </p>
        <p className="hero">{dollars(snapshot.price, 2)}</p>
        <p className="hero-detail">
          <strong className={snapshot.return_year < 0 ? "loss" : "gain"}>{signedPercent(snapshot.return_year)}</strong>{" "}
          over the past year with dividends. SPY returned {signedPercent(snapshot.market_return_year)}. Close of{" "}
          {day(snapshot.price_date)}.
        </p>
        <JobStatus run={run} />
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
      </header>

      <nav className="tabs" aria-label="Report">
        {TABS.map((name) => (
          <NavLink key={name} to={`/companies/${ticker}${name === "summary" ? "" : `/${name}`}`} end>
            {name[0]?.toUpperCase() + name.slice(1)}
          </NavLink>
        ))}
      </nav>

      {tab === "summary" && <Summary company={company} />}
      {tab === "valuation" && <Valuation {...shared} />}
      {tab === "business" && <Business company={company} />}
      {tab === "filings" && <Filings {...shared} />}
      {/* Only hidden, so that unsaved text survives a look at another tab. */}
      <div hidden={tab !== "thesis"}>
        <Thesis {...shared} />
      </div>
      {!TABS.some((name) => name === tab) && <p className="note">There is no such part of the report.</p>}
    </article>
  );
}
