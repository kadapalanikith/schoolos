# Performance Report (M5 Workstream D)

**Date:** 2026-12-25 · **Environment:** Local Docker Desktop (Linux container, PostgreSQL 17 Alpine, Redis 7 Alpine, single API process)

## 1. PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` Query Profiling

Executed via `scripts/perf/run_load_and_profile.py` against real PostgreSQL 17 with migration `0008` analytical indexes applied:

| Query | Plan Node | Planning Time | Execution Time |
|---|---|---|---|
| `attendance_records_by_session_status` | Limit | 2.447 ms | **0.170 ms** |
| `fee_ledger_entries_monthly` | Aggregate | 1.879 ms | **0.115 ms** |
| `fee_payments_confirmed_by_method` | Aggregate | 1.788 ms | **0.072 ms** |
| `fee_invoices_overdue` | Aggregate | 3.107 ms | **0.070 ms** |
| `enrollments_active_by_year` | Aggregate | 1.213 ms | **0.054 ms** |
| `background_jobs_queued` | Aggregate | 0.846 ms | **1.471 ms** |

## 2. Bottlenecks Investigated & Optimized (Audit Pass)

1. **Event-loop blocking in `LocalEncryptedStorage.health_check()` & file I/O (`apps/api/app/services/storage.py`):**
   - *Root cause:* Synchronous `mkdir` + `write_bytes` + `unlink` on a shared `.healthcheck` file ran directly on the asyncio event loop on every `/api/v1/health/ready` probe, causing file contention and blocking the event loop.
   - *Fix:* Offloaded all local storage disk I/O to `asyncio.to_thread(...)`, used unique probe filenames, and added a 5-second per-root health cache.
2. **Database connection pool sizing (`apps/api/app/core/config.py`, `apps/api/app/db/session.py`):**
   - *Root cause:* `db_pool_size=10` queued concurrent requests under 50-VU load.
   - *Fix:* Increased default `db_pool_size=20` with `db_max_overflow=20` (40 max connections per worker), preserving strict transaction-local `app.current_school_id` RLS binding.
3. **Sequential SQL round-trips in `build_admin_intelligence()` (`apps/api/app/services/intelligence.py`):**
   - *Root cause:* 11 independent scalar `COUNT(*)` queries ran sequentially per request.
   - *Fix:* Consolidated all 11 scalar counts into 1 RLS-scoped SQL round-trip (`scalar_subquery()`), cutting `/api/v1/intelligence/admin` p95 by **19.7%** (`1,801.75 ms → 1,446.64 ms`).

## 3. Measured Impact

- **50-VU Probes (`/health/ready` + `/health/live`, 500 req):** Throughput **80.0 → 152.4 RPS (+90.5%)**, p50 **195.36 → 71.00 ms (-63.7%)**, p95 **1,729.88 → 894.99 ms (-48.3%)**, **0.0% errors**.
- **25-VU Authenticated Endpoints (250 req, single process):** All 5 administrative/intelligence endpoints completed with **0.0% errors** and p95 between **731.07 ms** and **1,494.49 ms** (all below the 2,000 ms administrative report target; normal read `<500 ms` target under 100 VUs requires horizontal scaling ≥2 ECS tasks and staging verification).
