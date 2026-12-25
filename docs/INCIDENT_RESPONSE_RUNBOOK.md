# Incident Response & Operational Runbooks (Workstream E4)

## 1. Application & Worker Restart
- **API:** `aws ecs update-service --cluster schoolos-prod --service api --force-new-deployment`. Verify `GET /api/v1/health/ready` returns `200`.
- **Worker:** `aws ecs update-service --cluster schoolos-prod --service worker --force-new-deployment`. Verify `outbox.queued` drains in `GET /api/v1/health/detailed`.

## 2. Failed Notification Recovery (`#failed-notifications`, `#failed-background-jobs`, `#stuck-outbox`)
1. Check `GET /api/v1/health/detailed` for `outbox.failed` and provider status.
2. Inspect failed rows in `/app/school/communication` (Delivery History) or `message_deliveries` (`status = 'failed'`).
3. Verify vendor credentials / DLT template status / SMS spend budget.
4. Trigger retry via `POST /api/v1/communication/deliveries/{id}/retry`.

## 3. Payment Reconciliation (`#payment-reconciliation`)
1. Check `PaymentOrder` rows in `status = 'review'` and `fee_reconciliations` in `difference` or `changed`.
2. Reconcile lost webhooks via the gateway reconciliation endpoint (`POST /api/v1/fees/orders/{id}/reconcile`).
3. Never mutate `fee_ledger_entries` directly; post an approved `FeeAdjustment` or `FeeRefund`.

## 4. Database Maintenance & Connection Exhaustion (`#database-connection-exhaustion`, `#database-storage-pressure`)
1. Check active sessions: `SELECT state, count(*) FROM pg_stat_activity GROUP BY state;`.
2. Verify `db_statement_timeout_ms=15000` is active and terminate idle-in-transaction blockers if needed.
3. Expand RDS `gp3` storage (autoscaling enabled up to `max_allocated_storage = 200 GB`).

## 5. Secret Rotation & Incident-Time Revocation
1. Rotate `SCHOOLOS_SECRET_KEY` in AWS Secrets Manager (invalidates existing web/mobile sessions; users re-authenticate cleanly).
2. Rotate vendor keys (Razorpay, MSG91, Meta WhatsApp, SES IAM keys) in vendor console + Secrets Manager, then force ECS redeployment.
3. Revoke compromised user sessions immediately via `POST /api/v1/auth/logout-all` or `sessions.revoked_at = now()`.

## 6. Security Incident Response (`#security-incident`)
1. **Contain:** Suspend affected school or user account; rotate compromised keys; block abusive IPs at AWS WAFv2.
2. **Preserve Evidence:** Export `audit_events`, `platform_audit_events`, `file_download_audits`, and CloudWatch JSON logs (correlated by `request_id`/`correlation_id`).
3. **Notify:** Follow DPDP Act 2023 / DPDP Rules 2025 Rule 7 breach notification timelines to the Data Protection Board of India (DPBI) and affected Data Principals upon legal counsel direction.

## 7. Rollback
1. Re-deploy previous immutable ECR image tag to ECS (`api`, `worker`, `web`).
2. Only run `alembic downgrade` if a migration caused schema breakage AND a verified pre-migration backup exists.
