"use client";

import { ListPlus, Loader2 } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { ReviewStatusBadge, RiskBadge, DECISION_LABEL } from "@/components/common/badges";
import { FilterSelect } from "@/components/common/filter-select";
import { KpiCard } from "@/components/common/kpi-card";
import { EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError } from "@/lib/api/client";
import { type ReviewQuery, useBulkReviews, useEditions, useMe, useReviewSummary, useReviews } from "@/lib/api/hooks";
import { fmtDate, fmtInt, fmtPct } from "@/lib/format";
import { can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { ReviewPanel } from "./review-panel";

export function ReviewsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { data: me } = useMe();
  const editions = useEditions();
  const scored = (editions.data ?? []).filter((e) => e.has_predictions);
  const [query, setQuery] = useState<ReviewQuery>({ page: 1, page_size: 25 });
  const edition = query.edition ?? scored.at(-1)?.edition_number;
  const summary = useReviewSummary(edition);
  const reviews = useReviews({ ...query });
  const openId = params.get("review");
  const setOpen = (id: string | null) => {
    const next = new URLSearchParams(params.toString());
    if (id) next.set("review", id); else next.delete("review");
    router.replace(`${pathname}${next.toString() ? `?${next}` : ""}`, { scroll: false });
  };
  const patch = (p: Partial<ReviewQuery>) => setQuery((q) => ({ ...q, ...p, page: p.page ?? 1 }));

  return (
    <>
      <PageHeader title="Planner review centre"
        description="Review products the model flags, record decisions and overrides, and keep a complete audit trail. Human decisions never change the model's prediction."
        actions={can(me, "reviews:write") && edition ? <BulkQueueDialog edition={edition} /> : null} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <KpiCard label={`High risk not yet reviewed (ed. ${edition ?? "—"})`} accent="var(--risk-high)" loading={summary.isLoading}
          value={fmtInt(summary.data?.high_risk_unreviewed)} />
        <KpiCard label="Pending" loading={summary.isLoading} value={fmtInt(summary.data?.pending)} />
        <KpiCard label="In review" loading={summary.isLoading} value={fmtInt(summary.data?.in_review)} />
        <KpiCard label="Escalated" loading={summary.isLoading} value={fmtInt(summary.data?.escalated)} />
        <KpiCard label="Reviewed" loading={summary.isLoading} value={fmtInt(summary.data?.reviewed)} />
        <KpiCard label="Planner overrides" loading={summary.isLoading} value={fmtInt(summary.data?.overrides)}
          hint="Decisions that differ from the model's flag" />
      </div>

      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            <FilterSelect label="Edition" value={query.edition ? String(query.edition) : undefined}
              options={scored.map((e) => ({ value: String(e.edition_number), label: `Edition ${e.edition_number}` }))}
              onChange={(v) => patch({ edition: v ? Number(v) : undefined })} />
            <FilterSelect label="Status" value={query.status} onChange={(v) => patch({ status: v })}
              options={[{ value: "pending", label: "Pending" }, { value: "in_review", label: "In review" },
                { value: "escalated", label: "Escalated" }, { value: "reviewed", label: "Reviewed" }]} />
            <FilterSelect label="Assigned" value={query.assigned} onChange={(v) => patch({ assigned: v })} allLabel="Anyone"
              options={[{ value: "me", label: "Assigned to me" }, { value: "unassigned", label: "Unassigned" }]} />
            <FilterSelect label="Decision" value={query.decision} onChange={(v) => patch({ decision: v })}
              options={Object.entries(DECISION_LABEL).map(([value, label]) => ({ value, label }))} />
            <FilterSelect label="Overrides" value={query.override === undefined ? undefined : String(query.override)}
              onChange={(v) => patch({ override: v === undefined ? undefined : v === "true" })}
              options={[{ value: "true", label: "Overrides only" }, { value: "false", label: "Agrees with model" }]} />
          </div>
          {reviews.error ? <ErrorState error={reviews.error} onRetry={reviews.refetch} /> : reviews.isLoading ? <LoadingBlock rows={6} /> :
            !reviews.data?.items.length ? (
              <EmptyState title="No reviews match" description="Queue high-risk products for review, or send a product to review from its detail page." />
            ) : (
              <div className={cn("overflow-x-auto rounded-md border", reviews.isFetching && "opacity-70")}>
                <Table>
                  <TableHeader>
                    <TableRow className="bg-muted/50">
                      <TableHead>Product</TableHead><TableHead>Edition</TableHead><TableHead>Dept</TableHead>
                      <TableHead className="text-right">Model probability</TableHead><TableHead>Model risk</TableHead>
                      <TableHead>Status</TableHead><TableHead>Decision</TableHead><TableHead>Assignee</TableHead><TableHead>Due</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {reviews.data.items.map((r) => (
                      <TableRow key={r.id} className="cursor-pointer" onClick={() => setOpen(r.id)} data-state={openId === r.id ? "selected" : undefined}>
                        <TableCell className="font-medium">
                          <button className="text-primary hover:underline" onClick={(e) => { e.stopPropagation(); setOpen(r.id); }}>{r.product_key}</button>
                        </TableCell>
                        <TableCell className="tabular-nums">{r.edition_number}</TableCell>
                        <TableCell className="tabular-nums">{r.hierarchy_level2}</TableCell>
                        <TableCell className="text-right tabular-nums">{fmtPct(r.model_probability)}</TableCell>
                        <TableCell><RiskBadge band={r.model_risk_band} /></TableCell>
                        <TableCell><ReviewStatusBadge status={r.status} /></TableCell>
                        <TableCell className="text-sm">
                          {r.decision ? DECISION_LABEL[r.decision] : <span className="text-muted-foreground">—</span>}
                          {r.is_override && <span className="ml-1.5 rounded bg-risk-medium/15 px-1.5 py-0.5 text-[10px] font-medium">override</span>}
                        </TableCell>
                        <TableCell className="text-sm">{r.assignee_name ?? <span className="text-muted-foreground">Unassigned</span>}</TableCell>
                        <TableCell className="text-sm text-muted-foreground">{fmtDate(r.due_date)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          {reviews.data && <Pagination page={query.page ?? 1} pageSize={query.page_size ?? 25} total={reviews.data.total}
            onPage={(page) => patch({ page })} />}
        </CardContent>
      </Card>

      <Sheet open={!!openId} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent side="right" className="w-full overflow-y-auto sm:max-w-lg">
          <SheetHeader>
            <SheetTitle>Review</SheetTitle>
            <SheetDescription>Model output and planner decision are stored separately.</SheetDescription>
          </SheetHeader>
          <div className="px-4 pb-6">{openId && <ReviewPanel reviewId={openId} />}</div>
        </SheetContent>
      </Sheet>
    </>
  );
}

function BulkQueueDialog({ edition }: { edition: number }) {
  const [open, setOpen] = useState(false);
  const [limit, setLimit] = useState(25);
  const bulk = useBulkReviews();
  async function submit() {
    try {
      const res = await bulk.mutateAsync({ edition_number: edition, risk_band: "High", limit });
      toast.success(`${res.created} high-risk products queued for review`);
      setOpen(false);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not queue reviews.");
    }
  }
  const invalid = !Number.isInteger(limit) || limit < 1 || limit > 500;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button size="sm" />}><ListPlus className="size-4" /> Queue high-risk products</DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Queue high-risk products · edition {edition}</DialogTitle>
          <DialogDescription>Creates pending reviews for the highest-probability High-risk products that have no review yet.</DialogDescription>
        </DialogHeader>
        <div className="space-y-1">
          <Label htmlFor="bulk-limit">Number of products (1–500)</Label>
          <Input id="bulk-limit" type="number" min={1} max={500} value={limit} aria-invalid={invalid}
            onChange={(e) => setLimit(Number(e.target.value))} />
          {invalid && <p className="text-xs text-destructive">Enter a whole number between 1 and 500.</p>}
        </div>
        <DialogFooter>
          <Button onClick={submit} disabled={invalid || bulk.isPending}>
            {bulk.isPending && <Loader2 className="size-4 animate-spin" />} Queue reviews
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
