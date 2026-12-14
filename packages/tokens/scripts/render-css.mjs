import { fontSize, motion, radius, shadow, theme } from "../src/index.ts";

const kebab = (s) => s.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);

const block = (selector, colors) =>
  `${selector} {\n${Object.entries(colors)
    .map(([k, v]) => `  --${kebab(k)}: ${v};`)
    .join("\n")}\n}\n`;

export async function renderCss() {
  const statics = [
    ...Object.entries(radius).map(([k, v]) => `  --radius-${k}: ${v === 9999 ? "9999px" : `${v}px`};`),
    ...Object.entries(shadow).map(([k, v]) => `  --shadow-${k}: ${v};`),
    ...Object.entries(motion.duration).map(([k, v]) => `  --duration-${k}: ${v}ms;`),
    ...Object.entries(motion.easing).map(([k, v]) => `  --ease-${k}: ${v};`),
    ...Object.entries(fontSize).map(([k, [size, lh]]) => `  --text-${k}: ${size / 16}rem;\n  --text-${k}--line-height: ${lh / 16}rem;`),
  ].join("\n");

  return [
    "/* AUTO-GENERATED from packages/tokens/src/index.ts — do not edit by hand. */",
    "/* Regenerate: pnpm --filter @schoolos/tokens generate */",
    "",
    block(":root", theme.light).replace("}\n", `  color-scheme: light;\n}\n`),
    block(':root[data-theme="dark"], .dark', theme.dark).replace("}\n", `  color-scheme: dark;\n}\n`),
    `:root {\n${statics}\n}\n`,
  ].join("\n");
}
