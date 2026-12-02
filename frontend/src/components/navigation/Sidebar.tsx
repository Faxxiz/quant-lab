import type { AppSection } from "../../App";

const sections: { name: AppSection; icon: string; available: boolean }[] = [
  { name: "Overview", icon: "◫", available: false },
  { name: "Market Data", icon: "▤", available: true },
  { name: "Market Scanner", icon: "⌕", available: false },
  { name: "Strategy Lab", icon: "⌘", available: false },
  { name: "Backtesting", icon: "↗", available: false },
  { name: "Paper Trading", icon: "▱", available: false },
  { name: "Research", icon: "⌁", available: false },
];

type SidebarProps = {
  activeSection: AppSection;
  onNavigate: (section: AppSection) => void;
};

export function Sidebar({ activeSection, onNavigate }: SidebarProps) {
  return (
    <aside className="sidebar">
      <a className="brand" href="#market-data" aria-label="Quant Lab home">
        <span className="brand-mark" aria-hidden="true">
          Q
        </span>
        <span className="brand-name">
          Quant<span>Lab</span>
        </span>
      </a>

      <div className="sidebar-caption">WORKSPACE</div>
      <nav className="primary-nav" aria-label="Main navigation">
        {sections.map((section) => (
          <button
            className={`nav-item ${activeSection === section.name ? "active" : ""}`}
            key={section.name}
            type="button"
            aria-current={activeSection === section.name ? "page" : undefined}
            aria-disabled={!section.available || undefined}
            onClick={() => onNavigate(section.name)}
          >
            <span className="nav-icon" aria-hidden="true">
              {section.icon}
            </span>
            <span className="nav-label">{section.name}</span>
            {section.available ? null : (
              <span className="nav-upcoming">Soon</span>
            )}
          </button>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <div className="local-indicator">
          <span />
          LOCAL ENVIRONMENT
        </div>
        <p>Research tools for your local workspace.</p>
      </div>
    </aside>
  );
}
