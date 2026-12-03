import { type FormEvent, useEffect, useState } from "react";

import {
  type Assumptions,
  type CashFlowModel,
  type Company,
  explainError,
  type ForecastYear,
  type ModelResult,
  type Rating,
  valueCompany,
} from "../api";
import { day, dollars, money, percent, signedPercent, times } from "../format";
import { Fact, Headings } from "../parts";
import type { TabProps } from "./CompanyPage";
import { ValueRanges } from "./ValueRanges";

const FIELDS: [keyof Assumptions, string, string][] = [
  ["first_growth", "Growth, year 1", "From analysts, if they cover it"],
  ["second_growth", "Growth, year 2", "From analysts, if they cover it"],
  ["growth", "Growth, years 3 to 5", "A year. Then it fades."],
  ["terminal_growth", "Long-run growth", "After year ten"],
  ["margin", "Operating margin", "Reached in year five"],
  ["wacc", "Discount rate", "What investors require"],
  ["exit_multiple", "Exit multiple", "EV/EBITDA after year ten"],
  ["tax_rate", "Tax rate", "Of operating income"],
  ["capex", "Capital expenditure", "Share of revenue now"],
  ["depreciation", "Depreciation", "Share of revenue now"],
  ["working_capital", "Working capital", "Per dollar of new revenue"],
];

/** Everything is typed as a percentage, except for the multiple. */
const unitOf = (name: keyof Assumptions) => (name === "exit_multiple" ? 1 : 100);

export function Valuation(props: TabProps) {
  const { company } = props;
  const { valuation, rating } = company;
  return (
    <>
      <div className="split">
        {rating?.reason === null && <PriceTarget rating={rating} snapshot={company.snapshot} />}
        <section>
          <h2>Estimates of value</h2>
          <ValueRanges company={company} />
        </section>
      </div>
      {valuation.reason === null ? (
        // A refreshed report has new figures to start from.
        <Model key={company.created} {...props} model={valuation} />
      ) : (
        <section>
          <h2>Cash flow model</h2>
          <p className="note">{valuation.reason}</p>
        </section>
      )}
      <Peers {...props} />
    </>
  );
}

/** How the estimates become one number. */
function PriceTarget({ rating, snapshot }: { rating: Rating; snapshot: Company["snapshot"] }) {
  const { price } = snapshot;
  const drift = rating.cost_of_equity - snapshot.dividend_yield;
  return (
    <section>
      <h2>Price target</h2>
      <div className="scroll">
        <table>
          <Headings names={["Method", "Weight", "In 12 months"]} />
          <tbody>
            {rating.methods.map((method) => (
              <tr key={method.name}>
                <th scope="row" className="wrap">
                  {method.name}
                  <span className="hint">{method.detail}</span>
                </th>
                <td className="number">{percent(method.weight, 0)}</td>
                <td className="number">{dollars(method.value)}</td>
              </tr>
            ))}
            <tr className="total">
              <th scope="row" className="wrap">
                Fair value
                <span className="hint">What the methods say a share should be worth, averaged by weight</span>
              </th>
              <td />
              <td className="number">{dollars(rating.fair_value)}</td>
            </tr>
            <tr>
              <th scope="row" className="wrap">
                Price without any change in valuation
                <span className="hint">
                  {dollars(price, 2)} plus the {percent(rating.cost_of_equity)} a year that investors require, less
                  dividends
                </span>
              </th>
              <td />
              <td className="number">{dollars(price * (1 + drift))}</td>
            </tr>
            <tr className="total">
              <th scope="row" className="wrap">
                12-month target
                <span className="hint">Halfway between the two, where the price is expected to be</span>
              </th>
              <td />
              <td className="number">{dollars(rating.target)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="note">
        Fair value is an opinion of worth, and the target a forecast of the price. They differ because prices rarely move
        all the way to fair value within a year.
        {rating.wide && " The estimates are far apart here, so the target says less than usual."}
      </p>
    </section>
  );
}

type Draft = Record<keyof Assumptions, string>;

/** Numbers as typed, so that half-finished numbers stay as they are. */
const toDraft = (a: Assumptions) =>
  Object.fromEntries(FIELDS.map(([name]) => [name, String(Number((a[name] * unitOf(name)).toFixed(2)))])) as Draft;

const toAssumptions = (draft: Draft) =>
  Object.fromEntries(FIELDS.map(([name]) => [name, Number((Number(draft[name]) / unitOf(name)).toFixed(6))])) as unknown as Assumptions;

const isSame = (a: Draft, b: Draft) => FIELDS.every(([name]) => a[name] !== "" && Number(a[name]) === Number(b[name]));

function Model({ company, save, model }: TabProps & { model: CashFlowModel }) {
  const { ticker, snapshot, notes } = company;
  const [draft, setDraft] = useState(() => toDraft(notes.assumptions ?? model.assumptions));
  const [found, setFound] = useState<ModelResult>(model);
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const cases = model.scenarios.map((s) => ({ name: s.name, draft: toDraft(s.assumptions) }));
  const chosen = cases.find((c) => isSame(draft, c.draft))?.name;
  const isSaved = notes.assumptions !== null && isSame(draft, toDraft(notes.assumptions));

  useEffect(() => {
    if (FIELDS.some(([name]) => draft[name].trim() === "" || !Number.isFinite(Number(draft[name])))) {
      setProblem("Every assumption needs a number.");
      return;
    }
    if (isSame(draft, toDraft(model.assumptions))) {
      setFound(model);
      setProblem(null);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      valueCompany(ticker, toAssumptions(draft)).then(
        (result) => {
          if (!current) return;
          setFound(result);
          setProblem(null);
        },
        (error: unknown) => current && setProblem(explainError(error)),
      );
    }, 250);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [ticker, draft, model]);

  async function keep(assumptions: Assumptions | null) {
    setSaving(true);
    try {
      await save({ assumptions });
      if (assumptions === null) setDraft(toDraft(model.assumptions));
    } catch (error) {
      setProblem(explainError(error));
    }
    setSaving(false);
  }

  const { result } = found;
  return (
    <>
      <section>
        <div className="section-head">
          <h2>Cash flow model</h2>
          <div className="toggle" role="group" aria-label="Scenario">
            {cases.map((c) => (
              <button key={c.name} type="button" aria-pressed={chosen === c.name} onClick={() => setDraft(c.draft)}>
                {c.name[0]?.toUpperCase() + c.name.slice(1)}
              </button>
            ))}
            {notes.assumptions && (
              <button
                type="button"
                aria-pressed={isSaved && !chosen}
                onClick={() => notes.assumptions && setDraft(toDraft(notes.assumptions))}
              >
                My case
              </button>
            )}
          </div>
        </div>
        <div className="model">
          <form className="form" onSubmit={(event: FormEvent) => event.preventDefault()}>
            <div className="fields">
              {FIELDS.map(([name, label, hint]) => (
                <label key={name}>
                  {label}, {unitOf(name) === 1 ? "×" : "%"}
                  <input
                    type="number"
                    step="any"
                    value={draft[name]}
                    onChange={(e) => setDraft({ ...draft, [name]: e.target.value })}
                  />
                  <span className="hint">{hint}</span>
                </label>
              ))}
            </div>
            <div className="actions">
              <button
                type="button"
                className="button"
                disabled={saving || isSaved || problem !== null}
                onClick={() => void keep(toAssumptions(draft))}
              >
                {isSaved ? "Saved as my case" : "Save as my case"}
              </button>
              {notes.assumptions && (
                <button type="button" className="text-button" disabled={saving} onClick={() => void keep(null)}>
                  Remove my case
                </button>
              )}
            </div>
          </form>
          <div aria-live="polite">
            <p className="quiet">Value per share</p>
            <p className="hero small">{dollars(result.per_share, 2)}</p>
            <p className="hero-detail">
              {signedPercent(result.per_share / snapshot.price - 1, 0)} against the price of {dollars(snapshot.price, 2)}.
              {result.per_share <= 0 &&
                " With these assumptions the business never earns enough to be worth anything, so the model isn't part of the price target."}
            </p>
            {problem && (
              <p className="problem" role="alert">
                {problem}
              </p>
            )}
            <p className="note">
              {found.implied_growth === null
                ? "No growth rate between −50% and 100% would justify the price under the other assumptions."
                : `The price is justified if revenue grows ${percent(found.implied_growth)} a year for five years, with everything else as entered.`}
            </p>
            <dl className="facts">
              <Fact name="Forecast years" value={money(result.enterprise_value - result.terminal_value)} />
              <Fact
                name="After year ten, average of two"
                value={`${money(result.terminal_value)}${result.terminal_share === null ? "" : `, ${percent(result.terminal_share, 0)}`}`}
              />
              <Fact name="As a growing perpetuity" value={money(result.by_growth)} />
              <Fact
                name="Sold at the exit multiple"
                value={result.by_multiple === null ? "Not possible with a loss" : money(result.by_multiple)}
              />
              <Fact name="Enterprise value" value={money(result.enterprise_value)} />
              <Fact
                name={model.start.net_claims < 0 ? "Plus net cash" : "Less net debt and other claims"}
                value={money(Math.abs(model.start.net_claims))}
              />
              <Fact name="Value of the shares" value={money(result.equity_value)} />
              <Fact name="Shares" value={`${Math.round(model.start.shares / 1e6).toLocaleString("en-US")} million`} />
            </dl>
          </div>
        </div>
      </section>
      <section>
        <h2>Forecast, $ billions</h2>
        <Forecast years={result.years} />
      </section>
      <div className="split">
        <section>
          <h2>Value by discount rate and long-run growth</h2>
          <Sensitivity found={found} price={snapshot.price} />
        </section>
        <section>
          <h2>Estimated discount rate</h2>
          <dl className="facts">
            <Fact name="10-year Treasury yield" value={percent(model.capital.risk_free, 2)} />
            <Fact name="Beta over five years" value={model.capital.beta.toFixed(2)} />
            <Fact name="Extra return of shares, assumed" value={percent(model.capital.equity_premium)} />
            <Fact name="Cost of equity" value={percent(model.capital.cost_of_equity)} />
            <Fact name="Cost of debt before tax" value={percent(model.capital.cost_of_debt)} />
            <Fact name="Equity share of funding" value={percent(model.capital.equity_weight, 0)} />
            <Fact name="Discount rate (WACC)" value={percent(model.capital.wacc, 2)} />
          </dl>
        </section>
      </div>
      <p className="note">
        {model.sources.growth
          ? "Growth in the first two years is what analysts expect. "
          : "There are no usable forecasts, so growth is that of recent years. "}
        {model.sources.multiple === null
          ? "The exit multiple is assumed. "
          : `The exit multiple is the median of similar companies (${times(model.sources.multiple)}), kept between 6 and 16. `}
        Margins are before one-off charges. The bear and bull cases move growth and margin by as much as they have varied,
        the discount rate by one point and the exit multiple by two.
      </p>
    </>
  );
}

const FORECAST_ROWS: [keyof ForecastYear, string, 1 | -1][] = [
  ["revenue", "Revenue", 1],
  ["operating_income", "Operating income", 1],
  ["tax", "Tax", -1],
  ["depreciation", "Depreciation", 1],
  ["capex", "Capital expenditure", -1],
  ["working_capital", "Working capital", -1],
  ["free_cash_flow", "Free cash flow", 1],
  ["present_value", "Present value", 1],
];

const billions = (value: number) => {
  const size = Math.abs(value) / 1e9;
  const text = size.toFixed(size < 10 ? 2 : 1);
  return value < 0 && Number(text) !== 0 ? `−${text}` : text;
};

function Forecast({ years }: { years: ForecastYear[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Year</th>
            {years.map((_, i) => (
              <th key={i} scope="col" className="number">
                {i + 1}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {FORECAST_ROWS.map(([name, label, sign]) => (
            <tr key={name} className={name === "free_cash_flow" ? "total" : undefined}>
              <th scope="row">{label}</th>
              {years.map((year, i) => (
                <td key={i} className="number">
                  {billions(year[name] * sign)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Sensitivity({ found, price }: { found: ModelResult; price: number }) {
  const { rates, growths, values } = found.sensitivity;
  return (
    <div className="scroll">
      <table className="sensitivity">
        <thead>
          <tr>
            <th scope="col">Discount rate</th>
            {growths.map((growth) => (
              <th key={growth} scope="col" className="number">
                {percent(growth)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rates.map((rate, i) => (
            <tr key={rate}>
              <th scope="row">{percent(rate)}</th>
              {growths.map((growth, j) => {
                const value = values[i]?.[j] ?? null;
                return (
                  <td key={growth} className={`number ${i === 2 && j === 2 ? "chosen" : ""}`}>
                    {value === null ? "–" : dollars(value)}
                    {value !== null && value > price && <span aria-label="above the price"> ▲</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">Columns are long-run growth. ▲ marks values above the current price.</p>
    </div>
  );
}

const COLUMNS = { pe: "P/E", ev_ebitda: "EV/EBITDA", ps: "P/S", pb: "P/B" } as const;

function Peers({ company, rebuild, busy }: TabProps) {
  const { comps } = company;
  const [editing, setEditing] = useState(false);
  const [list, setList] = useState("");

  function open() {
    setList(comps.rows.map((row) => row.ticker).join(", "));
    setEditing(true);
  }
  function submit(peers: string[]) {
    rebuild({ peers });
    setEditing(false);
  }

  return (
    <section>
      <div className="section-head">
        <h2>Comparable companies</h2>
        {!editing && (
          <button type="button" className="button" onClick={open} disabled={busy}>
            Change companies
          </button>
        )}
      </div>
      {editing && (
        <form
          className="form inline"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            submit(list.split(/[\s,]+/).filter(Boolean));
          }}
        >
          <label>
            Tickers, up to 15
            <input value={list} onChange={(e) => setList(e.target.value.toUpperCase())} required autoComplete="off" />
          </label>
          <button type="submit" className="button primary" disabled={busy}>
            Compare
          </button>
          {company.peers_chosen && (
            <button type="button" className="button" disabled={busy} onClick={() => submit([])}>
              Choose automatically
            </button>
          )}
          <button type="button" className="text-button" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </form>
      )}
      {comps.rows.length === 0 ? (
        <p className="note">No similar companies were found. Choose some yourself.</p>
      ) : (
        <PeerTable company={company} />
      )}
      <p className="note">
        {company.peers_chosen
          ? "You chose these companies."
          : "Chosen by industry first and size second. Check that these are real competitors, because the rating depends on them."}{" "}
        Growth is over the last fiscal year. Latest figures: {day(company.snapshot.period_end)}.
      </p>
      {comps.implied.length > 0 && (
        <>
          <h3>Price implied by their multiples</h3>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Multiple</th>
                  {["Their median", "Lower quarter", "Median", "Upper quarter"].map((name) => (
                    <th key={name} scope="col" className="number">
                      {name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {comps.implied.map((row) => (
                  <tr key={row.multiple}>
                    <th scope="row">{row.multiple}</th>
                    <td className="number">{times(row.median)}</td>
                    <td className="number">{dollars(row.low)}</td>
                    <td className="number">{dollars(row.price)}</td>
                    <td className="number">{dollars(row.high)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function PeerTable({ company: { comps } }: { company: Company }) {
  const cells = (row: Company["comps"]["median"]) => (
    <>
      {comps.used.map((name) => (
        <td key={name} className="number">
          {times(row[name])}
        </td>
      ))}
      <td className="number">{signedPercent(row.growth)}</td>
      <td className="number">{percent(row.operating_margin)}</td>
    </>
  );
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Company</th>
            {["Market value", ...comps.used.map((name) => COLUMNS[name]), "Growth", "Operating margin"].map((name) => (
              <th key={name} scope="col" className="number">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[comps.own, ...comps.rows].map((row, i) => (
            <tr key={row.ticker} className={i === 0 ? "total" : undefined}>
              <th scope="row">
                {row.ticker} <span className="quiet">{row.name}</span>
              </th>
              <td className="number">{money(row.market_cap)}</td>
              {cells(row)}
            </tr>
          ))}
          <tr className="total">
            <th scope="row">Median of the others</th>
            <td />
            {cells(comps.median)}
          </tr>
        </tbody>
      </table>
    </div>
  );
}
