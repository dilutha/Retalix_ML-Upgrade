"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { FilterSelect } from "@/components/common/filter-select";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import { useAssignees, useCreateReview } from "@/lib/api/hooks";

import { type CreateReviewValues, createReviewSchema } from "./schemas";

export function CreateReviewDialog({ editionNumber, productKey, trigger }: {
  editionNumber: number; productKey: number; trigger: React.ReactElement;
}) {
  const [open, setOpen] = useState(false);
  const assignees = useAssignees(open);
  const create = useCreateReview();
  const form = useForm<CreateReviewValues>({
    resolver: zodResolver(createReviewSchema), defaultValues: { assigned_to: null, due_date: null, comment: "" },
  });

  async function submit(values: CreateReviewValues) {
    try {
      await create.mutateAsync({ edition_number: editionNumber, product_key: productKey, assigned_to: values.assigned_to,
        due_date: values.due_date, comment: values.comment || null });
      toast.success(`Product ${productKey} sent to review`);
      setOpen(false);
      form.reset();
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "The review could not be created.");
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={trigger} />
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Send product {productKey} to review</DialogTitle>
          <DialogDescription>Edition {editionNumber}. The review is linked to the product&apos;s current model prediction.</DialogDescription>
        </DialogHeader>
        <form id="create-review" onSubmit={form.handleSubmit(submit)} className="space-y-4" noValidate>
          <Controller control={form.control} name="assigned_to" render={({ field }) => (
            <FilterSelect label="Assign to" className="flex flex-col gap-1" allLabel="Unassigned" value={field.value ?? undefined}
              options={(assignees.data ?? []).map((a) => ({ value: a.id, label: a.full_name ?? a.email }))}
              onChange={(v) => field.onChange(v ?? null)} />
          )} />
          <div className="space-y-1">
            <Label htmlFor="due">Due date (optional)</Label>
            <Input id="due" type="date" {...form.register("due_date")} />
            {form.formState.errors.due_date && <p className="text-xs text-destructive">{form.formState.errors.due_date.message}</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="comment">Comment (optional)</Label>
            <Textarea id="comment" rows={3} placeholder="What should the reviewer look at?" {...form.register("comment")} />
            {form.formState.errors.comment && <p className="text-xs text-destructive">{form.formState.errors.comment.message}</p>}
          </div>
        </form>
        <DialogFooter>
          <Button type="submit" form="create-review" disabled={create.isPending}>
            {create.isPending && <Loader2 className="size-4 animate-spin" />} Create review
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
