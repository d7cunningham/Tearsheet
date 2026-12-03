import type { TabProps } from "./CompanyPage";

/** Stands in for a part that didn't exist yet when the report was made. */
export function Outdated({ part, rebuild, busy }: { part: string } & Pick<TabProps, "rebuild" | "busy">) {
  return (
    <section>
      <p>This report was made before reports had a {part} part.</p>
      <button type="button" className="button spaced" onClick={() => rebuild()} disabled={busy}>
        Refresh the report
      </button>
    </section>
  );
}
