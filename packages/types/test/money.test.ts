import assert from "node:assert/strict";
import { test } from "node:test";
import { formatMoney, parseAmount, percentOf, plainAmount } from "../src/money.ts";

test("typed amounts become minor units without floating-point arithmetic", () => {
  for (const [text, minor] of [
    ["0", 0],
    ["1", 100],
    ["0.1", 10],
    ["0.07", 7],
    ["1,25,000.50", 12_500_050],
    [" 4.35 ", 435], // 4.35 * 100 is 434.99999999999994
    ["1.005", null],
    ["-5", null],
    ["1e3", null],
    ["", null],
    ["12.", null],
    ["1234567890", null],
  ] as const) {
    assert.equal(parseAmount(text), minor, text);
  }
  for (const n of [0, 5, 435, 12_500_050]) assert.equal(parseAmount(plainAmount(n)), n);
});

test("amounts and percentages are written for people", () => {
  assert.match(formatMoney(12_500_050), /1,25,000\.50/);
  assert.match(formatMoney(100, "USD"), /\$1\.00/);
  assert.equal(formatMoney(null), "—");
  assert.equal(percentOf(1250), "12.5%");
  assert.equal(percentOf(700), "7%");
});
