# Database Design

Supabase PostgreSQL. The schema is defined only by the SQL migrations in `supabase/migrations/` (decision D1 in
`ARCHITECTURE.md`); the SQLAlchemy models in `services/api/retalix_api/database/models.py` mirror it and
`test_schema_parity.py` fails if they diverge.

| Migration | Contents |
|---|---|
| `20261128000100_core_schema.sql` | Enums, all 20 tables, constraints, indexes, censoring and training-edition triggers |
| `20261128000200_auth_roles_rls.sql` | Role helper functions, new-user trigger, profile/role guards, grants, 28 RLS policies |
| `20261128000300_workflow_audit.sql` | Audit trigger, review preparation (override detection), review history + notifications, immutability, monitoring notifications |
| `20261128000400_storage.sql` | Private buckets `datasets` and `reports` with storage policies (skipped when the storage schema is absent) |
| `20261128000500_review_assignees.sql` | `review_assignees()` for the assignment picker |

## 1. Entity relationships

```mermaid
erDiagram
  profiles ||--|| user_roles : "has role"
  profiles ||--o{ planner_reviews : "creates / assigned / decides"
  profiles ||--o{ notifications : receives
  catalogue_editions ||--o{ product_edition_records : contains
  products ||--o{ product_edition_records : "listed in"
  suppliers ||--o{ products : supplies
  product_categories ||--o{ products : "HierarchyLevel1"
  departments ||--o{ products : "HierarchyLevel2"
  model_versions ||--o{ product_predictions : produces
  model_versions ||--o{ model_evaluations : "evaluated by"
  model_versions ||--o{ model_monitoring_runs : "monitored by"
  product_edition_records ||--o{ product_predictions : "scored as"
  product_predictions ||--o| prediction_explanations : "explained by"
  product_predictions ||--o{ planner_reviews : "reviewed against"
  planner_reviews ||--o{ planner_review_history : "history"
  model_monitoring_runs ||--o{ drift_metrics : "feature PSI"
  datasets ||--o{ data_ingestion_runs : "loaded by"
```

## 2. Tables

| Table | Purpose | Key constraints |
|---|---|---|
| `profiles` | One row per Supabase user (name, e-mail, `is_active`) | PK = `auth.users.id`; created by trigger `on_auth_user_created` |
| `user_roles` | One role per user: `admin`, `planner`, `analyst`, `viewer` | Default `viewer` on sign-up; admins cannot demote themselves (`guard_role_change`) |
| `catalogue_editions` | Editions 88-94 with season, week range, counts, `label_status` (`final`/`censored`) | Edition 94 is `censored` |
| `suppliers`, `product_categories`, `departments` | Reference data. Departments are separate from categories because `HierarchyLevel1` is not nested in `HierarchyLevel2` in this data | |
| `products` | Product master (supplier, hierarchy, sourcing, seasonal) | |
| `product_edition_records` | One row per product per edition: outcome, weeks observed, price, averages, and the weekly actuals/forecast/price series as `real[]` arrays for charts | Trigger `enforce_censored_outcome`: a censored edition can never store an outcome |
| `model_versions` | Registered models: version, algorithm, feature version, calibrator, thresholds, lineage, stage, approval | Partial unique index: at most one `production`; trigger `enforce_labelled_training_editions`: censored editions cannot be training editions |
| `model_evaluations` | Every evaluation result (hold-out, CV folds, calibration, segments, departments) | Values come from artefacts only |
| `product_predictions` | Batch and on-demand predictions (calibrated + raw probability, band, flag, source) | `flagged = (risk_band = 'High')`; unique current batch prediction per model/edition/product |
| `prediction_explanations` | Cached SHAP contributions, base value, narrative | One per prediction; additivity checked when computed |
| `planner_reviews` | Human review of a product-edition linked to its ML prediction | Override reason required when the decision contradicts the model (`is_override` computed by trigger, not by the client) |
| `planner_review_history` | Immutable event log: created, assigned, status changed, decision recorded, comment | UPDATE/DELETE blocked by trigger |
| `model_monitoring_runs` | Live (unlabelled) and backtest (labelled) monitoring results, alerts, PSI | CHECK: `labels_available OR (performance IS NULL AND calibration IS NULL)`, so edition 94 can never carry accuracy figures |
| `drift_metrics` | Per-feature PSI with structural flag and note | |
| `datasets`, `data_ingestion_runs` | Dataset registry (SHA-256, row counts, storage path) and ingestion history | |
| `audit_logs` | Role changes, activation changes, model stage changes, review changes | Immutable |
| `notifications` | In-app notifications (review assigned/decided, monitoring alerts) | Users see and update only their own |

## 3. Integrity rules that encode ML facts

| Rule | Enforced by | Why |
|---|---|---|
| Edition 94 has no outcome | Trigger on `product_edition_records` | Edition 94 ends at week −13; its `DiscontinuedTF=True` rows are censored, not labels |
| No censored edition in a model's training set | Trigger on `model_versions` | Training on censored rows would teach the model that everything is discontinued |
| No accuracy for unlabelled runs | CHECK on `model_monitoring_runs` | The UI must not show edition 94 accuracy |
| `flagged` equals High band | CHECK on `product_predictions` | One definition of "flagged" everywhere |
| Overrides need a reason | CHECK + trigger on `planner_reviews` | Accountability for decisions against the model |
| One production model | Partial unique index | Unambiguous serving |

## 4. Row Level Security

All application tables have RLS enabled. `anon` has no privileges. Policies use the SECURITY DEFINER helpers
`current_app_role()`, `has_any_role(VARIADIC app_role[])` and `is_active_user()`, wrapped in `(SELECT …)` so they are
evaluated once per statement.

| Table | viewer | analyst | planner | admin |
|---|---|---|---|---|
| catalogue, products, reference data, predictions, explanations, model versions, monitoring runs | read | read | read | read |
| model_evaluations, drift_metrics | – | read | read | read |
| datasets, data_ingestion_runs | – | read | – | read |
| planner_reviews | read | read | read, insert (own `created_by`), update | read, insert, update |
| planner_review_history | read | read | read, insert comments only | read, insert comments only |
| profiles | own | own | own + active users (assignment) | all, update |
| user_roles | own | own | own | all, insert/update/delete |
| audit_logs | – | – | – | read |
| notifications | own (read, mark read) | own | own | own |

Every policy also requires `is_active_user()`, so deactivating a profile revokes data access immediately, even with a
still-valid JWT.

Column-level grants narrow writes further: `authenticated` may insert/update only the human-workflow columns of
`planner_reviews` (status, assignment, decision, reason, notes) and may insert only comment events into
`planner_review_history`. `is_override`, `decided_by` and `decided_at` are set by the `prepare_planner_review` trigger.

## 5. How the API uses RLS

```mermaid
flowchart LR
  JWT[verified JWT claims] --> L["SQLAlchemy after_begin listener"]
  L -->|"select set_config('request.jwt.claims', :claims, true)"| TX[(transaction)]
  L -->|"set local role authenticated"| TX
  TX --> Q[endpoint queries]
```

* User requests: `new_user_session(claims)` opens a session whose every transaction starts with the two statements
  above, so `auth.uid()` and the policies see exactly the verified token (`database/session.py`).
* Service work (writing predictions, explanations, monitoring results; jobs): `new_service_session()` connects as the
  database owner, which bypasses RLS. It is never driven by user-supplied identity.

## 6. Ingestion

`python -m retalix_api.jobs.ingest` validates the raw CSVs with the original `data` module, then loads reference data,
products, editions and product-edition records with PostgreSQL `COPY` into temporary tables followed by idempotent
upserts. Measured locally: 178,905 product-editions (3,625,659 weekly rows packed into arrays) in about 62 s.
With `--upload` the raw files are also stored as Parquet in the private `datasets` bucket and registered with their
SHA-256 hash.
