# Production Go/No-Go Checklist (M5)

**Date:** 2026-12-25 · **Current Verdict:** **NOT READY FOR REAL SCHOOL DATA** (Verdict **B**: Engineering complete, but external/legal production gates remain).

---

## Gate A — Engineering Readiness

| Check | Status | Evidence |
|---|---|---|
| Critical & high code defects resolved | ✅ Passed | 0 known critical/high defects; `ruff`, `mypy` strict (126 files), ESLint, Prettier, TypeScript all 0 errors |
| Backend API & M5 regression tests passing | ✅ Passed | Real PostgreSQL 17 (`FORCE RLS`, `schoolos_app`) + Redis 7 suite passing |
| Frontend & security gate unit tests passing | ✅ Passed | 92 JS unit tests + 9 dependency-audit gate tests passing; 91 web + 13 marketing routes built |
| Multi-tenant isolation verified | ✅ Passed | 91/91 tenant tables `FORCE RLS`, `schoolos_app` non-owner/no-bypass, cross-tenant adversarial tests pass |
| Financial ledger invariants verified | ✅ Passed | Append-only DB grants + triggers + M4/M5 ledger & intelligence tests |
| Nonce-based CSP & security hardening enabled | ✅ Passed | Per-request 128-bit nonce CSP (`apps/web/src/middleware.ts`), breached-password check, step-up re-auth |
| CodeQL & automated security scanning configured | ✅ Passed | `codeql.yml`, `ci.yml`, `security.yml` (Gitleaks, Trivy IaC/container, CycloneDX SBOM) |
| Dependency security gate passing | 🟡 Conditional | Passing with 3 owner-approved temporary exceptions (`Pillow 13.0.0` expires **2027-01-05**; `domutils 3.2.2` expires **2027-01-31**). Must not auto-extend. |
| Backup & isolated restore drill verified | ✅ Passed | Encrypted `pg_dump` + isolated restore (`12.18s`), 91/91 `FORCE RLS` & ledger verified |
| Performance profiling & local load test completed | 🟡 Partial | `EXPLAIN ANALYZE` (<1.3 ms) & 50-VU local test (80 RPS, 0% errors) done; full 15-min 100-VU staging k6 test pending staging infra |
| Monitoring, health & alerting rules ready | ✅ Passed | `/health/live`, `/health/ready`, `/health/detailed`, `/health/metrics`, `infrastructure/monitoring/alerts.yml` |
| Deployment & rollback runbooks ready | ✅ Passed | `docs/DEPLOYMENT_RUNBOOK.md`, `docs/INCIDENT_RESPONSE_RUNBOOK.md`, Terraform IaC |

## Gate B — External & Legal Readiness (BLOCKERS)

| Blocker | Status | Required Action |
|---|---|---|
| Razorpay live/test-mode merchant verification | ⛔ Blocked | Complete merchant KYC, run staging test-mode webhook/refund verification, sign off `docs/finance/GATEWAY_INTEGRATION.md` §6 |
| MSG91 DLT entity & template approval | ⛔ Blocked | Approve DLT entity, sender ID, and all notice templates; verify with authorized test recipients |
| Meta WhatsApp Business Platform approval | ⛔ Blocked | Complete Meta Business verification & Utility template approvals; verify webhooks on staging |
| Amazon SES production access & domain DNS | ⛔ Blocked | Verify SPF/DKIM/DMARC, exit SES sandbox, wire SNS bounce/complaint topic |
| Physical Android & iOS device verification | ⛔ Blocked | Execute `docs/MOBILE_DEVICE_TEST_REPORT.md` scenarios on real Android & iOS hardware |
| Production AWS infrastructure, KMS & ClamAV daemon | ⛔ Blocked | Provision `infrastructure/terraform/` in `ap-south-1`, deploy `clamd` with `freshclam`, configure Secrets Manager |
| DPDP Act 2023 / Rules 2025 legal sign-off & statutory retention policy | ⛔ Blocked | Obtain qualified Indian legal counsel review of `docs/PRIVACY_AND_DPDP_READINESS.md`, DPA, and Privacy Notices |
| Independent penetration test | ⛔ Blocked | Complete external third-party penetration test and remediate any critical/high findings |

## Gate C — Pilot Approval (BLOCKED UNTIL GATES A & B PASS)

| Requirement | Status |
|---|---|
| Sri Balmiki High School admin & staff training | ⛔ Pending Gate B |
| Parent communication & DPDP notice distribution | ⛔ Pending Gate B |
| Synthetic-to-real data migration validation | ⛔ Pending Gate B |
| Support desk, incident response & 30-day parallel rollback readiness | ⛔ Pending Gate B |
| Formal written pilot launch approval | ⛔ Pending Gate B |
