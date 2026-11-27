"use client";

import { Activity, Boxes, ClipboardList, Flag, Layers } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Legend, ChartCard } from "@/components/charts/chart-kit";
import { ProbabilityHistogram, RiskMixChart, TrendChart } from "@/components/charts/charts";
import { AlertLevelBadge } from "@/components/common/badges";
import { FilterSelect } from "@/components/common/filter-select";
import { KpiCard } from "@/components/common/kpi-card";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useCurrentModel, useDashboard, useEditions } from "@/lib/api/hooks";
import { fmtInt, fmtNum, fmtPct, fmtRelative, titleCase } from "@/lib/format";

const RISK_LEGEND = [
  { label: "High", color: "var(--risk-high)" },
  { label: "Medium", color: "var(--risk-medium)" },
  { label: "Low", color: "var(--risk-low)" },
];

export function DashboardView() {
  const [edition, setEdition] = useState<number | undefined>();
  const editions = useEditions();
  const { data, isLoading, error, refetch } = useDashboard(edition);
  const model = useCurrentModel();
  const scored = editions.data?.filter((e) => e.has_predictions) ?? [];
  const live = data?.edition_label_status === "censored";

  return (
    <>
      <PageHeader
        title="Executive dashboard"
        description="Catalogue performance, discontinuation risk and model health. All figures come from the platform database."
        actions={
          <FilterSelect label="Scored edition" className="flex w-52 flex-col gap-1"
            value={edition ? String(edition) : undefined} allLabel="Latest scored edition"
            options={scored.map((e) => ({ value: String(e.edition_number),
              label: `Edition ${e.edition_number}${e.label_status === "censored" ? " · live" : " · back-test"}` }))}
            onChange={(v) => setEdition(v ? Number(v) : undefined)} />
        }
      />
      {error ? <ErrorState error={error} onRetry={refetch} /> : (
        <>
          {live && (
            <Alert>
              <Activity className="size-4" />
              <AlertTitle>Edition {data?.edition_number} is the live catalogue</AlertTitle>
              <AlertDescription>
                Its final outcomes are not known yet, so these are calibrated risk estimates, not measured accuracy.
              </AlertDescription>
            </Alert>
          )}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <KpiCard label="Products in catalogue history" icon={Boxes} loading={isLoading}
              value={fmtInt(data?.total_products)} hint={`${fmtInt(data?.total_editions)} catalogue editions`} />
            <KpiCard label={`Products in edition ${data?.edition_number ?? ""}`} icon={Layers} loading={isLoading}
              value={fmtInt(data?.products_in_edition)} hint={`${fmtInt(data?.risk.total)} scored at week −13`} />
            <KpiCard label="High risk (flagged)" accent="var(--risk-high)" icon={Flag} loading={isLoading}
              value={fmtInt(data?.risk.high)} hint={data ? `${fmtPct(data.risk.high / Math.max(data.risk.total, 1))} of scored` : ""} />
            <KpiCard label="Medium risk" accent="var(--risk-medium)" loading={isLoading} value={fmtInt(data?.risk.medium)}
              hint={data ? `${fmtPct(data.risk.medium / Math.max(data.risk.total, 1))} of scored` : ""} />
            <KpiCard label="Low risk" accent="var(--risk-low)" loading={isLoading} value={fmtInt(data?.risk.low)}
              hint={data ? `${fmtPct(data.risk.low / Math.max(data.risk.total, 1))} of scored` : ""} />
            <KpiCard label="Open reviews" icon={ClipboardList} loading={isLoading} value={fmtInt(data?.reviews_open)}
              hint={<Link href="/reviews" className="text-primary hover:underline">Open review centre</Link>} />
          </div>

          {isLoading || !data ? <LoadingBlock rows={6} /> : (
            <>
              <div className="grid gap-4 xl:grid-cols-3">
                <ChartCard className="xl:col-span-2" title="Discontinuation by catalogue edition"
                  description="Share of each edition's products discontinued at the refresh, and the share the model flags High where scored."
                  legend={<Legend items={[{ label: "Actual discontinued", color: "var(--viz-series-1)" },
                    { label: "Predicted High share", color: "var(--viz-series-2)", dashed: true }]} />}
                  table={{ columns: ["Edition", "Products", "Discontinued", "Rate", "Predicted High"],
                    rows: data.trend.map((t) => [t.edition_number, fmtInt(t.product_count), fmtInt(t.discontinued_count),
                      t.discontinuation_rate == null ? "Unknown (live)" : fmtPct(t.discontinuation_rate, 1),
                      t.predicted_high_share == null ? "—" : fmtPct(t.predicted_high_share, 1)]) }}>
                  <TrendChart data={data.trend} />
                </ChartCard>
                <ModelHealthCard data={data} />
              </div>

              <div className="grid gap-4 xl:grid-cols-2">
                <ChartCard title="Calibrated probability distribution"
                  description={`Products of edition ${data.edition_number} by calibrated discontinuation probability, with the band cut-offs.`}
                  table={{ columns: ["Probability", "Products"],
                    rows: data.probability_histogram.map((b) => [`${fmtPct(b.lower)}–${fmtPct(b.upper)}`, b.count]) }}>
                  <ProbabilityHistogram bins={data.probability_histogram} threshold={model.data?.decision_threshold}
                    mediumFloor={model.data?.medium_floor} />
                </ChartCard>
                <ChartCard title="Risk mix by department (HierarchyLevel2)"
                  description="The model relies strongly on department patterns; treat unfamiliar departments with care."
                  legend={<Legend items={RISK_LEGEND} />}
                  table={{ columns: ["Department", "Products", "High", "Medium", "Low", "Mean p", "Actual rate"],
                    rows: data.departments.map((d) => [d.key, d.products, d.high, d.medium, d.low, fmtPct(d.mean_probability),
                      d.actual_rate == null ? "—" : fmtPct(d.actual_rate)]) }}>
                  <RiskMixChart data={data.departments} keyLabel="Department" />
                </ChartCard>
              </div>

              <ChartCard title="Suppliers with the most high-risk products" height={240}
                description="Top 12 suppliers by number of High-risk products in this edition."
                legend={<Legend items={RISK_LEGEND} />}
                table={{ columns: ["Supplier", "Products", "High", "High share", "Mean p"],
                  rows: data.suppliers.map((s) => [s.key, s.products, s.high, fmtPct(s.high_share), fmtPct(s.mean_probability)]) }}>
                <RiskMixChart data={data.suppliers} keyLabel="Supplier" />
              </ChartCard>
            </>
          )}
        </>
      )}
    </>
  );
}

function ModelHealthCard({ data }: { data: NonNullable<ReturnType<typeof useDashboard>["data"]> }) {
  const h = data.model_health;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Model health</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <Row label="Production model" value={h.model_version ? `v${h.model_version}` : "None"} />
        <Row label="Algorithm" value={h.algorithm ? titleCase(h.algorithm) : "—"} />
        <Row label="Calibration" value={h.calibration_method ? titleCase(h.calibration_method) : "—"} />
        <Row label="Monitoring status" value={<AlertLevelBadge level={h.alert_level} />} />
        <Row label="Alerts in last run" value={fmtInt(h.alerts)} />
        <Row label="Prediction PSI" value={fmtNum(h.prediction_psi)} />
        <Row label="Outcome labels" value={h.labels_available == null ? "—" : h.labels_available ? "Available" : "Not yet (live edition)"} />
        <Row label="Last monitored" value={fmtRelative(h.last_monitoring_at)} />
        <Link href="/models" className="inline-block pt-1 text-xs text-primary hover:underline">View model intelligence →</Link>
      </CardContent>
    </Card>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b pb-2 last:border-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium">{value}</span>
    </div>
  );
}
