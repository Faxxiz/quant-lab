import type { AppSection } from "../../App";
import {
  Activity,
  ChartNoAxesCombined,
  Database,
  FlaskConical,
  LayoutDashboard,
  Microscope,
  Search,
  type LucideIcon,
} from "lucide-react";
import { Button } from "../ui/ActionButton";

const sections = [
  { name: "Overview", icon: LayoutDashboard, available: false },
  { name: "Market Data", icon: Database, available: true },
  { name: "Market Scanner", icon: Search, available: true },
  { name: "Strategy Lab", icon: FlaskConical, available: false },
  { name: "Backtesting", icon: ChartNoAxesCombined, available: false },
  { name: "Paper Trading", icon: Activity, available: false },
  { name: "Research", icon: Microscope, available: false },
] satisfies { name: AppSection; icon: LucideIcon; available: boolean }[];

type SidebarProps = {
  activeSection: AppSection;
  onNavigate: (section: AppSection) => void;
};

export function Sidebar({ activeSection, onNavigate }: SidebarProps) {
  return (
    <aside className="sidebar sticky top-0 flex h-screen min-h-[580px] flex-col border-r border-border/70 bg-sidebar p-4 max-[720px]:relative max-[720px]:h-auto max-[720px]:min-h-0 max-[720px]:w-full max-[720px]:border-r-0 max-[720px]:border-b">
      <a
        className="brand flex items-center gap-2.5 text-foreground"
        href="#market-data"
        aria-label="Quant Lab home"
      >
        <span
          className="brand-mark grid place-items-center rounded-md border border-primary/30 bg-primary/10 font-serif text-primary"
          aria-hidden="true"
        >
          Q
        </span>
        <span className="brand-name font-semibold tracking-tight">
          Quant<span>Lab</span>
        </span>
      </a>

      <div className="sidebar-caption mb-2 px-2 text-[10px] tracking-[0.14em] text-muted-foreground">
        WORKSPACE
      </div>
      <nav
        className="primary-nav grid gap-1 max-[720px]:flex max-[720px]:max-w-full max-[720px]:min-w-0 max-[720px]:overflow-x-auto"
        aria-label="Main navigation"
      >
        {sections.map((section) => {
          const Icon = section.icon;
          return (
            <Button
              variant="quiet"
              size="sm"
              className={`nav-item h-9 min-h-9 w-full justify-start gap-3 px-2.5 text-muted-foreground max-[720px]:h-10 max-[720px]:min-h-10 max-[720px]:w-auto max-[720px]:min-w-max ${activeSection === section.name ? "active text-accent-foreground" : ""}`}
              key={section.name}
              type="button"
              aria-current={activeSection === section.name ? "page" : undefined}
              aria-disabled={!section.available || undefined}
              onClick={() => onNavigate(section.name)}
            >
              <Icon className="size-4 shrink-0" aria-hidden="true" />
              <span className="nav-label">{section.name}</span>
              {section.available ? null : (
                <span className="nav-upcoming rounded bg-muted px-1.5 py-0.5 text-[9px] text-muted-foreground">
                  Soon
                </span>
              )}
            </Button>
          );
        })}
      </nav>

      <div className="sidebar-bottom mt-auto border-t border-border/70 pt-4 max-[720px]:hidden">
        <div className="local-indicator text-[9px] tracking-[0.11em] text-muted-foreground">
          <span className="bg-positive" />
          LOCAL ENVIRONMENT
        </div>
        <p className="mt-2 text-[10px] leading-relaxed text-muted-foreground">
          Research tools for your local workspace.
        </p>
      </div>
    </aside>
  );
}
