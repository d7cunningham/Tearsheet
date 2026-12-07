import { useNavigate } from "react-router";

import { buildCompany } from "../api";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";
import { CompanySearch } from "./CompanySearch";

/** Builds a report on any company, and opens it. */
export function TickerForm() {
  const navigate = useNavigate();
  const run = useJob();

  const build = (ticker: string) =>
    void run.start(
      () => buildCompany(ticker),
      (job) => navigate(`/research/${job.result.ticker ?? ticker}`),
    );

  return (
    <>
      <CompanySearch label="Company or ticker" className="form inline" placeholder="Apple or AAPL" onSubmit={build}>
        <button type="submit" className="button primary" disabled={run.busy}>
          Create report
        </button>
      </CompanySearch>
      <JobStatus run={run} />
      <p className="note">A new company takes a minute or so, as similar companies are downloaded too.</p>
    </>
  );
}
