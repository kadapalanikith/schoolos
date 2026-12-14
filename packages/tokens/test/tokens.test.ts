import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { renderCss } from "../scripts/render-css.mjs";
import { type ThemeColors, palette, theme } from "../src/index.ts";

function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16);
  const channels = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  const [r, g, b] = channels as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground, background, minimum ratio] — WCAG 2.2 AA: 4.5 text, 3.0 UI/large text.
const pairs: Array<[keyof ThemeColors, keyof ThemeColors, number]> = [
  ["foreground", "background", 4.5],
  ["foreground", "surface", 4.5],
  ["mutedForeground", "background", 4.5],
  ["mutedForeground", "surface", 4.5],
  ["primaryForeground", "primary", 4.5],
  ["primary", "surface", 4.5],
  ["primarySoftForeground", "primarySoft", 4.5],
  ["accentForeground", "accent", 4.5],
  ["accentSoftForeground", "accentSoft", 4.5],
  ["success", "successSoft", 4.5],
  ["warning", "warningSoft", 4.5],
  ["danger", "dangerSoft", 4.5],
  ["dangerForeground", "danger", 4.5],
  ["info", "infoSoft", 4.5],
  ["success", "surface", 4.5],
  ["danger", "surface", 4.5],
  ["ring", "background", 3],
  ["borderStrong", "surface", 1.4],
];

for (const name of ["light", "dark"] as const) {
  for (const [fg, bg, min] of pairs) {
    test(`${name}: ${fg} on ${bg} meets ${min}:1`, () => {
      const ratio = contrast(theme[name][fg], theme[name][bg]);
      assert.ok(ratio >= min, `${fg} on ${bg} is ${ratio.toFixed(2)}:1, needs ${min}:1`);
    });
  }
}

test("both themes define identical roles", () => {
  assert.deepEqual(Object.keys(theme.light).sort(), Object.keys(theme.dark).sort());
});

test("brand marigold with ink text is legible", () => {
  assert.ok(contrast(palette.ink[950], palette.marigold[400]) >= 7);
});

test("css/tokens.css is in sync with src/index.ts", async () => {
  const onDisk = readFileSync(new URL("../css/tokens.css", import.meta.url), "utf8");
  assert.equal(onDisk.replace(/\r\n/g, "\n"), await renderCss(), "Run: pnpm --filter @schoolos/tokens generate");
});
