# API Documentation

FastAPI service `retalix_api`. Interactive OpenAPI documentation is served at `/docs` (and the schema at
`/openapi.json`) in every environment **except production**, where it is disabled.

## Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1` (health probes at the root) |
| Authentication | `Authorization: Bearer <Supabase access token>`. The token is verified by the API (signature via JWKS or HS256 secret, expiry, `aud=authenticated`, `role=authenticated`). User IDs are taken from the token only, never from the request body. |
| Authorisation | Role read from the database per request (`user_roles`, `profiles.is_active`), then endpoint role check, then PostgreSQL RLS |
| Schemas | Every request and response is a Pydantic model; see `services/api/retalix_api/schemas/` |
| Pagination | `?offset=&limit=` → `{ "items": [...], "total": n, "offset": o, "limit": l }` |
| Errors | `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`. Internal details are never returned; they are logged with the same `request_id` (also sent as the `x-request-id` response header; a safe incoming `x-request-id` is propagated). |
| Status codes | 401 missing/invalid token · 403 wrong role, inactive user or RLS/guard-trigger denial (SQLSTATE 42501) · 404 · 409 conflict or integrity violation (unique/check constraints, SQLSTATE 23514) · 422 validation · 503 model not loaded |

## Roles

| Alias in code | Roles |
|---|---|
| `CurrentUser` | any active user (admin, planner, analyst, viewer) |
| `Analyst` | admin, analyst, planner |
| `Planner` | admin, planner |
| `Admin` | admin |

## Endpoints

### Health
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/health` | public | Liveness: process is up |
| GET | `/ready` | public | Readiness: database reachable and model loaded (returns 503 otherwise) |

### Auth
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/auth/me` | CurrentUser | The signed-in user, role and permission list (the UI uses it only to show/hide controls) |
| PATCH | `/api/v1/auth/me` | CurrentUser | Update own display name |

### Catalogue and products
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/catalogues` | CurrentUser | Editions with product counts, label status and (final editions only) discontinuation rate |
| GET | `/api/v1/catalogues/lookups` | CurrentUser | Filter values (editions, suppliers, categories, departments) |
| GET | `/api/v1/products` | CurrentUser | Search/filter: edition, product, supplier, hierarchy, season, outcome, risk band, review status; sortable |
| GET | `/api/v1/products/{product_key}` | CurrentUser | Product master, edition history, weekly sales vs forecast (each week flagged `used_for_prediction` when it is at or before the prediction point), current predictions |

### Predictions, explanations, what-if
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/predictions` | CurrentUser | Risk explorer over current predictions (default: highest probability first) |
| POST | `/api/v1/predictions` | Analyst | Score one product-edition now with the served model; stored with source `on_demand` |
| GET | `/api/v1/predictions/product/{product_key}` | CurrentUser | All stored predictions for a product |
| GET | `/api/v1/predictions/{prediction_id}` | CurrentUser | One stored prediction |
| POST | `/api/v1/explanations` | CurrentUser | SHAP explanation for a stored prediction; computed once with the original `LocalExplainer` (additivity enforced), then cached |
| GET | `/api/v1/explanations/{prediction_id}` | CurrentUser | Cached explanation |
| GET | `/api/v1/what-if/defaults` | Analyst | The product's actual figures at the prediction point, to pre-fill a scenario |
| POST | `/api/v1/what-if` | Analyst | Re-score an edited copy of the product through `apply_scenario` and the training feature code; returns baseline vs scenario, warnings for unusual inputs, and stores the scenario |

Example (omitted fields keep the product's actual values from `/what-if/defaults`):

```http
POST /api/v1/what-if
Authorization: Bearer eyJ...
Content-Type: application/json

{ "edition_number": 94, "product_key": 123456,
  "actuals": 12.5, "forecast": 15.0, "price": 9.99,
  "weeks_listed": 11, "new_to_range": false, "explain": true }
```

Edition 93/94 predictions carry `labels_available`; for edition 94 it is `false` and no outcome is ever returned.

### Planner reviews
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/reviews` | CurrentUser | Review queue (filters: `edition`, `status`, `assigned` = `me` / `unassigned` / user id, `decision`, `override`) |
| GET | `/api/v1/reviews/summary` | CurrentUser | Counts by status/decision for an edition |
| GET | `/api/v1/reviews/assignees` | Planner | Active planners/admins who can be assigned |
| POST | `/api/v1/reviews` | Planner | Open a review linked to the product's current prediction (409 if one exists) |
| POST | `/api/v1/reviews/bulk` | Planner | Queue the N highest-risk unreviewed products of an edition |
| GET | `/api/v1/reviews/{review_id}` | CurrentUser | One review |
| PATCH | `/api/v1/reviews/{review_id}` | Planner | Status, assignment or decision. A decision against the model (e.g. `retain` on a High-risk product) is an override and requires `override_reason` |
| POST | `/api/v1/reviews/{review_id}/comments` | Planner | Add a comment |
| GET | `/api/v1/reviews/{review_id}/history` | CurrentUser | Immutable history |

### Dashboard, models, monitoring
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/dashboard/overview` | CurrentUser | KPIs, risk mix, probability histogram, edition trend, department and supplier segments, model health — all aggregated from stored rows |
| GET | `/api/v1/models` | CurrentUser | Registered versions |
| GET | `/api/v1/models/current` | CurrentUser | Production model and what this API instance serves (version, feature version, thresholds) |
| GET | `/api/v1/models/{version}` | CurrentUser | Version detail and lineage |
| GET | `/api/v1/models/{version}/metrics` | Analyst | All evaluation records (hold-out, CV folds, calibration, segments) |
| GET | `/api/v1/monitoring/overview` | Analyst | Latest live and backtest runs, alerts |
| GET | `/api/v1/monitoring/runs` | Analyst | Run history |
| GET | `/api/v1/monitoring/drift` | Analyst | Feature PSI (with structural notes) and prediction PSI |
| GET | `/api/v1/monitoring/calibration` | Analyst | Reliability data — labelled editions only |

### Notifications and administration
| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/v1/notifications` | CurrentUser | Own notifications |
| POST | `/api/v1/notifications/{id}/read` | CurrentUser | Mark one read |
| POST | `/api/v1/notifications/read-all` | CurrentUser | Mark all read |
| GET | `/api/v1/admin/users` | Admin | Users with roles and status |
| PATCH | `/api/v1/admin/users/{user_id}` | Admin | Change role or active status (self-demotion blocked by the database) |
| GET | `/api/v1/admin/audit-logs` | Admin | Audit trail with filters |

## Calling the API locally

```bash
eval "$(scripts/supabase-env.sh)"
TOKEN=$(curl -s "$SUPABASE_URL/auth/v1/token?grant_type=password" \
  -H "apikey: $NEXT_PUBLIC_SUPABASE_ANON_KEY" -H "Content-Type: application/json" \
  -d '{"email":"analyst@retalix.local","password":"RetalixDemo-analyst-2026"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8000/api/v1/models/current -H "Authorization: Bearer $TOKEN"
```

(The demo account exists only after `make seed-users` on a local Supabase.)
