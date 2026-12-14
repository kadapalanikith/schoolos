// Usage: pnpm brand:generate   (from repo root)
// Generates SVG + PNG + ICO brand assets into assets/branding/ and copies the
// platform-specific files into each app. Deterministic: same input, same output.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Resvg } from "@resvg/resvg-js";
import opentype from "opentype.js";
import { C, appIconSvg, symbolBody } from "./geometry.mjs";

const require = createRequire(import.meta.url);
const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const out = (...p) => join(root, "assets", "branding", ...p);
const write = (path, data) => {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, data);
};
const png = (svg, width) => new Resvg(svg, { fitTo: { mode: "width", value: width }, font: { loadSystemFonts: false } }).render().asPng();

// ---------- Wordmark: Bricolage Grotesque Bold, outlined to paths ----------
const fontPath = join(dirname(require.resolve("@fontsource/bricolage-grotesque")), "files", "bricolage-grotesque-latin-700-normal.woff");
const fontBuf = readFileSync(fontPath);
const font = opentype.parse(fontBuf.buffer.slice(fontBuf.byteOffset, fontBuf.byteOffset + fontBuf.byteLength));
const FS = 100; // font size in wordmark units
const tracking = -0.02 * FS;

function wordmark(x, baseline, schoolFill, osFill) {
  let cursor = x;
  const parts = [];
  for (const [text, fill] of [
    ["School", schoolFill],
    ["OS", osFill],
  ]) {
    const glyphs = font.stringToGlyphs(text);
    let d = "";
    for (const g of glyphs) {
      d += g.getPath(cursor, baseline, FS).toPathData(2);
      cursor += (g.advanceWidth / font.unitsPerEm) * FS + tracking;
    }
    parts.push(`<path d="${d}" fill="${fill}"/>`);
  }
  return { svg: parts.join(""), width: cursor - x - tracking };
}

const capHeight = ((font.tables.os2.sCapHeight || 700) / font.unitsPerEm) * FS;

const variants = {
  light: { cell: C.chalk600, dot: C.marigold, text: C.ink900, os: C.chalk600, bg: null },
  dark: { cell: C.chalk300, dot: C.marigold, text: C.inkDarkText, os: C.chalk300, bg: null },
  mono: { cell: C.ink900, dot: C.ink900, text: C.ink900, os: C.ink900, bg: null },
  "mono-white": { cell: "#FFFFFF", dot: "#FFFFFF", text: "#FFFFFF", os: "#FFFFFF", bg: null },
};

function horizontal(v) {
  const sym = 112; // symbol box height
  const s = sym / 64;
  const gap = 26;
  const baseline = sym / 2 + capHeight / 2;
  const wm = wordmark(sym + gap, baseline, v.text, v.os);
  const w = Math.ceil(sym + gap + wm.width + 4);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${sym}" width="${w}" height="${sym}" role="img" aria-label="SchoolOS"><title>SchoolOS</title><g transform="scale(${s})">${symbolBody(v)}</g>${wm.svg}</svg>`;
}

function vertical(v) {
  const sym = 160;
  const s = sym / 64;
  const probe = wordmark(0, 0, "", "");
  const w = Math.ceil(Math.max(sym, probe.width) + 8);
  const baseline = sym + 28 + capHeight;
  const wm = wordmark((w - probe.width) / 2, baseline, v.text, v.os);
  const h = Math.ceil(baseline + 24);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="SchoolOS"><title>SchoolOS</title><g transform="translate(${(w - sym) / 2} 0) scale(${s})">${symbolBody(v)}</g>${wm.svg}</svg>`;
}

const symbolSvg = (v) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64" role="img" aria-label="SchoolOS"><title>SchoolOS</title>${symbolBody(v)}</svg>`;

const files = [];
const save = (rel, data) => {
  write(out(rel), data);
  files.push(rel);
};

// ---------- Logos ----------
save("logo/schoolos-symbol.svg", symbolSvg(variants.light));
for (const [name, v] of Object.entries(variants)) {
  save(`logo/schoolos-symbol-${name}.svg`, symbolSvg(v));
  const h = horizontal(v);
  const vert = vertical(v);
  save(`logo/schoolos-horizontal-${name}.svg`, h);
  save(`logo/schoolos-vertical-${name}.svg`, vert);
  save(`logo/png/schoolos-horizontal-${name}@2x.png`, png(h, 1200));
  save(`logo/png/schoolos-vertical-${name}@2x.png`, png(vert, 800));
  save(`logo/png/schoolos-symbol-${name}-512.png`, png(symbolSvg(v), 512));
}
// Primary logo = horizontal, light background.
save("logo/schoolos-logo.svg", horizontal(variants.light));

// ---------- App icons ----------
const iosIcon = appIconSvg({ size: 1024 });
save("app-icon/source/app-icon.svg", iosIcon);
save("app-icon/ios/AppIcon-1024.png", png(iosIcon, 1024));

// Full iOS AppIcon.appiconset (Xcode 14+ accepts a single 1024 universal image;
// the classic sizes are included for tooling that still expects them).
const iosSizes = [
  ["iphone", "20x20", [2, 3]],
  ["iphone", "29x29", [2, 3]],
  ["iphone", "40x40", [2, 3]],
  ["iphone", "60x60", [2, 3]],
  ["ipad", "20x20", [1, 2]],
  ["ipad", "29x29", [1, 2]],
  ["ipad", "40x40", [1, 2]],
  ["ipad", "76x76", [1, 2]],
  ["ipad", "83.5x83.5", [2]],
];
const images = [];
for (const [idiom, size, scales] of iosSizes) {
  for (const sc of scales) {
    const px = Math.round(Number.parseFloat(size) * sc);
    const filename = `Icon-${size.split("x")[0]}@${sc}x.png`;
    if (!images.some((i) => i.filename === filename)) save(`app-icon/ios/AppIcon.appiconset/${filename}`, png(iosIcon, px));
    images.push({ idiom, size, scale: `${sc}x`, filename });
  }
}
save("app-icon/ios/AppIcon.appiconset/Icon-1024.png", png(iosIcon, 1024));
images.push({ idiom: "ios-marketing", size: "1024x1024", scale: "1x", filename: "Icon-1024.png" });
save(
  "app-icon/ios/AppIcon.appiconset/Contents.json",
  `${JSON.stringify({ images, info: { version: 1, author: "schoolos-brand-tools" } }, null, 2)}\n`,
);

// Android adaptive icon: 108dp canvas, content inside the 66dp safe zone (61%).
const fg = appIconSvg({ size: 1024, transparent: true, glyphScale: 0.5 });
const bgSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024"><rect width="1024" height="1024" fill="${C.chalk700}"/></svg>`;
const mono = appIconSvg({ size: 1024, transparent: true, glyphScale: 0.5, cell: "#FFFFFF", dot: "#FFFFFF" });
save("app-icon/android/adaptive-foreground.svg", fg);
save("app-icon/android/adaptive-foreground-1024.png", png(fg, 1024));
save("app-icon/android/adaptive-background-1024.png", png(bgSvg, 1024));
save("app-icon/android/adaptive-monochrome-1024.png", png(mono, 1024));
save("app-icon/android/play-store-512.png", png(iosIcon, 512));
const densities = { mdpi: 1, hdpi: 1.5, xhdpi: 2, xxhdpi: 3, xxxhdpi: 4 };
const legacyRound = appIconSvg({ size: 1024, rounded: true, glyphScale: 0.56 }).replace(/rx="[\d.]+"/, 'rx="512"');
const legacySquare = appIconSvg({ size: 1024, rounded: true, glyphScale: 0.56 });
for (const [d, m] of Object.entries(densities)) {
  save(`app-icon/android/mipmap-${d}/ic_launcher.png`, png(legacySquare, 48 * m));
  save(`app-icon/android/mipmap-${d}/ic_launcher_round.png`, png(legacyRound, 48 * m));
  save(`app-icon/android/mipmap-${d}/ic_launcher_foreground.png`, png(fg, 108 * m));
  save(`app-icon/android/mipmap-${d}/ic_launcher_monochrome.png`, png(mono, 108 * m));
}

// ---------- Favicons & web ----------
const favRounded = appIconSvg({ size: 64, rounded: true, glyphScale: 0.66 });
save("favicon/favicon.svg", favRounded);
const icoSizes = [16, 32, 48];
const icoPngs = icoSizes.map((s) => png(appIconSvg({ size: 64, rounded: true, glyphScale: s <= 16 ? 0.74 : 0.66 }), s));
save("favicon/favicon.ico", ico(icoPngs, icoSizes));
save("favicon/apple-touch-icon.png", png(iosIcon, 180));
save("favicon/icon-192.png", png(appIconSvg({ size: 512, rounded: true }), 192));
save("favicon/icon-512.png", png(appIconSvg({ size: 512, rounded: true }), 512));
save("favicon/maskable-512.png", png(appIconSvg({ size: 512, glyphScale: 0.5 }), 512));

// Social preview 1200x630: logo + outlined tagline, register-ruled background.
function textPath(text, x, baseline, size, fill) {
  const d = font.getPath(text, x, baseline, size, { letterSpacing: -0.01 }).toPathData(2);
  return `<path d="${d}" fill="${fill}"/>`;
}
const ruled = Array.from(
  { length: 17 },
  (_, i) => `<line x1="0" x2="1200" y1="${36 + i * 32}" y2="${36 + i * 32}" stroke="${C.chalk600}" stroke-opacity="0.08"/>`,
).join("");
const og = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630"><rect width="1200" height="630" fill="${C.paper}"/>${ruled}<line x1="96" x2="96" y1="0" y2="630" stroke="#DC2626" stroke-opacity="0.18"/><g transform="translate(150 170) scale(1.15)">${horizontal(
  variants.light,
)
  .replace(/^<svg[^>]*>|<\/svg>$/g, "")
  .replace(
    /<title>.*?<\/title>/,
    "",
  )}</g>${textPath("The whole school day,", 152, 400, 58, C.ink900)}${textPath("in one calm place.", 152, 466, 58, C.chalk600)}<rect x="0" y="582" width="1200" height="48" fill="${C.chalk700}"/><circle cx="1104" cy="582" r="22" fill="${C.marigold}"/></svg>`;
save("social/og-image.svg", og);
save("social/og-image.png", png(og, 1200));

function ico(pngs, sizes) {
  const header = Buffer.alloc(6);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(pngs.length, 4);
  const dir = Buffer.alloc(16 * pngs.length);
  let offset = 6 + dir.length;
  pngs.forEach((buf, i) => {
    const s = sizes[i];
    dir.writeUInt8(s >= 256 ? 0 : s, i * 16);
    dir.writeUInt8(s >= 256 ? 0 : s, i * 16 + 1);
    dir.writeUInt16LE(1, i * 16 + 4);
    dir.writeUInt16LE(32, i * 16 + 6);
    dir.writeUInt32LE(buf.length, i * 16 + 8);
    dir.writeUInt32LE(offset, i * 16 + 12);
    offset += buf.length;
  });
  return Buffer.concat([header, dir, ...pngs]);
}

// ---------- Distribute into apps ----------
const copies = [
  ["favicon/favicon.ico", "apps/marketing/src/app/favicon.ico"],
  ["favicon/favicon.svg", "apps/marketing/src/app/icon.svg"],
  ["favicon/apple-touch-icon.png", "apps/marketing/src/app/apple-icon.png"],
  ["social/og-image.png", "apps/marketing/src/app/opengraph-image.png"],
  ["logo/schoolos-horizontal-light.svg", "apps/marketing/public/brand/schoolos-horizontal-light.svg"],
  ["favicon/favicon.ico", "apps/web/src/app/favicon.ico"],
  ["favicon/favicon.svg", "apps/web/src/app/icon.svg"],
  ["favicon/apple-touch-icon.png", "apps/web/src/app/apple-icon.png"],
  ["favicon/icon-192.png", "apps/web/public/icon-192.png"],
  ["favicon/icon-512.png", "apps/web/public/icon-512.png"],
  ["favicon/maskable-512.png", "apps/web/public/maskable-512.png"],
  ["app-icon/ios/AppIcon-1024.png", "apps/mobile/assets/images/icon.png"],
  ["app-icon/android/adaptive-foreground-1024.png", "apps/mobile/assets/images/adaptive-icon.png"],
  ["app-icon/android/adaptive-monochrome-1024.png", "apps/mobile/assets/images/adaptive-icon-monochrome.png"],
  ["logo/png/schoolos-symbol-light-512.png", "apps/mobile/assets/images/splash-icon.png"],
  ["favicon/icon-192.png", "apps/mobile/assets/images/favicon.png"],
];
for (const [from, to] of copies) {
  const dest = join(root, to);
  mkdirSync(dirname(dest), { recursive: true });
  copyFileSync(out(from), dest);
}

write(
  out("manifest.json"),
  `${JSON.stringify({ generatedBy: "scripts/brand/generate.mjs", files: files.sort(), distributedTo: copies.map(([, t]) => t) }, null, 2)}\n`,
);
console.log(`Generated ${files.length} brand files and copied ${copies.length} into apps.`);
