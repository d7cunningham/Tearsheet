import { useState } from "react";
import { Link } from "react-router";

import { deleteReport, fetchResults, type Result } from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, decimal, percent, signedPercent } from "../format";
import { Headings, toneOf } from "../parts";
import { useLoad } from "../useLoad";

const COLUMNS = [
  "Strategy",
  "Period",
  "Per year",
  "Sharpe",
  "Worst fall",
  "Walk-forward Sharpe",
  "Deflated Sharpe",
  "Out-of-sample Sharpe",
  "Run on",
  "",
];

/** Every saved backtest, newest first. */
export function Results() {
  const state = useLoad(fetchResults);
  const [deleted, setDeleted] = useState<string[]>([]);
  const results = state.kind === "ready" ? state.data.filter((r) => !deleted.includes(r.id)) : [];
  return (
    <section>
      <h2>Backtests</h2>
      {state.kind === "loading" && <p className="note">Loading…</p>}
      {state.kind === "failed" && <p className="note">Can't load results. Check that the backend is running.</p>}
      {state.kind === "ready" && results.length === 0 && (
        <p className="note">None yet. Open a strategy and choose Backtest.</p>
      )}
      {results.length > 0 && (
        <div className="scroll tall">
          <table>
            <Headings names={COLUMNS} text={[0, 1]} />
            <tbody>
              {results.map((result) => (
                <Row key={result.id} result={result} onDeleted={() => setDeleted((ids) => [...ids, result.id])} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {results.some((result) => result.saw_holdout) && (
        <p className="note">* Ran into the out-of-sample period, so it isn't comparable with the others.</p>
      )}
    </section>
  );
}

function Row({ result, onDeleted }: { result: Result; onDeleted: () => void }) {
  return (
    <tr>
      <th scope="row">
        <Link to={`/backtests/${result.id}`}>{result.name}</Link>
      </th>
      <td className="quiet">
        {day(result.start)} to {day(result.end)}
        {result.saw_holdout && " *"}
      </td>
      <td className={`number ${toneOf(result.annual_return)}`}>{signedPercent(result.annual_return)}</td>
      <td className="number">{decimal(result.sharpe)}</td>
      <td className="number">{percent(result.max_drawdown)}</td>
      <td className="number">{decimal(result.walk_forward_sharpe)}</td>
      <td className="number">{percent(result.deflated_probability, 0)}</td>
      <td className="number">{decimal(result.out_of_sample_sharpe)}</td>
      <td className="number quiet">{day(result.created)}</td>
      <td className="number">
        <DeleteButton
          name={`${result.name} backtest from ${day(result.created)}`}
          onDelete={() => deleteReport(result.id)}
          onDeleted={onDeleted}
        />
      </td>
    </tr>
  );
}
