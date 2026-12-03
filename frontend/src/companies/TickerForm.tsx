import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";

import { buildCompany } from "../api";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";

/** Builds a report on any company, and opens it. */
export function TickerForm() {
  const navigate = useNavigate();
  const run = useJob();
  const [ticker, setTicker] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    void run.start(
      () => buildCompany(ticker),
      (job) => navigate(`/research/${job.result.ticker ?? ticker}`),
    );
  }

  return (
    <>
      <form className="form inline" onSubmit={submit}>
        <label className="narrow">
          Ticker
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="AAPL"
            required
            autoComplete="off"
          />
        </label>
        <button type="submit" className="button primary" disabled={run.busy}>
          Create report
        </button>
      </form>
      <JobStatus run={run} />
      <p className="note">A new company takes a minute or so, as similar companies are downloaded too.</p>
    </>
  );
}
