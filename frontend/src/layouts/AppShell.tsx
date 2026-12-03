import type { ReactNode } from "react";
import type { AppSection } from "../App";
import { Sidebar } from "../components/navigation/Sidebar";
import { Separator } from "../components/ui/separator";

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
    <div className="app-shell min-h-screen grid grid-cols-[14.5rem_minmax(0,1fr)] bg-background text-foreground max-[720px]:grid-cols-1">
      <Sidebar activeSection={activeSection} onNavigate={onNavigate} />
      <div className="app-main-column min-w-0 bg-background">
        <header className="topbar border-border/70 bg-background/95 backdrop-blur">
          <div className="breadcrumb flex items-center gap-2 text-xs text-muted-foreground">
            <span className="font-semibold tracking-[0.12em] text-foreground/70">
              QUANT LAB
            </span>
            <Separator orientation="vertical" className="h-3" />
            {activeSection}
          </div>
          <div className="topbar-context text-[10px] tracking-[0.1em] text-muted-foreground">
            <span className="local-dot bg-positive" />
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
