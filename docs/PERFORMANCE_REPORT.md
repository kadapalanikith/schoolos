# Performance Report (M5 Workstream D)

**Date:** 2026-12-25 · **Environment:** Local Docker Desktop (Linux container, PostgreSQL 17 Alpine, Redis 7 Alpine, 1 API worker)

## 1. PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` Query Profiling

Executed via `scripts/perf/run_load_and_profile.py` against real PostgreSQL 17 with migration `0008` analytical indexes applied:

| Query | Plan Node | Planning Time | Execution Time |
|---|---|---|---|
| `attendance_records_by_session_status` | Limit | 3.462 ms | **0.213 ms** |
| `fee_ledger_entries_monthly` | Aggregate | 2.227 ms | **0.126 ms** |
| `fee_payments_confirmed_by_method` | Aggregate | 3.505 ms | **0.300 ms** |
| `fee_invoices_overdue` | Aggregate | 2.243 ms | **0.042 ms** |
| `enrollments_active_by_year` | Aggregate | 1.112 ms | **0.064 ms** |
| `background_jobs_queued` | Aggregate | 0.903 ms | **1.250 ms** |

## 2. Indexes Added in Migration `0008`

- `ix_attendance_records_school_session_status` on `attendance_records (school_id, session_id, status)`
- `ix_fee_ledger_entries_school_type_date` on `fee_ledger_entries (school_id, entry_type, occurred_on)`
- `ix_fee_payments_school_status_confirmed` on `fee_payments (school_id, status, confirmed_on)`
- `ix_fee_invoices_school_status_due` on `fee_invoices (school_id, status, due_on)`
- `ix_enrollments_school_year_status` on `enrollments (school_id, academic_year_id, status)`
- `ix_background_jobs_status_run_at` on `background_jobs (status, run_at)`

## 3. Measured Bottleneck & Optimization

- **Finding:** During the initial 50-concurrency load run, `GET /api/v1/health/ready` created a new `Redis.from_url()` connection on every probe, inflating p50 latency to `195.36 ms`.
- **Fix:** Switched `_check_redis()` in `apps/api/app/api/v1/health.py` to reuse the shared pooled `get_redis()` client.
- **Result:** p50 latency dropped from **195.36 ms → 120.54 ms (-38.3%)** with 0% errors.
- **Remaining Tail Bottleneck:** Under 50 concurrent DB-touching probes against a single container with `db_pool_size=10`, connection pool queueing produces p95 latency of ~1.7s. Production deployments must scale `db_pool_size` + horizontal ECS tasks (≥2 tasks) and verify with the full 15-minute k6 suite (`scripts/perf/load_test.js`) against staging RDS.
