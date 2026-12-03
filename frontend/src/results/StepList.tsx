import type { ReactNode } from "react";
import { Link } from "react-router";

import type { ForwardSummary, Result } from "../api";
import { decimal, percent, signedPercent } from "../format";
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

interface Props {
  steps: Steps;
  forward?: ForwardSummary;
  /** The result being shown, which isn't linked to itself. */
  open?: string;
  validate?: ReactNode;
  startForward?: ReactNode;
}

/** The path from an idea to a tested strategy, with what has been done so far. */
export function StepList({ steps, forward, open, validate, startForward }: Props) {
  return (
    <ol className="steps">
      {KINDS.map(({ kind, name, detail }) => {
        const result = steps[kind];
        return (
          <Step
            key={kind}
            name={name}
            to={result && resultPath(result)}
            open={result !== undefined && result.id === open}
            detail={result ? detail(result) : "Not run"}
            action={kind === "validation" && !result && validate}
          />
        );
      })}
      <Step
        name="Forward test"
        to={forward && `/forward/${forward.id}`}
        open={false}
        detail={forward ? `${signedPercent(forward.total_return)} in ${forward.days} ${forward.days === 1 ? "day" : "days"}` : "Not started"}
        action={!forward && startForward}
      />
    </ol>
  );
}

interface StepProps {
  name: string;
  to: string | undefined;
  open: boolean;
  detail: string;
  action: ReactNode;
}

function Step({ name, to, open, detail, action }: StepProps) {
  return (
    <li className={to ? "done" : ""} aria-current={open ? "step" : undefined}>
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <circle cx="10" cy="10" r="9" />
        {to && <path d="M6 10.5l2.7 2.7L14 7.5" />}
      </svg>
      <div>
        {to && !open ? <Link to={to}>{name}</Link> : <strong>{name}</strong>}
        <div className="hint">{detail}</div>
        {action}
      </div>
    </li>
  );
}
