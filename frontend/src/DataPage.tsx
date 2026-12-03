import { type FormEvent, useCallback, useState } from "react";

import { fetchData, startDownload } from "./api";
import { day } from "./format";
import { JobStatus } from "./JobStatus";
import { useJob } from "./useJob";
import { useLoad } from "./useLoad";

export function DataPage() {
  const [version, setVersion] = useState(0);
  // A new function makes useLoad fetch again after a download.
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchData(signal), [version]));
  const run = useJob();
  const { busy, start } = run;
  const [text, setText] = useState("");
  const tickers = state.kind === "ready" ? state.data.tickers : [];

  const download = (names: string[]) =>
    void start(
      () => startDownload(names),
      () => setVersion((old) => old + 1),
    );

  function add(event: FormEvent) {
    event.preventDefault();
    const names = text.split(/[\s,]+/).filter(Boolean);
    if (names.length) download(names);
  }

  return (
    <>
      <section>
        <h1>Data</h1>
        <p className="lede">
          Prices come from Yahoo Finance and financials from the SEC. Backtests only read what is stored here.
        </p>
        <form className="form inline" onSubmit={add}>
          <label>
            Tickers
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="AAPL MSFT TLT" autoComplete="off" />
          </label>
          <button type="submit" className="button primary" disabled={busy}>
            Download
          </button>
          <button
            type="button"
            className="button"
            disabled={busy || tickers.length === 0}
            onClick={() => download(tickers.map((row) => row.ticker))}
          >
            Update all
          </button>
        </form>
        {state.kind === "ready" && !state.data.sec_contact_set && (
          <p className="note">
            Company financials are off. The SEC asks for a contact, which you can set as{" "}
            <code>TEARSHEET_SEC_USER_AGENT</code> in <code>.env</code>.
          </p>
        )}
        <JobStatus run={run} />
      </section>
      <section>
        <h2>Stored tickers{tickers.length > 0 && `, ${tickers.length.toLocaleString("en-US")}`}</h2>
        {state.kind === "failed" && <p className="note">Can't load the list. Check that the backend is running.</p>}
        {state.kind === "ready" && tickers.length === 0 && <p className="note">Nothing downloaded yet.</p>}
        {tickers.length > 0 && (
          <div className="scroll tall list">
            <table>
              <thead>
                <tr>
                  <th scope="col">Ticker</th>
                  <th scope="col">From</th>
                  <th scope="col">To</th>
                  <th scope="col" className="number">
                    Trading days
                  </th>
                  <th scope="col">SEC financials</th>
                </tr>
              </thead>
              <tbody>
                {tickers.map((row) => (
                  <tr key={row.ticker}>
                    <th scope="row">{row.ticker}</th>
                    <td>{day(row.first)}</td>
                    <td>{day(row.last)}</td>
                    <td className="number">{row.days.toLocaleString("en-US")}</td>
                    <td className={row.financials ? "" : "quiet"}>{row.financials ? "Yes" : "No"}</td>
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
