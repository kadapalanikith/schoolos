"""M5 Workstream D: PostgreSQL EXPLAIN ANALYZE profiling and repeatable concurrent load test.

Run inside the Linux API container against real PostgreSQL 17 + Redis 7:
  /opt/venv/bin/python /scripts/perf/run_load_and_profile.py
"""

import asyncio
import json
import statistics
import time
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
            row = (await conn.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"))).scalar_one()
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


async def run_concurrent_load(concurrency: int = 50, total_requests: int = 500) -> dict[str, object]:
    """Execute concurrent HTTP load against live FastAPI ASGI app + real PostgreSQL + Redis."""
    app = create_app()
    latencies_ms: list[float] = []
    errors = 0
    sem = asyncio.Semaphore(concurrency)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://loadtest") as client:
        async def hit(idx: int) -> None:
            nonlocal errors
            path = "/api/v1/health/ready" if idx % 2 == 0 else "/api/v1/health/live"
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    if resp.status_code != 200:
                        errors += 1
                except Exception:
                    errors += 1
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(hit(i) for i in range(total_requests)))
        elapsed = time.perf_counter() - t_start

    latencies_ms.sort()

    def pct(p: float) -> float:
        idx = min(len(latencies_ms) - 1, int(len(latencies_ms) * p))
        return round(latencies_ms[idx], 2)

    return {
        "concurrency": concurrency,
        "total_requests": total_requests,
        "elapsed_seconds": round(elapsed, 2),
        "throughput_rps": round(total_requests / elapsed, 1),
        "error_count": errors,
        "error_rate_pct": round((errors / total_requests) * 100, 3),
        "p50_ms": pct(0.50),
        "p95_ms": pct(0.95),
        "p99_ms": pct(0.99),
        "mean_ms": round(statistics.mean(latencies_ms), 2),
    }


async def main() -> None:
    profiles = await profile_queries()
    load = await run_concurrent_load(concurrency=50, total_requests=500)
    await dispose_engine()
    print(json.dumps({"profiles": profiles, "load_test": load}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
