# Load Testing Report (M5 Workstream D2)

**Date:** 2026-12-25 · **Tools:** `scripts/perf/run_load_and_profile.py` (executed locally) and `scripts/perf/load_test.js` (repeatable k6 script for staging).

## 1. Local Benchmark Results (Executed — Single Process, Docker PG 17 + Redis 7)

### A. Probes Benchmark (50 Concurrent Clients, 500 Requests)

| Metric | Initial M5 Baseline | Post-Audit Optimization | Change |
|---|---|---|---|
| Throughput | 80.0 RPS | **152.4 RPS** | **+90.5%** |
| Error Rate | 0.0% (0/500) | **0.0% (0/500)** | — |
| p50 Latency | 195.36 ms | **71.00 ms** | **-63.7%** |
| p95 Latency | 1,729.88 ms | **894.99 ms** | **-48.3%** |
| p99 Latency | 2,062.49 ms | **1,091.99 ms** | **-47.1%** |

### B. Real Authenticated Endpoints Benchmark (25 Concurrent Clients, 250 Requests)

| Endpoint | Requests | p50 | p95 | p99 | Target (<2,000 ms report p95) |
|---|---|---|---|---|---|
| `/api/v1/intelligence/academic` | 50 | 575.26 ms | **731.07 ms** | 763.18 ms | ✅ Below 2,000 ms |
| `/api/v1/intelligence/insights` | 50 | 744.91 ms | **918.09 ms** | 931.07 ms | ✅ Below 2,000 ms |
| `/api/v1/intelligence/finance` | 50 | 824.68 ms | **1,276.18 ms** | 1,332.41 ms | ✅ Below 2,000 ms |
| `/api/v1/intelligence/admin?period=monthly` | 50 | 1,074.81 ms | **1,446.64 ms** | 1,504.58 ms | ✅ Below 2,000 ms (down from 1,801.75 ms) |
| `/api/v1/dashboard/admin` | 50 | 1,019.32 ms | **1,494.49 ms** | 1,549.35 ms | ✅ Below 2,000 ms (exceeds 500 ms read target on 1 local process) |
| **Combined (250 req, 0% errors, 27.0 RPS)** | **250** | **838.10 ms** | **1,368.15 ms** | **1,504.58 ms** | — |

## 2. Full Pilot-Scale Target (10,000 Students / 100 VUs / 15 Minutes)

- **Explicit Status:** **NOT TESTED LOCALLY.** The 100-VU, 15-minute sustained k6 test against a 10,000-student dataset on staging RDS has **not** been executed because `k6` is not installed locally and staging AWS infrastructure has not been provisioned.
- **Required Action:** Run `k6 run scripts/perf/load_test.js` against multi-task staging ECS + RDS before Gate A/B sign-off.
