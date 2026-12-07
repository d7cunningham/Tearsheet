/** The pictures of the two tools: code for the backtester, a report for research. */
export function Glyph({ kind, className = "glyph" }: { kind: "code" | "report"; className?: string }) {
  return (
    <svg className={className} viewBox="0 0 120 120" aria-hidden="true">
      {kind === "code" ? (
        <>
          <path d="M38 30L10 60l28 30M82 30l28 30-28 30" />
          <path className="rise" d="M40 76l12-12 10 8 18-22" />
        </>
      ) : (
        <>
          <rect x="24" y="14" width="72" height="92" rx="4" />
          <path d="M38 36h44M38 50h44M38 64h26" />
          <path className="rise" d="M38 92l12-10 10 6 22-18" />
        </>
      )}
    </svg>
  );
}
