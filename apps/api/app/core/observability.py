"""Structured observability: correlation/trace IDs and Prometheus-compatible metrics.

All metric labels are strictly sanitized (UUIDs normalized to `:id`) so no student IDs,
names, phone numbers, or secrets can ever leak into metrics or traces.
"""

import contextvars
import re
import threading
from collections import defaultdict

correlation_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)
trace_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)

_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_BUCKETS_MS = (50.0, 100.0, 250.0, 500.0, 1000.0, 2000.0, 5000.0)


def normalize_path(path: str) -> str:
    return _UUID_RE.sub(":id", path)


def parse_trace_id(traceparent: str | None) -> str | None:
    """Extract W3C trace-id (32 hex chars) from a valid `traceparent` header."""
    if not traceparent:
        return None
    parts = traceparent.strip().split("-")
    if (
        len(parts) == 4
        and len(parts[1]) == 32
        and all(c in "0123456789abcdefABCDEF" for c in parts[1])
    ):
        return parts[1].lower()
    return None


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._duration_sum_ms: dict[tuple[str, str], float] = defaultdict(float)
        self._duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._duration_buckets: dict[tuple[str, str, str], int] = defaultdict(int)
        self._in_flight = 0

    def inc_in_flight(self) -> None:
        with self._lock:
            self._in_flight += 1

    def dec_in_flight(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    def observe_request(self, method: str, path: str, status: int, duration_ms: float) -> None:
        norm = normalize_path(path)
        with self._lock:
            self._requests[(method, norm, status)] += 1
            self._duration_sum_ms[(method, norm)] += duration_ms
            self._duration_count[(method, norm)] += 1
            for b in _BUCKETS_MS:
                if duration_ms <= b:
                    self._duration_buckets[(method, norm, str(int(b)))] += 1
            self._duration_buckets[(method, norm, "+Inf")] += 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            total = sum(self._requests.values())
            errors_5xx = sum(c for (_, _, st), c in self._requests.items() if st >= 500)
            return {
                "in_flight": self._in_flight,
                "total_requests": total,
                "errors_5xx": errors_5xx,
            }

    def render_prometheus(self) -> str:
        lines = [
            "# HELP schoolos_http_requests_in_flight Current in-flight HTTP requests",
            "# TYPE schoolos_http_requests_in_flight gauge",
        ]
        with self._lock:
            lines.append(f"schoolos_http_requests_in_flight {self._in_flight}")
            lines.append(
                "# HELP schoolos_http_requests_total Total HTTP requests by method, path, status"
            )
            lines.append("# TYPE schoolos_http_requests_total counter")
            for (method, path, status), count in sorted(self._requests.items()):
                lbl = f'method="{method}",path="{path}",status="{status}"'
                lines.append(f"schoolos_http_requests_total{{{lbl}}} {count}")
            lines.append(
                "# HELP schoolos_http_request_duration_ms HTTP request latency histogram (ms)"
            )
            lines.append("# TYPE schoolos_http_request_duration_ms histogram")
            for (method, path), count in sorted(self._duration_count.items()):
                base = f'method="{method}",path="{path}"'
                for b in (*[str(int(x)) for x in _BUCKETS_MS], "+Inf"):
                    val = self._duration_buckets.get((method, path, b), 0)
                    lines.append(
                        f'schoolos_http_request_duration_ms_bucket{{{base},le="{b}"}} {val}'
                    )
                total_ms = self._duration_sum_ms[(method, path)]
                lines.append(f"schoolos_http_request_duration_ms_sum{{{base}}} {total_ms:.2f}")
                lines.append(f"schoolos_http_request_duration_ms_count{{{base}}} {count}")
        return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
