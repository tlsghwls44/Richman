import type { ReactNode } from "react";

type StatusTone = "neutral" | "info" | "notice" | "grade" | "success" | "error";

export function StatusBadge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: StatusTone;
}) {
  return <span className="status-badge" data-tone={tone}>{children}</span>;
}
