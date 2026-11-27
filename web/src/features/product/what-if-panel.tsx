"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { FlaskConical, Loader2, RotateCcw } from "lucide-react";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { RiskBadge } from "@/components/common/badges";
import { ErrorState, LoadingBlock } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useScenarioDefaults, useWhatIf } from "@/lib/api/hooks";
import type { ScenarioDefaults } from "@/lib/api/types";
import { fmtPct } from "@/lib/format";
import { cn } from "@/lib/utils";

import { FactorList } from "./factors";

const amount = z.number({ error: "Enter a number" }).min(0, "Must be zero or more").finite();

export function scenarioSchema(maxWeeks: number) {
  return z.object({
    actuals: amount,
    forecast: amount,
    price: amount,
    actuals_4_weeks_earlier: amount.nullable(),
    forecast_4_weeks_earlier: amount.nullable(),
    weeks_listed: z.number({ error: "Enter a whole number" }).int("Enter a whole number").min(1, "At least 1 week")
      .max(maxWeeks, `At most ${maxWeeks} weeks at this prediction point`),
    new_to_range: z.boolean(),
  });
}
export type ScenarioValues = z.infer<ReturnType<typeof scenarioSchema>>;

function defaultsToValues(d: ScenarioDefaults): ScenarioValues {
  return {
    actuals: d.actuals, forecast: d.forecast, price: d.price, actuals_4_weeks_earlier: d.actuals_4_weeks_earlier,
    forecast_4_weeks_earlier: d.forecast_4_weeks_earlier, weeks_listed: d.weeks_listed, new_to_range: false,
  };
}

export function WhatIfPanel({ edition, productKey, baseline }: { edition: number; productKey: number; baseline: number }) {
  const defaults = useScenarioDefaults(edition, productKey);
  if (defaults.error) return <ErrorState error={defaults.error} />;
  if (!defaults.data) return <LoadingBlock rows={4} />;
  return <WhatIfForm key={`${edition}-${productKey}`} defaults={defaults.data} baseline={baseline} />;
}

function NumberField({ id, label, error, disabled, step = "any", register }: {
  id: string; label: string; error?: string; disabled?: boolean; step?: string;
  register: ReturnType<ReturnType<typeof useForm<ScenarioValues>>["register"]>;
}) {
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs">{label}</Label>
      <Input id={id} type="number" step={step} inputMode="decimal" disabled={disabled} aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined} {...register} />
      {error && <p id={`${id}-error`} className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function WhatIfForm({ defaults, baseline }: { defaults: ScenarioDefaults; baseline: number }) {
  const mutation = useWhatIf();
  const form = useForm<ScenarioValues>({
    resolver: zodResolver(scenarioSchema(defaults.max_weeks_listed)),
    defaultValues: defaultsToValues(defaults),
  });
  useEffect(() => form.reset(defaultsToValues(defaults)), [defaults, form]);
  const { errors, isDirty } = form.formState;
  const num = (name: keyof ScenarioValues, nullable = false) =>
    form.register(name, { setValueAs: (v) => (v === "" || v === null ? (nullable ? null : Number.NaN) : Number(v)) });

  function submit(values: ScenarioValues) {
    mutation.mutate({
      edition_number: defaults.edition_number, product_key: defaults.product_key, ...values,
      actuals_4_weeks_earlier: defaults.has_earlier_point ? values.actuals_4_weeks_earlier : null,
      forecast_4_weeks_earlier: defaults.has_earlier_point ? values.forecast_4_weeks_earlier : null, explain: true,
    });
  }
  const result = mutation.data;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold"><FlaskConical className="size-4" /> What-if scenario</CardTitle>
        <CardDescription className="text-xs">
          Change the product&apos;s figures at the prediction point ({defaults.max_weeks_listed > 0 ? "13 weeks before the refresh" : ""}).
          The scenario is re-scored by the production model on the server through the same feature code as training.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <form onSubmit={form.handleSubmit(submit)} className="space-y-4" noValidate aria-label="What-if scenario">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <NumberField id="wf-actuals" label="Avg weekly sales" register={num("actuals")} error={errors.actuals?.message} />
            <NumberField id="wf-forecast" label="Expected weekly sales" register={num("forecast")} error={errors.forecast?.message} />
            <NumberField id="wf-price" label="Selling price (£)" register={num("price")} error={errors.price?.message} />
            <NumberField id="wf-actuals-4" label="Sales 4 weeks earlier" disabled={!defaults.has_earlier_point}
              register={num("actuals_4_weeks_earlier", true)} error={errors.actuals_4_weeks_earlier?.message} />
            <NumberField id="wf-forecast-4" label="Forecast 4 weeks earlier" disabled={!defaults.has_earlier_point}
              register={num("forecast_4_weeks_earlier", true)} error={errors.forecast_4_weeks_earlier?.message} />
            <NumberField id="wf-weeks" label="Weeks listed so far" step="1" register={num("weeks_listed")}
              error={errors.weeks_listed?.message} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={form.watch("new_to_range")}
              onCheckedChange={(v) => form.setValue("new_to_range", v === true, { shouldDirty: true })} />
            Treat as new to the range (no earlier catalogues)
          </label>
          <p className="text-xs text-muted-foreground">A price of 0 is treated as not recorded.</p>
          <div className="flex gap-2">
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending && <Loader2 className="size-4 animate-spin" />} Run scenario
            </Button>
            <Button type="button" variant="outline" disabled={!isDirty && !result}
              onClick={() => { form.reset(defaultsToValues(defaults)); mutation.reset(); }}>
              <RotateCcw className="size-4" /> Reset to actual
            </Button>
          </div>
        </form>

        <div aria-live="polite" className="space-y-3">
          {mutation.error ? <ErrorState error={mutation.error} /> : !result ? (
            <div className="flex h-full min-h-40 items-center justify-center rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
              Run a scenario to see how the model responds. Current estimate: {fmtPct(baseline)}.
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">Actual figures</p>
                  <p className="text-xl font-semibold tabular-nums">{fmtPct(result.baseline_probability)}</p>
                  <RiskBadge band={result.baseline_risk_band} />
                </div>
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">Scenario</p>
                  <p className="text-xl font-semibold tabular-nums">
                    {fmtPct(result.probability)}{" "}
                    <span className={cn("text-sm font-medium", result.delta > 0 ? "text-[var(--risk-high-text)]" : result.delta < 0 ? "text-[var(--risk-low-text)]" : "text-muted-foreground")}>
                      {result.delta >= 0 ? "+" : "−"}{Math.abs(result.delta * 100).toFixed(1)} pts
                    </span>
                  </p>
                  <RiskBadge band={result.risk_band} />
                </div>
              </div>
              {result.input_warnings.length > 0 && (
                <ul className="list-disc space-y-1 rounded-md bg-risk-medium/10 py-2 pr-3 pl-7 text-xs">
                  {result.input_warnings.map((w) => <li key={w}>{w}</li>)}
                </ul>
              )}
              {result.summary && <p className="text-sm leading-relaxed">{result.summary}</p>}
              <div className="grid gap-3 sm:grid-cols-2">
                <FactorList title="Raising the risk" factors={result.raising} tone="raise" />
                <FactorList title="Lowering the risk" factors={result.lowering} tone="lower" />
              </div>
              <p className="text-xs text-muted-foreground">{result.disclaimer} Model v{result.model_version}.</p>
            </>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
