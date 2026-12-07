import type { ReactNode } from "react";

/** One line of a list of figures. */
export function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

/** One large figure in a row of them. `tone` colours gains and losses. */
export function Stat({ name, value, tone, children }: { name: string; value: string; tone?: string; children?: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd className={tone}>{value}</dd>
      {children && <dd className="quiet">{children}</dd>}
    </div>
  );
}

/**
 * The class that colours a share by its sign. `digits` is how many decimals of a percentage are shown, so that a
 * figure that shows as 0% isn't coloured as a gain or a loss.
 */
export const toneOf = (value: number | null | undefined, digits = 1) => {
  const shown = value == null ? 0 : Math.round(value * 100 * 10 ** digits);
  return shown === 0 ? "" : shown < 0 ? "loss" : "gain";
};

export function Warnings({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <section className="warnings" aria-label="Warnings">
      <h2>Warnings</h2>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

export function ScaleToggle({ log, onChange }: { log: boolean; onChange: (log: boolean) => void }) {
  return (
    <div className="toggle" role="group" aria-label="Scale">
      <button type="button" aria-pressed={!log} onClick={() => onChange(false)}>
        Linear
      </button>
      <button type="button" aria-pressed={log} onClick={() => onChange(true)}>
        Log
      </button>
    </div>
  );
}

/** A line of column headings. The first one is text and the others are numbers, unless listed. */
export function Headings({ names, text = [0] }: { names: string[]; text?: number[] }) {
  return (
    <thead>
      <tr>
        {names.map((name, i) => (
          <th key={name || i} scope="col" className={text.includes(i) ? undefined : "number"}>
            {name}
          </th>
        ))}
      </tr>
    </thead>
  );
}
