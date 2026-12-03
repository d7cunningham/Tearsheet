import { useState } from "react";
import { Link } from "react-router";

import {
  deleteReport,
  deleteValidation,
  fetchForwardTests,
  fetchHoldout,
  fetchResults,
  fetchStrategies,
  type ForwardSummary,
  type Result,
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { className } from "../editor/templates";
import { day, decimal, percent } from "../format";
import { useLoad } from "../useLoad";
import { findForward, type Group, groupResults, resultPath } from "./group";
import { KINDS, StepList } from "./StepList";

export function ResultsPage() {
  const state = useLoad(fetchResults);
  const strategies = useLoad(fetchStrategies);
  const forward = useLoad(fetchForwardTests);
  const [deleted, setDeleted] = useState<string[]>([]);
  const groups = state.kind === "ready" ? groupResults(state.data.filter((r) => !deleted.includes(r.id))) : [];
  const files = strategies.kind === "ready" ? strategies.data : [];

  return (
    <>
      <h1>Results</h1>
      <p className="lede">Backtests, validations and holdout tests for each strategy.</p>
      {state.kind === "loading" && <p className="note">Loading…</p>}
      {state.kind === "failed" && <p className="note">Can't load results. Check that the backend is running.</p>}
      {state.kind === "ready" && groups.length === 0 && (
        <p className="note">
          No results yet. <Link to="/strategies">Open a strategy</Link> and choose Backtest.
        </p>
      )}
      {groups.map((group) => (
        <StrategyResults
          key={group.name}
          group={group}
          forward={forward.kind === "ready" ? findForward(forward.data.tests, group.current[0]?.version) : undefined}
          file={files.find((file) => className(file.name) === group.name)?.name}
          onDeleted={(id) => setDeleted((ids) => [...ids, id])}
        />
      ))}
      <HoldoutLog />
    </>
  );
}

interface GroupProps {
  group: Group;
  forward: ForwardSummary | undefined;
  file: string | undefined;
  onDeleted: (id: string) => void;
}

function StrategyResults({ group, forward, file, onDeleted }: GroupProps) {
  return (
    <section className="strategy-results" aria-label={group.name}>
      <div className="section-head">
        <h2>{group.name}</h2>
        {file && <Link to={`/strategies/${file}`}>Edit strategy</Link>}
      </div>
      <StepList steps={group.steps} forward={forward} />
      <ResultTable results={group.current} onDeleted={onDeleted} />
      {group.earlier.length > 0 && (
        <details className="output">
          <summary>Earlier versions ({group.earlier.length})</summary>
          <ResultTable results={group.earlier} onDeleted={onDeleted} />
        </details>
      )}
    </section>
  );
}

function ResultTable({ results, onDeleted }: { results: Result[]; onDeleted: (id: string) => void }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Result</th>
            <th scope="col">Period</th>
            {["Per year", "Sharpe", "Worst fall", "Walk-forward Sharpe", "Deflated Sharpe", "Run on"].map((name) => (
              <th key={name} scope="col" className="number">
                {name}
              </th>
            ))}
            <th scope="col">
              <span className="sr-only">Delete</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {results.map((result) => {
            const kind = KINDS.find((item) => item.kind === result.kind)?.name ?? result.kind;
            return (
              <tr key={result.id}>
                <th scope="row">
                  <Link to={resultPath(result)}>{kind}</Link>
                </th>
                <td>
                  {day(result.start)} to {day(result.end)}
                  {result.saw_holdout && <span className="quiet"> (includes holdout data)</span>}
                </td>
                <td className="number">{percent(result.annual_return)}</td>
                <td className="number">{decimal(result.sharpe)}</td>
                <td className="number">{percent(result.max_drawdown)}</td>
                <td className="number">{decimal(result.walk_forward_sharpe)}</td>
                <td className="number">{percent(result.deflated_probability, 0)}</td>
                <td className="number quiet">{day(result.created)}</td>
                <td className="number">
                  <DeleteButton
                    name={`${result.name} ${kind.toLowerCase()} from ${day(result.created)}`}
                    onDelete={() => (result.kind === "validation" ? deleteValidation : deleteReport)(result.id)}
                    onDeleted={() => onDeleted(result.id)}
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function HoldoutLog() {
  const holdout = useLoad(fetchHoldout);
  if (holdout.kind !== "ready") return null;
  const { start, uses } = holdout.data;
  return (
    <section className="after">
      <h2>Holdout log</h2>
      <p className="note">
        Data from {day(start)} on is locked. Backtests and validations never see it. A finished strategy can be tested
        there from its validation report, and every look is recorded here, even if its result is deleted.
      </p>
      {uses.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Strategy</th>
              <th scope="col">Tested on</th>
              <th scope="col">Code</th>
            </tr>
          </thead>
          <tbody>
            {uses.map((use, i) => (
              <tr key={`${use.time}-${i}`}>
                <th scope="row">{use.strategy}</th>
                <td>{day(use.time)}</td>
                <td className="quiet">
                  <code>{use.code.slice(0, 8)}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
