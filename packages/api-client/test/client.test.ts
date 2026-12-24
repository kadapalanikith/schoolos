import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, createApiClient, fieldErrors, stripTrailingSlashes } from "../src/index.ts";

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });

test("returns parsed JSON on success", async () => {
  const client = createApiClient({
    baseUrl: "http://api.test/",
    fetch: async (url) => {
      assert.equal(String(url), "http://api.test/api/v1/health/live");
      return json(200, { status: "ok", service: "api", version: "0.1.0", environment: "test" });
    },
  });
  const res = await client.health();
  assert.equal(res.status, "ok");
});

test("maps the error envelope to ApiError", async () => {
  const client = createApiClient({
    baseUrl: "http://api.test",
    fetch: async () => json(404, { error: { code: "not_found", message: "Nope", request_id: "req-1" } }),
  });
  await assert.rejects(client.request("/x"), (e: unknown) => {
    assert.ok(e instanceof ApiError);
    assert.equal(e.code, "not_found");
    assert.equal(e.requestId, "req-1");
    assert.equal(e.retryable, false);
    return true;
  });
});

test("network failures are retryable ApiErrors", async () => {
  const client = createApiClient({
    baseUrl: "http://api.test",
    fetch: async () => {
      throw new TypeError("fetch failed");
    },
  });
  await assert.rejects(client.request("/x"), (e: unknown) => e instanceof ApiError && e.code === "network_error" && e.retryable);
});

test("times out slow requests", async () => {
  const client = createApiClient({
    baseUrl: "http://api.test",
    timeoutMs: 20,
    fetch: (_url, init) => new Promise((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new Error("aborted")))),
  });
  await assert.rejects(client.request("/slow"), (e: unknown) => e instanceof ApiError && e.code === "timeout");
});

test("web requests send CSRF on unsafe methods only, mobile sends bearer token", async () => {
  const seen: { method: string; headers: Record<string, string>; credentials?: RequestCredentials }[] = [];
  const fakeFetch = (async (_url: string, init: RequestInit) => {
    seen.push({ method: init.method ?? "GET", headers: init.headers as Record<string, string>, credentials: init.credentials });
    return new Response("{}", { status: 200 });
  }) as unknown as typeof fetch;
  const web = createApiClient({ baseUrl: "https://x", fetch: fakeFetch, credentials: "same-origin", getCsrfToken: () => "csrf-1" });
  await web.auth.session();
  await web.auth.logout();
  assert.equal(seen[0]?.headers["X-CSRF-Token"], undefined);
  assert.equal(seen[1]?.headers["X-CSRF-Token"], "csrf-1");
  assert.equal(seen[1]?.credentials, "same-origin");
  const mobile = createApiClient({ baseUrl: "https://x", fetch: fakeFetch, getAccessToken: async () => "tok" });
  await mobile.me.children();
  assert.equal(seen[2]?.headers.Authorization, "Bearer tok");
});

test("fieldErrors maps 422 details by field", () => {
  const err = new ApiError(422, "validation_error", "x", null, [{ loc: ["body", "postal_code"], msg: "Value error, bad pin" }]);
  assert.deepEqual(fieldErrors(err), { postal_code: "bad pin" });
  assert.deepEqual(fieldErrors(new Error("x")), {});
});

test("stripTrailingSlashes removes only slashes at the end", () => {
  for (const [input, expected] of [
    ["", ""],
    ["/", ""],
    ["////", ""],
    ["https://api.test", "https://api.test"],
    ["https://api.test/", "https://api.test"],
    ["https://api.test///", "https://api.test"],
    ["https://api.test//v1/", "https://api.test//v1"],
    ["https://api.test/ ", "https://api.test/ "],
  ] as const) {
    assert.equal(stripTrailingSlashes(input), expected);
    assert.equal(stripTrailingSlashes(input), input.replace(/\/+$/, ""), "same as the expression it replaced");
  }
});

test("stripTrailingSlashes stays fast on long runs of slashes", () => {
  const run = "/".repeat(1_000_000);
  const started = performance.now();
  assert.equal(stripTrailingSlashes(`${run}x`), `${run}x`); // the old expression's worst case
  assert.equal(stripTrailingSlashes(`x${run}`), "x");
  assert.ok(performance.now() - started < 1000);
});

test("every form of base URL gives the same request address", async () => {
  const seen: string[] = [];
  for (const baseUrl of ["", "/", "http://api.test", "http://api.test///"]) {
    const client = createApiClient({
      baseUrl,
      fetch: async (url) => {
        seen.push(String(url));
        return json(200, {});
      },
    });
    await client.request("/x");
  }
  assert.deepEqual(seen, ["/x", "/x", "http://api.test/x", "http://api.test/x"]);
});

test("M4 routes: ids are escaped, reasons and report filters are sent", async () => {
  const seen: { url: string; method?: string; body: unknown }[] = [];
  const client = createApiClient({
    baseUrl: "https://x",
    fetch: async (url, init) => {
      seen.push({ url: String(url), method: init?.method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      return json(200, {});
    },
  });
  await client.fees.cancelInvoice("a/b", "Wrong class");
  await client.family.order("o1");
  await client.conversations.end("c1", "close", "Solved");
  await client.announcements.publish("n1");
  assert.deepEqual(seen, [
    { url: "https://x/api/v1/fees/invoices/a%2Fb/cancel", method: "POST", body: { reason: "Wrong class" } },
    { url: "https://x/api/v1/me/fees/orders/o1", method: "GET", body: undefined },
    { url: "https://x/api/v1/conversations/c1/close", method: "POST", body: { reason: "Solved" } },
    { url: "https://x/api/v1/announcements/n1/publish", method: "POST", body: { at: null } },
  ]);
  assert.equal(
    client.fees.reportUrl("daily", "csv", { from: "2026-04-01" }),
    "https://x/api/v1/fees/reports/daily?from=2026-04-01&format=csv",
  );
  assert.equal(client.fees.documentUrl("receipts", "r1"), "https://x/api/v1/fee-documents/receipts/r1/pdf");
});
