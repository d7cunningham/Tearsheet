import type { ReactNode } from "react";

import { REFERENCE } from "./reference";
import type { RunForm } from "./settings";

interface Props {
  form: RunForm;
  onChange: (form: RunForm) => void;
}

export function RunSettings({ form, onChange }: Props) {
  const field = (name: Exclude<keyof RunForm, "fillAt">) => ({
    value: form[name],
    onChange: (event: { target: { value: string } }) => onChange({ ...form, [name]: event.target.value }),
  });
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
          100 basis points are 1%. Each trade pays half the spread plus the slippage. The defaults suit large companies, so
          raise them for small ones.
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
    </div>
  );
}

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
