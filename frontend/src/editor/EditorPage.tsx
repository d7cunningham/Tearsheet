import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { ApiError, fetchStrategy, isNotFound, saveStrategy, startDownload, startRun, type StrategyFile } from "../api";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { CodeEditor } from "./CodeEditor";
import { loadDraft, saveDraft } from "./drafts";
import { RunResult } from "./RunResult";
import { Reference, RunSettings } from "./RunSettings";
import { loadForm, rememberForm, toRequest } from "./settings";

export default function EditorPage() {
  const { name = "" } = useParams();
  const state = useLoad(useCallback((signal: AbortSignal) => fetchStrategy(name, signal), [name]));
  if (state.kind === "loading") return <p className="quiet">Loading strategy…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Strategy not found" : "Can't load this strategy"}</h1>
        <p className="lede">
          <Link to="/strategies">All strategies</Link>
        </p>
      </>
    );
  }
  return <Workbench key={name} file={state.data} />;
}

function Workbench({ file }: { file: StrategyFile }) {
  const navigate = useNavigate();
  const [saved, setSaved] = useState(file);
  const [draft] = useState(() => loadDraft(file.name));
  const [source, setSource] = useState(draft?.source ?? file.source);
  // The version the code on screen started from. An old draft may predate the file on disk.
  const [basedOn, setBasedOn] = useState(draft?.version ?? file.version);
  const [form, setForm] = useState(loadForm);
  const [notice, setNotice] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [panel, setPanel] = useState<"settings" | "reference">("settings");
  const { job, error, busy, start, cancel } = useJob();
  const changed = source !== saved.source;

  useEffect(() => {
    saveDraft(file.name, changed ? { source, version: basedOn } : null);
    if (!changed) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [file.name, source, changed, basedOn]);

  /** Saves the code and returns whether the file now matches the screen. */
  async function save(replacing: string | null = basedOn): Promise<boolean> {
    setNotice(null);
    if (!changed && !conflict) return true;
    try {
      const written = await saveStrategy(file.name, source, replacing);
      setSaved(written);
      setBasedOn(written.version);
      setConflict(false);
      return true;
    } catch (problem) {
      setConflict(problem instanceof ApiError && problem.status === 409);
      setNotice(problem instanceof TypeError ? "Can't reach the backend, so nothing was saved." : (problem as Error).message);
      return false;
    }
  }

  async function run(kind: "backtest" | "validation") {
    if (busy) return;
    const request = toRequest(form, kind, source);
    if (typeof request === "string") {
      setNotice(request);
      return;
    }
    if (!(await save())) return;
    await start(
      () => startRun(request),
      (done) => {
        if (done.result.validation_id) navigate(`/validation/${done.result.validation_id}`);
      },
    );
  }

  /** Downloads what a failed run was missing, then runs it again. */
  function download(tickers: string[]) {
    const kind = job?.kind === "validation" ? "validation" : "backtest";
    void start(
      () => startDownload(tickers),
      (done) => {
        const updates = done.result.updates ?? [];
        if (updates.every((update) => update.ok)) void run(kind);
      },
    );
  }

  async function resolve(keep: "mine" | "theirs") {
    try {
      const latest = await fetchStrategy(file.name);
      if (keep === "mine") {
        await save(latest.version);
        return;
      }
      setSaved(latest);
      setSource(latest.source);
      setBasedOn(latest.version);
      setConflict(false);
      setNotice(null);
    } catch (problem) {
      if (!isNotFound(problem)) setNotice((problem as Error).message);
      else if (keep === "mine") await save(null);
      else setNotice("The file was deleted. Keep yours to create it again.");
    }
  }

  const problem = useMemo(
    () => (job?.state === "failed" && job.error_line ? { line: job.error_line, message: job.error ?? "" } : null),
    [job],
  );

  return (
    <article className="workbench">
      <header className="workbench-head">
        <div>
          <p className="crumb">
            <Link to="/strategies">Strategies</Link>
          </p>
          <h1>{file.name}</h1>
        </div>
        <div className="actions">
          <span className="quiet" role="status">
            {changed ? "Unsaved changes" : "Saved"}
          </span>
          <button type="button" className="button" onClick={() => void save()} disabled={!changed}>
            Save
          </button>
          <button type="button" className="button" onClick={() => void run("validation")} disabled={busy}>
            Validate
          </button>
          <button type="button" className="button primary" onClick={() => void run("backtest")} disabled={busy}>
            Backtest
          </button>
        </div>
      </header>

      {notice && (
        <div className="problem" role="alert">
          {notice}
          {conflict && (
            <span className="actions">
              <button type="button" className="button" onClick={() => void resolve("theirs")}>
                Load the file, dropping my changes
              </button>
              <button type="button" className="button" onClick={() => void resolve("mine")}>
                Keep mine, replacing the file
              </button>
            </span>
          )}
        </div>
      )}

      <div className="bench">
        <CodeEditor
          value={source}
          onChange={setSource}
          onSave={() => void save()}
          onRun={() => void run("backtest")}
          problem={problem}
        />
        <aside>
          <div className="toggle" role="group" aria-label="Side panel">
            <button type="button" aria-pressed={panel === "settings"} onClick={() => setPanel("settings")}>
              Settings
            </button>
            <button type="button" aria-pressed={panel === "reference"} onClick={() => setPanel("reference")}>
              Reference
            </button>
          </div>
          {panel === "settings" ? (
            <RunSettings
              form={form}
              onChange={(next) => {
                setForm(next);
                rememberForm(next);
              }}
            />
          ) : (
            <Reference />
          )}
        </aside>
      </div>

      <section aria-label="Result" className="result">
        <RunResult job={job} error={error} onCancel={cancel} onDownload={download} />
      </section>
    </article>
  );
}
