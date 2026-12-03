import type { ForwardSummary, Result } from "../api";

/** The latest result of each kind for one version of a strategy. */
export type Steps = Partial<Record<Result["kind"], Result>>;

export interface Group {
  name: string;
  /** Results for the logic and settings that were run last, newest first. */
  current: Result[];
  /** Results for anything else this strategy has been. */
  earlier: Result[];
  steps: Steps;
}

/** `results` must be newest first, as the backend sends them. */
export function groupResults(results: Result[]): Group[] {
  const byName = new Map<string, Result[]>();
  for (const result of results) {
    byName.set(result.name, [...(byName.get(result.name) ?? []), result]);
  }
  return [...byName].map(([name, all]) => {
    const version = all[0]?.version;
    const current = all.filter((result) => result.version === version);
    return {
      name,
      current,
      earlier: all.filter((result) => result.version !== version),
      steps: findSteps(current),
    };
  });
}

export function findSteps(results: Result[]): Steps {
  const steps: Steps = {};
  for (const result of results) steps[result.kind] ??= result;
  return steps;
}

export const resultPath = (result: Result) =>
  result.kind === "validation" ? `/validation/${result.id}` : `/backtests/${result.id}`;

/** The running test of one version of a strategy, or else its latest stopped one. */
export function findForward(tests: ForwardSummary[], version: string | undefined): ForwardSummary | undefined {
  const same = tests.filter((test) => test.version !== undefined && test.version === version);
  return same.find((test) => test.status === "running") ?? same[0];
}
