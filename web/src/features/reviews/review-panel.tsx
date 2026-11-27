"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertTriangle, Bot, Loader2, MessageSquare, UserRoundCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { DECISION_LABEL, OutcomeBadge, ReviewStatusBadge, RiskBadge } from "@/components/common/badges";
import { FilterSelect } from "@/components/common/filter-select";
import { ErrorState, LoadingBlock } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import { useAddComment, useAssignees, useMe, useReview, useReviewHistory, useUpdateReview } from "@/lib/api/hooks";
import type { Review, ReviewHistoryItem } from "@/lib/api/types";
import { fmtDate, fmtPct, fmtRelative } from "@/lib/format";
import { can } from "@/lib/permissions";

import { type DecisionValues, decisionSchema, isOverride } from "./schemas";

export function ReviewPanel({ reviewId }: { reviewId: string }) {
  const review = useReview(reviewId);
  const { data: me } = useMe();
  if (review.error) return <ErrorState error={review.error} onRetry={review.refetch} />;
  if (!review.data) return <LoadingBlock rows={8} />;
  const r = review.data;
  const editable = can(me, "reviews:write");
  return (
    <div className="space-y-5">
      <section className="rounded-lg border bg-muted/30 p-4" aria-label="Model prediction">
        <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
          <Bot className="size-3.5" /> Model prediction (read-only)
        </h3>
        <div className="flex items-center justify-between">
          <span className="text-2xl font-semibold tabular-nums">{fmtPct(r.model_probability)}</span>
          <RiskBadge band={r.model_risk_band} />
        </div>
        <p className="mt-1 text-xs text-muted-foreground">
          {r.model_flagged ? "Flagged for discontinuation review" : "Not flagged"} · model v{r.model_version} · prediction #{r.prediction_id}
        </p>
        {r.actual_outcome !== null && (
          <p className="mt-1 text-xs">Actual outcome: <OutcomeBadge discontinued={r.actual_outcome} /></p>
        )}
        <Link href={`/products/${r.product_key}?edition=${r.edition_number}`} className="mt-2 inline-block text-xs text-primary hover:underline">
          Open product intelligence →
        </Link>
      </section>

      <section aria-label="Planner decision" className="space-y-3">
        <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
          <UserRoundCheck className="size-3.5" /> Planner decision
        </h3>
        {editable ? <DecisionForm review={r} /> : <ReadOnlyDecision review={r} />}
      </section>

      <Separator />
      <Timeline reviewId={r.id} canComment={editable} />
    </div>
  );
}

function ReadOnlyDecision({ review }: { review: Review }) {
  return (
    <dl className="grid grid-cols-2 gap-y-1.5 text-sm">
      <dt className="text-muted-foreground">Status</dt><dd><ReviewStatusBadge status={review.status} /></dd>
      <dt className="text-muted-foreground">Decision</dt><dd>{review.decision ? DECISION_LABEL[review.decision] : "—"}</dd>
      <dt className="text-muted-foreground">Override</dt><dd>{review.is_override ? "Yes" : "No"}</dd>
      <dt className="text-muted-foreground">Assigned to</dt><dd>{review.assignee_name ?? "Unassigned"}</dd>
    </dl>
  );
}

function DecisionForm({ review }: { review: Review }) {
  const update = useUpdateReview(review.id);
  const assignees = useAssignees();
  const form = useForm<DecisionValues>({
    resolver: zodResolver(decisionSchema(review.model_flagged)),
    defaultValues: { status: review.status, decision: review.decision, override_reason: review.override_reason ?? "",
      decision_note: review.decision_note ?? "" },
  });
  useEffect(() => {
    form.reset({ status: review.status, decision: review.decision, override_reason: review.override_reason ?? "",
      decision_note: review.decision_note ?? "" });
  }, [review, form]);
  const decision = form.watch("decision");
  const overriding = isOverride(decision, review.model_flagged);

  async function save(values: DecisionValues) {
    try {
      await update.mutateAsync({ status: values.status, decision: values.decision,
        override_reason: overriding ? values.override_reason : null, decision_note: values.decision_note || null });
      toast.success("Review updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "The review could not be updated.");
    }
  }
  async function assign(id: string | undefined) {
    try {
      await update.mutateAsync(id ? { assigned_to: id } : { unassign: true });
      toast.success(id ? "Reviewer assigned" : "Review unassigned");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Assignment failed.");
    }
  }

  const errors = form.formState.errors;
  return (
    <form onSubmit={form.handleSubmit(save)} className="space-y-3" noValidate aria-label="Decision">
      <FilterSelect label="Assigned to" className="flex flex-col gap-1" allLabel="Unassigned" value={review.assigned_to ?? undefined}
        options={(assignees.data ?? []).map((a) => ({ value: a.id, label: a.full_name ?? a.email }))} onChange={assign} />
      <div className="grid grid-cols-2 gap-3">
        <Controller control={form.control} name="status" render={({ field }) => (
          <FilterSelect label="Status" className="flex flex-col gap-1" value={field.value} allLabel="Pending"
            options={[{ value: "in_review", label: "In review" }, { value: "reviewed", label: "Reviewed" },
              { value: "escalated", label: "Escalated" }]}
            onChange={(v) => field.onChange(v ?? "pending")} />
        )} />
        <Controller control={form.control} name="decision" render={({ field }) => (
          <FilterSelect label="Decision" className="flex flex-col gap-1" value={field.value ?? undefined} allLabel="Not decided"
            options={(Object.keys(DECISION_LABEL) as (keyof typeof DECISION_LABEL)[]).map((d) => ({ value: d, label: DECISION_LABEL[d] }))}
            onChange={(v) => field.onChange((v as DecisionValues["decision"]) ?? null)} />
        )} />
      </div>
      {errors.decision && <p className="text-xs text-destructive">{errors.decision.message}</p>}
      {overriding && (
        <div className="space-y-1 rounded-md border border-risk-medium/40 bg-risk-medium/10 p-3">
          <p className="flex items-center gap-1.5 text-xs font-medium">
            <AlertTriangle className="size-3.5" /> This decision overrides the model ({review.model_flagged ? "flagged" : "not flagged"}).
          </p>
          <Label htmlFor="override-reason" className="text-xs">Override reason (required)</Label>
          <Textarea id="override-reason" rows={2} aria-invalid={!!errors.override_reason} {...form.register("override_reason")} />
          {errors.override_reason && <p className="text-xs text-destructive">{errors.override_reason.message}</p>}
        </div>
      )}
      <div className="space-y-1">
        <Label htmlFor="decision-note" className="text-xs">Decision note</Label>
        <Textarea id="decision-note" rows={2} {...form.register("decision_note")} />
      </div>
      <Button type="submit" disabled={update.isPending || !form.formState.isDirty}>
        {update.isPending && <Loader2 className="size-4 animate-spin" />} Save decision
      </Button>
    </form>
  );
}

const EVENT_TEXT: Record<ReviewHistoryItem["event_type"], (h: ReviewHistoryItem) => string> = {
  created: () => "opened the review",
  assigned: () => "assigned a reviewer",
  status_changed: (h) => `changed status ${h.from_status?.replace("_", " ")} → ${h.to_status?.replace("_", " ")}`,
  decision_recorded: (h) => `recorded decision “${h.decision ? DECISION_LABEL[h.decision] : "—"}”${h.is_override ? " (override)" : ""}`,
  comment: () => "commented",
};

function Timeline({ reviewId, canComment }: { reviewId: string; canComment: boolean }) {
  const history = useReviewHistory(reviewId);
  const add = useAddComment(reviewId);
  const [comment, setComment] = useState("");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!comment.trim()) return;
    try {
      await add.mutateAsync(comment.trim());
      setComment("");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Comment could not be added.");
    }
  }
  return (
    <section className="space-y-3" aria-label="Review history">
      <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        <MessageSquare className="size-3.5" /> History
      </h3>
      {history.data ? (
        <ol className="space-y-3 border-l pl-4">
          {history.data.map((h) => (
            <li key={h.id} className="relative text-sm">
              <span className="absolute top-1.5 -left-[21px] size-2 rounded-full bg-primary" aria-hidden />
              <p><span className="font-medium">{h.actor_name ?? "System"}</span> {EVENT_TEXT[h.event_type](h)}</p>
              {h.comment && <p className="mt-0.5 rounded-md bg-muted/50 px-2 py-1 text-sm">{h.comment}</p>}
              <p className="text-xs text-muted-foreground" title={fmtDate(h.created_at, true)}>{fmtRelative(h.created_at)}</p>
            </li>
          ))}
        </ol>
      ) : <LoadingBlock rows={3} />}
      {canComment && (
        <form onSubmit={submit} className="space-y-2">
          <Label htmlFor="new-comment" className="sr-only">Add a comment</Label>
          <Textarea id="new-comment" rows={2} placeholder="Add a comment…" value={comment} onChange={(e) => setComment(e.target.value)} />
          <Button size="sm" variant="outline" type="submit" disabled={!comment.trim() || add.isPending}>Add comment</Button>
        </form>
      )}
    </section>
  );
}
