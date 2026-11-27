"use client";

import { ClipboardPlus, Info, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo } from "react";

import { ChartCard, Legend } from "@/components/charts/chart-kit";
import { SalesForecastChart, ShapChart } from "@/components/charts/charts";
import { OutcomeBadge, ReviewStatusBadge, RiskBadge } from "@/components/common/badges";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useExplanation, useMe, usePrediction, useProduct } from "@/lib/api/hooks";
import type { EditionRecord, PredictionSummary } from "@/lib/api/types";
import { fmtDate, fmtInt, fmtMoney, fmtNum, fmtPct, seasonLabel } from "@/lib/format";
import { can } from "@/lib/permissions";

import { CreateReviewDialog } from "../reviews/create-review-dialog";
import { FactorList } from "./factors";
import { WhatIfPanel } from "./what-if-panel";

export function ProductDetailView({ productKey, edition }: { productKey: number; edition?: number }) {
  const router = useRouter();
  const { data: me } = useMe();
  const { data, error, isLoading, refetch } = useProduct(productKey, edition);
  const selected = data?.selected_edition;
  const record = data?.editions.find((e) => e.edition_number === selected);
  const prediction = data?.predictions.find((p) => p.edition_number === selected);

  if (error) return <ErrorState error={error} onRetry={refetch} />;
  if (isLoading || !data || !record) return <LoadingBlock rows={10} />;
  const p = data.product;

  return (
    <>
      <PageHeader
        title={`Product ${p.product_key}`}
        description={`Supplier ${p.supplier_id} · Department ${p.hierarchy_level2} · Product type ${p.hierarchy_level1} · ${p.sourcing === "DI" ? "Imported" : "Domestic"} · ${p.is_seasonal ? "Seasonal" : "Non-seasonal"}`}
        actions={
          <>
            <ReviewStatusBadge status={data.review_status} />
            {data.review_id ? (
              <Button variant="outline" size="sm" render={<Link href={`/reviews?review=${data.review_id}`} />}>Open review</Button>
            ) : prediction && can(me, "reviews:write") ? (
              <CreateReviewDialog editionNumber={record.edition_number} productKey={p.product_key}
                trigger={<Button size="sm"><ClipboardPlus className="size-4" /> Send to review</Button>} />
            ) : null}
          </>
        }
      />

      <Tabs value={String(selected)} onValueChange={(v) => router.replace(`/products/${productKey}?edition=${v}`, { scroll: false })}>
        <TabsList aria-label="Catalogue edition">
          {data.editions.map((e) => (
            <TabsTrigger key={e.edition_number} value={String(e.edition_number)}>
              Ed. {e.edition_number}{e.label_status === "censored" ? " · live" : ""}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="grid gap-4 xl:grid-cols-3">
        <PredictionCard prediction={prediction} record={record} />
        <SnapshotCard record={record} horizon={data.horizon} />
      </div>

      <ChartCard title={`Weekly sales vs forecast · edition ${record.edition_number}`}
        description={`Only weeks up to ${data.horizon} weeks before the refresh are used for the prediction (left of the marker).`}
        legend={<Legend items={[{ label: "Actual sales per week", color: "var(--viz-series-1)" },
          { label: "Forecast per week", color: "var(--viz-series-2)", dashed: true }]} />}
        table={{ columns: ["Week", "Actual", "Forecast", "Price", "Used for prediction"],
          rows: record.weekly.map((w) => [w.week, fmtInt(w.actuals), fmtInt(w.forecast), fmtMoney(w.price), w.used_for_prediction ? "Yes" : "No"]) }}>
        <SalesForecastChart weekly={record.weekly} horizon={data.horizon} />
      </ChartCard>

      {prediction && <ExplanationSection prediction={prediction} />}
      {prediction && can(me, "whatif:run") && (
        <WhatIfPanel edition={record.edition_number} productKey={p.product_key} baseline={prediction.probability} />
      )}
      <HistoryCard editions={data.editions} predictions={data.predictions} />
    </>
  );
}

function PredictionCard({ prediction, record }: { prediction?: PredictionSummary; record: EditionRecord }) {
  const detail = usePrediction(prediction?.id);
  if (!prediction) {
    return (
      <Card className="xl:col-span-1">
        <CardHeader><CardTitle className="text-sm font-semibold">Discontinuation risk</CardTitle></CardHeader>
        <CardContent className="space-y-2 text-sm text-muted-foreground">
          <p>This edition is not scored.</p>
          <p className="text-xs">
            Editions 89–92 trained the production model, so scores for them would be in-sample and misleading. Scores exist for
            the held-out edition 93 and the live edition 94.
          </p>
          <div className="pt-2 text-foreground">Outcome: <OutcomeBadge discontinued={record.discontinued} /></div>
        </CardContent>
      </Card>
    );
  }
  const d = detail.data;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Discontinuation risk</CardTitle>
        <CardDescription className="text-xs">Calibrated probability that the product is discontinued at the next refresh.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-end justify-between gap-3">
          <span className="text-4xl font-semibold tabular-nums tracking-tight">{fmtPct(prediction.probability)}</span>
          <RiskBadge band={prediction.risk_band} className="text-sm" />
        </div>
        <p className="text-sm">
          {prediction.flagged ? "Flagged for discontinuation review" : "Not flagged for review"}
          {prediction.rank_percentile != null && (
            <span className="text-muted-foreground"> · higher than {fmtPct(prediction.rank_percentile)} of products in this edition</span>
          )}
        </p>
        {d && (
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
            <dt className="text-muted-foreground">High band from</dt><dd className="text-right tabular-nums">{fmtPct(d.decision_threshold, 1)}</dd>
            <dt className="text-muted-foreground">Medium band from</dt><dd className="text-right tabular-nums">{fmtPct(d.medium_floor, 1)}</dd>
            <dt className="text-muted-foreground">Uncalibrated score</dt><dd className="text-right tabular-nums">{fmtNum(d.raw_probability)}</dd>
            <dt className="text-muted-foreground">Actual outcome</dt>
            <dd className="text-right">{d.labels_available ? <OutcomeBadge discontinued={d.actual_outcome} /> : "Not known yet"}</dd>
          </dl>
        )}
        {d && d.input_warnings.length > 0 && (
          <Alert><Info className="size-4" /><AlertTitle>Check inputs</AlertTitle>
            <AlertDescription><ul className="list-disc pl-4">{d.input_warnings.map((w) => <li key={w}>{w}</li>)}</ul></AlertDescription></Alert>
        )}
        <div className="flex flex-wrap gap-1.5 border-t pt-3 text-[11px] text-muted-foreground">
          <Badge variant="outline">Model v{prediction.model_version}</Badge>
          <Badge variant="outline" title="Feature contract version">{prediction.feature_version}</Badge>
          <Badge variant="outline">Scored {fmtDate(prediction.scored_at, true)}</Badge>
        </div>
      </CardContent>
    </Card>
  );
}

function SnapshotCard({ record, horizon }: { record: EditionRecord; horizon: number }) {
  const atPrediction = useMemo(() => record.weekly.filter((w) => w.used_for_prediction).at(-1), [record]);
  const items = [
    ["Season", seasonLabel(record.season)],
    ["Weeks observed", `${record.weeks_observed} (weeks ${record.first_week} to ${record.last_week})`],
    [`Sales per week at −${horizon}`, fmtInt(atPrediction?.actuals)],
    [`Forecast per week at −${horizon}`, fmtInt(atPrediction?.forecast)],
    ["Average sales per week", fmtInt(record.avg_actuals_per_week)],
    ["Average forecast per week", fmtInt(record.avg_forecast_per_week)],
    ["Forecast accuracy (edition)", fmtPct(record.forecast_accuracy)],
    ["Latest selling price", fmtMoney(record.latest_price)],
  ];
  return (
    <Card className="xl:col-span-2">
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Catalogue snapshot · edition {record.edition_number}</CardTitle>
        <CardDescription className="text-xs">
          Outcome: <OutcomeBadge discontinued={record.discontinued} />
          {record.latest_status && <> · latest listing status {record.latest_status} (shown for context; never a model input)</>}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-1 gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
          {items.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-3 border-b pb-1.5">
              <dt className="text-muted-foreground">{k}</dt><dd className="text-right font-medium tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

function ExplanationSection({ prediction }: { prediction: PredictionSummary }) {
  const { data, error, isLoading, refetch } = useExplanation(prediction.id);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="size-4" /> {prediction.flagged ? "Why was this product flagged?" : "What influenced this estimate?"}
        </CardTitle>
        <CardDescription className="text-xs">
          SHAP contributions compared with an average development product. They describe what the model took into account,
          not proven causes.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? <ErrorState error={error} onRetry={refetch} /> : isLoading || !data ? (
          <div className="space-y-2"><p className="text-sm text-muted-foreground">Computing the SHAP explanation on the model service…</p><LoadingBlock rows={4} /></div>
        ) : (
          <div className="grid gap-6 xl:grid-cols-2">
            <div className="space-y-4">
              {data.summary && <p className="text-sm leading-relaxed">{data.summary}</p>}
              <div className="grid gap-4 sm:grid-cols-2">
                <FactorList title="Raising the risk" factors={data.raising} tone="raise" />
                <FactorList title="Lowering the risk" factors={data.lowering} tone="lower" />
              </div>
              <div>
                <h4 className="mb-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Suggested next steps</h4>
                <ul className="list-disc space-y-1 pl-5 text-sm">{data.recommendations.map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            </div>
            <div className="space-y-2">
              <Legend items={[{ label: "Raises risk", color: "var(--viz-raise)" }, { label: "Lowers risk", color: "var(--viz-lower)" }]} />
              <div className="h-80"><ShapChart contributions={data.contributions} /></div>
              <p className="text-[11px] text-muted-foreground">
                {data.method} · log-odds scale (calibrated) · base value {fmtNum(data.base_value)} · additivity error{" "}
                {data.additivity_error?.toExponential(1)} · contributions below 0.05 are not described.
              </p>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function HistoryCard({ editions, predictions }: { editions: EditionRecord[]; predictions: PredictionSummary[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Catalogue history</CardTitle>
        <CardDescription className="text-xs">Every edition this product was listed in.</CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Edition</TableHead><TableHead>Season</TableHead><TableHead className="text-right">Weeks</TableHead>
              <TableHead className="text-right">Avg sales/wk</TableHead><TableHead className="text-right">Avg forecast/wk</TableHead>
              <TableHead className="text-right">Price</TableHead><TableHead>Outcome</TableHead><TableHead>Model risk</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {[...editions].reverse().map((e) => {
              const pr = predictions.find((p) => p.edition_number === e.edition_number);
              return (
                <TableRow key={e.edition_number}>
                  <TableCell className="font-medium">{e.edition_number}</TableCell>
                  <TableCell className="text-muted-foreground">{seasonLabel(e.season)}</TableCell>
                  <TableCell className="text-right tabular-nums">{e.weeks_observed}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtInt(e.avg_actuals_per_week)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtInt(e.avg_forecast_per_week)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtMoney(e.latest_price)}</TableCell>
                  <TableCell><OutcomeBadge discontinued={e.discontinued} /></TableCell>
                  <TableCell>{pr ? <span className="flex items-center gap-2"><RiskBadge band={pr.risk_band} /><span className="text-xs tabular-nums">{fmtPct(pr.probability)}</span></span> : <span className="text-xs text-muted-foreground">Not scored</span>}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
