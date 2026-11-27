# Implementation Checklist

Status legend: [x] done and verified · [~] implemented, partially verified (see note) · [ ] not done

## Phase 1 – Audit
- [x] Repository audit, metric verification, baseline test run (122 passed) – `docs/ARCHITECTURE_AUDIT.md`

## Phase 2 – Supabase database and auth
- [ ] Migrations: schema, constraints, indexes
- [ ] RLS policies + role helpers
- [ ] Audit/history triggers
- [ ] Storage buckets
- [ ] Migration test against PostgreSQL with auth shim
- [ ] Migration test against local Supabase stack

## Phase 3 – FastAPI + ML integration
- [ ] Inference service wrapping existing package
- [ ] JWT verification (HS256 secret / JWKS)
- [ ] Routers: auth, catalogue, products, predictions, explanations, what-if, reviews, models, monitoring, admin, health
- [ ] Ingestion + batch scoring jobs
- [ ] API tests, parity tests

## Phase 4/5 – Next.js frontend
- [ ] Layout, auth, design system
- [ ] Pages A–H
- [ ] Frontend tests

## Phase 6 – MLOps
- [ ] MLflow tracking of baseline + pipeline runs
- [ ] Registry, aliases, promotion gates, rollback
- [ ] Training pipeline wrapper
- [ ] Monitoring job persisted to DB

## Phase 7 – DevOps
- [ ] Dockerfiles, compose, env templates
- [ ] GitHub Actions CI/CD
- [ ] Terraform

## Phase 8 – Docs and validation
- [ ] Docs set
- [ ] MLOps learning guide (after verification)
- [ ] Completion report
