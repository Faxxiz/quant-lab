import type { ReactNode } from "react";
import type { AppSection } from "../App";
import { Sidebar } from "../components/navigation/Sidebar";

type AppShellProps = {
  activeSection: AppSection;
  onNavigate: (section: AppSection) => void;
  children: ReactNode;
};

export function AppShell({
  activeSection,
  onNavigate,
  children,
}: AppShellProps) {
  return (
    <div className="app-shell">
      <Sidebar activeSection={activeSection} onNavigate={onNavigate} />
      <div className="app-main-column">
        <header className="topbar">
          <div className="breadcrumb">
            <span>QUANT LAB</span>
            <span className="breadcrumb-separator">/</span>
            {activeSection}
          </div>
          <div className="topbar-context">
            <span className="local-dot" />
            LOCAL WORKSPACE
          </div>
        </header>
        <main className="main-content">{children}</main>
        <footer className="site-footer">
          Quant Lab <span>·</span> Local research environment
        </footer>
      </div>
    </div>
  );
}
