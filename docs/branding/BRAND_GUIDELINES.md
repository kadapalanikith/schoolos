# SchoolOS Brand Guidelines

**Version 1.0 (P0)** · Source of truth for code: `packages/tokens/src/index.ts` · Asset generator: `scripts/brand/generate.mjs`

## 1. Brand idea

**"The whole school day, in one calm place."**

SchoolOS is calm, capable and honest. It should feel like a well-run school office: organised, warm and unhurried. It should never feel like a game or an advertisement. The identity borrows from the physical texture of Indian schools: the green chalkboard, the ruled attendance register, and marigold.

Voice: plain, kind and specific. Write for a busy teacher reading on a phone in a noisy corridor. Prefer verbs and numbers to adjectives. Never overstate. If something is not built yet, say so.

## 2. Logo

### The Day Grid symbol

Three rounded cells (the timetable, the register, the system) and one marigold circle (the individual learner, "present"). The symbol says that the system exists to serve each child.

- Built on a 64-unit grid: cells are 24 × 24 with radius 7 and a 4-unit gutter; the circle has radius 12.5 and centre (46, 18).
- The circle is always marigold `#F5A524`, except in single-colour reproduction.
- Minimum size: 16 px (favicon) or 6 mm in print. Below 24 px, use the boxed app-icon version.

### Lockups

| File | Use |
|---|---|
| `logo/schoolos-logo.svg` | **Primary logo** (horizontal, light background) |
| `logo/schoolos-horizontal-{light,dark,mono,mono-white}.svg` | Headers, documents, footers |
| `logo/schoolos-vertical-{light,dark,mono,mono-white}.svg` | Splash screens, square placements, print |
| `logo/schoolos-symbol-{light,dark,mono,mono-white}.svg` | Avatars, social, small spaces |
| `logo/png/*` | Raster exports (@2x) for tools that cannot use SVG |

**Wordmark:** "School" in ink and "OS" in chalk green, set in Bricolage Grotesque Bold with −2% tracking, **outlined to paths** so it never depends on installed fonts.

**Clear space:** at least the height of one grid cell (24/64 of the symbol height) on all sides.

**Don't:** recolour the circle, rotate or skew, add shadows or gradients, rearrange the cells, put the light logo on busy photos, or use a graduation cap alongside it.

## 3. Colour

### Core palette

| Name | Hex | Use |
|---|---|---|
| Chalk 600 (primary) | `#1B6A5A` | Primary actions, links, active navigation (light theme) |
| Chalk 700 | `#175647` | Hover, app icon background, brand bands |
| Chalk 300 | `#71BFAD` | Primary in dark theme |
| Marigold 400 (accent) | `#F5A524` | The circle, highlights, step numbers. Always with ink text |
| Ink 900 | `#1D1C1A` | Body text (light theme) |
| Paper (Ink 25) | `#FBFAF7` | Page background (light theme) |
| Night 900 | `#0E1412` | Page background (dark theme) |

Full 11-step scales (chalk, marigold, ink) and all semantic roles live in `packages/tokens`. **Always use semantic roles** (`primary`, `surface`, `muted-foreground`, …), never raw hex values, in product code.

### Status colours

Success (green), warning (amber), danger (red) and info (blue) are distinct from the brand green and marigold. Attendance maps Present → success, Absent → danger, Late → warning and On leave → info. Each always appears with an icon and a label.

### Accessibility

Every text/background semantic pair meets WCAG 2.2 AA in both themes. This is enforced by `packages/tokens/test/tokens.test.ts`. Marigold is never used for text on light backgrounds; use `accent-soft-foreground` (`#6E400D`) instead.

## 4. Typography

| Role | Typeface | Notes |
|---|---|---|
| Display and headings | **Bricolage Grotesque** (OFL) | Characterful; used only for headings and the wordmark. Tracking −1 to −3.5% at large sizes |
| Interface and body | **Figtree** (OFL) | Open apertures, legible at small sizes. Body is 16 px with a 24 px line height |
| Identifiers | **JetBrains Mono** (OFL) | Admission numbers, receipt numbers, codes |
| Telugu and other scripts | **Noto Sans Telugu / Noto Sans** (fallback) | Until full localisation (P3) |

Type scale (px): 12 · 14 · 16 · 18 · 20 · 24 · 30 · 36 · 48 · 60.

## 5. Iconography and imagery

- Icons: **Lucide** with a 2 px stroke and rounded joins. They are always paired with a label in navigation.
- No stock photos of children. Show the product (real or clearly labelled previews) and simple geometric illustration using the Day Grid shapes.
- Never show real student data in marketing. Use clearly fictional sample names.

## 6. Motion

Purposeful and short: 140–320 ms with `cubic-bezier(0.2, 0, 0, 1)`. Motion explains a change (a panel appearing, a status updating); it never decorates. `prefers-reduced-motion` disables animation globally.

## 7. App icons and favicons

| Asset | Location | Spec |
|---|---|---|
| iOS App Store icon | `app-icon/ios/AppIcon-1024.png` | 1024², opaque, full-bleed (iOS applies the mask) |
| iOS asset catalogue | `app-icon/ios/AppIcon.appiconset/` | All legacy sizes plus `Contents.json` |
| Android adaptive foreground | `app-icon/android/adaptive-foreground-1024.png` | Glyph inside the 66/108 safe zone (verified by test) |
| Android adaptive background | `#175647` (solid) / `adaptive-background-1024.png` | |
| Android themed (monochrome) | `app-icon/android/adaptive-monochrome-1024.png` | Android 13+ themed icons |
| Android legacy mipmaps | `app-icon/android/mipmap-{mdpi…xxxhdpi}/` | `ic_launcher`, `_round`, `_foreground`, `_monochrome` |
| Play Store | `app-icon/android/play-store-512.png` | 512² |
| Favicon | `favicon/favicon.ico` (16/32/48), `favicon.svg` | Boxed symbol for contrast on any tab colour |
| PWA | `favicon/icon-192.png`, `icon-512.png`, `maskable-512.png` | |
| Apple touch | `favicon/apple-touch-icon.png` | 180² |
| Social preview | `social/og-image.png` | 1200 × 630 |

**Regenerate everything:** `pnpm brand:generate`. **Verify:** `pnpm --filter @schoolos/brand-tools test` (17 checks covering dimensions, ICO structure, iOS opacity, the Android safe zone and accessible names). The generator also copies platform files into `apps/marketing`, `apps/web` and `apps/mobile`.

## 8. Design rationale record

- **Why not a graduation cap?** It is the most common education logo and says "university", not "school operations". The Day Grid is ownable and works at favicon size.
- **Why green when "success" is also green?** The brand green is a deep blue-leaning teal (`#1B6A5A`); success is a brighter leaf green (`#15803D`) and always carries a check icon. They are never adjacent without labels.
- **How the assets were made:** no AI image generation skill was available in this environment. Every asset is deterministic vector geometry, rasterised with resvg, so it is reproducible, lossless and easy to refine.
