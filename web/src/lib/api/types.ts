/**
 * Response types of the Retalix Intelligence API (mirrors services/api/retalix_api/schemas).
 * These are data shapes only. The frontend never computes probabilities, bands, SHAP values or scenarios.
 */
export type RiskBand = "High" | "Medium" | "Low";
export type ReviewStatus = "pending" | "in_review" | "reviewed" | "escalated";
export type ReviewDecision = "retain" | "discontinue" | "monitor";
export type Role = "admin" | "planner" | "analyst" | "viewer";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Me {
  id: string;
  email: string;
  full_name: string | null;
  role: Role;
  permissions: string[];
}

export interface Edition {
  edition_number: number;
  season: string;
  label_status: "final" | "censored";
  first_week: number;
  last_week: number;
  product_count: number;
  discontinued_count: number | null;
  discontinuation_rate: number | null;
  weekly_rows: number;
  has_predictions: boolean;
}

export interface Lookups {
  editions: number[];
  suppliers: number[];
  hierarchy_level1: number[];
  hierarchy_level2: number[];
  seasons: string[];
  risk_bands: RiskBand[];
}

export interface ProductListItem {
  edition_number: number;
  product_key: number;
  supplier_id: number;
  hierarchy_level1: number;
  hierarchy_level2: number;
  sourcing: string;
  is_seasonal: boolean;
  season: string;
  discontinued: boolean | null;
  weeks_observed: number;
  latest_price: number | null;
  avg_actuals_per_week: number | null;
  avg_forecast_per_week: number | null;
  prediction_id: number | null;
  probability: number | null;
  risk_band: RiskBand | null;
  flagged: boolean | null;
  review_id: string | null;
  review_status: ReviewStatus | null;
}

export interface WeeklyPoint {
  week: number;
  actuals: number | null;
  forecast: number | null;
  price: number | null;
  used_for_prediction: boolean;
}

export interface EditionRecord {
  edition_number: number;
  season: string;
  label_status: "final" | "censored";
  discontinued: boolean | null;
  first_week: number;
  last_week: number;
  weeks_observed: number;
  latest_status: string | null;
  latest_price: number | null;
  avg_price: number | null;
  avg_actuals_per_week: number | null;
  avg_forecast_per_week: number | null;
  total_actuals: number | null;
  total_forecast: number | null;
  forecast_accuracy: number | null;
  weekly: WeeklyPoint[];
}

export interface PredictionSummary {
  id: number;
  edition_number: number;
  probability: number;
  risk_band: RiskBand;
  flagged: boolean;
  model_version: string;
  feature_version: string;
  scored_at: string;
  rank_percentile: number | null;
}

export interface ProductDetail {
  product: {
    product_key: number;
    supplier_id: number;
    hierarchy_level1: number;
    hierarchy_level2: number;
    sourcing: string;
    is_seasonal: boolean;
  };
  editions: EditionRecord[];
  predictions: PredictionSummary[];
  selected_edition: number;
  horizon: number;
  review_id: string | null;
  review_status: ReviewStatus | null;
}

export interface Prediction {
  id: number;
  edition_number: number;
  product_key: number;
  probability: number;
  raw_probability: number | null;
  risk_band: RiskBand;
  flagged: boolean;
  decision_threshold: number;
  medium_floor: number;
  model_version: string;
  feature_version: string;
  horizon: number;
  source: string;
  scored_at: string;
  features: Record<string, number | string | null>;
  input_warnings: string[];
  input_notes: string[];
  labels_available: boolean;
  actual_outcome: boolean | null;
}

export interface Factor {
  feature: string;
  label: string;
  contribution: number;
  sentence: string;
}

export interface Contribution {
  feature: string;
  label: string;
  value: number | string | null;
  contribution: number;
  negligible: boolean;
}

export interface Explanation {
  prediction_id: number;
  method: string;
  base_value: number;
  probability: number;
  contributions: Contribution[];
  raising: Factor[];
  lowering: Factor[];
  summary: string | null;
  recommendations: string[];
  additivity_error: number | null;
  explainer_config: Record<string, unknown>;
  computed_at: string;
  cached: boolean;
}

export interface ScenarioDefaults {
  edition_number: number;
  product_key: number;
  actuals: number;
  forecast: number;
  price: number;
  actuals_4_weeks_earlier: number | null;
  forecast_4_weeks_earlier: number | null;
  weeks_listed: number;
  max_weeks_listed: number;
  has_earlier_point: boolean;
}

export interface WhatIfRequest {
  edition_number: number;
  product_key: number;
  actuals?: number | null;
  forecast?: number | null;
  price?: number | null;
  actuals_4_weeks_earlier?: number | null;
  forecast_4_weeks_earlier?: number | null;
  weeks_listed?: number | null;
  new_to_range?: boolean;
  explain?: boolean;
}

export interface WhatIfResponse {
  prediction_id: number;
  baseline_probability: number;
  baseline_risk_band: RiskBand;
  probability: number;
  risk_band: RiskBand;
  flagged: boolean;
  delta: number;
  model_version: string;
  feature_version: string;
  scored_at: string;
  features: Record<string, number | string | null>;
  input_warnings: string[];
  input_notes: string[];
  raising: Factor[];
  lowering: Factor[];
  summary: string | null;
  disclaimer: string;
}

export interface Review {
  id: string;
  edition_number: number;
  product_key: number;
  supplier_id: number | null;
  hierarchy_level2: number | null;
  prediction_id: number;
  model_probability: number;
  model_risk_band: RiskBand;
  model_flagged: boolean;
  model_version: string;
  status: ReviewStatus;
  decision: ReviewDecision | null;
  is_override: boolean;
  override_reason: string | null;
  decision_note: string | null;
  assigned_to: string | null;
  assignee_name: string | null;
  created_by: string;
  decided_by: string | null;
  decided_at: string | null;
  due_date: string | null;
  created_at: string;
  updated_at: string;
  actual_outcome: boolean | null;
}

export interface ReviewHistoryItem {
  id: number;
  event_type: "created" | "assigned" | "status_changed" | "decision_recorded" | "comment";
  from_status: ReviewStatus | null;
  to_status: ReviewStatus | null;
  decision: ReviewDecision | null;
  is_override: boolean | null;
  assigned_to: string | null;
  comment: string | null;
  actor_id: string | null;
  actor_name: string | null;
  created_at: string;
}

export interface Assignee {
  id: string;
  email: string;
  full_name: string | null;
  role: Role;
}

export interface ReviewSummary {
  edition_number: number | null;
  pending: number;
  in_review: number;
  reviewed: number;
  escalated: number;
  overrides: number;
  high_risk_unreviewed: number;
}

export interface SegmentRisk {
  key: number;
  products: number;
  high: number;
  medium: number;
  low: number;
  mean_probability: number;
  high_share: number;
  actual_rate: number | null;
}

export interface Dashboard {
  edition_number: number | null;
  edition_label_status: "final" | "censored" | null;
  total_products: number;
  total_editions: number;
  products_in_edition: number;
  model_flagged: number;
  reviews_open: number;
  risk: { high: number; medium: number; low: number; total: number };
  mean_probability: number | null;
  trend: (Edition & { predicted_high_share: number | null })[];
  probability_histogram: { lower: number; upper: number; count: number }[];
  departments: SegmentRisk[];
  suppliers: SegmentRisk[];
  model_health: {
    model_version: string | null;
    algorithm: string | null;
    calibration_method: string | null;
    stage: string | null;
    last_monitoring_at: string | null;
    alert_level: "ok" | "warning" | "critical" | null;
    alerts: number;
    prediction_psi: number | null;
    labels_available: boolean | null;
  };
}

export interface Evaluation {
  evaluation_type: string;
  dataset_split: string;
  edition_number: number | null;
  segment: string | null;
  n: number | null;
  roc_auc: number | null;
  pr_auc: number | null;
  brier: number | null;
  log_loss: number | null;
  ece: number | null;
  precision_score: number | null;
  recall_score: number | null;
  f1_score: number | null;
  metrics: Record<string, unknown>;
}

export interface ModelVersion {
  id: string;
  version: string;
  stage: "candidate" | "approved" | "production" | "archived" | "rejected";
  algorithm: string;
  horizon: number;
  feature_version: string;
  calibration_method: string | null;
  calibration_version: string | null;
  calibration_params: { method: string; a: number; b: number } | null;
  decision_threshold: number;
  medium_floor: number;
  train_editions: number[];
  test_edition: number | null;
  sklearn_version: string | null;
  trained_at: string | null;
  calibrated_at: string | null;
  promoted_at: string | null;
  approved_at: string | null;
  mlflow_model_name: string | null;
  mlflow_model_version: string | null;
  mlflow_run_id: string | null;
  artifact_uri: string | null;
  created_at: string;
  headline: Record<string, number | null>;
}

export interface ModelDetail extends ModelVersion {
  feature_columns: string[];
  approval: Record<string, unknown> | null;
  lineage: Record<string, unknown>;
  serving: (Record<string, unknown> & { matches_registry?: boolean }) | null;
}

export interface Alert {
  category: string;
  severity: "warning" | "critical";
  message: string;
  metric: string | null;
  value: number | null;
  threshold: number | null;
}

export interface MonitoringRun {
  id: string;
  model_version: string;
  edition_number: number;
  run_type: "live" | "backtest";
  status: string;
  started_at: string;
  finished_at: string | null;
  n_predictions: number | null;
  labels_available: boolean;
  mean_probability: number | null;
  predicted_positive_rate: number | null;
  share_high: number | null;
  share_medium: number | null;
  share_low: number | null;
  prediction_psi: number | null;
  performance: (Record<string, number> & { departments?: DepartmentPerformance[] }) | null;
  calibration: (Record<string, number> & { reliability?: ReliabilityBin[] }) | null;
  alerts: Alert[];
  alert_level: "ok" | "warning" | "critical";
  mlflow_run_id: string | null;
}

export interface DepartmentPerformance {
  department: number | string;
  n: number;
  observed_rate: number;
  mean_predicted: number;
  roc_auc: number | null;
  pr_auc: number | null;
  note: string | null;
}

export interface ReliabilityBin {
  n: number;
  mean_predicted: number;
  observed_rate: number;
}

export interface DriftMetric {
  drift_type: "feature" | "prediction";
  feature: string;
  psi: number | null;
  status: string;
  is_structural: boolean;
  note: string | null;
}

export interface MonitoringOverview {
  production_model: string | null;
  latest_live: MonitoringRun | null;
  latest_backtest: MonitoringRun | null;
  alerts: Alert[];
  model_history: { version: string; stage: string; promoted_at: string | null; created_at: string }[];
  performance_by_edition: Evaluation[];
  notes: string[];
}

export interface DriftResponse {
  run: MonitoringRun | null;
  metrics: DriftMetric[];
  thresholds: { psi_moderate: number; psi_significant: number };
}

export interface CalibrationResponse {
  model_version: string | null;
  evaluations: Evaluation[];
  reliability: ReliabilityBin[];
  backtest: Record<string, unknown> | null;
  calibrator: { method: string; a: number; b: number } | null;
  notes: string[];
}

export interface Notification {
  id: number;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  role: Role | null;
  is_active: boolean;
  created_at: string;
}

export interface AuditLog {
  id: number;
  actor_id: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}
