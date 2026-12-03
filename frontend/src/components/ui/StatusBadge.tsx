import type { ReactNode } from "react";
import { Badge } from "./badge";
import { cn } from "cn";

type StatusBadgeProps = {
  tone: "good" | "bad" | "pending" | "muted";
  children: ReactNode;
};

export function StatusBadge({ tone, children }: StatusBadgeProps) {
  const toneClass = {
    good: "border-positive/25 bg-positive/10 text-positive",
    bad: "border-negative/25 bg-negative/10 text-negative",
    pending: "border-warning/25 bg-warning/10 text-warning",
    muted: "border-border bg-muted text-muted-foreground",
  }[tone];
  return (
    <Badge variant="outline" className={cn("badge gap-1.5", toneClass)}>
      <span
        className="badge-dot size-1.5 rounded-full bg-current"
        aria-hidden="true"
      />
      {children}
    </Badge>
  );
}
