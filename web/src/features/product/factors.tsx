import { ArrowDownRight, ArrowUpRight } from "lucide-react";

import type { Factor } from "@/lib/api/types";
import { cn } from "@/lib/utils";

/** Plain-English SHAP factors produced by the Python narrative module. */
export function FactorList({ title, factors, tone }: { title: string; factors: Factor[]; tone: "raise" | "lower" }) {
  const Icon = tone === "raise" ? ArrowUpRight : ArrowDownRight;
  return (
    <div className="space-y-2">
      <h4 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        <Icon className="size-3.5" style={{ color: tone === "raise" ? "var(--viz-raise)" : "var(--viz-lower)" }} aria-hidden />
        {title}
      </h4>
      {factors.length === 0 ? (
        <p className="text-sm text-muted-foreground">No factor noticeably {tone === "raise" ? "raised" : "lowered"} the risk.</p>
      ) : (
        <ul className="space-y-2">
          {factors.map((f) => (
            <li key={f.feature} className={cn("rounded-md border-l-[3px] bg-muted/40 px-3 py-2 text-sm leading-snug")}
              style={{ borderColor: tone === "raise" ? "var(--viz-raise)" : "var(--viz-lower)" }}>
              <span className="block text-xs font-medium text-muted-foreground">{f.label}</span>
              {f.sentence}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
