import assert from "node:assert/strict";
import { test } from "node:test";
import { ApiError, createApiClient } from "../src/index.ts";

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
