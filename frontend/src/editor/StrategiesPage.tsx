import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";

import { deleteStrategy, fetchStrategies, saveStrategy } from "../api";
import { DeleteButton } from "../DeleteButton";
import { day } from "../format";
import { useLoad } from "../useLoad";
import { saveDraft } from "./drafts";
import { fileName, fillTemplate, type Template, TEMPLATES } from "./templates";

export function StrategiesPage() {
  const state = useLoad(fetchStrategies);
  const [deleted, setDeleted] = useState<string[]>([]);
  const strategies = state.kind === "ready" ? state.data.filter((s) => !deleted.includes(s.name)) : [];
  return (
    <>
      <h1>Strategies</h1>
      <p className="lede">Write a strategy in Python, backtest it, then check whether the result holds up.</p>
      <div className="split list-and-form">
        <section>
          <h2>Your strategies</h2>
          {state.kind === "loading" && <p className="note">Loading…</p>}
          {state.kind === "failed" && (
            <p className="note">Can't load strategies. Check that the backend is running.</p>
          )}
          {state.kind === "ready" && strategies.length === 0 && (
            <p className="note">Nothing here yet. Create your first one to get started.</p>
          )}
          {state.kind === "ready" && (
            <ul className="features">
              {strategies.map((strategy) => (
                <li key={strategy.name}>
                  <div>
                    <Link className="feature-name" to={`/strategies/${strategy.name}`}>
                      {strategy.name}
                    </Link>
                    <div className="feature-summary">{strategy.summary || "No description"}</div>
                  </div>
                  <div className="phase">
                    {day(strategy.modified)}
                    <DeleteButton
                      name={strategy.name}
                      onDelete={() => deleteStrategy(strategy.name, strategy.version)}
                      onDeleted={() => {
                        saveDraft(strategy.name, null);
                        setDeleted((names) => [...names, strategy.name]);
                      }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <h2>New strategy</h2>
          <NewStrategy />
        </section>
      </div>
    </>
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
