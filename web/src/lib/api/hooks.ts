"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "./client";
import type {
  AdminUser, Assignee, AuditLog, CalibrationResponse, Dashboard, DriftResponse, Edition, Explanation, Lookups, Me,
  ModelDetail, ModelVersion, MonitoringOverview, MonitoringRun, Notification, Page, Prediction, ProductDetail,
  ProductListItem, Review, ReviewHistoryItem, ReviewSummary, Role, ScenarioDefaults, WhatIfRequest, WhatIfResponse,
  Evaluation,
} from "./types";

export type ProductQuery = {
  edition?: number;
  product_key?: number;
  supplier?: number;
  hierarchy_level1?: number;
  hierarchy_level2?: number;
  season?: string;
  discontinued?: string;
  risk_band?: string;
  review_status?: string;
  sort?: string;
  order?: "asc" | "desc";
  page?: number;
  page_size?: number;
};

export const keys = {
  me: ["me"] as const,
  editions: ["editions"] as const,
  lookups: ["lookups"] as const,
  dashboard: (edition?: number) => ["dashboard", edition ?? "latest"] as const,
  products: (q: ProductQuery) => ["products", q] as const,
  predictions: (q: ProductQuery) => ["predictions", q] as const,
  product: (key: number, edition?: number) => ["product", key, edition ?? "latest"] as const,
  prediction: (id: number) => ["prediction", id] as const,
  explanation: (id: number) => ["explanation", id] as const,
  scenario: (edition: number, key: number) => ["scenario", edition, key] as const,
  reviews: (q: Record<string, unknown>) => ["reviews", q] as const,
  review: (id: string) => ["review", id] as const,
  reviewHistory: (id: string) => ["review-history", id] as const,
  reviewSummary: (edition?: number) => ["review-summary", edition ?? "all"] as const,
  assignees: ["assignees"] as const,
  models: ["models"] as const,
  currentModel: ["models", "current"] as const,
  modelMetrics: (v: string) => ["models", v, "metrics"] as const,
  monitoring: ["monitoring", "overview"] as const,
  monitoringRuns: ["monitoring", "runs"] as const,
  drift: (runId?: string) => ["monitoring", "drift", runId ?? "latest"] as const,
  calibration: ["monitoring", "calibration"] as const,
  notifications: ["notifications"] as const,
  users: ["admin", "users"] as const,
  audit: (q: Record<string, unknown>) => ["admin", "audit", q] as const,
};

export const useMe = () => useQuery({ queryKey: keys.me, queryFn: () => apiFetch<Me>("/auth/me"), staleTime: 60_000 });
export const useEditions = () => useQuery({ queryKey: keys.editions, queryFn: () => apiFetch<Edition[]>("/catalogues") });
export const useLookups = () =>
  useQuery({ queryKey: keys.lookups, queryFn: () => apiFetch<Lookups>("/catalogues/lookups"), staleTime: 300_000 });

export const useDashboard = (edition?: number) =>
  useQuery({ queryKey: keys.dashboard(edition), queryFn: () => apiFetch<Dashboard>("/dashboard/overview", { query: { edition } }) });

export const useProducts = (q: ProductQuery) =>
  useQuery({ queryKey: keys.products(q), queryFn: () => apiFetch<Page<ProductListItem>>("/products", { query: q }),
    placeholderData: keepPreviousData });

export const usePredictions = (q: ProductQuery) =>
  useQuery({ queryKey: keys.predictions(q), queryFn: () => apiFetch<Page<ProductListItem>>("/predictions", { query: q }),
    placeholderData: keepPreviousData });

export const useProduct = (key: number, edition?: number) =>
  useQuery({ queryKey: keys.product(key, edition),
    queryFn: () => apiFetch<ProductDetail>(`/products/${key}`, { query: { edition } }) });

export const usePrediction = (id?: number) =>
  useQuery({ queryKey: keys.prediction(id ?? 0), enabled: !!id, queryFn: () => apiFetch<Prediction>(`/predictions/${id}`) });

/** Computes (or returns the cached) SHAP explanation for a stored prediction on the server. */
export const useExplanation = (predictionId?: number) =>
  useQuery({
    queryKey: keys.explanation(predictionId ?? 0),
    enabled: !!predictionId,
    staleTime: Infinity,
    queryFn: () => apiFetch<Explanation>("/explanations", { method: "POST", body: { prediction_id: predictionId } }),
  });

export const useScenarioDefaults = (edition: number, key: number, enabled = true) =>
  useQuery({ queryKey: keys.scenario(edition, key), enabled,
    queryFn: () => apiFetch<ScenarioDefaults>("/what-if/defaults", { query: { edition_number: edition, product_key: key } }) });

export const useWhatIf = () =>
  useMutation({ mutationFn: (body: WhatIfRequest) => apiFetch<WhatIfResponse>("/what-if", { method: "POST", body }) });

export type ReviewQuery = { status?: string; edition?: number; assigned?: string; decision?: string; override?: boolean;
  page?: number; page_size?: number };

export const useReviews = (q: ReviewQuery) =>
  useQuery({ queryKey: keys.reviews(q), queryFn: () => apiFetch<Page<Review>>("/reviews", { query: q }),
    placeholderData: keepPreviousData });
export const useReview = (id?: string) =>
  useQuery({ queryKey: keys.review(id ?? ""), enabled: !!id, queryFn: () => apiFetch<Review>(`/reviews/${id}`) });
export const useReviewHistory = (id?: string) =>
  useQuery({ queryKey: keys.reviewHistory(id ?? ""), enabled: !!id,
    queryFn: () => apiFetch<ReviewHistoryItem[]>(`/reviews/${id}/history`) });
export const useReviewSummary = (edition?: number) =>
  useQuery({ queryKey: keys.reviewSummary(edition), queryFn: () => apiFetch<ReviewSummary>("/reviews/summary", { query: { edition } }) });
export const useAssignees = (enabled = true) =>
  useQuery({ queryKey: keys.assignees, enabled, queryFn: () => apiFetch<Assignee[]>("/reviews/assignees") });

function useInvalidateReviews() {
  const client = useQueryClient();
  return () => {
    for (const key of [["reviews"], ["review"], ["review-history"], ["review-summary"], ["products"], ["predictions"],
      ["product"], ["dashboard"], ["notifications"]]) {
      client.invalidateQueries({ queryKey: key });
    }
  };
}

export function useCreateReview() {
  const invalidate = useInvalidateReviews();
  return useMutation({
    mutationFn: (body: { edition_number: number; product_key: number; assigned_to?: string | null; due_date?: string | null;
      comment?: string | null }) => apiFetch<Review>("/reviews", { method: "POST", body }),
    onSuccess: invalidate,
  });
}

export function useBulkReviews() {
  const invalidate = useInvalidateReviews();
  return useMutation({
    mutationFn: (body: { edition_number: number; risk_band: string; limit: number; assigned_to?: string | null }) =>
      apiFetch<{ created: number }>("/reviews/bulk", { method: "POST", body }),
    onSuccess: invalidate,
  });
}

export function useUpdateReview(id: string) {
  const invalidate = useInvalidateReviews();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<Review>(`/reviews/${id}`, { method: "PATCH", body }),
    onSuccess: invalidate,
  });
}

export function useAddComment(id: string) {
  const invalidate = useInvalidateReviews();
  return useMutation({
    mutationFn: (comment: string) => apiFetch<ReviewHistoryItem>(`/reviews/${id}/comments`, { method: "POST", body: { comment } }),
    onSuccess: invalidate,
  });
}

export const useModels = () => useQuery({ queryKey: keys.models, queryFn: () => apiFetch<ModelVersion[]>("/models") });
export const useCurrentModel = () =>
  useQuery({ queryKey: keys.currentModel, queryFn: () => apiFetch<ModelDetail>("/models/current") });
export const useModelMetrics = (version?: string, enabled = true) =>
  useQuery({ queryKey: keys.modelMetrics(version ?? ""), enabled: !!version && enabled,
    queryFn: () => apiFetch<{ version: string; evaluations: Evaluation[] }>(`/models/${version}/metrics`) });

export const useMonitoringOverview = (enabled = true) =>
  useQuery({ queryKey: keys.monitoring, enabled, queryFn: () => apiFetch<MonitoringOverview>("/monitoring/overview") });
export const useMonitoringRuns = (enabled = true) =>
  useQuery({ queryKey: keys.monitoringRuns, enabled, queryFn: () => apiFetch<MonitoringRun[]>("/monitoring/runs") });
export const useDrift = (runId?: string, enabled = true) =>
  useQuery({ queryKey: keys.drift(runId), enabled, queryFn: () => apiFetch<DriftResponse>("/monitoring/drift", { query: { run_id: runId } }) });
export const useCalibration = (enabled = true) =>
  useQuery({ queryKey: keys.calibration, enabled, queryFn: () => apiFetch<CalibrationResponse>("/monitoring/calibration") });

export const useNotifications = () =>
  useQuery({ queryKey: keys.notifications, queryFn: () => apiFetch<Notification[]>("/notifications"), refetchInterval: 60_000 });
export function useMarkNotificationsRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id?: number) =>
      apiFetch<{ updated: number }>(id ? `/notifications/${id}/read` : "/notifications/read-all", { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.notifications }),
  });
}

export const useUsers = (enabled = true) =>
  useQuery({ queryKey: keys.users, enabled, queryFn: () => apiFetch<AdminUser[]>("/admin/users") });
export function useUpdateUser() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; role?: Role; is_active?: boolean }) =>
      apiFetch<AdminUser>(`/admin/users/${id}`, { method: "PATCH", body }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: keys.users });
      client.invalidateQueries({ queryKey: ["admin", "audit"] });
    },
  });
}
export const useAuditLogs = (q: { entity_type?: string; page?: number; page_size?: number }, enabled = true) =>
  useQuery({ queryKey: keys.audit(q), enabled, queryFn: () => apiFetch<Page<AuditLog>>("/admin/audit-logs", { query: q }),
    placeholderData: keepPreviousData });
