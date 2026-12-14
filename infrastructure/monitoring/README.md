# Monitoring and Observability Plan

| Signal | P0 status | Plan |
|---|---|---|
| Structured logs | **Built**: JSON lines with `request_id`, sensitive-key redaction, one access line per request | Ship to CloudWatch Logs; 30-day hot retention |
| Health | **Built**: `/health/live`, `/health/ready` (DB + Redis, 503 when degraded) | ALB target-group checks, ECS health |
| Metrics | — | OpenTelemetry metrics: request rate, latency p50/p95/p99, error rate per route; DB pool saturation; queue depth (P2) |
| Tracing | — | OpenTelemetry tracing (FastAPI, SQLAlchemy, httpx) with request ID correlation (P4) |
| Errors | — | Error tracking (e.g. Sentry) for API, web and mobile, with PII scrubbing (P4) |
| Product health | — | Ethical, aggregate-only metrics (attendance submission time, notification latency). No student engagement tracking |
| Alerts | — | 5xx rate, readiness failures, p95 latency, DB CPU/storage, queue backlog, failed logins spike |
