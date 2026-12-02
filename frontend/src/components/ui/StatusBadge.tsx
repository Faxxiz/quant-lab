import type { ReactNode } from "react";

type StatusBadgeProps = {
  tone: "good" | "bad" | "pending" | "muted";
  children: ReactNode;
};

export function StatusBadge({ tone, children }: StatusBadgeProps) {
  return (
    <span className={`badge badge-${tone}`}>
      <span className="badge-dot" aria-hidden="true" />
      {children}
    </span>
  );
}
