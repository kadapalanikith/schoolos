# Observability Guide (Workstream E)

**Implementation:** `apps/api/app/core/logging.py`, `middleware.py`, `observability.py`, `apps/api/app/api/v1/health.py`, `infrastructure/monitoring/alerts.yml`.

## 1. Structured JSON Logging & Correlation

Every HTTP request emits a single structured JSON log line to `stdout` containing:
- `ts` (UTC ISO-8601), `level`, `logger`, `msg`
- `request_id` (`X-Request-ID`), `correlation_id` (`X-Correlation-ID`), `trace_id` (parsed from W3C `traceparent`)
- `method`, `path` (query strings omitted to prevent PII leaks), `status`, `duration_ms`

**PII & Secret Redaction:** `JsonFormatter` automatically redacts sensitive keys (`phone`, `email`, `code`, `password`, `token`, `secret`, `authorization`, `cookie`, `aadhaar`, `otp`, `api_key`, etc.) and scrubs PostgreSQL `DETAIL` lines and Pydantic `input_value` payloads from exception tracebacks.

## 2. Health & Readiness Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/v1/health/live` | Public | Container liveness probe (process alive only; never touches external deps) |
| `GET /api/v1/health/ready` | Public | Load-balancer readiness probe (checks PostgreSQL, Redis, Object Storage; returns `503` if any fails) |
| `GET /api/v1/health/detailed` | `platform.audit.read` or `school.settings.manage` | Full dependency status including malware scanner, outbox queue counts (`queued`, `running`, `failed`), provider modes, and HTTP error/in-flight counters |
| `GET /api/v1/health/metrics` | `platform.audit.read` or `X-Metrics-Token` | Prometheus exposition format (`schoolos_http_requests_total`, `schoolos_http_request_duration_ms_*`, `schoolos_http_requests_in_flight`) with UUIDs normalized to `:id` |

## 3. Alerting Rules

`infrastructure/monitoring/alerts.yml` defines 12 Prometheus alert rules covering API error spikes (>1% 5xx), p95 latency (>500ms), DB connections (>80%), DB storage (<15%), failed background jobs, stuck outbox messages (>10m), payment reconciliation failures, provider delivery failures, disk exhaustion, backup age (>25h), TLS certificate expiry (<21d), and HTTP 403 security anomalies.
