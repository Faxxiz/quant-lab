import { useState } from "react";
import { AppShell } from "./layouts/AppShell";
import { MarketDataPage } from "./pages/MarketDataPage";
import { MarketScannerPage } from "./pages/MarketScannerPage";

export type AppSection =
  | "Overview"
  | "Market Data"
  | "Market Scanner"
  | "Strategy Lab"
  | "Backtesting"
  | "Paper Trading"
  | "Research";

function App() {
  const [activeSection, setActiveSection] = useState<AppSection>("Market Data");

  return (
    <AppShell activeSection={activeSection} onNavigate={setActiveSection}>
      {activeSection === "Market Data" ? (
        <MarketDataPage />
      ) : activeSection === "Market Scanner" ? (
        <MarketScannerPage />
      ) : (
        <section className="upcoming-page" aria-labelledby="upcoming-title">
          <p className="eyebrow">Module roadmap</p>
          <h1 id="upcoming-title">{activeSection}</h1>
          <p className="upcoming-copy">
            This module is upcoming. Market Data is the only available workspace
            in this sprint.
          </p>
          <span className="badge badge-muted">UPCOMING</span>
        </section>
      )}
    </AppShell>
  );
}

export default App;
