# Load Testing Report (M5 Workstream D2)

**Date:** 2026-12-25 · **Tools:** `scripts/perf/run_load_and_profile.py` (executed locally) and `scripts/perf/load_test.js` (repeatable k6 script for 100 VU / 15-minute staging runs).

## 1. Local Benchmark Results (Executed)

| Parameter / Metric | Baseline Run | Post-Redis-Pool Optimization |
|---|---|---|
| Environment | Docker Linux (Python 3.12, PG 17, Redis 7, 1 worker) | Same |
| Dataset | Local dev DB (4,890 synthetic users, 1,984 test schools, 571 ledger entries) | Same |
| Concurrency | 50 concurrent async clients | 50 concurrent async clients |
| Total Requests | 500 | 500 |
| Throughput | **80.5 RPS** | **80.0 RPS** |
| Error Rate | **0.0%** (0/500) | **0.0%** (0/500) |
| p50 Latency | 195.36 ms | **120.54 ms** (-38.3%) |
| p95 Latency | 1,560.66 ms | 1,729.88 ms |
| p99 Latency | 1,886.61 ms | 2,062.49 ms |

## 2. Full Pilot-Scale Target (10,000 Students / 100 VUs / 15 Minutes)

- **Status:** k6 script (`scripts/perf/load_test.js`) is ready with thresholds (`http_req_failed < 1%`, read `p95 < 500ms`, report `p95 < 2000ms`).
- **Honest Limitation:** The full 15-minute 100-VU sustained k6 test against a 10,000-student staging RDS environment has **not** been executed because `k6` is not installed locally and staging AWS infrastructure is not provisioned (no paid cloud resources provisioned in M5). Execute `scripts/perf/load_test.js` against staging before Gate A/B sign-off.
