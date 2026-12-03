import { lazy, Suspense } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router";

import { CompaniesPage } from "./companies/CompaniesPage";
import { CompanyPage } from "./companies/CompanyPage";
import { DataPage } from "./DataPage";
import { StrategiesPage } from "./editor/StrategiesPage";
import { ForwardPage } from "./live/ForwardPage";
import { ForwardTestPage } from "./live/ForwardTestPage";
import { PortfolioPage } from "./live/PortfolioPage";
import { PortfoliosPage } from "./live/PortfoliosPage";
import { ReportPage } from "./report/ReportPage";
import { ResultsPage } from "./results/ResultsPage";
import { type HealthState, useHealth } from "./useHealth";
import { ValidationPage } from "./validation/ValidationPage";

// The code editor is large, so it is only loaded when needed.
const EditorPage = lazy(() => import("./editor/EditorPage"));

interface Feature {
  name: string;
  summary: string;
  phase: number;
  /** Where the feature lives, once it exists. */
  path?: string;
  /** Other addresses that belong to it. */
  also?: string[];
}

const QUANT: Feature[] = [
  { name: "Strategies", summary: "Write and run them in Python", phase: 5, path: "/strategies" },
  {
    name: "Results",
    summary: "Backtests, validations and holdout tests",
    phase: 6,
    path: "/results",
    also: ["/backtests/", "/validation/"],
  },
  { name: "Forward tests", summary: "Frozen code, append-only signal log", phase: 7, path: "/forward" },
  { name: "Paper portfolios", summary: "Your own trades, marked to market daily", phase: 7, path: "/portfolios" },
  { name: "Data", summary: "Download prices and SEC financials", phase: 5, path: "/data" },
];

const RESEARCH: Feature[] = [
  {
    name: "Company reports",
    summary: "Valuation, business, filings and your thesis",
    phase: 8,
    path: "/companies",
  },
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
          <NavLink className="nav-item" to="/" end>
            Overview
          </NavLink>
          <NavGroup title="Quant" features={QUANT} />
          <NavGroup title="Research" features={RESEARCH} />
        </nav>
        <Status state={health} />
      </aside>

      <main>
        <Routes>
          <Route index element={<Overview />} />
          <Route path="strategies" element={<StrategiesPage />} />
          <Route
            path="strategies/:name"
            element={
              <Suspense fallback={<p className="quiet">Loading the editor…</p>}>
                <EditorPage />
              </Suspense>
            }
          />
          <Route path="validation/:id" element={<ValidationPage />} />
          <Route path="forward" element={<ForwardPage />} />
          <Route path="forward/:id" element={<ForwardTestPage />} />
          <Route path="portfolios" element={<PortfoliosPage />} />
          <Route path="portfolios/:id" element={<PortfolioPage />} />
          <Route path="companies" element={<CompaniesPage />} />
          <Route path="companies/:ticker/:tab?" element={<CompanyPage />} />
          <Route path="data" element={<DataPage />} />
          <Route path="results" element={<ResultsPage />} />
          {/* These had their own pages before. */}
          <Route path="backtests" element={<Navigate to="/results" replace />} />
          <Route path="validation" element={<Navigate to="/results" replace />} />
          <Route path="backtests/:id" element={<ReportPage />} />
          <Route path="*" element={<h1>Page not found</h1>} />
        </Routes>
      </main>
    </div>
  );
}

function Overview() {
  return (
    <>
      <h1>Test the strategy. Research the stock.</h1>
      <p className="lede">
        A backtesting engine and an equity research desk that share the same point-in-time data.
      </p>
      <div className="columns">
        <FeatureList title="Quant" features={QUANT} />
        <FeatureList title="Research" features={RESEARCH} />
      </div>
    </>
  );
}

function NavGroup({ title, features }: { title: string; features: Feature[] }) {
  const { pathname } = useLocation();
  return (
    <div className="nav-group">
      <div className="nav-title">{title}</div>
      {features.map((feature) =>
        feature.path ? (
          <Link
            key={feature.name}
            className="nav-item"
            to={feature.path}
            aria-current={
              [feature.path, ...(feature.also ?? [])].some((path) => pathname.startsWith(path)) ? "page" : undefined
            }
          >
            {feature.name}
          </Link>
        ) : (
          <span key={feature.name} className="nav-item" aria-disabled="true">
            {feature.name}
          </span>
        ),
      )}
    </div>
  );
}

function FeatureList({ title, features }: { title: string; features: Feature[] }) {
  return (
    <section>
      <h2>{title}</h2>
      <ul className="features">
        {features.map((feature) => (
          <li key={feature.name}>
            <div>
              <div className="feature-name">{feature.name}</div>
              <div className="feature-summary">{feature.summary}</div>
            </div>
            {feature.path ? (
              <Link to={feature.path}>Open</Link>
            ) : (
              <span className="phase">Phase {feature.phase}</span>
            )}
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
