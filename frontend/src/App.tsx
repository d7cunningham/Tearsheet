import { useHealth, type HealthState } from "./useHealth";

interface Feature {
  name: string;
  summary: string;
  phase: number;
}

const QUANT: Feature[] = [
  { name: "Backtests", summary: "Write a strategy, run it, read the report", phase: 5 },
  { name: "Validation", summary: "Walk-forward, holdout, deflated Sharpe", phase: 6 },
  { name: "Forward tests", summary: "Frozen code, append-only signal log", phase: 7 },
  { name: "Paper portfolios", summary: "Positions marked to market daily", phase: 7 },
];

const RESEARCH: Feature[] = [
  { name: "Company reports", summary: "DCF, comparables and scenarios", phase: 8 },
  { name: "Filings", summary: "10-K diffs, insider trades, earnings quality", phase: 9 },
  { name: "Investibility score", summary: "Sector percentiles, every weight shown", phase: 11 },
  { name: "Sectors", summary: "Score distribution and ranked names", phase: 12 },
];

export function App() {
  const health = useHealth();

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 17l6-7 4 4 8-9" />
          </svg>
          Tearsheet
        </div>
        <nav aria-label="Main">
          <a className="nav-item" href="/" aria-current="page">
            Overview
          </a>
          <NavGroup title="Quant" features={QUANT} />
          <NavGroup title="Research" features={RESEARCH} />
        </nav>
        <Status state={health} />
      </aside>

      <main>
        <h1>Test the strategy. Research the stock.</h1>
        <p className="lede">
          A backtesting engine and an equity research desk that share the same point-in-time data.
        </p>
        <div className="columns">
          <FeatureList title="Quant" features={QUANT} />
          <FeatureList title="Research" features={RESEARCH} />
        </div>
      </main>
    </div>
  );
}

function NavGroup({ title, features }: { title: string; features: Feature[] }) {
  return (
    <div className="nav-group">
      <div className="nav-title">{title}</div>
      {features.map((feature) => (
        <span key={feature.name} className="nav-item" aria-disabled="true">
          {feature.name}
        </span>
      ))}
    </div>
  );
}

function FeatureList({ title, features }: { title: string; features: Feature[] }) {
  return (
    <section>
      <h2>{title}</h2>
      <ul>
        {features.map((feature) => (
          <li key={feature.name}>
            <div>
              <div className="feature-name">{feature.name}</div>
              <div className="feature-summary">{feature.summary}</div>
            </div>
            <span className="phase">Phase {feature.phase}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Status({ state }: { state: HealthState }) {
  const { tone, label } = describe(state);
  return (
    <div className="status" role="status">
      <span className={`dot ${tone}`} aria-hidden="true" />
      {label}
    </div>
  );
}

function describe(state: HealthState): { tone: string; label: string } {
  switch (state.kind) {
    case "loading":
      return { tone: "idle", label: "Connecting" };
    case "offline":
      return { tone: "bad", label: "Backend offline" };
    case "online":
      return state.health.status === "ok"
        ? { tone: "good", label: `Connected, v${state.health.version}` }
        : { tone: "warn", label: "Storage not writable" };
  }
}
