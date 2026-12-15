# AWS Deployment Plan

**Status:** planned. P0 provides production-style container images and environment-based configuration; infrastructure-as-code (Terraform or AWS CDK, decided in P4) is not written yet.

| Component | AWS service | Notes |
|---|---|---|
| API | ECS Fargate service behind an ALB | Image: `infrastructure/docker/api.Dockerfile` (non-root, healthcheck). Liveness `/api/v1/health/live`, readiness `/api/v1/health/ready` |
| Worker *(P2)* | ECS Fargate service | Same image, different command |
| Migrations | One-off ECS task before each deploy | Runs `alembic upgrade head` with the owner-role secret |
| Database | RDS PostgreSQL 17, Multi-AZ, encrypted, automated backups plus PITR | App role `schoolos_app` (non-owner, NOBYPASSRLS); owner role for migrations only |
| Cache / queue | ElastiCache Redis (TLS, auth) | |
| Files | S3 (private, SSE, versioning) + CloudFront signed URLs | Tenant-prefixed keys |
| Web app | ECS Fargate (Next.js standalone) or AWS Amplify Hosting | Decide in P4 |
| Marketing | Static export to S3 + CloudFront | Fully static today |
| Secrets | AWS Secrets Manager → ECS task env | |
| Edge | Route 53, ACM, CloudFront, WAF | HSTS, rate limiting |
| Observability | CloudWatch Logs (JSON), metrics, alarms; OpenTelemetry → X-Ray or a vendor | See `../monitoring/README.md` |
| Mobile | Expo EAS Build/Submit | Bundle IDs `app.schoolos.mobile` |

**Production settings the API enforces at start-up:** https web, CORS and MSG91 URLs; `ssl=require` or stricter to PostgreSQL; `rediss://` to Redis; trusted proxy ranges no broader than /8 (use the load balancer and web subnets).

**Scheduled task:** `python -m app.cli purge-expired`, daily. **Backups:** see [the runbook](../../docs/guides/BACKUP_RESTORE_RUNBOOK.md).

**Region:** ap-south-1 (Mumbai) for data residency; backups stay in India.

**Environments:** separate AWS accounts (or at least VPCs) for staging and production; no production data in staging.

**Deploy order:** build images → run migrations task → rolling update of API → worker → web. Migrations follow expand/contract so the old and new app versions both work during a deploy.
