import { Strategies } from "../editor/Strategies";
import { ForwardTests } from "../live/ForwardTests";
import { Results } from "./Results";

export function BacktesterPage() {
  return (
    <>
      <h1 className="sr-only">Backtester</h1>
      <div className="side-by-side">
        <Strategies />
        <div className="stack">
          <Results />
          <ForwardTests />
        </div>
      </div>
    </>
  );
}
