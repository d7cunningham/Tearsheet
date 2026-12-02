import { type FormEvent, useCallback, useState } from "react";

import { fetchData, startDownload } from "./api";
import { day } from "./format";
import { useJob } from "./useJob";
import { useLoad } from "./useLoad";

export function DataPage() {
  const [version, setVersion] = useState(0);
  // A new function makes useLoad fetch again after a download.
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchData(signal), [version]));
  const { job, error, busy, start, cancel } = useJob();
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

  const problems = (job?.result.updates ?? []).filter((u) => !u.ok || u.message.includes("WARNING"));
  return (
    <>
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
      {busy && (
        <div className="running" role="status">
          <span className="spinner" aria-hidden="true" />
          {job?.progress || "Starting"}…
          <button type="button" className="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
      {(error || job?.error) && (
        <p className="problem" role="alert">
          {error ?? job?.error}
        </p>
      )}
      {!busy && problems.length > 0 && (
        <ul className="problem" role="alert">
          {problems.map((update) => (
            <li key={update.ticker + update.kind}>
              {update.ticker}, {update.kind}: {update.message}
            </li>
          ))}
        </ul>
      )}
      {state.kind === "failed" && <p className="note">Can't load the list. Check that the backend is running.</p>}
      {state.kind === "ready" && tickers.length === 0 && <p className="note">Nothing downloaded yet.</p>}
      {tickers.length > 0 && (
        <div className="scroll">
          <table className="reports">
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
    </>
  );
}
