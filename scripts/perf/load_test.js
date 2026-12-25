/* global __ENV */
// Repeatable k6 load test for SchoolOS M5 Performance & Scalability (Workstream D2).
// Target: 100 concurrent authenticated users, 50 RPS sustained for 15 minutes.
// Usage:
//   k6 run -e BASE_URL=http://localhost:8000 -e BEARER_TOKEN=<token> scripts/perf/load_test.js

import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  scenarios: {
    pilot_sustained: {
      executor: "ramping-vus",
      startVUs: 10,
      stages: [
        { duration: "2m", target: 100 },
        { duration: "15m", target: 100 },
        { duration: "1m", target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    "http_req_duration{kind:read}": ["p(95)<500"],
    "http_req_duration{kind:report}": ["p(95)<2000"],
  },
};

const BASE = __ENV.BASE_URL || "http://localhost:8000";
const TOKEN = __ENV.BEARER_TOKEN || "";

export default function () {
  const headers = TOKEN ? { Authorization: `Bearer ${TOKEN}` } : {};

  const r1 = http.get(`${BASE}/api/v1/health/ready`, { headers, tags: { kind: "read" } });
  check(r1, { "health ready 200": (r) => r.status === 200 });

  if (TOKEN) {
    const r2 = http.get(`${BASE}/api/v1/dashboard/admin`, { headers, tags: { kind: "read" } });
    check(r2, { "dashboard 200": (r) => r.status === 200 });

    const r3 = http.get(`${BASE}/api/v1/intelligence/admin`, { headers, tags: { kind: "report" } });
    check(r3, { "intelligence admin 200": (r) => r.status === 200 });

    const r4 = http.get(`${BASE}/api/v1/intelligence/finance`, { headers, tags: { kind: "report" } });
    check(r4, { "intelligence finance 200": (r) => r.status === 200 });
  }

  sleep(0.5);
}
