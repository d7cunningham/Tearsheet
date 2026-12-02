/** Unsaved code, kept for this browser tab so that leaving the page doesn't lose it. */

export interface Draft {
  source: string;
  /** The saved version the draft started from. */
  version: string;
}

const key = (name: string) => `tearsheet.draft.${name}`;

export function loadDraft(name: string): Draft | null {
  try {
    return JSON.parse(sessionStorage.getItem(key(name)) ?? "null") as Draft | null;
  } catch {
    return null;
  }
}

export function saveDraft(name: string, draft: Draft | null) {
  try {
    if (draft) sessionStorage.setItem(key(name), JSON.stringify(draft));
    else sessionStorage.removeItem(key(name));
  } catch {
    // Storage can be full or blocked. The warning on closing the tab still applies.
  }
}
