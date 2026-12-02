import type { Year } from "../api";
import { percent, signedPercent } from "../format";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Returns this large or larger get the strongest colour. */
const FULL_COLOR = 0.1;

export function cellColor(value: number | null): string | undefined {
  if (value === null) return undefined;
  const strength = Math.min(Math.abs(value) / FULL_COLOR, 1) * 55;
  return `color-mix(in srgb, var(${value < 0 ? "--red" : "--green"}) ${strength.toFixed(0)}%, var(--neutral))`;
}

export function MonthlyReturns({ years, benchmark }: { years: Year[]; benchmark: string | null }) {
  return (
    <div className="scroll">
      <table className="heatmap">
        <thead>
          <tr>
            <th scope="col">Year</th>
            {MONTHS.map((month) => (
              <th key={month} scope="col">
                {month}
              </th>
            ))}
            <th scope="col">Total</th>
            {benchmark && <th scope="col">{benchmark}</th>}
          </tr>
        </thead>
        <tbody>
          {years.toReversed().map((year) => (
            <tr key={year.year}>
              <th scope="row">{year.year}</th>
              {year.months.map((value, i) => (
                <td
                  key={MONTHS[i]}
                  style={{ background: cellColor(value) }}
                  title={value === null ? undefined : `${MONTHS[i]} ${year.year}: ${signedPercent(value, 2)}`}
                >
                  {value === null ? "" : percent(value).replace("%", "")}
                </td>
              ))}
              <td className="total">{percent(year.total)}</td>
              {benchmark && <td className="quiet">{percent(year.benchmark)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
