import { z } from "zod";

export const createReviewSchema = z.object({
  assigned_to: z.string().uuid().nullable(),
  due_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Use a valid date").nullable().or(z.literal("").transform(() => null)),
  comment: z.string().trim().max(4000, "Keep comments under 4,000 characters").optional(),
});
export type CreateReviewValues = z.infer<typeof createReviewSchema>;

/**
 * Decision form. Whether a decision contradicts the model is shown as guidance here, but the API and the database
 * decide (is_override is computed by a trigger from the stored prediction).
 */
export function decisionSchema(modelFlagged: boolean) {
  return z
    .object({
      status: z.enum(["pending", "in_review", "reviewed", "escalated"]),
      decision: z.enum(["retain", "discontinue", "monitor"]).nullable(),
      override_reason: z.string().trim().max(4000).optional(),
      decision_note: z.string().trim().max(4000).optional(),
    })
    .superRefine((v, ctx) => {
      if (v.status === "reviewed" && !v.decision) {
        ctx.addIssue({ code: "custom", path: ["decision"], message: "Record a decision before marking the review as reviewed." });
      }
      if (isOverride(v.decision, modelFlagged) && !v.override_reason) {
        ctx.addIssue({ code: "custom", path: ["override_reason"],
          message: "This decision differs from the model's flag, so explain the override." });
      }
    });
}
export type DecisionValues = z.infer<ReturnType<typeof decisionSchema>>;

export function isOverride(decision: string | null | undefined, modelFlagged: boolean): boolean {
  return (decision === "retain" && modelFlagged) || (decision === "discontinue" && !modelFlagged);
}
