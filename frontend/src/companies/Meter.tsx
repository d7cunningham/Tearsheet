import { decimal } from "../format";

/** A score or percentile as a bar from 0 to 100, with a mark at the middle.
 * The colours change where a rating does. */
const tone = (value: number) => (value >= 60 ? "gain" : value <= 40 ? "loss" : "");

export function Meter({ value }: { value: number | null }) {
  return (
    <span className="meter">
      <span className="meter-track" aria-hidden="true">
        {value !== null && <span className={`meter-fill ${tone(value)}`} style={{ width: `${value}%` }} />}
      </span>
      <span className="meter-value">{decimal(value, 0)}</span>
    </span>
  );
}
