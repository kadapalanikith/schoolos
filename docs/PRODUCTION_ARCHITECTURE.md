# Production Architecture

**Milestone:** M5 · **Target Region:** AWS `ap-south-1` (Mumbai, India) · **IaC:** `infrastructure/terraform/`

## 1. Topology Overview

SchoolOS uses a multi-tenant, container-based architecture designed for high isolation and low operational overhead at pilot scale, scaling horizontally as schools onboard:

- **Edge & WAF:** Amazon CloudFront / ALB with ACM TLS 1.3 certificates and AWS WAFv2 managed rule sets (OWASP Core, Known Bad Inputs, rate limiting).
- **Web & Marketing (ECS Fargate):** Next.js 16 production containers (`@schoolos/web`, `@schoolos/marketing`). Web enforces a per-request 128-bit cryptographic nonce Content Security Policy (`apps/web/src/middleware.ts`) and proxies `/api/v1/*` to the internal API so session cookies remain first-party, `HttpOnly`, `Secure`, and `SameSite=Lax`.
- **API & Background Worker (ECS Fargate, Private Subnets):** FastAPI + Uvicorn ASGI containers (`apps/api`) and dedicated worker containers running `python -m app.cli run-worker` against the PostgreSQL transactional outbox.
- **Database (Amazon RDS PostgreSQL 17, Private Subnets):** Multi-AZ in production, KMS-encrypted storage (`gp3`), automated daily backups + WAL archiving for Point-in-Time Recovery (PITR). Runtime connects as non-owner `schoolos_app` (`NOSUPERUSER NOBYPASSRLS`) with `FORCE ROW LEVEL SECURITY` on all 91 tenant-scoped tables.
- **Cache & Rate Limiting (Amazon ElastiCache Redis 7, TLS `rediss://`):** Session ephemeral state, OTP codes, rate-limit sliding windows, and SMS/WhatsApp spend guards.
- **Object Storage & Malware Scanning:** Private KMS-encrypted Amazon S3 bucket (`block_public_acls`, `restrict_public_buckets`, versioning enabled) with ClamAV `clamd` sidecar/service scanning every upload in quarantine before it can become downloadable.
- **Secrets & Keys:** AWS Secrets Manager + AWS KMS Customer Managed Key (CMK) with automatic annual rotation.
- **Observability:** Structured JSON logs to encrypted CloudWatch Log Groups (90-day retention), Prometheus metrics at `/api/v1/health/metrics`, alert rules in `infrastructure/monitoring/alerts.yml`.

## 2. Environment Separation

| Environment | Purpose | Live Payments | Real SMS/WhatsApp/Email | Data |
|---|---|---|---|---|
| `development` | Local Docker Compose | Disabled (refused) | Dev outboxes only | Synthetic only |
| `staging` | Pre-release verification | Test-mode sandbox only | Whitelisted test recipients | Synthetic only |
| `production` | Live schools (post-Go/No-Go) | Gated (`SCHOOLOS_PAYMENTS_LIVE_ENABLED`) | Approved templates only | Real school data (blocked until Gate A+B+C pass) |

## 3. Data Residency & DPDP Note

Deploying primary RDS, S3, and backups in `ap-south-1` (Mumbai) keeps school and child records within India by default and minimizes latency for Indian schools. Under the DPDP Act 2023 (Section 16), cross-border transfers are permitted unless restricted to specific blacklisted territories by Central Government notification; qualified legal counsel must confirm vendor sub-processor terms (AWS, Razorpay, MSG91, Meta) prior to launch.
