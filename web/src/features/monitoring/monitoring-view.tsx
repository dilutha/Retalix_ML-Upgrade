"use client";

import { AlertTriangle, Info, ShieldAlert } from "lucide-react";

import { ChartCard, Legend } from "@/components/charts/chart-kit";
import { EditionPerformanceChart, PsiChart, ReliabilityChart } from "@/components/charts/charts";
import { AlertLevelBadge } from "@/components/common/badges";
import { KpiCard } from "@/components/common/kpi-card";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCalibration, useDrift, useMonitoringOverview, useMonitoringRuns } from "@/lib/api/hooks";
import type { Alert as AlertT, MonitoringRun } from "@/lib/api/types";
import { fmtDate, fmtInt, fmtNum, fmtPct, titleCase } from "@/lib/format";

import { StageBadge } from "../models/models-view";

const CATEGORY_HELP: Record<string, string> = {
  data_drift: "Inputs moved away from the training data. Needs no labels.",
  prediction_drift: "The distribution of scores moved. Needs no labels.",
  performance_degradation: "Ranking quality fell. Only measurable once real outcomes exist.",
  calibration_deterioration: "Probabilities stopped matching observed rates. Needs real outcomes.",
  concept_drift: "Performance fell although inputs did not drift: the input–outcome relation changed.",
};

export function MonitoringView() {
  const overview = useMonitoringOverview();
  const drift = useDrift();
  const calibration = useCalibration();
  const runs = useMonitoringRuns();

  if (overview.error) return <ErrorState error={overview.error} onRetry={overview.refetch} />;
  if (!overview.data) return <LoadingBlock rows={10} />;
  const { latest_live: live, latest_backtest: backtest } = overview.data;
  const featureDrift = drift.data?.metrics.filter((m) => m.drift_type === "feature") ?? [];
  const perf = [
    ...overview.data.performance_by_edition.filter((e) => e.evaluation_type === "cv_fold")
      .map((e) => ({ edition: `Ed. ${e.edition_number}`, roc_auc: e.roc_auc, pr_auc: e.pr_auc, kind: "chronological CV" })),
    ...(backtest?.performance ? [{ edition: `Ed. ${backtest.edition_number}`, roc_auc: backtest.performance.roc_auc,
      pr_auc: backtest.performance.pr_auc, kind: "back-test monitoring run" }] : []),
  ];

  return (
    <>
      <PageHeader title="MLOps monitoring centre"
        description={`Drift, calibration and performance monitoring for production model ${overview.data.production_model ?? "—"}. Alerts recommend investigation; they never retrain automatically.`} />

      <Card className="border-primary/30 bg-accent/40">
        <CardContent className="flex gap-3 text-sm">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div className="space-y-1">{overview.data.notes.map((n) => <p key={n}>{n}</p>)}</div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <KpiCard label={`Live edition ${live?.edition_number ?? ""} status`} value={<AlertLevelBadge level={live?.alert_level} />}
          hint={live ? `Run ${fmtDate(live.finished_at, true)}` : "No run yet"} />
        <KpiCard label="Products monitored (live)" value={fmtInt(live?.n_predictions)} />
        <KpiCard label="Prediction PSI (live vs reference)" value={fmtNum(live?.prediction_psi)}
          hint={`moderate ≥ ${drift.data?.thresholds.psi_moderate ?? 0.1}, significant ≥ ${drift.data?.thresholds.psi_significant ?? 0.25}`} />
        <KpiCard label="Live High-risk share" accent="var(--risk-high)" value={fmtPct(live?.share_high, 1)}
          hint={backtest ? `${fmtPct(backtest.share_high, 1)} in back-test edition ${backtest.edition_number}` : undefined} />
        <KpiCard label={`Back-test ROC-AUC (ed. ${backtest?.edition_number ?? "—"})`} value={fmtNum(backtest?.performance?.roc_auc)}
          hint="Real outcomes available" />
        <KpiCard label="Back-test calibrated Brier" value={fmtNum(backtest?.calibration?.brier, 4)}
          hint={`ECE ${fmtNum(backtest?.calibration?.ece_10_quantile_bins)}`} />
      </div>

      <AlertsCard alerts={overview.data.alerts} />

      <div className="grid gap-4 xl:grid-cols-2">
        <ChartCard title={`Feature drift (PSI) · live edition ${drift.data?.run?.edition_number ?? ""}`} height={460}
          description="Population Stability Index of each model input against its training distribution. Grey bars are structural (large by construction); values above 2 are capped in the chart."
          legend={<Legend items={[{ label: "Significant", color: "var(--risk-high)" }, { label: "Moderate", color: "var(--risk-medium)" },
            { label: "Stable", color: "var(--viz-seq)" }, { label: "Structural", color: "var(--viz-grid)" }]} />}
          table={{ columns: ["Feature", "PSI", "Status", "Note"], rows: featureDrift.map((m) => [m.feature, fmtNum(m.psi), m.status + (m.is_structural ? " (structural)" : ""), m.note ?? ""]) }}>
          {drift.isLoading ? <LoadingBlock rows={8} /> : (
            <PsiChart metrics={featureDrift} moderate={drift.data?.thresholds.psi_moderate ?? 0.1}
              significant={drift.data?.thresholds.psi_significant ?? 0.25} />
          )}
        </ChartCard>
        <div className="space-y-4">
          <ChartCard title="Performance by edition" height={220}
            description="Only editions with real outcomes. The live edition has no measured performance."
            legend={<Legend items={[{ label: "ROC-AUC", color: "var(--viz-series-1)" }, { label: "PR-AUC", color: "var(--viz-series-2)" }]} />}
            table={{ columns: ["Edition", "Source", "ROC-AUC", "PR-AUC"], rows: perf.map((p) => [p.edition, p.kind, fmtNum(p.roc_auc), fmtNum(p.pr_auc)]) }}>
            <EditionPerformanceChart data={perf} />
          </ChartCard>
          <ChartCard title={`Calibration · back-test edition ${backtest?.edition_number ?? ""}`} height={220}
            description="Observed discontinuation rate against the mean calibrated probability in 10 quantile bins. The dashed diagonal is perfect calibration."
            table={{ columns: ["Products", "Mean predicted", "Observed"], rows: (calibration.data?.reliability ?? []).map((b) => [b.n, fmtPct(b.mean_predicted, 1), fmtPct(b.observed_rate, 1)]) }}>
            {calibration.data?.reliability.length ? <ReliabilityChart bins={calibration.data.reliability} /> : <LoadingBlock rows={4} />}
          </ChartCard>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <CalibrationTable />
        <DepartmentTable run={backtest} />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader><CardTitle className="text-sm font-semibold">Monitoring runs</CardTitle></CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader><TableRow><TableHead>Finished</TableHead><TableHead>Edition</TableHead><TableHead>Type</TableHead>
                <TableHead>Model</TableHead><TableHead>Labels</TableHead><TableHead className="text-right">Prediction PSI</TableHead>
                <TableHead className="text-right">ROC-AUC</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
              <TableBody>
                {runs.data?.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell className="text-sm">{fmtDate(r.finished_at ?? r.started_at, true)}</TableCell>
                    <TableCell>{r.edition_number}</TableCell>
                    <TableCell>{r.run_type === "live" ? "Live (drift only)" : "Back-test"}</TableCell>
                    <TableCell>v{r.model_version}</TableCell>
                    <TableCell>{r.labels_available ? "Available" : "None"}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtNum(r.prediction_psi)}</TableCell>
                    <TableCell className="text-right tabular-nums">{r.performance ? fmtNum(r.performance.roc_auc) : "—"}</TableCell>
                    <TableCell><AlertLevelBadge level={r.alert_level} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-sm font-semibold">Model version history</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            {overview.data.model_history.map((m) => (
              <div key={m.version} className="flex items-center justify-between gap-2 border-b pb-2 text-sm last:border-0">
                <span className="truncate font-medium">{m.version}</span>
                <span className="flex items-center gap-2"><StageBadge stage={m.stage as never} /><span className="text-xs text-muted-foreground">{fmtDate(m.promoted_at ?? m.created_at)}</span></span>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

function AlertsCard({ alerts }: { alerts: AlertT[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Active alerts</CardTitle>
        <CardDescription className="text-xs">Classified by failure mode, from the latest live and back-test runs.</CardDescription>
      </CardHeader>
      <CardContent>
        {alerts.length === 0 ? <p className="text-sm text-muted-foreground">No alerts.</p> : (
          <ul className="space-y-2">
            {alerts.map((a, i) => (
              <li key={i} className="flex gap-3 rounded-md border p-3">
                {a.severity === "critical" ? <ShieldAlert className="mt-0.5 size-4 shrink-0 text-destructive" /> :
                  <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[var(--risk-medium-text)]" />}
                <div className="min-w-0 text-sm">
                  <p className="font-medium">{titleCase(a.category)} · <span className="capitalize">{a.severity}</span></p>
                  <p>{a.message}</p>
                  <p className="text-xs text-muted-foreground">
                    {CATEGORY_HELP[a.category]}
                    {a.value != null && ` Value ${fmtNum(a.value)} vs threshold ${fmtNum(a.threshold)}.`}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function CalibrationTable() {
  const { data } = useCalibration();
  const label: Record<string, string> = {
    development_oof_raw: "Development OOF · raw", development_oof_calibrated_in_sample: "Development OOF · calibrated (in-sample)",
    test_raw: "Edition 93 · raw", test_calibrated: "Edition 93 · calibrated",
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Calibration metrics</CardTitle>
        <CardDescription className="text-xs">
          {data?.calibrator ? `Platt calibrator a = ${fmtNum(data.calibrator.a)}, b = ${fmtNum(data.calibrator.b)}, fitted on out-of-fold development predictions.` : ""}
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <TableHeader><TableRow><TableHead>Sample</TableHead><TableHead className="text-right">Brier</TableHead>
            <TableHead className="text-right">Log loss</TableHead><TableHead className="text-right">ECE</TableHead></TableRow></TableHeader>
          <TableBody>
            {data?.evaluations.map((e) => (
              <TableRow key={e.dataset_split}>
                <TableCell className="text-sm">{label[e.dataset_split] ?? e.dataset_split}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtNum(e.brier, 4)}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtNum(e.log_loss)}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtNum(e.ece)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function DepartmentTable({ run }: { run: MonitoringRun | null }) {
  const departments = run?.performance?.departments ?? [];
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-semibold">Department-level performance · edition {run?.edition_number ?? "—"}</CardTitle>
        <CardDescription className="text-xs">ROC-AUC is undefined for departments with a single outcome (e.g. discontinued in full).</CardDescription>
      </CardHeader>
      <CardContent className="max-h-80 overflow-auto">
        <Table>
          <TableHeader><TableRow><TableHead>Department</TableHead><TableHead className="text-right">Products</TableHead>
            <TableHead className="text-right">Observed</TableHead><TableHead className="text-right">Mean predicted</TableHead>
            <TableHead className="text-right">ROC-AUC</TableHead></TableRow></TableHeader>
          <TableBody>
            {departments.map((d) => (
              <TableRow key={String(d.department)}>
                <TableCell>{d.department}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtInt(d.n)}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtPct(d.observed_rate)}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtPct(d.mean_predicted)}</TableCell>
                <TableCell className="text-right tabular-nums" title={d.note ?? undefined}>{d.roc_auc == null ? "n/a" : fmtNum(d.roc_auc)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
