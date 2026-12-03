import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";

import { createPortfolio, explainError, fetchPortfolios, isNotDownloaded, startDownload } from "../api";
import { day, dollars, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function PortfoliosPage() {
  const state = useLoad(fetchPortfolios);
  return (
    <>
      <h1>Paper portfolios</h1>
      <p className="lede">Your own picks with pretend money, valued after every market close.</p>
      <NewPortfolio />
      {state.kind === "failed" && <p className="note">Can't load portfolios. Check that the backend is running.</p>}
      {state.kind === "ready" && state.data.length > 0 && (
        <div className="scroll">
          <table className="reports">
            <thead>
              <tr>
                <th scope="col">Portfolio</th>
                <th scope="col">Created</th>
                <th scope="col">Valued on</th>
                <th scope="col" className="number">
                  Positions
                </th>
                <th scope="col" className="number">
                  Value
                </th>
                <th scope="col" className="number">
                  Return
                </th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((portfolio) => (
                <tr key={portfolio.id}>
                  <th scope="row">
                    <Link to={`/portfolios/${portfolio.id}`}>{portfolio.name}</Link>
                  </th>
                  <td>{day(portfolio.created)}</td>
                  <td>{day(portfolio.as_of)}</td>
                  <td className="number">{portfolio.positions}</td>
                  <td className="number">{dollars(portfolio.equity)}</td>
                  <td className="number">{signedPercent(portfolio.total_return, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function NewPortfolio() {
  const navigate = useNavigate();
  const run = useJob();
  const [name, setName] = useState("");
  const [cash, setCash] = useState("100000");
  const [error, setError] = useState<string | null>(null);

  async function create(retry = true) {
    setError(null);
    try {
      const { id } = await createPortfolio(name, Number(cash));
      navigate(`/portfolios/${id}`);
    } catch (problem) {
      // Comparing with SPY needs its prices.
      if (retry && isNotDownloaded(problem)) void run.start(() => startDownload(["SPY"]), () => void create(false));
      else setError(explainError(problem));
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void create();
  }

  return (
    <>
      <form className="form inline" onSubmit={submit}>
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} autoComplete="off" />
        </label>
        <label className="narrow">
          Starting cash, $
          <input type="number" min="1" step="any" value={cash} onChange={(e) => setCash(e.target.value)} required />
        </label>
        <button type="submit" className="button primary" disabled={run.busy}>
          Create portfolio
        </button>
      </form>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <JobStatus run={run} />
    </>
  );
}
