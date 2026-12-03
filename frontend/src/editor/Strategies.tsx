import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";

import { deleteStrategy, fetchStrategies, saveStrategy } from "../api";
import { DeleteButton } from "../DeleteButton";
import { useLoad } from "../useLoad";
import { saveDraft } from "./drafts";
import { fileName, fillTemplate, type Template, TEMPLATES } from "./templates";

/** The strategy files, and a way to add one. */
export function Strategies() {
  const state = useLoad(fetchStrategies);
  const [deleted, setDeleted] = useState<string[]>([]);
  const [adding, setAdding] = useState(false);
  const strategies = state.kind === "ready" ? state.data.filter((s) => !deleted.includes(s.name)) : [];
  return (
    <section>
      <div className="section-head">
        <h2>Strategies</h2>
        <button type="button" className={`button ${adding ? "" : "primary"}`} onClick={() => setAdding(!adding)}>
          {adding ? "Cancel" : "New strategy"}
        </button>
      </div>
      {adding && <NewStrategy />}
      {state.kind === "loading" && <p className="note">Loading…</p>}
      {state.kind === "failed" && <p className="note">Can't load strategies. Check that the backend is running.</p>}
      {state.kind === "ready" && strategies.length === 0 && <p className="note">Nothing here yet.</p>}
      <ul className="rows">
        {strategies.map((strategy) => (
          <li key={strategy.name}>
            <div>
              <Link to={`/strategies/${strategy.name}`}>{strategy.name}</Link>
              <span className="hint">{strategy.summary || "No description"}</span>
            </div>
            <DeleteButton
              name={strategy.name}
              onDelete={() => deleteStrategy(strategy.name, strategy.version)}
              onDeleted={() => {
                saveDraft(strategy.name, null);
                setDeleted((names) => [...names, strategy.name]);
              }}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

function NewStrategy() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [template, setTemplate] = useState<Template>("rebalance");
  const [error, setError] = useState<string | null>(null);
  const file = fileName(title);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Give it a name that contains at least one letter.");
      return;
    }
    try {
      await saveStrategy(file, fillTemplate(template, file), null);
      navigate(`/strategies/${file}`);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  return (
    <form className="form" onSubmit={create}>
      <label>
        Name
        <input value={title} onChange={(e) => setTitle(e.target.value)} autoComplete="off" />
      </label>
      {file && <p className="hint">Saved as strategies/{file}.py</p>}
      <fieldset>
        <legend>Start from</legend>
        {(Object.keys(TEMPLATES) as Template[]).map((key) => (
          <label key={key} className="choice">
            <input type="radio" name="template" checked={template === key} onChange={() => setTemplate(key)} />
            <span>
              {TEMPLATES[key].label}
              <span className="hint">{TEMPLATES[key].detail}</span>
            </span>
          </label>
        ))}
      </fieldset>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className="button primary">
        Create strategy
      </button>
    </form>
  );
}
