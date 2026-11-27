"use client";

import { CheckCircle2, GitBranch, XCircle } from "lucide-react";

import { ChartCard, Legend } from "@/components/charts/chart-kit";
import { EditionPerformanceChart } from "@/components/charts/charts";
import { KpiCard } from "@/components/common/kpi-card";
import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentModel, useMe, useModelMetrics, useModels } from "@/lib/api/hooks";
import type { Evaluation, ModelVersion } from "@/lib/api/types";
import { fmtDate, fmtInt, fmtNum, fmtPct, titleCase } from "@/lib/format";
import { can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

const STAGE_STYLE: Record<ModelVersion["stage"], string> = {
  production: "bg-risk-low/12 text-[var(--risk-low-text)] ring-risk-low/30",
  approved: "bg-accent text-accent-foreground ring-primary/20",
  candidate: "bg-muted text-muted-foreground ring-border",
  rejected: "bg-risk-high/10 text-[var(--risk-high-text)] ring-risk-high/25",
  archived: "bg-muted text-muted-foreground ring-border",
};

export function StageBadge({ stage }: { stage: ModelVersion["stage"] }) {
  return <span className={cn("inline-flex rounded-full px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset", STAGE_STYLE[stage])}>{stage}</span>;
}

export function ModelsView() {
  const { data: me } = useMe();
  const current = useCurrentModel();
  const models = useModels();
  const showMetrics = can(me, "models:metrics");
  const metrics = useModelMetrics(current.data?.version, showMetrics);

  if (current.error) return <ErrorState error={current.error} onRetry={current.refetch} />;
  if (!current.data) return <LoadingBlock rows={10} />;
  const m = current.data;
  const h = m.headline;
  const evaluations = metrics.data?.evaluations ?? [];

  return (
    <>
      <PageHeader title="Model intelligence"
        description="The production model, its validation evidence, lineage and the model registry (mirrored from MLflow)." />

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-1">
          <CardHeader>
            <CardTitle className="flex items-center justify-between text-sm font-semibold">
              Production model <StageBadge stage={m.stage} />
            </CardTitle>
            <CardDescription className="text-xs">Version {m.version} · {titleCase(m.algorithm)}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {[
              ["Prediction point", `${m.horizon} weeks before the refresh`],
              ["Trained", fmtDate(m.trained_at, true)],
              ["Calibrated", fmtDate(m.calibrated_at, true)],
              ["Calibration", m.calibration_params ? `Platt: logit(p) = ${fmtNum(m.calibration_params.a)}·logit(raw) + ${fmtNum(m.calibration_params.b)}` : "—"],
              ["High band from", fmtPct(m.decision_threshold, 1)],
              ["Medium band from", fmtPct(m.medium_floor, 1)],
              ["Training editions", m.train_editions.join(", ")],
              ["Held-out test edition", String(m.test_edition ?? "—")],
              ["scikit-learn", m.sklearn_version ?? "—"],
              ["Promoted", fmtDate(m.promoted_at, true)],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b pb-1.5 last:border-0">
                <span className="text-muted-foreground">{k}</span><span className="text-right font-medium">{v}</span>
              </div>
            ))}
            {m.serving && (
              <p className={cn("flex items-center gap-1.5 pt-1 text-xs", m.serving.matches_registry ? "text-[var(--risk-low-text)]" : "text-destructive")}>
                {m.serving.matches_registry ? <CheckCircle2 className="size-3.5" /> : <XCircle className="size-3.5" />}
                {m.serving.matches_registry ? "The API is serving exactly this registered version and feature contract."
                  : "The served model differs from the registry."}
              </p>
            )}
          </CardContent>
        </Card>

        <div className="space-y-4 xl:col-span-2">
          {showMetrics ? (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <KpiCard label="Chronological CV ROC-AUC" value={fmtNum(h.cv_roc_auc)} hint="Mean of editions 90–92" />
                <KpiCard label="Chronological CV PR-AUC" value={fmtNum(h.cv_pr_auc)} hint="Primary selection metric" />
                <KpiCard label={`Edition ${m.test_edition} ROC-AUC`} value={fmtNum(h.test_roc_auc)} hint="Held-out test" />
                <KpiCard label={`Edition ${m.test_edition} PR-AUC`} value={fmtNum(h.test_pr_auc)} hint="Held-out test" />
                <KpiCard label="Calibrated Brier" value={fmtNum(h.test_brier, 4)} hint="Lower is better" />
                <KpiCard label="Calibrated log loss" value={fmtNum(h.test_log_loss)} />
                <KpiCard label="Calibrated ECE" value={fmtNum(h.test_ece)} hint="10 quantile bins" />
                <KpiCard label="Feature contract" value={<span className="text-sm">{m.feature_version}</span>} />
              </div>
              <Card className="border-risk-medium/40 bg-risk-medium/5">
                <CardContent className="text-sm leading-relaxed">
                  <strong>Read these results with context.</strong> Edition {m.test_edition}&apos;s high scores are helped by ten
                  departments discontinued in full; chronological cross-validation (ROC-AUC {fmtNum(h.cv_roc_auc)}) is the better
                  guide to a typical edition. The model leans heavily on department membership and is weaker for departments it has
                  rarely seen. Edition 94 has no outcomes yet, so no accuracy is reported for it.
                </CardContent>
              </Card>
            </>
          ) : (
            <Card><CardContent className="text-sm text-muted-foreground">Detailed evaluation metrics are available to analysts, planners and administrators.</CardContent></Card>
          )}
        </div>
      </div>

      {showMetrics && evaluations.length > 0 && <EvaluationSections evaluations={evaluations} testEdition={m.test_edition} />}

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">Model registry</CardTitle>
          <CardDescription className="text-xs">
            Every registered version. Promotion requires passing gates and a named approver; ROC-AUC alone never promotes a model.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {models.isLoading ? <LoadingBlock /> : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Version</TableHead><TableHead>Stage</TableHead><TableHead>Algorithm</TableHead>
                  <TableHead>MLflow</TableHead><TableHead className="text-right">CV PR-AUC</TableHead>
                  <TableHead className="text-right">Test ROC-AUC</TableHead><TableHead className="text-right">Brier</TableHead>
                  <TableHead>Registered</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {models.data?.map((v) => (
                  <TableRow key={v.id}>
                    <TableCell className="font-medium">{v.version}</TableCell>
                    <TableCell><StageBadge stage={v.stage} /></TableCell>
                    <TableCell>{titleCase(v.algorithm)}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {v.mlflow_model_version ? <span className="inline-flex items-center gap-1"><GitBranch className="size-3" />v{v.mlflow_model_version}</span> : "—"}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{fmtNum(v.headline.cv_pr_auc)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtNum(v.headline.test_roc_auc)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtNum(v.headline.test_brier, 4)}</TableCell>
                    <TableCell className="text-sm text-muted-foreground">{fmtDate(v.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">Lineage</CardTitle>
          <CardDescription className="text-xs">Where this model came from: code, data, environment and experiment run.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 text-sm md:grid-cols-2">
          <dl className="space-y-1.5">
            {Object.entries(m.lineage).filter(([, v]) => v != null && typeof v !== "object").map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b pb-1.5">
                <dt className="text-muted-foreground">{titleCase(k)}</dt><dd className="max-w-[60%] truncate text-right font-mono text-xs" title={String(v)}>{String(v)}</dd>
              </div>
            ))}
          </dl>
          <div>
            <p className="mb-1.5 text-xs font-medium text-muted-foreground">Model inputs ({m.feature_columns.length})</p>
            <div className="flex flex-wrap gap-1">{m.feature_columns.map((f) => <Badge key={f} variant="outline" className="font-mono text-[11px]">{f}</Badge>)}</div>
            <p className="mt-2 text-xs text-muted-foreground">Excluded by design: Status (planner listing decision — leakage), product identifiers, observations after week −13.</p>
          </div>
        </CardContent>
      </Card>
    </>
  );
}

function EvaluationSections({ evaluations, testEdition }: { evaluations: Evaluation[]; testEdition: number | null }) {
  const folds = evaluations.filter((e) => e.evaluation_type === "cv_fold");
  const holdout = evaluations.find((e) => e.evaluation_type === "holdout_test");
  const chart = [
    ...folds.map((f) => ({ edition: `Ed. ${f.edition_number}`, roc_auc: f.roc_auc, pr_auc: f.pr_auc, kind: "chronological CV fold" })),
    ...(holdout ? [{ edition: `Ed. ${testEdition}`, roc_auc: holdout.roc_auc, pr_auc: holdout.pr_auc, kind: "held-out test" }] : []),
  ];
  const comparison = evaluations.filter((e) => e.evaluation_type === "model_comparison");
  const departments = evaluations.filter((e) => e.evaluation_type === "department").sort((a, b) => (b.n ?? 0) - (a.n ?? 0));
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <ChartCard title="Performance by edition" description="Expanding-window folds (each trained only on earlier editions) and the held-out test edition."
        legend={<Legend items={[{ label: "ROC-AUC", color: "var(--viz-series-1)" }, { label: "PR-AUC", color: "var(--viz-series-2)" }]} />}
        table={{ columns: ["Edition", "Kind", "ROC-AUC", "PR-AUC"], rows: chart.map((c) => [c.edition, c.kind, fmtNum(c.roc_auc), fmtNum(c.pr_auc)]) }}>
        <EditionPerformanceChart data={chart} />
      </ChartCard>
      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-semibold">Algorithm comparison</CardTitle>
          <CardDescription className="text-xs">Best configuration of each algorithm, chronological CV over editions 90–92. Selected by PR-AUC.</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader><TableRow><TableHead>Algorithm</TableHead><TableHead className="text-right">CV PR-AUC</TableHead><TableHead className="text-right">CV ROC-AUC</TableHead></TableRow></TableHeader>
            <TableBody>
              {comparison.sort((a, b) => (b.pr_auc ?? 0) - (a.pr_auc ?? 0)).map((c, i) => (
                <TableRow key={c.segment}>
                  <TableCell className="font-medium">{titleCase(c.segment ?? "")}{i === 0 && <Badge className="ml-2" variant="secondary">selected</Badge>}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtNum(c.pr_auc)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtNum(c.roc_auc)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="mt-4 mb-1.5 text-xs font-medium text-muted-foreground">Department performance on edition {testEdition} (largest departments)</p>
          <div className="max-h-56 overflow-auto">
            <Table>
              <TableHeader><TableRow><TableHead>Department</TableHead><TableHead className="text-right">Products</TableHead><TableHead className="text-right">Observed rate</TableHead><TableHead className="text-right">ROC-AUC</TableHead></TableRow></TableHeader>
              <TableBody>
                {departments.map((d) => (
                  <TableRow key={d.segment}>
                    <TableCell>{d.segment}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(d.n)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtPct((d.metrics as { observed_rate?: number }).observed_rate)}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.roc_auc == null ? <span className="text-xs text-muted-foreground" title={String((d.metrics as { note?: string }).note ?? "")}>n/a</span> : fmtNum(d.roc_auc)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
