import { lazy, Suspense, useState } from "react";
import { AppShell } from "./layouts/AppShell";
import { TooltipProvider } from "./components/ui/tooltip";

const MarketDataPage = lazy(() =>
  import("./pages/MarketDataPage").then((module) => ({
    default: module.MarketDataPage,
  })),
);
const OverviewPage = lazy(() =>
  import("./pages/OverviewPage").then((module) => ({
    default: module.OverviewPage,
  })),
);
const MarketScannerPage = lazy(() =>
  import("./pages/MarketScannerPage").then((module) => ({
    default: module.MarketScannerPage,
  })),
);
const StrategyLabPage = lazy(() =>
  import("./pages/StrategyLabPage").then((module) => ({
    default: module.StrategyLabPage,
  })),
);
const BacktestingPage = lazy(() =>
  import("./pages/BacktestingPage").then((module) => ({
    default: module.BacktestingPage,
  })),
);
const ResearchAgentPage = lazy(() =>
  import("./pages/ResearchAgentPage").then((module) => ({
    default: module.ResearchAgentPage,
  })),
);
const PaperTradingPage = lazy(() =>
  import("./pages/PaperTradingPage").then((module) => ({
    default: module.PaperTradingPage,
  })),
);

export type AppSection =
  | "Overview"
  | "Market Data"
  | "Market Scanner"
  | "Strategy Lab"
  | "Backtesting"
  | "Paper Trading"
  | "Research";

function App() {
  const [activeSection, setActiveSection] = useState<AppSection>("Overview");

  return (
    <TooltipProvider>
      <AppShell activeSection={activeSection} onNavigate={setActiveSection}>
        <Suspense
          fallback={
            <div className="loading-state" role="status">
              Opening workspace…
            </div>
          }
        >
          {activeSection === "Overview" ? (
            <OverviewPage onNavigate={setActiveSection} />
          ) : activeSection === "Market Data" ? (
            <MarketDataPage />
          ) : activeSection === "Market Scanner" ? (
            <MarketScannerPage />
          ) : activeSection === "Strategy Lab" ? (
            <StrategyLabPage />
          ) : activeSection === "Backtesting" ? (
            <BacktestingPage />
          ) : activeSection === "Research" ? (
            <ResearchAgentPage />
          ) : activeSection === "Paper Trading" ? (
            <PaperTradingPage />
          ) : (
            <section className="upcoming-page" aria-labelledby="upcoming-title">
              <p className="eyebrow">Module roadmap</p>
              <h1 id="upcoming-title">{activeSection}</h1>
              <p className="upcoming-copy">
                This module is upcoming. Market Data is the only available
                workspace in this sprint.
              </p>
              <span className="badge badge-muted">UPCOMING</span>
            </section>
          )}
        </Suspense>
      </AppShell>
    </TooltipProvider>
  );
}

export default App;
