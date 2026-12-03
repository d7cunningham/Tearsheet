import { type FormEvent, useState } from "react";

import { explainError } from "../api";
import { day } from "../format";
import type { TabProps } from "./CompanyPage";

const FIELDS = [
  ["thesis", "Thesis", "Why the market has this company wrong, and what it is worth."],
  ["catalysts", "Catalysts", "What could make the price move, and when."],
  ["risks", "What would prove me wrong", "Facts that would change your mind, such as a margin below a set level."],
] as const;

export function Thesis({ company, save }: TabProps) {
  const { notes } = company;
  const [draft, setDraft] = useState({ thesis: notes.thesis, catalysts: notes.catalysts, risks: notes.risks });
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const changed = FIELDS.some(([name]) => draft[name] !== notes[name]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setProblem(null);
    try {
      await save(draft);
    } catch (error) {
      setProblem(explainError(error));
    }
    setSaving(false);
  }

  return (
    <section>
      <h2>My thesis</h2>
      <form className="form thesis" onSubmit={(event) => void submit(event)}>
        {FIELDS.map(([name, label, hint]) => (
          <label key={name}>
            <span className="thesis-name">{label}</span>
            <textarea
              rows={name === "thesis" ? 9 : 5}
              maxLength={20_000}
              placeholder={hint}
              value={draft[name]}
              onChange={(e) => setDraft({ ...draft, [name]: e.target.value })}
            />
          </label>
        ))}
        <div className="actions">
          <button type="submit" className="button primary" disabled={!changed || saving}>
            Save
          </button>
          <span className="quiet" role="status">
            {changed ? "Not saved yet" : notes.updated ? `Saved ${day(notes.updated)}` : ""}
          </span>
        </div>
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
      </form>
      <p className="note">Refreshing the report keeps what you wrote.</p>
    </section>
  );
}
