import type { LucideIcon } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export function KpiCard({ label, value, hint, icon: Icon, loading, accent }: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  icon?: LucideIcon;
  loading?: boolean;
  accent?: string; // CSS colour for the small marker; the label always names the metric
}) {
  return (
    <Card className="gap-0 py-0">
      <CardContent className="flex flex-col gap-1.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            {accent && <span className="size-2 rounded-full" style={{ background: accent }} aria-hidden />}
            {label}
          </span>
          {Icon && <Icon className="size-4 text-muted-foreground" aria-hidden />}
        </div>
        {loading ? <Skeleton className="h-7 w-24" /> : <div className={cn("text-2xl font-semibold tabular-nums tracking-tight")}>{value}</div>}
        {hint && <div className="text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  );
}
