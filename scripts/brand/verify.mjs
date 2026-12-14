// Verifies generated brand assets: existence, PNG dimensions, ICO structure,
// iOS icon opacity (App Store rejects alpha) and Android safe-zone compliance.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const b = (...p) => join(root, "assets", "branding", ...p);

function pngInfo(path) {
  const buf = readFileSync(path);
  assert.equal(buf.toString("hex", 0, 8), "89504e470d0a1a0a", `${path} is not a PNG`);
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20), colorType: buf.readUInt8(25) };
}

const expect = {
  "app-icon/ios/AppIcon-1024.png": 1024,
  "app-icon/android/adaptive-foreground-1024.png": 1024,
  "app-icon/android/adaptive-monochrome-1024.png": 1024,
  "app-icon/android/play-store-512.png": 512,
  "app-icon/android/mipmap-mdpi/ic_launcher.png": 48,
  "app-icon/android/mipmap-xxxhdpi/ic_launcher.png": 192,
  "app-icon/android/mipmap-xxxhdpi/ic_launcher_foreground.png": 432,
  "favicon/apple-touch-icon.png": 180,
  "favicon/icon-192.png": 192,
  "favicon/icon-512.png": 512,
  "favicon/maskable-512.png": 512,
};

for (const [rel, size] of Object.entries(expect)) {
  test(`${rel} is ${size}x${size}`, () => {
    const { width, height } = pngInfo(b(rel));
    assert.equal(width, size);
    assert.equal(height, size);
  });
}

test("social preview is 1200x630", () => {
  const { width, height } = pngInfo(b("social/og-image.png"));
  assert.deepEqual([width, height], [1200, 630]);
});

test("iOS App Store icon has no transparency in its source (full-bleed background)", () => {
  const svg = readFileSync(b("app-icon/source/app-icon.svg"), "utf8");
  assert.match(svg, /<rect width="1024" height="1024" fill="#[0-9A-F]{6}"\/>/);
});

test("Android adaptive foreground keeps the glyph inside the 66/108 safe zone", () => {
  const svg = readFileSync(b("app-icon/android/adaptive-foreground.svg"), "utf8");
  const m = svg.match(/translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)/);
  assert.ok(m);
  // Visible artwork spans units 6..58 of the 64-unit symbol grid.
  const glyphPx = 52 * Number(m[3]);
  // Diagonal of the glyph's bounding box must fit within the safe-zone circle.
  assert.ok(glyphPx * Math.SQRT2 <= 1024 * (66 / 108) + 1, `glyph ${glyphPx}px too large`);
});

test("favicon.ico contains 16, 32 and 48 px PNG images", () => {
  const buf = readFileSync(b("favicon/favicon.ico"));
  assert.equal(buf.readUInt16LE(2), 1);
  const count = buf.readUInt16LE(4);
  const sizes = Array.from({ length: count }, (_, i) => buf.readUInt8(6 + i * 16));
  assert.deepEqual(sizes, [16, 32, 48]);
});

test("iOS appiconset Contents.json references existing files", () => {
  const contents = JSON.parse(readFileSync(b("app-icon/ios/AppIcon.appiconset/Contents.json"), "utf8"));
  for (const img of contents.images) pngInfo(b("app-icon/ios/AppIcon.appiconset", img.filename));
});

test("every logo variant exists as SVG with an accessible name", () => {
  for (const kind of ["horizontal", "vertical", "symbol"]) {
    for (const v of ["light", "dark", "mono", "mono-white"]) {
      const svg = readFileSync(b("logo", `schoolos-${kind}-${v}.svg`), "utf8");
      assert.match(svg, /aria-label="SchoolOS"/);
    }
  }
});
