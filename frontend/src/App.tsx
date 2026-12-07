import { lazy, Suspense } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router";

import { BacktesterPage } from "./backtester/BacktesterPage";
import { CompanyPage } from "./companies/CompanyPage";
import { CompanySearch } from "./companies/CompanySearch";
import { ResearchPage } from "./companies/ResearchPage";
import { DataPage } from "./DataPage";
import { Glyph } from "./Glyph";
import { GuidePage } from "./GuidePage";
import { HomePage } from "./HomePage";
import { ForwardTestPage } from "./live/ForwardTestPage";
import { ReportPage } from "./report/ReportPage";
import { type HealthState, useHealth } from "./useHealth";

// The code editor is large, so it is only loaded when needed.
const EditorPage = lazy(() => import("./editor/EditorPage"));

/** The two main parts, with the addresses that belong to each. */
const PARTS = [
  { name: "Backtester", path: "/backtester", also: ["/backtests/", "/strategies/", "/forward/"], glyph: "code" },
  { name: "Research", path: "/research", also: [], glyph: "report" },
] as const;

/** Pages that existed before, and what replaced them. */
const MOVED: Record<string, string> = {
  strategies: "/backtester",
  backtests: "/backtester",
  results: "/backtester",
  validation: "/backtester",
  forward: "/backtester",
  "portfolios/*": "/backtester",
  "validation/*": "/backtester",
  companies: "/research",
  "score/*": "/research",
};

export function App() {
  const health = useHealth();
  const { pathname } = useLocation();
  const isOpen = (paths: string[]) => (paths.some((path) => pathname.startsWith(path)) ? "page" : undefined);

  return (
    <>
      <header className="topbar">
        <Link className="brand" to="/">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 17l6-7M13 14l8-9" />
            <path className="fall" d="M9 10l4 4" />
          </svg>
          Tearsheet
        </Link>
        <nav className="parts" aria-label="Main">
          {PARTS.map((part) => (
            <Link
              key={part.name}
              to={part.path}
              className={`part part-${part.glyph}`}
              aria-current={isOpen([part.path, ...part.also])}
            >
              <Glyph kind={part.glyph} className="part-glyph" />
              {part.name}
            </Link>
          ))}
        </nav>
        <GoToCompany />
        <Link to="/guide" aria-current={isOpen(["/guide"])}>
          Guide
        </Link>
        <Link to="/data" aria-current={isOpen(["/data"])}>
          Data
        </Link>
        <Status state={health} />
      </header>

      <main>
        <Routes>
          <Route index element={<HomePage />} />
          <Route path="backtester" element={<BacktesterPage />} />
          <Route
            path="strategies/:name"
            element={
              <Suspense fallback={<p className="quiet">Loading the editor…</p>}>
                <EditorPage />
              </Suspense>
            }
          />
          <Route path="backtests/:id/:tab?" element={<ReportPage />} />
          <Route path="forward/:id" element={<ForwardTestPage />} />
          <Route path="research" element={<ResearchPage />} />
          <Route path="research/:ticker/:tab?" element={<CompanyPage />} />
          <Route path="data" element={<DataPage />} />
          <Route path="guide" element={<GuidePage />} />
          {Object.entries(MOVED).map(([path, to]) => (
            <Route key={path} path={path} element={<Navigate to={to} replace />} />
          ))}
          <Route path="companies/:ticker/:tab?" element={<MovedCompany />} />
          <Route path="*" element={<h1>Page not found</h1>} />
        </Routes>
      </main>
    </>
  );
}

function MovedCompany() {
  const { ticker = "" } = useParams();
  return <Navigate to={`/research/${ticker}`} replace />;
}

/** Opens the report on a company from anywhere. Its page offers to create one that doesn't exist. */
function GoToCompany() {
  const navigate = useNavigate();
  return (
    <CompanySearch
      label="Open the report on a company"
      className="search"
      placeholder="Search a company"
      onSubmit={(ticker) => navigate(`/research/${encodeURIComponent(ticker.toUpperCase())}`)}
      direct
    />
  );
}

function Status({ state }: { state: HealthState }) {
  const { tone, label } = describe(state);
  return (
    <div className="status" role="status" title={label}>
      <span className={`dot ${tone}`} aria-hidden="true" />
      <span>{label}</span>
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
        ? { tone: "good", label: "Connected" }
        : { tone: "warn", label: "Storage not writable" };
  }
}
