# Deployment Runbook (Workstream G3 & G4)

## 1. Controlled Staging-to-Production Release Process

> [!IMPORTANT]
> Production deployments and database migrations are **never automatic**. Every production release requires an approved release tag, a verified pre-migration backup, and explicit operator execution.

### Pre-Deployment Checks
1. CI (`ci.yml`), CodeQL (`codeql.yml`), and Security/SBOM (`security.yml`) green on `main`.
2. No expired entries in `.github/security/dependency-exceptions.json`.
3. Staging deployment verified with smoke tests (`GET /api/v1/health/ready`, login, dashboard, finance read).

### Database Migration Procedure
1. Create a verified RDS snapshot / `pg_dump -Fc` backup before migrating.
2. Run migrations via a one-off ECS task using `SCHOOLOS_MIGRATION_DATABASE_URL` (owner role `schoolos`):
   `python -m alembic upgrade head`
3. Verify `alembic current` matches the release migration head and confirm `schoolos_app` retains `NOSUPERUSER NOBYPASSRLS`.

### Application Rollout & Verification
1. Build and push immutable SHA-tagged container images (`infrastructure/docker/api.Dockerfile`, web build) to Amazon ECR.
2. Deploy ECS services in order: `api` → `worker` → `web` → `marketing`.
3. Verify `GET /api/v1/health/ready` returns `200` and `GET /api/v1/health/detailed` shows all checks healthy.
4. Monitor CloudWatch logs and Prometheus alerts (`infrastructure/monitoring/alerts.yml`) for 30 minutes.

### Rollback Conditions & Procedure
Trigger immediate rollback if:
- 5xx error rate exceeds 1% for 5 minutes
- `/api/v1/health/ready` fails on new tasks
- Authentication, tenant isolation, or financial ledger invariants show any anomaly

Rollback by updating ECS task definitions back to the previous immutable ECR image tag.
