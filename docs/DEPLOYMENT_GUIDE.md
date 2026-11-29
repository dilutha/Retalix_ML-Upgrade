# Deployment Guide

> **Status: not deployed.** The AWS infrastructure is defined in `infra/terraform` and validated
> (`terraform validate`), and the GitHub workflows are written and linted (`actionlint`), but nothing has been applied
> to an AWS account or a hosted Supabase project. Creating these resources costs money and needs credentials and
> explicit approval from the owner.

## 1. Target architecture (AWS + hosted Supabase)

```mermaid
flowchart TB
  U[Users] -->|HTTPS| ALB["Application Load Balancer<br/>TLS 1.3, HTTP→HTTPS"]
  subgraph VPC
    ALB -->|"/api/*, /health, /ready"| API["ECS Fargate: api<br/>FastAPI + model"]
    ALB -->|everything else| WEB["ECS Fargate: web<br/>Next.js standalone"]
    API -->|"Cloud Map: mlflow.retalix-env.internal"| MLF["ECS Fargate: mlflow<br/>(not public)"]
    JOBS["ECS task: jobs<br/>(on demand / EventBridge Scheduler)"] --> MLF
    MLF --> RDS[("RDS PostgreSQL<br/>MLflow metadata, private subnets")]
  end
  MLF --> S3[("S3: MLflow artefacts<br/>versioned, encrypted")]
  API --> SB[("Supabase: Postgres + Auth + Storage")]
  JOBS --> SB
  WEB --> SB
  SM[(Secrets Manager)] -.->|injected at task start| API & JOBS & MLF
  CW[(CloudWatch logs + alarms → SNS)] -.- API & WEB & MLF
  ECR[(ECR: api, web, mlflow)] -.-> API & WEB & MLF
  GH[GitHub Actions] -->|OIDC role| ECR
  GH -->|register task defs, update services| API
  GH -->|supabase db push| SB
```

Terraform files:

| File | Resources |
|---|---|
| `network.tf` | VPC, 2 public subnets (tasks, ALB), 2 isolated data subnets (RDS), security groups (ALB → web/api only; api → mlflow; mlflow → RDS) |
| `alb.tf` | ALB, target groups (`/ready` health check for the API), HTTP/HTTPS listeners, path rule |
| `ecs.tf` | Cluster, Cloud Map namespace, log groups, task definitions (api, jobs, web, mlflow), services with circuit-breaker rollback, optional monitoring schedule |
| `storage.tf` | ECR repositories (immutable tags, scan on push, lifecycle), S3 artefact bucket, RDS PostgreSQL, Secrets Manager containers |
| `iam.tf` | Execution role (pull, logs, read only this environment's secrets), task roles (api: none; mlflow: bucket get/put/list), scheduler role |
| `github_oidc.tf` | GitHub OIDC provider and deploy role restricted to `repo:<owner>/<repo>:environment:<env>` |
| `monitoring.tf` | SNS topic, alarms: ALB 5xx, no healthy API target, API p95 latency, API memory, structured error-log metric |

## 2. One-time setup (manual)

### 2.1 Supabase (one project per environment)
1. Create the project. Note the project ref, URL, anon/publishable key, and the database password.
2. Auth settings: disable public sign-ups if access should be invite-only; set password policy, e-mail
   confirmation, site URL (`APP_URL`) and redirect URLs.
3. Apply migrations: `supabase link --project-ref <ref>` then `supabase db push` (or let the deploy workflow do it).
4. Create the first administrator: create the user in the Supabase dashboard, then run the jobs task with
   `python -m retalix_api.jobs.users set-role --email <email> --role admin`.
5. Connection string for the API: use the Supabase **pooler** (transaction mode, port 6543) or the direct
   connection, as `postgresql+psycopg://...`. The API disables prepared statements so the transaction pooler works.

### 2.2 AWS
1. Create an S3 bucket for Terraform state (versioned, encrypted).
2. Request an ACM certificate for the domain (required for production).
3. `cd infra/terraform`, copy `envs/staging.tfvars.example` → `envs/staging.tfvars` and
   `envs/staging.backend.hcl.example` → `envs/staging.backend.hcl`, fill them in (no secrets).
4. Review the plan, then apply **only with approval**:
   ```bash
   terraform init -backend-config=envs/staging.backend.hcl
   terraform plan  -var-file=envs/staging.tfvars -out staging.plan
   terraform apply staging.plan
   ```
   The first apply uses image tag `bootstrap`, which does not exist yet; services start once the first deploy pushes
   images (or run the deploy workflow first, then `terraform apply`).
5. Populate secrets (values never go through Terraform):
   ```bash
   aws secretsmanager put-secret-value --secret-id retalix-staging/database_url --secret-string 'postgresql+psycopg://...'
   aws secretsmanager put-secret-value --secret-id retalix-staging/supabase_service_role_key --secret-string '<key>'
   ```

### 2.3 GitHub
1. Create environments `staging` and `production`. Protect `production` with required reviewers and restrict it to
   `main`.
2. Per environment, variables: `AWS_DEPLOY_ROLE_ARN` (Terraform output `github_deploy_role_arn`), `AWS_REGION`,
   `APP_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_PROJECT_REF`.
   Secrets: `SUPABASE_ACCESS_TOKEN`, `SUPABASE_DB_PASSWORD`.
3. Repository variable `DEPLOY_ENABLED=true` switches the deploy workflow on.

## 3. Release flow

```mermaid
flowchart LR
  PR[Pull request] --> CI["CI: lint, types, tests,<br/>ML parity + gates, API + RLS,<br/>web build, image scan"]
  CI --> M[merge to main]
  M --> D["Deploy (staging):<br/>CI again → migrations → build + push images → new task defs → wait stable → smoke test"]
  D --> MAN["Manual dispatch: production<br/>(environment approval)"]
```

* Images are tagged with the first 12 characters of the commit SHA; ECR tags are immutable.
* The web image is built per environment because `NEXT_PUBLIC_*` values are compiled into the browser bundle.
* ECS deployment circuit breakers roll back automatically if new tasks fail health checks.
* Application rollback: re-run the deploy workflow for an earlier commit, or point the service at the previous task
  definition revision (`aws ecs update-service --task-definition <family>:<rev>`).
* Model rollback is separate from application rollback: see `MODEL_LIFECYCLE.md`.
* Database migrations are forward-only; write a new migration to undo a change.

## 4. Running jobs in AWS

```bash
aws ecs run-task --cluster retalix-staging --launch-type FARGATE \
  --task-definition retalix-staging-jobs \
  --network-configuration 'awsvpcConfiguration={subnets=[<subnet>],securityGroups=[<api-sg>],assignPublicIp=ENABLED}' \
  --overrides '{"containerOverrides":[{"name":"jobs","command":["python","-m","retalix_api.jobs.batch_score"]}]}'
```

Subnet and security group ids are in the Terraform output `network`. Ingestion of raw CSVs needs the files inside the
task (e.g. downloaded from the private `datasets` bucket) and is normally run from a workstation against the hosted
database instead.

To open the MLflow UI, which is deliberately not public, use a bastion/SSM port-forward or run MLflow's UI locally
against the same backend from a trusted network.

## 5. Cost estimate (not measured)

Rough monthly figures for **one environment with the default sizes**, from AWS on-demand list prices for us-east-1
at the time of writing (eu-west-2 is roughly 10-15% higher). Use the AWS Pricing Calculator for real numbers; no bill
has been observed because nothing was deployed.

| Item | Size | ≈ USD / month |
|---|---|---|
| Fargate api | 1 vCPU, 3 GB, 24×7 | 39 |
| Fargate mlflow | 0.5 vCPU, 1 GB | 18 |
| Fargate web | 0.25 vCPU, 0.5 GB | 9 |
| Application Load Balancer | 1 ALB, low traffic | 20-25 |
| RDS PostgreSQL | db.t4g.micro, 20 GB gp3, single-AZ | 14 |
| Public IPv4 addresses | ≈ 5 (tasks + ALB) | 18 |
| Secrets Manager, CloudWatch logs, ECR, S3 | small volumes | 5-10 |
| **Total (staging-like)** | | **≈ 125-135** |

Production defaults (2 api + 2 web tasks, Multi-AZ RDS, Container Insights) roughly double this. Supabase is billed
separately (free tier for development; paid plans for production backups and support).

Ways to reduce cost: scale staging services to 0 outside working hours, use Fargate Spot for web/mlflow in staging,
or run MLflow only when training. A NAT gateway (≈ 35 USD/month + data) is avoided by design; adding private
subnets for production hardening adds that cost or the cost of VPC interface endpoints.

## 6. Production hardening checklist

- [ ] ACM certificate and HTTPS-only listener
- [ ] Private application subnets with NAT gateway or VPC endpoints (ECR, Secrets Manager, CloudWatch Logs, S3)
- [ ] AWS WAF on the ALB; Content-Security-Policy on the web app
- [ ] Supabase: invite-only sign-up, MFA for administrators, point-in-time recovery
- [ ] Alarm e-mail confirmed; on-call owner for alarms
- [ ] Load test the API memory/CPU sizing with real traffic
- [ ] Decide the Streamlit prototype's retirement (parity tests pass; not removed)
