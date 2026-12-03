import type { Company, NewsPoint, Sentiment, Stance, Street as Analysts } from "../api";
import { day, decimal, dollars, money, percent, signedPercent } from "../format";
import { Fact, Headings, Stat, toneOf } from "../parts";
import type { TabProps } from "./CompanyPage";
import { Meter } from "./Meter";
import { Outdated } from "./Outdated";

/** What analysts, the press and other investors make of the company. */
export function Street({ company, rebuild, busy }: TabProps) {
  const { street, sentiment, rating } = company;
  if (rating === null) return <Outdated part="Wall Street" rebuild={rebuild} busy={busy} />;
  return (
    <>
      {street === null || street.analysts === 0 ? (
        <section>
          <h2>Wall Street consensus</h2>
          <p className="note">Yahoo Finance lists no analysts who cover this company.</p>
        </section>
      ) : (
        <Consensus street={street} price={company.snapshot.price} />
      )}
      <News sentiment={sentiment} company={company} />
      {street && <Estimates street={street} />}
      {street?.analysts === 0 && <Others street={street} />}
    </>
  );
}

const RATINGS = ["Strong buy", "Buy", "Hold", "Sell", "Strong sell"];

/** Yahoo's average from 1 to 5, in words. */
export const ratingWord = (value: number) => RATINGS[Math.min(4, Math.max(0, Math.round(value) - 1))] ?? "";

const PAST = ["This month", "Last month"];

function Consensus({ street, price }: { street: Analysts; price: number }) {
  return (
    <>
      <section>
        <h2>Wall Street consensus</h2>
        <dl className="stats">
          <Stat name="Average rating" value={street.rating === null ? "–" : ratingWord(street.rating)}>
            {street.rating !== null && `${decimal(street.rating, 1)}, from 1 (strong buy) to 5`}
          </Stat>
          <Stat name="Average target" value={street.target === null ? "–" : dollars(street.target, 2)}>
            {street.target_low !== null &&
              street.target_high !== null &&
              `${dollars(street.target_low)} to ${dollars(street.target_high)}`}
          </Stat>
          <Stat name="Upside to it" value={signedPercent(street.upside)} tone={toneOf(street.upside)}>
            Price {dollars(price, 2)}
          </Stat>
          <Stat name="Targets of the last 90 days" value={street.recent_target === null ? "–" : dollars(street.recent_target, 2)}>
            Average of {street.recent_targets}
          </Stat>
          <Stat name="Analysts" value={String(street.analysts)} />
        </dl>
      </section>
      <div className="split">
        <div className="stack">
          <section>
            <h2>Ratings by month</h2>
            <div className="scroll">
              <table>
                <Headings names={["Month", "Buy", "Hold", "Sell", "Share"]} text={[0, 4]} />
                <tbody>
                  {street.counts.map((row) => (
                    <tr key={row.months_ago}>
                      <th scope="row">{PAST[row.months_ago] ?? `${row.months_ago} months ago`}</th>
                      <td className="number">{row.buy}</td>
                      <td className="number">{row.hold}</td>
                      <td className="number">{row.sell}</td>
                      <td className="meter-cell">
                        <span className="stacked" aria-hidden="true">
                          <span className="buy" style={{ flexGrow: row.buy }} />
                          <span className="hold" style={{ flexGrow: row.hold }} />
                          <span className="sell" style={{ flexGrow: row.sell }} />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="note">
              The research notes themselves are only for the banks' clients. Their ratings, targets and estimates are
              public.
            </p>
          </section>
          <Others street={street} />
        </div>
        <section>
          <h2>Latest changes by firm</h2>
          {street.actions.length === 0 ? (
            <p className="note">None are listed.</p>
          ) : (
            <div className="scroll tall">
              <table>
                <Headings names={["Date", "Firm", "Rating", "Target"]} text={[0, 1, 2]} />
                <tbody>
                  {street.actions.map((row, i) => (
                    <tr key={`${row.day}-${row.firm}-${i}`}>
                      <td className="quiet">{day(row.day)}</td>
                      <th scope="row">{row.firm}</th>
                      <td>
                        {row.rating ?? "–"}
                        <span className={`hint ${row.action === "Upgrade" ? "gain" : row.action === "Downgrade" ? "loss" : ""}`}>
                          {row.action}
                          {row.rating_before && row.rating_before !== row.rating && ` from ${row.rating_before}`}
                        </span>
                      </td>
                      <td className="number">
                        {row.target === null ? "–" : dollars(row.target)}
                        {row.target !== null && row.target_before !== null && row.target !== row.target_before && (
                          <span className="hint">from {dollars(row.target_before)}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

/** The score of the news, and how the headlines were split. */
export function Tone({ sentiment }: { sentiment: Sentiment }) {
  return (
    <div className="tone">
      <Meter value={sentiment.score} />
      <span className="quiet">
        {sentiment.positive} positive, {sentiment.neutral} neutral, {sentiment.negative} negative
      </span>
    </div>
  );
}

const STANCES: Record<Stance, string> = {
  "very positive": "gain",
  positive: "gain",
  neutral: "quiet",
  negative: "loss",
  "very negative": "loss",
};

function News({ sentiment, company }: { sentiment: Company["sentiment"]; company: Company }) {
  if (sentiment === null || sentiment.reason !== null) {
    return (
      <section>
        <h2>News sentiment</h2>
        <p className="note">{sentiment?.reason ?? "Refresh the report to get it."}</p>
      </section>
    );
  }
  return (
    <div className="split">
      <section>
        <h2>News sentiment</h2>
        <Tone sentiment={sentiment} />
        <p className="finding">{sentiment.summary}</p>
        <NewsPoints title="Positives" points={sentiment.positives} />
        <NewsPoints title="Concerns" points={sentiment.concerns} />
        <p className="note">
          {sentiment.model} read {sentiment.read} headlines on {day(sentiment.created)} and labelled each one.{" "}
          {sentiment.items.length} were about {company.ticker}. The score follows from the labels by a fixed rule, in which
          newer ones count more. An AI can misread a headline, so the links lead to the sources.
        </p>
      </section>
      <section>
        <h2>Headlines</h2>
        <div className="scroll tall">
          <table>
            <Headings names={["No.", "Headline", "Reading"]} text={[0, 1, 2]} />
            <tbody>
              {sentiment.items.map((item) => (
                <tr key={item.number}>
                  <td className="quiet">{item.number}</td>
                  <th scope="row" className="wrap">
                    <a href={item.link} target="_blank" rel="noreferrer">
                      {item.title}
                    </a>
                    <span className="hint">{[item.source, day(item.day)].filter(Boolean).join(", ")}</span>
                  </th>
                  <td className={STANCES[item.stance]}>{item.stance[0]?.toUpperCase() + item.stance.slice(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function NewsPoints({ title, points }: { title: string; points: NewsPoint[] }) {
  if (points.length === 0) return null;
  return (
    <>
      <h3>{title}</h3>
      <ul className="points">
        {points.map((point) => (
          <li key={point.text}>
            {point.text} <span className="quiet">[{point.items.join(", ")}]</span>
          </li>
        ))}
      </ul>
    </>
  );
}

const eps = (value: number | null) => (value === null ? "–" : dollars(value, 2));

function Estimates({ street }: { street: Analysts }) {
  const { estimates, surprises, eps_revised_from: before, eps_revised_to: now } = street;
  if (estimates.length === 0 && surprises.length === 0) return null;
  return (
    <div className="split">
      <section>
        <h2>Analysts' estimates</h2>
        <div className="scroll">
          <table>
            <Headings names={["Period", "EPS", "Range", "EPS growth", "Revenue", "Revenue growth", "Analysts"]} />
            <tbody>
              {estimates.map((row) => (
                <tr key={row.period}>
                  <th scope="row">{row.period}</th>
                  <td className="number">{eps(row.eps)}</td>
                  <td className="number quiet">
                    {row.eps_low === null || row.eps_high === null ? "–" : `${eps(row.eps_low)} to ${eps(row.eps_high)}`}
                  </td>
                  <td className="number">{signedPercent(row.eps_growth)}</td>
                  <td className="number">{money(row.revenue)}</td>
                  <td className="number">{signedPercent(row.revenue_growth)}</td>
                  <td className="number quiet">{row.analysts ?? "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {before !== null && now !== null && (
          <p className="note">
            The estimate of next year's earnings was {eps(before)} a share 90 days ago, and is {eps(now)} now.
          </p>
        )}
      </section>
      <section>
        <h2>Earnings surprises</h2>
        <div className="scroll">
          <table>
            <Headings names={["Quarter to", "Reported", "Expected", "Difference"]} />
            <tbody>
              {surprises.map((row) => (
                <tr key={row.quarter}>
                  <th scope="row">{day(row.quarter)}</th>
                  <td className="number">{eps(row.actual)}</td>
                  <td className="number quiet">{eps(row.estimate)}</td>
                  <td className={`number ${toneOf(row.surprise)}`}>{signedPercent(row.surprise)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {street.next_earnings && <p className="note">Next results are expected on {day(street.next_earnings)}.</p>}
      </section>
    </div>
  );
}

function Others({ street }: { street: Analysts }) {
  const { reddit } = street;
  return (
    <section>
      <h2>Short sellers and Reddit</h2>
      <dl className="facts">
        <Fact name="Shares sold short, of those that trade" value={percent(street.short_share)} />
        <Fact name="Change in a month" value={signedPercent(street.short_change)} />
        <Fact name="Days of trading to buy them back" value={decimal(street.short_days, 1)} />
        <Fact
          name="Reddit mentions in the last day"
          value={reddit ? `${reddit.mentions}${reddit.rank === null ? "" : `, number ${reddit.rank} of all stocks`}` : "–"}
        />
        <Fact name="Reddit mentions in the day before" value={reddit ? String(reddit.before) : "–"} />
      </dl>
      <p className="note">
        Shown for context, and not a part of the rating. Short interest comes from Yahoo Finance and mentions from
        ApeWisdom.
      </p>
    </section>
  );
}
