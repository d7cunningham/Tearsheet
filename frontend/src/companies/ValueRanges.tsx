import type { Company } from "../api";
import { dollars } from "../format";

interface Range {
  name: string;
  detail: string;
  low: number;
  middle: number | null;
  high: number;
}

/** Every estimate of what a share is worth, on one scale next to its price. */
export function ValueRanges({ company }: { company: Company }) {
  const { price, low, high } = company.snapshot;
  const rows = ranges(company);
  const all = [{ name: "Price over the past year", detail: "Lowest to highest", low, middle: null, high }, ...rows];
  const bottom = Math.min(0, ...all.map((row) => row.low));
  const top = Math.max(price, ...all.map((row) => row.high)) * 1.04;
  const at = (value: number) => `${((value - bottom) / (top - bottom)) * 100}%`;

  return (
    <>
      <div className="ranges">
        <div className="ranges-head" aria-hidden="true">
          <span />
          <span className="ranges-price">
            <span style={{ left: at(price) }}>Price {dollars(price)}</span>
          </span>
          <span />
        </div>
        {all.map((row) => (
          <div key={row.name} className="ranges-row">
            <div>
              {row.name}
              <span className="hint">{row.detail}</span>
            </div>
            <div className="ranges-track" aria-hidden="true">
              <span className="ranges-now" style={{ left: at(price) }} />
              {row.high > row.low && (
                <span className="ranges-bar" style={{ left: at(row.low), width: `calc(${at(row.high)} - ${at(row.low)})` }} />
              )}
              {row.middle !== null && <span className="ranges-middle" style={{ left: at(row.middle) }} />}
            </div>
            <div className="number">
              {row.middle !== null && <strong>{dollars(row.middle)}</strong>}
              {row.high > row.low && (
                <span className="hint">
                  {dollars(row.low)} to {dollars(row.high)}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
      {rows.length === 0 && <p className="note">There is nothing to base an estimate on.</p>}
    </>
  );
}

function ranges({ valuation, comps, rating, street }: Company): Range[] {
  const rows: Range[] = [];
  if (street?.target != null && street.target_low !== null && street.target_high !== null) {
    rows.push({
      name: "Wall Street targets",
      detail: `${street.analysts} ${street.analysts === 1 ? "analyst" : "analysts"}, in 12 months`,
      low: street.target_low,
      middle: street.target,
      high: street.target_high,
    });
  }
  const own = rating?.reason === null ? rating.methods.find((method) => method.name === "Its own history") : undefined;
  if (own) {
    const { name, value } = own;
    rows.push({ name, detail: "At its usual multiple, in 12 months", low: value, middle: value, high: value });
  }
  if (valuation.reason === null) {
    const of = (name: string) => valuation.scenarios.find((s) => s.name === name)?.per_share ?? 0;
    rows.push({
      name: "Cash flow model",
      detail: "Bear, base and bull case",
      low: of("bear"),
      middle: of("base"),
      high: of("bull"),
    });
  }
  for (const row of comps.implied) {
    rows.push({
      name: `${row.multiple} of similar companies`,
      detail: `Middle half of ${row.peers} companies`,
      low: row.low,
      middle: row.price,
      high: row.high,
    });
  }
  return rows;
}
