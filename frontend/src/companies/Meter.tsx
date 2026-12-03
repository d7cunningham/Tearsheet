import { decimal } from "../format";

/** A score or percentile as a bar from 0 to 100, with a mark at the middle. */
export function Meter({ value }: { value: number | null }) {
  return (
    <span className="meter">
      <span className="meter-track" aria-hidden="true">
        {value !== null && <span className="meter-fill" style={{ width: `${value}%` }} />}
      </span>
      <span className="meter-value">{decimal(value, 0)}</span>
    </span>
  );
}
