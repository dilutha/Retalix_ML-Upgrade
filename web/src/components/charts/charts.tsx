"use client";

import {
  Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter,
  Tooltip, XAxis, YAxis,
} from "recharts";

import type { Contribution, ReliabilityBin, SegmentRisk, WeeklyPoint } from "@/lib/api/types";
import { fmtInt, fmtNum, fmtPct } from "@/lib/format";

import { AXIS, GRID, TooltipBox } from "./chart-kit";

const RISK_COLORS = { high: "var(--risk-high)", medium: "var(--risk-medium)", low: "var(--risk-low)" };
const CURSOR = { fill: "var(--muted)", opacity: 0.5 };

/* eslint-disable @typescript-eslint/no-explicit-any -- Recharts tooltip payloads are untyped */

// ------------------------------------------------------------------ risk mix by segment (stacked bars)
export function RiskMixChart({ data, keyLabel }: { data: SegmentRisk[]; keyLabel: string }) {
  const rows = data.map((d) => ({ ...d, name: String(d.key) }));
  return (
    <ResponsiveContainer>
      <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: -12 }} barCategoryGap="22%">
        <CartesianGrid {...GRID} />
        <XAxis dataKey="name" {...AXIS} interval={0} tick={{ fontSize: 10 }} />
        <YAxis {...AXIS} tickFormatter={(v) => fmtInt(v)} />
        <Tooltip cursor={CURSOR} content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const d: SegmentRisk = payload[0].payload;
          return <TooltipBox title={`${keyLabel} ${d.key}`} rows={[
            { label: "High", value: fmtInt(d.high), color: RISK_COLORS.high },
            { label: "Medium", value: fmtInt(d.medium), color: RISK_COLORS.medium },
            { label: "Low", value: fmtInt(d.low), color: RISK_COLORS.low },
            { label: "Mean probability", value: fmtPct(d.mean_probability) },
            ...(d.actual_rate != null ? [{ label: "Actual discontinuation", value: fmtPct(d.actual_rate) }] : []),
          ]} />;
        }} />
        {/* 2px surface gap between stacked segments, rounded data end on the top segment only */}
        <Bar dataKey="low" stackId="r" fill={RISK_COLORS.low} stroke="var(--viz-surface)" strokeWidth={1} />
        <Bar dataKey="medium" stackId="r" fill={RISK_COLORS.medium} stroke="var(--viz-surface)" strokeWidth={1} />
        <Bar dataKey="high" stackId="r" fill={RISK_COLORS.high} stroke="var(--viz-surface)" strokeWidth={1} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ probability histogram (single series)
export function ProbabilityHistogram({ bins, threshold, mediumFloor }: {
  bins: { lower: number; upper: number; count: number }[];
  threshold?: number;
  mediumFloor?: number;
}) {
  const rows = bins.map((b) => ({ ...b, mid: (b.lower + b.upper) / 2 }));
  return (
    <ResponsiveContainer>
      <BarChart data={rows} margin={{ top: 16, right: 8, bottom: 0, left: -12 }} barCategoryGap={2}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="mid" type="number" domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} {...AXIS}
          tickFormatter={(v) => fmtPct(v)} />
        <YAxis {...AXIS} tickFormatter={(v) => fmtInt(v)} />
        <Tooltip cursor={CURSOR} content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const b = payload[0].payload;
          return <TooltipBox title={`${fmtPct(b.lower)}–${fmtPct(b.upper)} probability`}
            rows={[{ label: "Products", value: fmtInt(b.count), color: "var(--viz-seq)" }]} />;
        }} />
        <Bar dataKey="count" fill="var(--viz-seq)" radius={[4, 4, 0, 0]} />
        {mediumFloor != null && (
          <ReferenceLine x={mediumFloor} stroke="var(--viz-axis)" strokeDasharray="4 3"
            label={{ value: "Medium", position: "top", fontSize: 10, fill: "var(--viz-axis)" }} />
        )}
        {threshold != null && (
          <ReferenceLine x={threshold} stroke="var(--foreground)" strokeDasharray="4 3"
            label={{ value: "High (review)", position: "top", fontSize: 10, fill: "var(--foreground)" }} />
        )}
      </BarChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ discontinuation trend by edition
export function TrendChart({ data }: {
  data: { edition_number: number; discontinuation_rate: number | null; predicted_high_share: number | null; label_status: string }[];
}) {
  return (
    <ResponsiveContainer>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="edition_number" {...AXIS} tickFormatter={(v) => `Ed. ${v}`} />
        <YAxis {...AXIS} domain={[0, 0.6]} tickFormatter={(v) => fmtPct(v)} />
        <Tooltip content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const d = payload[0].payload;
          return <TooltipBox title={`Edition ${d.edition_number}${d.label_status === "censored" ? " (live)" : ""}`} rows={[
            { label: "Actual discontinued", value: d.discontinuation_rate == null ? "Not known yet" : fmtPct(d.discontinuation_rate, 1),
              color: "var(--viz-series-1)" },
            { label: "Predicted High share", value: d.predicted_high_share == null ? "Not scored" : fmtPct(d.predicted_high_share, 1),
              color: "var(--viz-series-2)" },
          ]} />;
        }} />
        <Line dataKey="discontinuation_rate" stroke="var(--viz-series-1)" strokeWidth={2} dot={{ r: 4 }} connectNulls={false} />
        <Line dataKey="predicted_high_share" stroke="var(--viz-series-2)" strokeWidth={2} strokeDasharray="5 3" dot={{ r: 4 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ weekly sales vs forecast
export function SalesForecastChart({ weekly, horizon }: { weekly: WeeklyPoint[]; horizon: number }) {
  const rows = weekly.map((w) => ({ ...w, weeksBefore: -w.week }));
  const peak = Math.max(0, ...weekly.flatMap((w) => [w.actuals ?? 0, w.forecast ?? 0]));
  const tick = (v: number) => (peak < 10 ? v.toFixed(peak < 1 ? 2 : 1) : fmtInt(v));
  return (
    <ResponsiveContainer>
      <LineChart data={rows} margin={{ top: 16, right: 12, bottom: 0, left: -8 }}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="weeksBefore" reversed {...AXIS} tickFormatter={(v) => `${v}w`} />
        <YAxis {...AXIS} tickFormatter={tick} />
        <Tooltip content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const d = payload[0].payload;
          return <TooltipBox title={`${d.weeksBefore} weeks before refresh${d.used_for_prediction ? "" : " (after prediction point)"}`} rows={[
            { label: "Actual sales / week", value: d.actuals == null ? "—" : tick(d.actuals), color: "var(--viz-series-1)" },
            { label: "Forecast / week", value: d.forecast == null ? "—" : tick(d.forecast), color: "var(--viz-series-2)" },
          ]} />;
        }} />
        <ReferenceLine x={horizon} stroke="var(--viz-axis)" strokeDasharray="4 3"
          label={{ value: "Prediction point", position: "top", fontSize: 10, fill: "var(--viz-axis)" }} />
        <Line dataKey="actuals" stroke="var(--viz-series-1)" strokeWidth={2} dot={false} connectNulls={false} />
        <Line dataKey="forecast" stroke="var(--viz-series-2)" strokeWidth={2} strokeDasharray="5 3" dot={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ SHAP contributions (diverging)
export function ShapChart({ contributions, max = 10 }: { contributions: Contribution[]; max?: number }) {
  const rows = contributions.filter((c) => !c.negligible).slice(0, max)
    .map((c) => ({ ...c, name: c.label }));
  return (
    <ResponsiveContainer>
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }} barCategoryGap="25%">
        <CartesianGrid {...GRID} horizontal={false} vertical />
        <XAxis type="number" {...AXIS} tickFormatter={(v) => fmtNum(v, 1)} />
        <YAxis type="category" dataKey="name" width={190} {...AXIS} tick={{ fontSize: 11 }} />
        <Tooltip cursor={CURSOR} content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const c: Contribution = payload[0].payload;
          return <TooltipBox title={c.label} rows={[
            { label: c.contribution > 0 ? "Raises risk by" : "Lowers risk by", value: `${fmtNum(Math.abs(c.contribution), 3)} log-odds`,
              color: c.contribution > 0 ? "var(--viz-raise)" : "var(--viz-lower)" },
            { label: "Feature value", value: c.value == null ? "missing" : typeof c.value === "number" ? fmtNum(c.value, 2) : String(c.value) },
          ]} />;
        }} />
        <ReferenceLine x={0} stroke="var(--viz-axis)" />
        <Bar dataKey="contribution" radius={4}>
          {rows.map((r) => <Cell key={r.feature} fill={r.contribution > 0 ? "var(--viz-raise)" : "var(--viz-lower)"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ reliability (calibration) diagram
export function ReliabilityChart({ bins }: { bins: ReliabilityBin[] }) {
  return (
    <ResponsiveContainer>
      <ComposedChart data={bins} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid {...GRID} vertical />
        <XAxis type="number" dataKey="mean_predicted" domain={[0, 1]} {...AXIS} tickFormatter={(v) => fmtPct(v)} />
        <YAxis type="number" domain={[0, 1]} {...AXIS} tickFormatter={(v) => fmtPct(v)} />
        <Tooltip content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const b: ReliabilityBin = payload[0].payload;
          return <TooltipBox title={`${fmtInt(b.n)} products`} rows={[
            { label: "Mean predicted", value: fmtPct(b.mean_predicted, 1), color: "var(--viz-series-1)" },
            { label: "Observed rate", value: fmtPct(b.observed_rate, 1) },
          ]} />;
        }} />
        <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--viz-axis)" strokeDasharray="4 3" />
        <Line dataKey="observed_rate" stroke="var(--viz-series-1)" strokeWidth={2} dot={false} />
        <Scatter dataKey="observed_rate" fill="var(--viz-series-1)" stroke="var(--viz-surface)" strokeWidth={2} />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ PSI by feature
export function PsiChart({ metrics, moderate, significant }: {
  metrics: { feature: string; psi: number | null; is_structural: boolean; status: string }[];
  moderate: number;
  significant: number;
}) {
  const rows = metrics.filter((m) => m.psi != null).map((m) => ({ ...m, value: Math.min(m.psi as number, 2) }));
  const color = (m: (typeof rows)[number]) =>
    m.is_structural ? "var(--viz-grid)" : m.status === "significant" ? "var(--risk-high)" : m.status === "moderate" ? "var(--risk-medium)" : "var(--viz-seq)";
  return (
    <ResponsiveContainer>
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 4 }} barCategoryGap="20%">
        <CartesianGrid {...GRID} horizontal={false} vertical />
        <XAxis type="number" domain={[0, 2]} {...AXIS} tickFormatter={(v) => (v >= 2 ? "≥2" : fmtNum(v, 1))} />
        <YAxis type="category" dataKey="feature" width={150} {...AXIS} tick={{ fontSize: 11 }} />
        <Tooltip cursor={CURSOR} content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const m = payload[0].payload;
          return <TooltipBox title={m.feature} rows={[
            { label: "PSI", value: fmtNum(m.psi, 3), color: color(m) },
            { label: "Status", value: m.is_structural ? `${m.status} (structural)` : m.status },
          ]} />;
        }} />
        <ReferenceLine x={moderate} stroke="var(--viz-axis)" strokeDasharray="4 3" />
        <ReferenceLine x={significant} stroke="var(--foreground)" strokeDasharray="4 3" />
        <Bar dataKey="value" radius={4}>
          {rows.map((r) => <Cell key={r.feature} fill={color(r)} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ ROC-AUC / PR-AUC per edition (grouped)
export function EditionPerformanceChart({ data }: { data: { edition: string; roc_auc: number | null; pr_auc: number | null; kind: string }[] }) {
  return (
    <ResponsiveContainer>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }} barGap={2} barCategoryGap="28%">
        <CartesianGrid {...GRID} />
        <XAxis dataKey="edition" {...AXIS} />
        <YAxis {...AXIS} domain={[0, 1]} tickFormatter={(v) => fmtNum(v, 1)} />
        <Tooltip cursor={CURSOR} content={({ active, payload }: any) => {
          if (!active || !payload?.length) return null;
          const d = payload[0].payload;
          return <TooltipBox title={`${d.edition} · ${d.kind}`} rows={[
            { label: "ROC-AUC", value: fmtNum(d.roc_auc), color: "var(--viz-series-1)" },
            { label: "PR-AUC", value: fmtNum(d.pr_auc), color: "var(--viz-series-2)" },
          ]} />;
        }} />
        <Bar dataKey="roc_auc" fill="var(--viz-series-1)" radius={[4, 4, 0, 0]} />
        <Bar dataKey="pr_auc" fill="var(--viz-series-2)" radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
