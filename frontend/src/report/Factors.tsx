import type { Attribution, Estimate } from "../api";
import { day, decimal, percent, signedPercent } from "../format";

const MEANING: Record<string, string> = {
  market: "Moves with the stock market",
  size: "Small companies over large",
  value: "Cheap companies over expensive",
  profitability: "Profitable over unprofitable",
  investment: "Cautious spenders over aggressive",
  momentum: "Recent winners over losers",
};

/** Conventional 5% threshold: the estimate is about two standard errors from zero. */
export const isSignificant = (estimate: Estimate) => Math.abs(estimate.t_stat) >= 1.96;

export function Factors({ attribution }: { attribution: Attribution }) {
  const { alpha, loadings } = attribution;
  const reach = Math.max(
    0.5,
    ...loadings.map((item) => Math.abs(item.value) + 1.96 * item.standard_error),
  );
  const position = (value: number) => `${50 + (value / reach) * 48}%`;

  return (
    <>
      <p className="finding">
        <strong>{signedPercent(alpha.value)} a year</strong> is left after accounting for these
        factors (t-stat {decimal(alpha.t_stat, 1)}).{" "}
        {isSignificant(alpha)
          ? "That is unlikely to be chance alone, if this was the only strategy tried."
          : "That is too uncertain to tell apart from zero."}
      </p>
      <table className="factors">
        <thead>
          <tr>
            <th scope="col">Factor</th>
            <th scope="col" className="number">
              Loading
            </th>
            <th scope="col" className="number">
              t-stat
            </th>
            <th scope="col">
              <span className="sr-only">Range</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {loadings.map((item) => {
            const margin = 1.96 * item.standard_error;
            const range = `95% range: ${decimal(item.value - margin)} to ${decimal(item.value + margin)}`;
            return (
              <tr key={item.name}>
                <th scope="row">
                  <span className="factor-name">{item.name}</span>
                  <span className="factor-meaning">{MEANING[item.name]}</span>
                </th>
                <td className="number">{decimal(item.value)}</td>
                <td className="number">{decimal(item.t_stat, 1)}</td>
                <td className="range" title={range}>
                  <svg role="img" aria-label={range}>
                    <line className="zero" x1="50%" x2="50%" y1="0" y2="100%" />
                    <line
                      className={isSignificant(item) ? "whisker strong" : "whisker"}
                      x1={position(item.value - margin)}
                      x2={position(item.value + margin)}
                      y1="50%"
                      y2="50%"
                    />
                    <circle
                      className={isSignificant(item) ? "dot-mark strong" : "dot-mark"}
                      cx={position(item.value)}
                      cy="50%"
                      r="5"
                    />
                  </svg>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="note">
        The factors explain {percent(attribution.r_squared, 0)} of daily movement. Bars show 95%
        ranges, and grey ones include zero. Fama-French five factors plus momentum, {day(attribution.start)} to{" "}
        {day(attribution.end)}.
      </p>
    </>
  );
}
