import { Fragment, type ReactNode, useState } from "react";

import type { Company, FundHolding, TextChange, TextComparison } from "../api";
import { day, dollars, money, percent, shares, signedPercent } from "../format";
import { Fact } from "../parts";
import type { TabProps } from "./CompanyPage";
import { News } from "./Street";

const STATUS = { flag: "⚠ Flagged", ok: "✓ Fine", unknown: "– Unknown" };

export function Filings(props: TabProps) {
  const { filings, rating } = props.company;
  return (
    <>
      {rating !== null && <News company={props.company} />}
      <section>
        <h2>Earnings quality</h2>
        <ul className="checks">
          {filings.quality.map((check) => (
            <li key={check.name}>
              <span className={`check ${check.status}`}>{STATUS[check.status]}</span>
              <div>
                {check.name}
                <span className="hint">{check.detail}</span>
              </div>
            </li>
          ))}
        </ul>
      </section>
      {filings.texts.map((text) => (
        <Wording key={text.form} text={text} />
      ))}
      <Insiders insiders={filings.insiders} />
      <Owners {...props} />
      <section>
        <h2>Announcements of the past year</h2>
        {filings.events.length === 0 ? (
          <p className="note">It filed no 8-K reports.</p>
        ) : (
          <div className="scroll tall">
            <table>
              <thead>
                <tr>
                  <th scope="col">Filed</th>
                  <th scope="col">Subject</th>
                  <th scope="col">
                    <span className="sr-only">Filing</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {filings.events.map((event) => (
                  <tr key={event.link}>
                    <td>{day(event.filed)}</td>
                    <td className="wrap">{event.events.join(", ")}</td>
                    <td className="number">
                      <Source href={event.link}>8-K</Source>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function Source({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

// Wording

function Wording({ text }: { text: TextComparison }) {
  return (
    <section>
      <h2>Wording changes in the {text.form}</h2>
      <p className="note lead">
        The <Source href={text.link}>report filed {day(text.filed)}</Source> against{" "}
        <Source href={text.previous_link}>the one filed {day(text.previous_filed)}</Source>. Paragraphs where only
        numbers changed are left out.
      </p>
      {text.sections.map((section) => (
        <div key={section.name}>
          <h3>{section.name}</h3>
          <dl className="stats small">
            <Stat name="Words" value={`${count(section.words_before)} → ${count(section.words)}`} />
            <Stat name="Added" value={count(section.words_added)} />
            <Stat name="Removed" value={count(section.words_removed)} />
            <Stat name="Similarity" value={percent(section.similarity)} />
          </dl>
          <Changes changes={section.changes} total={section.total_changes} />
        </div>
      ))}
      {text.skipped.length > 0 && (
        <p className="note">
          Not compared: {text.skipped.join(" and ").toLowerCase()}. At least one of the reports doesn't have the full
          section, or lays it out in an unusual way. A 10-Q often just refers to the risks in the 10-K.
        </p>
      )}
    </section>
  );
}

const count = (value: number) => value.toLocaleString("en-US");

function Stat({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

const FIRST = 4;
const KINDS = { added: "New paragraph", removed: "Removed paragraph", reworded: "Reworded" };

function Changes({ changes, total }: { changes: TextChange[]; total: number }) {
  const [all, setAll] = useState(false);
  if (changes.length === 0) return <p className="note">The wording is the same.</p>;
  return (
    <>
      <ol className="changes">
        {changes.slice(0, all ? undefined : FIRST).map((change, i) => (
          <li key={i}>
            <p className="hint">{KINDS[change.kind]}</p>
            <p>
              {change.pieces.map((piece, j) => (
                <Fragment key={j}>
                  {piece.kind === "added" && <ins>{piece.text}</ins>}
                  {piece.kind === "removed" && <del>{piece.text}</del>}
                  {piece.kind === "same" && shorten(piece.text, j === 0, j === change.pieces.length - 1)}{" "}
                </Fragment>
              ))}
            </p>
          </li>
        ))}
      </ol>
      {!all && changes.length > FIRST && (
        <button type="button" className="button" onClick={() => setAll(true)}>
          {total > changes.length ? `Show the ${changes.length} largest of ${total} changes` : `Show all ${total} changes`}
        </button>
      )}
    </>
  );
}

const CONTEXT = 18;

/** Cuts out the middle of long unchanged text, keeping the words next to a change. */
export function shorten(text: string, first: boolean, last: boolean): string {
  const words = text.split(" ");
  if (words.length <= 2 * CONTEXT + 4) return text;
  const start = first ? "" : words.slice(0, CONTEXT).join(" ");
  const end = last ? "" : words.slice(-CONTEXT).join(" ");
  return `${start} … ${end}`.trim();
}

// Insiders

function Insiders({ insiders }: { insiders: Company["filings"]["insiders"] }) {
  const { bought, sold } = insiders;
  const side = (total: typeof bought) =>
    total.trades === 0
      ? "None"
      : `${money(total.value)} by ${total.people} ${total.people === 1 ? "person" : "people"}`;
  return (
    <section>
      <h2>Insider trades</h2>
      <dl className="facts">
        <Fact name="Bought" value={side(bought)} />
        <Fact name="Sold" value={side(sold)} />
        {sold.trades > 0 && (
          <Fact name="Sold under a plan made in advance" value={money(sold.planned_value)} />
        )}
      </dl>
      <p className="note">
        Directors, senior officers and large owners, since {day(insiders.since)}. Only trades at market prices count, so
        not grants or shares withheld for tax. People sell for many reasons, but usually buy for one.
      </p>
      {insiders.trades.length > 0 && (
        <div className="scroll tall">
          <table>
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Person</th>
                <th scope="col" className="number">
                  Shares
                </th>
                <th scope="col" className="number">
                  Price
                </th>
                <th scope="col" className="number">
                  Value
                </th>
                <th scope="col">
                  <span className="sr-only">Filing</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {insiders.trades.map((trade, i) => (
                <tr key={`${trade.link}${i}`}>
                  <td>{day(trade.day)}</td>
                  <td>
                    {trade.owner}
                    <span className="quiet">
                      , {trade.role}
                      {trade.planned && " (planned)"}
                    </span>
                  </td>
                  <td className="number">{shares(trade.shares)}</td>
                  <td className="number">{trade.price === null ? "–" : dollars(trade.price, 2)}</td>
                  <td className="number">{money(trade.value)}</td>
                  <td className="number">
                    <Source href={trade.link}>Form 4</Source>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {insiders.trades.length > 0 && insiders.trades.length < bought.trades + sold.trades && (
        <p className="note">
          The {insiders.trades.length} largest of {bought.trades + sold.trades} trades. Negative shares are sales.
        </p>
      )}
    </section>
  );
}

// Fund holdings

function Owners({ company, rebuild, busy }: TabProps) {
  const { ownership } = company.filings;
  return (
    <section>
      <div className="section-head">
        <h2>Fund holdings</h2>
        <button type="button" className="button" onClick={() => rebuild({ holdings: true })} disabled={busy}>
          {ownership ? "Check for a new quarter" : "Download fund holdings"}
        </button>
      </div>
      {ownership === null ? (
        <p className="note">
          Large investment managers report what they own every quarter. The SEC publishes the reports of all managers
          together, so this downloads about 200 MB once and then works for every company. If it is already downloaded,
          the data doesn't cover this company.
        </p>
      ) : (
        <>
          <dl className="facts">
            <Fact
              name="Held by managers"
              value={`${percent(ownership.part)} of all shares`}
            />
            <Fact name="Change in the quarter" value={signedPercent(ownership.growth)} />
            <Fact name="Managers" value={count(ownership.managers)} />
            <Fact name="New and closed positions" value={`${count(ownership.new)} new, ${count(ownership.gone)} closed`} />
          </dl>
          <p className="note">
            Form 13F reports for {day(ownership.quarter)}, against {day(ownership.previous)}. They are filed up to 45
            days later, leave out short positions, and only cover managers with over $100 million. Changes only count
            managers that reported for both quarters.
          </p>
          <h3>Largest holders</h3>
          <Holders rows={ownership.largest} />
          <div className="split">
            <div>
              <h3>Largest purchases</h3>
              <Holders rows={ownership.buyers.slice(0, 8)} />
            </div>
            <div>
              <h3>Largest sales</h3>
              <Holders rows={ownership.sellers.slice(0, 8)} />
            </div>
          </div>
        </>
      )}
    </section>
  );
}

const millions = (value: number) =>
  value === 0 ? "0" :
  `${value < 0 ? "−" : ""}${(Math.abs(value) / 1e6).toLocaleString("en-US", { maximumFractionDigits: 1 })}M`;

function describeChange({ before, change, shares: now }: FundHolding): string {
  if (before === null || change === null) return "No earlier report";
  if (before === 0) return "New";
  return now === 0 ? "Sold all" : millions(change);
}

function Holders({ rows }: { rows: FundHolding[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Manager</th>
            <th scope="col" className="number">
              Shares
            </th>
            <th scope="col" className="number">
              Change
            </th>
            <th scope="col" className="number">
              Of company
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.manager}>
              <th scope="row" className="wrap">
                {row.manager}
              </th>
              <td className="number">{millions(row.shares)}</td>
              <td className="number">{describeChange(row)}</td>
              <td className="number">{percent(row.part, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
