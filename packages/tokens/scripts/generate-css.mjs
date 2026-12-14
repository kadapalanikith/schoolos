// Generates css/tokens.css from src/index.ts. Run: pnpm --filter @schoolos/tokens generate
// Node >= 23.6 strips TypeScript types natively, so no build step is needed.
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { renderCss } from "./render-css.mjs";

const out = fileURLToPath(new URL("../css/tokens.css", import.meta.url));
writeFileSync(out, await renderCss());
console.log(`wrote ${out}`);
