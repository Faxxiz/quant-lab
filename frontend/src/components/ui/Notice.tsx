import type { ReactNode } from "react";

type NoticeProps = {
  tone: "success" | "error" | "info";
  children: ReactNode;
  live?: boolean;
};

export function Notice({ tone, children, live = true }: NoticeProps) {
  return (
    <div
      className={`notice notice-${tone}`}
      role={tone === "error" ? "alert" : "status"}
      aria-live={live ? "polite" : undefined}
    >
      <span className="notice-mark" aria-hidden="true">
        {tone === "success" ? "✓" : tone === "error" ? "!" : "i"}
      </span>
      <div>{children}</div>
    </div>
  );
}
