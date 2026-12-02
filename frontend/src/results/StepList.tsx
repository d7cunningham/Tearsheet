import type { ReactNode } from "react";
import { Link } from "react-router";

import type { Result } from "../api";
import { decimal, percent } from "../format";
import { resultPath, type Steps } from "./group";

export const KINDS: { kind: Result["kind"]; name: string; detail: (result: Result) => string }[] = [
  { kind: "backtest", name: "Backtest", detail: (r) => `Sharpe ${decimal(r.sharpe)}` },
  {
    kind: "validation",
    name: "Validation",
    detail: (r) =>
      r.walk_forward_sharpe == null
        ? `Deflated Sharpe ${percent(r.deflated_probability, 0)}`
        : `Walk-forward Sharpe ${decimal(r.walk_forward_sharpe)}`,
  },
  { kind: "holdout", name: "Holdout test", detail: (r) => `Sharpe ${decimal(r.sharpe)}` },
];

/** The path from an idea to a tested strategy, with what has been done so far. */
export function StepList({ steps, open, action }: { steps: Steps; open?: string; action?: ReactNode }) {
  return (
    <ol className="steps">
      {KINDS.map(({ kind, name, detail }) => {
        const result = steps[kind];
        const isOpen = result !== undefined && result.id === open;
        return (
          <li key={kind} className={result ? "done" : ""} aria-current={isOpen ? "step" : undefined}>
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <circle cx="10" cy="10" r="9" />
              {result && <path d="M6 10.5l2.7 2.7L14 7.5" />}
            </svg>
            <div>
              {result && !isOpen ? <Link to={resultPath(result)}>{name}</Link> : <strong>{name}</strong>}
              <div className="hint">{result ? detail(result) : "Not run"}</div>
              {kind === "validation" && !result && action}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
