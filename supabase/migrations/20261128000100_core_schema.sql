-- Retalix Intelligence: core relational schema.
--
-- Design notes
-- * Raw weekly observations (~6M rows) stay in object storage. PostgreSQL holds one row per
--   product-edition with its weekly series packed into fixed-order arrays (index i = week first_week + i).
-- * ML outputs (predictions, explanations, evaluations, monitoring) are written by the service identity
--   only; human workflow data (reviews, comments) is written in the user's own security context.
-- * Edition 94 is censored: its outcome is unknown, enforced by a trigger and a monitoring CHECK.

create extension if not exists pgcrypto with schema extensions;

-- ---------------------------------------------------------------------------------------------
-- Enumerations
-- ---------------------------------------------------------------------------------------------
create type public.app_role as enum ('admin', 'planner', 'analyst', 'viewer');
create type public.risk_band as enum ('Low', 'Medium', 'High');
create type public.review_status as enum ('pending', 'in_review', 'reviewed', 'escalated');
create type public.review_decision as enum ('retain', 'discontinue', 'monitor');
create type public.model_stage as enum ('candidate', 'approved', 'production', 'archived', 'rejected');
create type public.label_status as enum ('final', 'censored');
create type public.run_status as enum ('running', 'succeeded', 'failed');

-- ---------------------------------------------------------------------------------------------
-- Generic helpers
-- ---------------------------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger language plpgsql set search_path = '' as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- ---------------------------------------------------------------------------------------------
-- Identity: profiles and roles (one application role per user)
-- ---------------------------------------------------------------------------------------------
create table public.profiles (
  id          uuid primary key references auth.users (id) on delete cascade,
  email       text not null,
  full_name   text,
  is_active   boolean not null default true,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create unique index profiles_email_key on public.profiles (lower(email));
create trigger profiles_updated_at before update on public.profiles
  for each row execute function public.set_updated_at();

create table public.user_roles (
  user_id     uuid primary key references public.profiles (id) on delete cascade,
  role        public.app_role not null default 'viewer',
  granted_by  uuid references public.profiles (id) on delete set null,
  granted_at  timestamptz not null default now()
);
create index user_roles_role_idx on public.user_roles (role);

-- ---------------------------------------------------------------------------------------------
-- Catalogue reference data
-- ---------------------------------------------------------------------------------------------
create table public.catalogue_editions (
  edition_number      integer primary key check (edition_number > 0),
  season              text not null check (season in ('spring_summer', 'autumn_winter')),
  label_status        public.label_status not null,
  first_week          smallint not null check (first_week between -24 and -1),
  last_week           smallint not null check (last_week between -24 and -1),
  product_count       integer not null default 0 check (product_count >= 0),
  discontinued_count  integer check (discontinued_count >= 0),
  weekly_rows         integer not null default 0 check (weekly_rows >= 0),
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  check (first_week <= last_week),
  -- A censored edition has no known outcomes, so it cannot carry a discontinued count.
  check (label_status = 'final' or discontinued_count is null)
);
create trigger catalogue_editions_updated_at before update on public.catalogue_editions
  for each row execute function public.set_updated_at();

create table public.suppliers (
  supplier_id  integer primary key,
  name         text,
  created_at   timestamptz not null default now()
);

-- HierarchyLevel1 (product type). Not nested in departments: 157 of 220 types span several departments.
create table public.product_categories (
  code        integer primary key,
  name        text,
  created_at  timestamptz not null default now()
);

-- HierarchyLevel2 (department).
create table public.departments (
  code        integer primary key,
  name        text,
  created_at  timestamptz not null default now()
);

create table public.products (
  product_key        integer primary key,
  supplier_id        integer not null references public.suppliers (supplier_id),
  hierarchy_level1   integer not null references public.product_categories (code),
  hierarchy_level2   integer not null references public.departments (code),
  sourcing           text not null check (sourcing in ('DI', 'DOM')),
  is_seasonal        boolean not null,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);
create index products_supplier_idx on public.products (supplier_id);
create index products_l1_idx on public.products (hierarchy_level1);
create index products_l2_idx on public.products (hierarchy_level2);
create trigger products_updated_at before update on public.products
  for each row execute function public.set_updated_at();

create table public.product_edition_records (
  id                     bigint generated always as identity primary key,
  edition_number         integer not null references public.catalogue_editions (edition_number),
  product_key            integer not null references public.products (product_key),
  spring_summer          boolean not null,
  discontinued           boolean,               -- NULL while the edition is censored
  first_week             smallint not null check (first_week between -24 and -1),
  last_week              smallint not null check (last_week between -24 and -1),
  weeks_observed         smallint not null check (weeks_observed between 1 and 24),
  latest_status          text check (latest_status in ('RI', 'RO')),  -- display only, never a model input
  latest_price           numeric(12, 2) check (latest_price >= 0),
  avg_price              numeric(12, 2) check (avg_price >= 0),
  avg_actuals_per_week   double precision check (avg_actuals_per_week >= 0),
  avg_forecast_per_week  double precision check (avg_forecast_per_week >= 0),
  total_actuals          double precision check (total_actuals >= 0),
  total_forecast         double precision check (total_forecast >= 0),
  weekly_actuals         real[] not null,
  weekly_forecast        real[] not null,
  weekly_price           real[] not null,
  created_at             timestamptz not null default now(),
  unique (edition_number, product_key),
  check (first_week <= last_week),
  check (cardinality(weekly_actuals) = last_week - first_week + 1),
  check (cardinality(weekly_forecast) = cardinality(weekly_actuals)),
  check (cardinality(weekly_price) = cardinality(weekly_actuals))
);
create index per_product_idx on public.product_edition_records (product_key, edition_number);
create index per_edition_discontinued_idx on public.product_edition_records (edition_number, discontinued);

create or replace function public.enforce_censored_outcome()
returns trigger language plpgsql set search_path = '' as $$
declare
  status public.label_status;
begin
  select label_status into status from public.catalogue_editions where edition_number = new.edition_number;
  if status = 'censored' and new.discontinued is not null then
    raise exception 'edition % is censored: its outcome is unknown and must be stored as NULL', new.edition_number
      using errcode = 'check_violation';
  end if;
  if status = 'final' and new.discontinued is null then
    raise exception 'edition % has final labels: discontinued must not be NULL', new.edition_number
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger product_edition_records_censoring
  before insert or update on public.product_edition_records
  for each row execute function public.enforce_censored_outcome();

-- ---------------------------------------------------------------------------------------------
-- Model registry mirror (MLflow is the source of truth for artefacts; this is the serving view)
-- ---------------------------------------------------------------------------------------------
create table public.model_versions (
  id                    uuid primary key default gen_random_uuid(),
  version               text not null unique,
  mlflow_model_name     text,
  mlflow_model_version  text,
  mlflow_run_id         text,
  algorithm             text not null,
  horizon               smallint not null check (horizon between 1 and 24),
  feature_version       text not null,
  calibration_method    text,
  calibration_version   text,
  calibration_params    jsonb,
  decision_threshold    double precision not null check (decision_threshold between 0 and 1),
  medium_floor          double precision not null check (medium_floor between 0 and 1),
  feature_columns       jsonb not null,
  train_editions        integer[] not null,
  test_edition          integer,
  sklearn_version       text,
  trained_at            timestamptz,
  calibrated_at         timestamptz,
  stage                 public.model_stage not null default 'candidate',
  approval              jsonb,
  approved_by           uuid references public.profiles (id) on delete set null,
  approved_at           timestamptz,
  promoted_by           uuid references public.profiles (id) on delete set null,
  promoted_at           timestamptz,
  artifact_uri          text,
  metadata              jsonb not null default '{}'::jsonb,
  created_at            timestamptz not null default now(),
  check (medium_floor <= decision_threshold),
  check (cardinality(train_editions) > 0)
);
create unique index model_versions_single_production on public.model_versions (stage) where stage = 'production';

-- A censored edition (outcome unknown) can never be registered as a training edition.
create or replace function public.enforce_labelled_training_editions()
returns trigger language plpgsql set search_path = '' as $$
declare
  bad integer[];
begin
  select array_agg(e.edition_number) into bad
  from public.catalogue_editions e
  where e.label_status = 'censored' and e.edition_number = any (new.train_editions);
  if bad is not null then
    raise exception 'censored editions % cannot be training editions', bad using errcode = 'check_violation';
  end if;
  if new.test_edition is not null and new.test_edition = any (new.train_editions) then
    raise exception 'test edition % is also a training edition', new.test_edition using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger model_versions_labelled_training
  before insert or update of train_editions, test_edition on public.model_versions
  for each row execute function public.enforce_labelled_training_editions();

create table public.model_evaluations (
  id                bigint generated always as identity primary key,
  model_version_id  uuid not null references public.model_versions (id) on delete cascade,
  evaluation_type   text not null check (evaluation_type in
                      ('holdout_test', 'chronological_cv', 'cv_fold', 'calibration', 'segment', 'department',
                       'model_comparison')),
  dataset_split     text not null,
  edition_number    integer,
  segment           text,
  n                 integer check (n >= 0),
  roc_auc           double precision check (roc_auc between 0 and 1),
  pr_auc            double precision check (pr_auc between 0 and 1),
  brier             double precision check (brier >= 0),
  log_loss          double precision check (log_loss >= 0),
  ece               double precision check (ece >= 0),
  precision_score   double precision check (precision_score between 0 and 1),
  recall_score      double precision check (recall_score between 0 and 1),
  f1_score          double precision check (f1_score between 0 and 1),
  metrics           jsonb not null default '{}'::jsonb,
  created_at        timestamptz not null default now()
);
create unique index model_evaluations_key on public.model_evaluations
  (model_version_id, evaluation_type, dataset_split, coalesce(edition_number, -1), coalesce(segment, ''));

-- ---------------------------------------------------------------------------------------------
-- Predictions and explanations
-- ---------------------------------------------------------------------------------------------
create table public.product_predictions (
  id                  bigint generated always as identity primary key,
  edition_number      integer not null,
  product_key         integer not null,
  model_version_id    uuid not null references public.model_versions (id),
  feature_version     text not null,
  horizon             smallint not null check (horizon between 1 and 24),
  source              text not null check (source in ('batch', 'what_if', 'api')),
  scoring_run_id      uuid,
  probability         double precision not null check (probability between 0 and 1),
  raw_probability     double precision check (raw_probability between 0 and 1),
  risk_band           public.risk_band not null,
  flagged             boolean not null,
  decision_threshold  double precision not null,
  medium_floor        double precision not null,
  features            jsonb not null,
  scenario            jsonb,
  is_current          boolean not null default false,
  created_by          uuid references public.profiles (id) on delete set null,
  scored_at           timestamptz not null default now(),
  foreign key (edition_number, product_key)
    references public.product_edition_records (edition_number, product_key),
  check (source = 'what_if' or scenario is null),
  check (source = 'batch' or not is_current),
  check (flagged = (risk_band = 'High'))
);
create unique index predictions_batch_key on public.product_predictions (edition_number, product_key, model_version_id)
  where source = 'batch';
create unique index predictions_current_key on public.product_predictions (edition_number, product_key)
  where is_current;
create index predictions_current_band_idx on public.product_predictions (edition_number, risk_band, probability desc)
  where is_current;
create index predictions_product_idx on public.product_predictions (product_key, edition_number);
create index predictions_model_idx on public.product_predictions (model_version_id);

create table public.prediction_explanations (
  prediction_id     bigint primary key references public.product_predictions (id) on delete cascade,
  method            text not null,
  base_value        double precision not null,
  probability       double precision not null check (probability between 0 and 1),
  contributions     jsonb not null,
  raising           jsonb not null default '[]'::jsonb,
  lowering          jsonb not null default '[]'::jsonb,
  summary           text,
  recommendations   jsonb not null default '[]'::jsonb,
  explainer_config  jsonb not null default '{}'::jsonb,
  additivity_error  double precision,
  computed_at       timestamptz not null default now()
);

-- ---------------------------------------------------------------------------------------------
-- Planner review workflow (human decisions are kept separate from the ML prediction)
-- ---------------------------------------------------------------------------------------------
create table public.planner_reviews (
  id               uuid primary key default gen_random_uuid(),
  edition_number   integer not null,
  product_key      integer not null,
  prediction_id    bigint not null references public.product_predictions (id) on delete restrict,
  status           public.review_status not null default 'pending',
  decision         public.review_decision,
  is_override      boolean not null default false,
  override_reason  text,
  decision_note    text,
  assigned_to      uuid references public.profiles (id) on delete set null,
  created_by       uuid not null references public.profiles (id),
  decided_by       uuid references public.profiles (id) on delete set null,
  decided_at       timestamptz,
  due_date         date,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  unique (edition_number, product_key),
  foreign key (edition_number, product_key)
    references public.product_edition_records (edition_number, product_key),
  check (status <> 'reviewed' or decision is not null),
  check (not is_override or length(trim(coalesce(override_reason, ''))) > 0)
);
create index planner_reviews_status_idx on public.planner_reviews (status, edition_number);
create index planner_reviews_assignee_idx on public.planner_reviews (assigned_to, status);

create table public.planner_review_history (
  id           bigint generated always as identity primary key,
  review_id    uuid not null references public.planner_reviews (id) on delete restrict,
  event_type   text not null check (event_type in
                 ('created', 'assigned', 'status_changed', 'decision_recorded', 'comment')),
  from_status  public.review_status,
  to_status    public.review_status,
  decision     public.review_decision,
  is_override  boolean,
  assigned_to  uuid references public.profiles (id) on delete set null,
  comment      text,
  actor_id     uuid references public.profiles (id) on delete set null,
  created_at   timestamptz not null default now(),
  check (event_type <> 'comment' or length(trim(coalesce(comment, ''))) > 0)
);
create index planner_review_history_review_idx on public.planner_review_history (review_id, created_at);

-- ---------------------------------------------------------------------------------------------
-- Monitoring
-- ---------------------------------------------------------------------------------------------
create table public.model_monitoring_runs (
  id                       uuid primary key default gen_random_uuid(),
  model_version_id         uuid not null references public.model_versions (id),
  edition_number           integer not null references public.catalogue_editions (edition_number),
  run_type                 text not null check (run_type in ('live', 'backtest')),
  status                   public.run_status not null default 'running',
  started_at               timestamptz not null default now(),
  finished_at              timestamptz,
  n_predictions            integer check (n_predictions >= 0),
  labels_available         boolean not null,
  mean_probability         double precision,
  predicted_positive_rate  double precision,
  share_high               double precision,
  share_medium             double precision,
  share_low                double precision,
  prediction_psi           double precision,
  performance              jsonb,
  calibration              jsonb,
  alerts                   jsonb not null default '[]'::jsonb,
  alert_level              text not null default 'ok' check (alert_level in ('ok', 'warning', 'critical')),
  mlflow_run_id            text,
  triggered_by             text,
  error                    text,
  -- No performance or calibration figures may be stored for an edition without real outcomes.
  check (labels_available or (performance is null and calibration is null))
);
create index monitoring_runs_model_idx on public.model_monitoring_runs (model_version_id, started_at desc);

create table public.drift_metrics (
  id                 bigint generated always as identity primary key,
  monitoring_run_id  uuid not null references public.model_monitoring_runs (id) on delete cascade,
  drift_type         text not null check (drift_type in ('feature', 'prediction')),
  feature            text not null,
  psi                double precision,
  status             text not null check (status in ('stable', 'moderate', 'significant', 'no data', 'missing column')),
  is_structural      boolean not null default false,
  note               text,
  unique (monitoring_run_id, drift_type, feature)
);

-- ---------------------------------------------------------------------------------------------
-- Data lineage
-- ---------------------------------------------------------------------------------------------
create table public.datasets (
  id              uuid primary key default gen_random_uuid(),
  name            text not null,
  version         text not null,
  kind            text not null check (kind in ('raw_catalogue', 'raw_products', 'processed', 'reference')),
  storage_bucket  text not null,
  storage_path    text not null,
  sha256          text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes      bigint not null check (size_bytes >= 0),
  row_count       bigint check (row_count >= 0),
  editions        integer[],
  schema          jsonb,
  created_at      timestamptz not null default now(),
  unique (name, version)
);

create table public.data_ingestion_runs (
  id                        uuid primary key default gen_random_uuid(),
  catalogue_dataset_id      uuid references public.datasets (id),
  products_dataset_id       uuid references public.datasets (id),
  status                    public.run_status not null default 'running',
  started_at                timestamptz not null default now(),
  finished_at               timestamptz,
  rows_read                 bigint,
  products_written          integer,
  product_editions_written  integer,
  validation_report         jsonb,
  error                     text,
  triggered_by              text
);

-- ---------------------------------------------------------------------------------------------
-- Audit and notifications
-- ---------------------------------------------------------------------------------------------
create table public.audit_logs (
  id           bigint generated always as identity primary key,
  actor_id     uuid,
  action       text not null,
  entity_type  text not null,
  entity_id    text not null,
  before       jsonb,
  after        jsonb,
  created_at   timestamptz not null default now()
);
create index audit_logs_entity_idx on public.audit_logs (entity_type, entity_id, created_at desc);
create index audit_logs_created_idx on public.audit_logs (created_at desc);

create table public.notifications (
  id          bigint generated always as identity primary key,
  user_id     uuid not null references public.profiles (id) on delete cascade,
  kind        text not null check (kind in ('review_assigned', 'review_escalated', 'monitoring_alert', 'model_promoted')),
  title       text not null,
  body        text,
  link        text,
  read_at     timestamptz,
  created_at  timestamptz not null default now()
);
create index notifications_user_idx on public.notifications (user_id, read_at, created_at desc);
