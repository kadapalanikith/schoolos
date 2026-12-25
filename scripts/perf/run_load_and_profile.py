"""M5 Workstream D: PostgreSQL EXPLAIN ANALYZE profiling and repeatable concurrent load test.

Benchmarks both unauthenticated probes and real authenticated school endpoints
(`/dashboard/admin`, `/intelligence/admin`, `/intelligence/academic`, `/intelligence/finance`,
`/intelligence/insights`) against real PostgreSQL 17 + Redis 7.
"""

import asyncio
import json
import logging
import statistics
import time
from collections import defaultdict
from datetime import date, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.session import dispose_engine, get_engine
from app.main import create_app


async def profile_queries() -> list[dict[str, object]]:
    """Run EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) on key analytical & operational queries."""
    today = date.today()
    month_ago = today - timedelta(days=30)
    queries = {
        "attendance_records_by_session_status": (
            "SELECT session_id, status, count(*) FROM attendance_records "
            "GROUP BY session_id, status LIMIT 50"
        ),
        "fee_ledger_entries_monthly": (
            f"SELECT to_char(occurred_on, 'YYYY-MM'), sum(amount_minor) "
            f"FROM fee_ledger_entries WHERE occurred_on >= '{month_ago}' GROUP BY 1"
        ),
        "fee_payments_confirmed_by_method": (
            f"SELECT method, count(*), sum(amount_minor) FROM fee_payments "
            f"WHERE status = 'confirmed' AND confirmed_on >= '{month_ago}' GROUP BY method"
        ),
        "fee_invoices_overdue": (
            f"SELECT count(*) FROM fee_invoices WHERE status = 'issued' AND due_on < '{today}'"
        ),
        "enrollments_active_by_year": (
            "SELECT academic_year_id, count(*) FROM enrollments "
            "WHERE status = 'active' GROUP BY academic_year_id"
        ),
        "background_jobs_queued": (
            "SELECT status, count(*) FROM background_jobs GROUP BY status"
        ),
    }
    results: list[dict[str, object]] = []
    async with get_engine().connect() as conn:
        for name, sql in queries.items():
            row = (
                await conn.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"))
            ).scalar_one()
            plan = row[0]
            results.append(
                {
                    "query": name,
                    "planning_ms": round(plan.get("Planning Time", 0.0), 3),
                    "execution_ms": round(plan.get("Execution Time", 0.0), 3),
                    "node_type": plan.get("Plan", {}).get("Node Type"),
                }
            )
    return results


def _stats(samples: list[float], errors: int, elapsed: float) -> dict[str, object]:
    ordered = sorted(samples)

    def pct(p: float) -> float:
        idx = min(len(ordered) - 1, int(len(ordered) * p))
        return round(ordered[idx], 2)

    return {
        "requests": len(ordered),
        "elapsed_seconds": round(elapsed, 2),
        "throughput_rps": round(len(ordered) / elapsed, 1) if elapsed > 0 else 0.0,
        "error_count": errors,
        "error_rate_pct": round((errors / len(ordered)) * 100, 3) if ordered else 0.0,
        "p50_ms": pct(0.50),
        "p95_ms": pct(0.95),
        "p99_ms": pct(0.99),
        "mean_ms": round(statistics.mean(ordered), 2) if ordered else 0.0,
    }


async def run_load_benchmarks(concurrency: int = 50, total_requests: int = 500) -> dict[str, object]:
    """Run concurrent HTTP benchmarks for probes and authenticated school endpoints."""
    app = create_app()
    logging.getLogger("schoolos.http").setLevel(logging.WARNING)

    # 1. Probe benchmark (/health/ready + /health/live)
    probe_lat: list[float] = []
    probe_err = 0
    sem = asyncio.Semaphore(concurrency)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://loadtest") as client:
        # Warm up DB pool & storage probe
        await client.get("/api/v1/health/ready")

        async def hit_probe(idx: int) -> None:
            nonlocal probe_err
            path = "/api/v1/health/ready" if idx % 2 == 0 else "/api/v1/health/live"
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    if resp.status_code != 200:
                        probe_err += 1
                except Exception:
                    probe_err += 1
                probe_lat.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        await asyncio.gather(*(hit_probe(i) for i in range(total_requests)))
        probe_elapsed = time.perf_counter() - t0

    # 2. Authenticated school endpoints benchmark (synthetic school)
    from tests.m4_helpers import fee_school

    school = await fee_school(app)
    endpoints = [
        "/api/v1/dashboard/admin",
        "/api/v1/intelligence/admin?period=monthly",
        "/api/v1/intelligence/academic",
        "/api/v1/intelligence/finance",
        "/api/v1/intelligence/insights",
    ]
    auth_lat: list[float] = []
    by_ep: dict[str, list[float]] = defaultdict(list)
    auth_err = 0
    auth_sem = asyncio.Semaphore(25)

    async def hit_auth(idx: int) -> None:
        nonlocal auth_err
        ep = endpoints[idx % len(endpoints)]
        async with auth_sem:
            t_req = time.perf_counter()
            try:
                resp = await school.admin.get(ep)
                if resp.status_code != 200:
                    auth_err += 1
            except Exception:
                auth_err += 1
            ms = (time.perf_counter() - t_req) * 1000.0
            auth_lat.append(ms)
            by_ep[ep].append(ms)

    t1 = time.perf_counter()
    await asyncio.gather(*(hit_auth(i) for i in range(250)))
    auth_elapsed = time.perf_counter() - t1

    per_endpoint = {}
    for ep, vals in by_ep.items():
        s_vals = sorted(vals)
        per_endpoint[ep] = {
            "requests": len(s_vals),
            "p50_ms": round(s_vals[int(len(s_vals) * 0.50)], 2),
            "p95_ms": round(s_vals[min(len(s_vals) - 1, int(len(s_vals) * 0.95))], 2),
            "p99_ms": round(s_vals[min(len(s_vals) - 1, int(len(s_vals) * 0.99))], 2),
        }

    return {
        "probes_50vu_500req": _stats(probe_lat, probe_err, probe_elapsed),
        "authenticated_25vu_250req": {
            **_stats(auth_lat, auth_err, auth_elapsed),
            "per_endpoint": per_endpoint,
        },
    }


async def main() -> None:
    profiles = await profile_queries()
    benchmarks = await run_load_benchmarks(concurrency=50, total_requests=500)
    await dispose_engine()
    print(json.dumps({"profiles": profiles, "benchmarks": benchmarks}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
