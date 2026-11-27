import { AlertTriangle, CheckCircle2, CircleDot, Clock, Eye, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";

import type { ReviewDecision, ReviewStatus, RiskBand } from "@/lib/api/types";
import { cn } from "@/lib/utils";

const RISK: Record<RiskBand, { icon: typeof TrendingUp; dot: string; text: string; bg: string }> = {
  High: { icon: TrendingUp, dot: "bg-risk-high", text: "text-[var(--risk-high-text)]", bg: "bg-risk-high/10 ring-risk-high/25" },
  Medium: { icon: CircleDot, dot: "bg-risk-medium", text: "text-[var(--risk-medium-text)]", bg: "bg-risk-medium/12 ring-risk-medium/35" },
  Low: { icon: TrendingDown, dot: "bg-risk-low", text: "text-[var(--risk-low-text)]", bg: "bg-risk-low/10 ring-risk-low/25" },
};

/** Risk band = icon + label + colour, never colour alone. */
export function RiskBadge({ band, className }: { band: RiskBand | null | undefined; className?: string }) {
  if (!band) return <span className="text-xs text-muted-foreground">Not scored</span>;
  const style = RISK[band];
  const Icon = style.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset",
      style.bg, style.text, className)}>
      <Icon className="size-3" aria-hidden />
      {band}
    </span>
  );
}

export const riskColor = (band: RiskBand) => `var(--risk-${band.toLowerCase()})`;

const STATUS: Record<ReviewStatus, { label: string; icon: typeof Clock; cls: string }> = {
  pending: { label: "Pending", icon: Clock, cls: "bg-muted text-muted-foreground ring-border" },
  in_review: { label: "In review", icon: Eye, cls: "bg-accent text-accent-foreground ring-primary/20" },
  reviewed: { label: "Reviewed", icon: CheckCircle2, cls: "bg-risk-low/10 text-[var(--risk-low-text)] ring-risk-low/25" },
  escalated: { label: "Escalated", icon: ShieldAlert, cls: "bg-risk-high/10 text-[var(--risk-high-text)] ring-risk-high/25" },
};

export function ReviewStatusBadge({ status }: { status: ReviewStatus | null | undefined }) {
  if (!status) return <span className="text-xs text-muted-foreground">Not reviewed</span>;
  const s = STATUS[status];
  const Icon = s.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", s.cls)}>
      <Icon className="size-3" aria-hidden />
      {s.label}
    </span>
  );
}

export const DECISION_LABEL: Record<ReviewDecision, string> = {
  retain: "Retain in range",
  discontinue: "Discontinue",
  monitor: "Monitor",
};

export function OutcomeBadge({ discontinued }: { discontinued: boolean | null }) {
  if (discontinued === null)
    return <span className="text-xs text-muted-foreground" title="The live edition's outcome is not known yet">Unknown (live)</span>;
  return discontinued ? (
    <span className="text-xs font-medium text-[var(--risk-high-text)]">Discontinued</span>
  ) : (
    <span className="text-xs font-medium text-muted-foreground">Retained</span>
  );
}

export function AlertLevelBadge({ level }: { level: "ok" | "warning" | "critical" | null | undefined }) {
  if (!level) return <span className="text-xs text-muted-foreground">No run yet</span>;
  const map = {
    ok: { label: "Healthy", icon: CheckCircle2, cls: "bg-risk-low/10 text-[var(--risk-low-text)] ring-risk-low/25" },
    warning: { label: "Warning", icon: AlertTriangle, cls: "bg-risk-medium/12 text-[var(--risk-medium-text)] ring-risk-medium/35" },
    critical: { label: "Critical", icon: ShieldAlert, cls: "bg-risk-high/10 text-[var(--risk-high-text)] ring-risk-high/25" },
  }[level];
  const Icon = map.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", map.cls)}>
      <Icon className="size-3" aria-hidden />
      {map.label}
    </span>
  );
}
