/**
 * SchoolOS design tokens — the single source of truth for web (CSS variables via
 * `css/tokens.css`) and mobile (imported directly as TypeScript).
 *
 * Palette concept: "Chalkboard & Marigold". A deep teal-green drawn from the
 * green chalkboards of Indian classrooms, a warm marigold accent, and warm
 * paper/ink neutrals. See docs/branding/BRAND_GUIDELINES.md.
 *
 * Do not hard-code colours in apps — use semantic tokens (`theme.light.*`).
 */

export const palette = {
  chalk: {
    50: "#EDF7F4",
    100: "#D2EDE6",
    200: "#A6DACD",
    300: "#71BFAD",
    400: "#41A08C",
    500: "#258470",
    600: "#1B6A5A",
    700: "#175647",
    800: "#15463B",
    900: "#123A31",
    950: "#08211C",
  },
  marigold: {
    50: "#FFF8E8",
    100: "#FEEBC2",
    200: "#FDD688",
    300: "#FBBD4D",
    400: "#F5A524",
    500: "#E08A0B",
    600: "#B86C06",
    700: "#8F5209",
    800: "#6E400D",
    900: "#5A3510",
  },
  ink: {
    0: "#FFFFFF",
    25: "#FBFAF7",
    50: "#F5F3EE",
    100: "#EBE8E0",
    200: "#DAD6CB",
    300: "#BDB8AB",
    400: "#9A9588",
    500: "#77736A",
    600: "#5B5850",
    700: "#45433D",
    800: "#2E2D29",
    900: "#1D1C1A",
    950: "#121211",
  },
  night: {
    900: "#0E1412",
    850: "#131A18",
    800: "#18201E",
    700: "#222C29",
    600: "#2E3A36",
  },
  green: { 50: "#ECFDF3", 600: "#16A34A", 700: "#15803D", 300: "#86EFAC" },
  red: { 50: "#FEF2F2", 600: "#DC2626", 700: "#B91C1C", 300: "#FCA5A5" },
  amber: { 50: "#FFFBEB", 600: "#D97706", 700: "#B45309", 300: "#FCD34D" },
  blue: { 50: "#EFF6FF", 600: "#2563EB", 700: "#1D4ED8", 300: "#93C5FD" },
} as const;

/** Semantic colour roles. Every role must exist in both themes. */
export type ColorRole =
  | "background"
  | "foreground"
  | "surface"
  | "surfaceRaised"
  | "surfaceSunken"
  | "muted"
  | "mutedForeground"
  | "border"
  | "borderStrong"
  | "input"
  | "ring"
  | "primary"
  | "primaryHover"
  | "primaryForeground"
  | "primarySoft"
  | "primarySoftForeground"
  | "accent"
  | "accentForeground"
  | "accentSoft"
  | "accentSoftForeground"
  | "success"
  | "successSoft"
  | "warning"
  | "warningSoft"
  | "danger"
  | "dangerSoft"
  | "dangerForeground"
  | "info"
  | "infoSoft";

export type ThemeColors = Record<ColorRole, string>;

const light: ThemeColors = {
  background: palette.ink[25],
  foreground: palette.ink[900],
  surface: palette.ink[0],
  surfaceRaised: palette.ink[0],
  surfaceSunken: palette.ink[50],
  muted: palette.ink[100],
  mutedForeground: palette.ink[600],
  border: palette.ink[200],
  borderStrong: palette.ink[300],
  input: palette.ink[300],
  ring: palette.chalk[500],
  primary: palette.chalk[600],
  primaryHover: palette.chalk[700],
  primaryForeground: palette.ink[0],
  primarySoft: palette.chalk[50],
  primarySoftForeground: palette.chalk[800],
  accent: palette.marigold[400],
  accentForeground: palette.ink[950],
  accentSoft: palette.marigold[50],
  accentSoftForeground: palette.marigold[800],
  success: palette.green[700],
  successSoft: palette.green[50],
  warning: palette.amber[700],
  warningSoft: palette.amber[50],
  danger: palette.red[700],
  dangerSoft: palette.red[50],
  dangerForeground: palette.ink[0],
  info: palette.blue[700],
  infoSoft: palette.blue[50],
};

const dark: ThemeColors = {
  background: palette.night[900],
  foreground: "#ECEFEA",
  surface: palette.night[850],
  surfaceRaised: palette.night[800],
  surfaceSunken: "#0A0F0D",
  muted: palette.night[700],
  mutedForeground: "#A6AFAA",
  border: palette.night[700],
  borderStrong: palette.night[600],
  input: palette.night[600],
  ring: palette.chalk[300],
  primary: palette.chalk[300],
  primaryHover: palette.chalk[200],
  primaryForeground: palette.chalk[950],
  primarySoft: "#14302A",
  primarySoftForeground: palette.chalk[200],
  accent: palette.marigold[300],
  accentForeground: palette.ink[950],
  accentSoft: "#33270F",
  accentSoftForeground: palette.marigold[200],
  success: palette.green[300],
  successSoft: "#0F2A1B",
  warning: palette.amber[300],
  warningSoft: "#2E2410",
  danger: palette.red[300],
  dangerSoft: "#341616",
  dangerForeground: palette.ink[950],
  info: palette.blue[300],
  infoSoft: "#13213D",
};

export const theme = { light, dark } as const;
export type ThemeName = keyof typeof theme;

/** 4-point spacing scale (values in px / dp). */
export const space = {
  0: 0,
  0.5: 2,
  1: 4,
  1.5: 6,
  2: 8,
  3: 12,
  4: 16,
  5: 20,
  6: 24,
  8: 32,
  10: 40,
  12: 48,
  16: 64,
  20: 80,
  24: 96,
} as const;

export const radius = {
  xs: 4,
  sm: 6,
  md: 10,
  lg: 14,
  xl: 20,
  full: 9999,
} as const;

/** Minimum interactive target. WCAG 2.2 2.5.8 requires 24px; we use 44/48 for touch. */
export const touchTarget = { web: 40, mobile: 48 } as const;

export const fontFamily = {
  /** Display & headings — characterful, used sparingly. */
  display: "Bricolage Grotesque",
  /** UI & body — open apertures, highly legible at small sizes. */
  sans: "Figtree",
  /** IDs, admission numbers, codes. */
  mono: "JetBrains Mono",
} as const;

/** Type scale: [fontSize, lineHeight] in px. Body is 16 on every platform. */
export const fontSize = {
  xs: [12, 16],
  sm: [14, 20],
  base: [16, 24],
  lg: [18, 28],
  xl: [20, 28],
  "2xl": [24, 32],
  "3xl": [30, 36],
  "4xl": [36, 42],
  "5xl": [48, 52],
  "6xl": [60, 64],
} as const satisfies Record<string, readonly [number, number]>;

export const fontWeight = {
  regular: "400",
  medium: "500",
  semibold: "600",
  bold: "700",
} as const;

export const motion = {
  duration: { instant: 80, fast: 140, base: 200, slow: 320 },
  easing: {
    standard: "cubic-bezier(0.2, 0, 0, 1)",
    enter: "cubic-bezier(0, 0, 0, 1)",
    exit: "cubic-bezier(0.3, 0, 1, 1)",
  },
} as const;

export const shadow = {
  sm: "0 1px 2px rgb(18 18 17 / 0.06)",
  md: "0 2px 8px -2px rgb(18 18 17 / 0.08), 0 1px 2px rgb(18 18 17 / 0.04)",
  lg: "0 12px 32px -8px rgb(18 18 17 / 0.14), 0 2px 6px rgb(18 18 17 / 0.05)",
} as const;

/** Attendance states map to semantic roles — colour is never the only signal (icons + labels too). */
export const attendanceStatus = {
  present: { role: "success", label: "Present", short: "P" },
  absent: { role: "danger", label: "Absent", short: "A" },
  late: { role: "warning", label: "Late", short: "L" },
  leave: { role: "info", label: "On leave", short: "LV" },
} as const satisfies Record<string, { role: ColorRole; label: string; short: string }>;

export const tokens = {
  palette,
  theme,
  space,
  radius,
  touchTarget,
  fontFamily,
  fontSize,
  fontWeight,
  motion,
  shadow,
  attendanceStatus,
} as const;

export default tokens;
