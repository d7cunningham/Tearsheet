import { useState } from "react";

import { isNotFound } from "./api";

interface Props {
  /** What is being deleted, for screen readers. */
  name: string;
  onDelete: () => Promise<void>;
  onDeleted: () => void;
}

/** Asks for a second click before deleting. */
export function DeleteButton({ name, onDelete, onDeleted }: Props) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setBusy(true);
    try {
      await onDelete();
      onDeleted();
    } catch (problem) {
      // Already gone, perhaps from another tab, is what was wanted.
      if (isNotFound(problem)) {
        onDeleted();
        return;
      }
      setError(problem instanceof TypeError ? "Can't reach the backend" : (problem as Error).message);
      setAsking(false);
      setBusy(false);
    }
  }

  if (!asking) {
    return (
      <span className="delete">
        {error && <span role="alert">{error}</span>}
        <button type="button" className="text-button" aria-label={`Delete ${name}`} onClick={() => setAsking(true)}>
          Delete
        </button>
      </span>
    );
  }
  return (
    <span className="delete">
      <button
        type="button"
        className="text-button danger"
        aria-label={`Delete ${name} for good`}
        onClick={() => void remove()}
        disabled={busy}
      >
        Delete for good
      </button>
      {/* Takes the place of the first button, so a double click changes nothing. */}
      <button type="button" className="text-button" autoFocus onClick={() => setAsking(false)} disabled={busy}>
        Keep
      </button>
    </span>
  );
}
