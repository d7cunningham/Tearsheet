import type { Company } from "../api";
import { dollars, signedPercent } from "../format";
import { toneOf } from "../parts";

interface Range {
  name: string;
  detail: string;
  low: number;
  middle: number;
  high: number;
}

const PRICE = "Share price";

/** Every estimate of what a share is worth, on one scale and against its price. */
export function ValueRanges({ company }: { company: Company }) {
  const { price, low, high } = company.snapshot;
  const rows = ranges(company);
  const all = [{ name: PRICE, detail: "Now, and the lowest and highest of a year", low, middle: price, high }, ...rows];
  const bottom = Math.min(0, ...all.map((row) => row.low));
  const top = Math.max(price, ...all.map((row) => row.high)) * 1.04;
  const at = (value: number) => `${((value - bottom) / (top - bottom)) * 100}%`;

  return (
    <>
      <div className="ranges">
        {all.map((row) => (
          <div key={row.name} className="ranges-row">
            <div>
              {row.name}
              <span className="hint">{row.detail}</span>
            </div>
            <div className={`ranges-track ${toneOf(row.middle / price - 1)}`} aria-hidden="true">
              {row.high > row.low && (
                <span className="ranges-bar" style={{ left: at(row.low), width: `calc(${at(row.high)} - ${at(row.low)})` }} />
              )}
              <span className="ranges-middle" style={{ left: at(row.middle) }} />
            </div>
            <div className="number">
              <strong>{dollars(row.middle)}</strong>
              {row.name !== PRICE && (
                <span className={toneOf(row.middle / price - 1, 0)}> {signedPercent(row.middle / price - 1, 0)}</span>
              )}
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
  const own = rating?.reason === null ? rating.methods.find((method) => method.name.startsWith("Its usual")) : undefined;
  if (own) {
    const { name, value } = own;
    rows.push({ name, detail: "Back towards what investors usually pay for it, in 12 months", low: value, middle: value, high: value });
  }
  const of = (name: string) =>
    valuation.reason === null ? (valuation.scenarios.find((s) => s.name === name)?.per_share ?? 0) : 0;
  // Below zero the model says nothing about the shares, and more growth only makes it worse.
  if (of("base") > 0) {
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
