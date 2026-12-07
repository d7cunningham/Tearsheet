import type { ReactNode } from "react";

import { REFERENCE } from "./reference";
import { DEFAULTS, type RunForm } from "./settings";

/** The settings most runs leave alone. They start hidden, unless one was changed. */
const ADVANCED: (keyof RunForm)[] = ["leverage", "fillAt", "spread", "slippage", "trainYears", "testYears"];

interface Props {
  form: RunForm;
  onChange: (form: RunForm) => void;
}

export function RunSettings({ form, onChange }: Props) {
  const field = (name: Exclude<keyof RunForm, "fillAt">) => ({
    value: form[name],
    onChange: (event: { target: { value: string } }) => onChange({ ...form, [name]: event.target.value }),
  });
  const changed = ADVANCED.filter((name) => form[name] !== DEFAULTS[name]).length;
  return (
    <div className="form compact">
      <Group title="Period">
        <label>
          From
          <input type="date" {...field("start")} />
        </label>
        <label>
          To
          <input type="date" {...field("end")} />
        </label>
        <p className="hint">Leave empty to use everything before the out-of-sample period.</p>
      </Group>
      <Group title="Account">
        <label>
          Starting cash, $
          <input type="number" min="1" step="any" {...field("cash")} />
        </label>
        <label>
          Compare with
          <input {...field("benchmark")} autoComplete="off" />
        </label>
        <p className="hint">Any stock or ETF, such as RSP. It is downloaded if needed.</p>
      </Group>
      <details className="advanced" open={changed > 0}>
        <summary>
          Advanced settings
          <span className="hint">
            {changed > 0
              ? `${changed} changed from the defaults`
              : "Leverage, fills, costs and walk-forward. The defaults suit most strategies"}
          </span>
        </summary>
        <Group title="Orders">
          <label>
            Maximum leverage
            <input type="number" min="0" step="any" {...field("leverage")} />
          </label>
          <label>
            Orders fill at
            <select
              value={form.fillAt}
              onChange={(event) => onChange({ ...form, fillAt: event.target.value as RunForm["fillAt"] })}
            >
              <option value="open">Next open</option>
              <option value="close">Next close</option>
            </select>
          </label>
          <p className="hint">A leverage of 1 means no borrowing. Orders decided at a close fill on the next bar.</p>
        </Group>
        <Group title="Costs, in basis points">
          <label>
            Spread
            <input type="number" min="0" step="any" {...field("spread")} />
          </label>
          <label>
            Slippage
            <input type="number" min="0" step="any" {...field("slippage")} />
          </label>
          <p className="hint">
            100 basis points are 1%. Each trade pays half the spread plus the slippage. The defaults suit large companies,
            so raise them for small ones.
          </p>
        </Group>
        <Group title="Walk-forward">
          <label>
            Train on, years
            <input type="number" min="0" step="any" {...field("trainYears")} />
          </label>
          <label>
            Then trade, years
            <input type="number" min="0" step="any" {...field("testYears")} />
          </label>
        </Group>
        <button type="button" className="button" disabled={changed === 0} onClick={() => onChange(resetAdvanced(form))}>
          Use the defaults
        </button>
      </details>
    </div>
  );
}

const resetAdvanced = (form: RunForm): RunForm =>
  ({ ...form, ...Object.fromEntries(ADVANCED.map((name) => [name, DEFAULTS[name]])) }) as RunForm;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset>
      <legend>{title}</legend>
      <div className="fields">{children}</div>
    </fieldset>
  );
}

export function Reference() {
  return (
    <div className="reference">
      {REFERENCE.map((group) => (
        <section key={group.title}>
          <h3>{group.title}</h3>
          <dl>
            {group.entries.map((entry) => (
              <div key={entry.code}>
                <dt>
                  <code>{entry.code}</code>
                </dt>
                <dd>{entry.meaning}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      <section>
        <h3>Data limits</h3>
        <ul className="limits">
          <li>Daily bars of US stocks and ETFs, from Yahoo Finance</li>
          <li>Financials from SEC filings, usable the day after filing. No analyst estimates</li>
          <li>Most delisted companies are missing, so results lean a little towards survivors</li>
          <li>Libraries: numpy, pandas, SciPy, scikit-learn, CVXPY</li>
          <li>Porting from QuantConnect: docs/porting-from-quantconnect.md</li>
        </ul>
      </section>
    </div>
  );
}
