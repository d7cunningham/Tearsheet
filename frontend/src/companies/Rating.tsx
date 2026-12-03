import { Fragment } from "react";

import type { Company, Rating, RatingName } from "../api";
import { decimal, dollars, percent, signedPercent, times } from "../format";
import { Headings } from "../parts";
import { Meter } from "./Meter";

const TONES: Record<RatingName, string> = { Outperform: "gain", "Peer Perform": "", Underperform: "loss" };

export function RatingBadge({ rating }: { rating: RatingName | null }) {
  return rating === null ? <span className="quiet">Not rated</span> : <span className={`badge ${TONES[rating]}`}>{rating}</span>;
}

/** The rating in words, as the first paragraph of a note would have it. */
export function describeRating(company: Company, rating: Rating): string {
  const direction = rating.upside < 0 ? "below" : "above";
  const street = company.street;
  return (
    `${company.name} is rated ${rating.rating}, with a score of ${decimal(rating.score, 0)} out of 100. ` +
    `The 12-month price target of ${dollars(rating.target)} is ${percent(Math.abs(rating.upside), 0)} ${direction} the price of ` +
    `${dollars(company.snapshot.price, 2)}. With dividends, that is an expected return of ${signedPercent(rating.expected_return, 0)}, ` +
    `when investors should require ${percent(rating.cost_of_equity, 0)} for the risk.` +
    (street?.target && street.analysts > 0
      ? ` The average target of ${street.analysts} Wall Street ${street.analysts === 1 ? "analyst" : "analysts"} is ${dollars(street.target)}.`
      : "")
  );
}

export function Components({ rating }: { rating: Rating }) {
  const unused = rating.components.filter((part) => part.score === null);
  return (
    <>
      <div className="scroll">
        <table>
          <Headings names={["Component", "Weight", "Score", "Adds"]} text={[0, 2]} />
          <tbody>
            {rating.components.map((part) => (
              <tr key={part.name}>
                <th scope="row">
                  {part.label}
                  <span className="hint">{part.description}</span>
                </th>
                <td className="number">{part.score === null ? "–" : percent(part.weight, 0)}</td>
                <td className="meter-cell">
                  <Meter value={part.score} />
                </td>
                <td className="number">{part.score === null ? "–" : decimal(part.score * part.weight, 1)}</td>
              </tr>
            ))}
            <tr className="total">
              <th scope="row">Score</th>
              <td className="number">100%</td>
              <td />
              <td className="number">{decimal(rating.score, 1)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="note">
        50 is a typical similar company. 60 and up is Outperform, 40 and below is Underperform.
        {unused.length > 0 &&
          ` ${unused.map((part) => part.label).join(" and ")} couldn't be scored, so the other weights are larger.`}
        {rating.held_back && ` ${rating.held_back}`}
      </p>
    </>
  );
}

function show(format: Rating["measures"][number]["format"], value: number | null): string {
  if (format === "times") return times(value);
  if (format === "number") return decimal(value, 1);
  if (format === "points") return value === null ? "–" : `${decimal(value * 100, 1)} pts`;
  return percent(value, Math.abs(value ?? 1) < 0.1 ? 2 : 1);
}

/** Every figure behind the components that compare the company with others. */
export function Measures({ ticker, rating }: { ticker: string; rating: Rating }) {
  return (
    <section>
      <h2>Comparison with similar companies</h2>
      <div className="scroll">
        <table>
          <Headings names={["Measure", ticker, "Peer median", "Percentile"]} text={[0, 3]} />
          <tbody>
            {rating.components
              .filter((part) => rating.measures.some((m) => m.component === part.name))
              .map((part) => (
                <Fragment key={part.name}>
                  <tr className="group-row">
                    <th scope="colgroup" colSpan={4}>
                      {part.label}
                    </th>
                  </tr>
                  {rating.measures
                    .filter((m) => m.component === part.name)
                    .map((m) => (
                      <tr key={m.name}>
                        <th scope="row">
                          {m.label}
                          <span className="hint">
                            {m.description}
                            {m.better === "low" && ", lower is better"}
                          </span>
                        </th>
                        <td className="number">{show(m.format, m.value)}</td>
                        <td className="number quiet">{show(m.format, m.median)}</td>
                        <td className="meter-cell">
                          <Meter value={m.percentile} />
                        </td>
                      </tr>
                    ))}
                </Fragment>
              ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Compared with the {rating.peers} companies in the Valuation tab. A high percentile is always the better side.
      </p>
    </section>
  );
}
