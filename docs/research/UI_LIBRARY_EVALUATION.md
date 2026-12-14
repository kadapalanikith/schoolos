# SchoolOS UI Library Evaluation

Status: Research baseline, v1 (2026-12-14)
Method: Latest versions and publish dates came from the npm registry (`registry.npmjs.org`, queried 2026-12-14). Star counts and last-push dates came from the GitHub REST API on the same day. Compatibility claims come from official changelogs and docs (see `RESEARCH_REFERENCES.md`). Star counts change daily and are snapshots only.

## 1. Platform baseline (verified 2026-12-14)

| Platform | Latest stable | Notes |
|---|---|---|
| Next.js | **16.5.1** (2026-12-07) | Next 16 shipped 2025-10-21. Turbopack is the default, the React Compiler is stable, and 16.4 adds React 19.3 features |
| React | **19.3.1** (2026-10-14) | |
| Expo SDK | **58** (`expo@58.1.3`, SDK released 2026-10-15) | Ships React Native **0.88.2**, React **19.3.0**, `react-native-reanimated` **4.7.1** + `react-native-worklets` 0.13.0, `react-native-svg` 15.16.0, `expo-router` ~58.1.0 (from `bundledNativeModules.json`) |
| React Native (upstream) | 0.89.0 (2026-12-09) | Newer than Expo's pinned 0.88. **Use the Expo-pinned version** |
| Tailwind CSS | **4.3.5** (2026-11-06) | v4 targets Chrome 111+, Safari 16.4+, Firefox 128+ |

**Implication for Indian Android users.** Tailwind v4's baseline (Chrome 111, March 2023) is met by any Android device running an auto-updating Chrome or WebView. Devices stuck on very old WebViews (for example in-app browsers on unpatched phones) may render degraded styles. Since v4.1, many `@property`-dependent utilities degrade more gracefully. **Mitigation:** the parent and student web surfaces must be usable (if plainer) without `color-mix()` and `@property`, and we test on a low-end reference device. This is a risk to monitor, not a blocker.

## 2. Evaluation criteria

1. **Compatibility**: React 19, Next 16 App Router (RSC), Expo SDK 58 / RN 0.88 (New Architecture).
2. **Maintenance**: recent release, commit activity, bus factor.
3. **Accessibility**: WAI-ARIA patterns, keyboard and focus management, screen-reader support, RN accessibility props.
4. **License**: OSI-approved and permissive (MIT, ISC, Apache-2.0). No paid or restrictive templates in the repo.
5. **Bundle size and performance**: tree-shakable, RSC-friendly, low runtime on low-end Android.
6. **React Native support**.
7. **Duplication risk**: two libraries doing the same job (two primitive layers, two animation libraries, two icon sets).

## 3. Candidates

### 3.1 UI/UX Pro Max skill (`nextlevelbuilder/ui-ux-pro-max-skill`)
- **What it is.** An AI-agent "skill" (Claude Code, Cursor, Copilot and others), not a runtime library. It ships a searchable design knowledge base: ~80 styles, 194 palettes, 74 font pairings, 141 UX guidelines, 22 stacks, a "Design System Generator", and a pre-delivery checklist covering 4.5:1 contrast, visible focus, and reduced motion. The search runs through local Python 3 scripts that use only the standard library and make no network calls, according to the README.
- **Maintenance and license.** MIT. ~163k GitHub stars per the API, last push 2026-12-13. Star snapshots on third-party sites vary widely (22k to 130k), so treat popularity as noisy.
- **Assessment.** Useful as a **design-time reference for agents and designers**. It is not a dependency and not a source of truth. Its generic style catalogue (glassmorphism, bento, neo-brutalism and so on) is aimed at landing pages and SaaS marketing. It can push toward trend-driven visuals that conflict with our low-literacy, low-bandwidth rules. Its Python scripts are local code execution, so review them before installing them into developer machines or CI.
- **Verdict.** **Optional dev-time advisory tool.** Any output must be checked against `UX_RESEARCH.md` and the SchoolOS token set. It is never committed into `apps/` or `packages/`, and is not run in CI.

### 3.2 shadcn/ui (CLI `shadcn@4.24.1`, repo ~130.6k stars, MIT, pushed 2026-12-10)
- **Model.** A code-distribution model: components are copied into the repo and owned there, built on Tailwind plus a primitive layer plus `class-variance-authority`. Fits the "own the code" goal and avoids a runtime UI-kit dependency.
- **Important 2026 change.** Since **July 2026 shadcn defaults new projects to Base UI**, and docs open on the Base UI tab. **Radix is not deprecated.** The changelog commits to shipping every update and new component on both, except components that exist only in Base UI. Pass `-b radix` to `shadcn init` to use Radix. React Aria was added as a third selectable base in July 2026. In February 2026 the Radix style moved to the unified `radix-ui` package.
- **Accessibility.** Inherited from the chosen primitive layer. Styling choices (focus rings, target sizes) are ours and must meet `UX_RESEARCH.md` G1/G9.
- **Verdict.** **Adopt the pattern** (components owned in-repo under `packages/ui-web`).

### 3.3 Radix UI Primitives (`radix-ui@1.8.4`, 2026-12-07; repo ~19.8k stars, MIT, pushed 2026-12-13)
- Maintained by WorkOS, with active releases (December 2026). Strong WAI-ARIA coverage, and the most-used primitive layer in the shadcn ecosystem with a large body of community examples. Unstyled, tree-shakable per component, React 19 compatible.
- **Risk.** It is no longer shadcn's default, so newer shadcn blocks and examples will appear first or only for Base UI. A few components exist only in Base UI.

### 3.4 Base UI (`@base-ui/react@1.9.0`, 2026-10-09; repo `mui/base-ui` ~11.6k stars, MIT, pushed 2026-12-14)
- Built by the MUI team together with original Radix and Floating UI authors. Stable 1.x line (shadcn cited 1.6.0 and over 6M weekly downloads when switching defaults). Peer deps are `react ^17 || ^18 || ^19`. Very active commit history.
- Unstyled, accessible, and render-prop and `className`-function friendly. **It is now the shadcn default.**
- Note the package rename: `@base-ui-components/react` (last 1.0.0-rc.0, 2025-12) has become `@base-ui/react`. Use the new name only.

### 3.5 React Aria Components (`react-aria-components@1.23.0`, Adobe, Apache-2.0)
- The strongest accessibility and i18n engineering of the three (deep internationalization, locale-aware date and number handling), and now a selectable shadcn base. Heavier and more opinionated API.
- **Verdict.** Not chosen as the primary layer, to avoid duplication. `@internationalized/date` could be considered for Telugu date formatting without adopting RAC components.

### 3.6 Aceternity UI
- No public open-source repo was found (the GitHub `aceternity/ui` lookup returned 404). Free components are copy-paste snippets. "Pro" and "All-Access" are paid one-time licences ($169-$199), and the licence page says the agreement is with each item's author and that some items carry third-party licence terms.
- Heavy reliance on large animated effects (3D cards, spotlight, parallax) built on Motion. These are costly on low-end Android and often lack reduced-motion handling.
- **Verdict.** **Rejected as a dependency and as a code source.** At most a visual-inspiration reference for marketing pages. **No copying of code**, because of licence ambiguity and performance concerns.

### 3.7 Magic UI (`magicuidesign/magicui`, ~24.2k stars, MIT, pushed 2026-12-11)
- MIT-licensed open-source animated components (shadcn-registry compatible) plus a separate paid "Pro" licence for templates. Marketing-oriented (marquees, particles, animated beams), with a Motion dependency.
- **Verdict.** **Not installed.** The open-source code is MIT, so selective reuse would be legal with attribution. However, our policy is to write marketing effects ourselves on Motion with reduced-motion handling, to keep the code consistent and budgets predictable. Inspiration only.

### 3.8 Motion (motion.dev) (`motion@15.0.2`, 2026-12-08; repo ~36.4k stars, MIT)
- The successor package to Framer Motion (`framer-motion` is published in lockstep at the same version). Peer deps are `react ^18 || ^19`. Has official reduced-motion support (`MotionConfig reducedMotion="user"`, `useReducedMotion`).
- Adds meaningful client JS. Components using it must be Client Components, which matters for RSC-heavy pages.
- **Verdict.** **Adopt narrowly**: marketing site only, imported via `motion/react` (or `motion/react-m` + `LazyMotion` to minimize bundle), wrapped in `MotionConfig reducedMotion="user"`. **Not** used in product app routes, where CSS transitions (Tailwind `transition-*`, `motion-safe:` and `motion-reduce:` variants) suffice.

### 3.9 Lucide (`lucide-react@1.91.0` and `lucide-react-native@1.91.0`, 2026-12-12; repo ~26.5k stars, ISC, with Feather-derived icons under MIT)
- Same icon set and names on web and native, which is ideal for a shared vocabulary of icons. Tree-shakable per-icon ESM. `lucide-react` peers include React 19. `lucide-react-native` renders through `react-native-svg` (Expo SDK 58 pins 15.16.0).
- **Verdict.** **Adopt both.** Import icons individually (never `import * as`). Icons always carry text labels (UX rule G3).

### 3.10 Tailwind CSS v4 (`tailwindcss@4.3.5`; repo ~99.2k stars, MIT)
- CSS-first config (`@theme`), Oxide engine, native cascade layers. Generated tokens from the shared design-token package can be emitted as CSS variables and consumed in `@theme`.
- **Verdict.** **Adopt** for web. See the browser-baseline note in section 1.

### 3.11 class-variance-authority (`class-variance-authority@0.7.1`, last npm release 2024-11-26; Apache-2.0)
- Tiny and stable, and used by shadcn. **Maintenance observation:** there has been no stable npm release in over two years. The author is developing v1 under a new package name, `cva` (`1.0.0-beta.12`), and the repo was pushed 2026-12-14. The alternative `tailwind-variants@4.1.0` (MIT) is active.
- **Verdict.** **Adopt `class-variance-authority` 0.7.1** with `tailwind-merge@3.7.3` and `clsx`, as shadcn components expect. The API surface is small and frozen, so the risk is low. Re-evaluate when `cva@1` goes stable.

### 3.12 NativeWind (`nativewind@4.2.7` stable, 2026-09-14; v5 at `5.0.0-rc.2`; repo ~8.1k stars, MIT)
- Tailwind classes compiled to RN styles. v4 targets Tailwind v3. **v5, which targets Tailwind v4, is still a release candidate.** An alternative, `uniwind@1.14.1` (~1.8k stars), is a newer Tailwind v4-for-RN engine.
- Adds Babel/Metro config complexity and an extra layer to debug on the New Architecture. The ecosystem is mid-transition (v4 to v5, Uniwind emerging).
- **Verdict.** **Deferred.** Revisit once NativeWind v5 (or Uniwind) is stable on Expo SDK 58 or later. Shared tokens let us switch later without redesign.

### 3.13 Tamagui (`tamagui@3.3.3`, 2026-11-13; repo ~14.3k stars, MIT)
- Universal (web plus native) styling and UI kit with an optimizing compiler. Powerful, but it would be a **second** web styling system alongside Tailwind/shadcn. The compiler adds build complexity, and the bus factor is concentrated.
- **Verdict.** **Rejected.** High duplication risk with the web stack, and the complexity is not justified for our UI surface.

### 3.14 React Native Reusables (`founded-labs/react-native-reusables`, ~8.8k stars, MIT, pushed 2026-11-17; primitives `@rn-primitives/*` 1.5.2, 2026-07)
- A shadcn-style copy-paste component set for RN on `@rn-primitives`, **requiring NativeWind (or Uniwind)**. Good conceptual fit (owned code), but it inherits the NativeWind decision. Primitive packages saw their last release in July 2026.
- **Verdict.** **Deferred together with NativeWind.** It is the leading candidate if we later adopt Tailwind-on-native. Until then, use as a reference for component APIs and accessibility props.

### 3.15 Gluestack UI (`@gluestack-ui/core@5.0.18`, 2026-12-13; repo ~5.4k stars; npm MIT, though the repo licence field is unset)
- Universal components (v2 and later are copy-paste on NativeWind). The project has gone through several major re-architectures (themed to v2 to v3 to core v5). The older `@gluestack-ui/themed` has been stale since 2025-04.
- **Verdict.** **Rejected.** Churn history, NativeWind dependency, and overlap with our in-repo approach.

### 3.16 react-native-reanimated (Expo SDK 58 pins `4.7.1` with `react-native-worklets 0.13.0`; latest 4.8.1; Software Mansion, MIT, ~11.1k stars)
- The de facto RN animation engine (UI-thread worklets). Reanimated 4 requires the New Architecture. It is already used transitively by common Expo libraries (gesture and navigation transitions).
- **Verdict.** **Adopt only at the Expo-pinned version** (`npx expo install`). Do not write custom Reanimated animations in v1 except where a library needs them. Respect `AccessibilityInfo.isReduceMotionEnabled()` / `useReducedMotion()`.

### 3.17 Other options considered
- **react-native-unistyles@3.9.1** (MIT): a high-performance StyleSheet superset with themes and breakpoints. A credible next step if plain `StyleSheet` plus tokens becomes painful, and lower-risk than NativeWind. **Watch list.**
- **Expo built-ins** (`expo-image` for caching and placeholders, `expo-sqlite` for the offline queue, `expo-localization`): adopt. Not UI kits, but central to performance and i18n.
- **MUI / Chakra / Mantine** (web kits): not evaluated in depth. They are runtime-styled kits that would duplicate Tailwind and conflict with the owned-code model.

## 4. Comparison summary

| Library | Version (2026-12-14) | License | React 19 / Next 16 | Expo 58 / RN | Maintenance | A11y | Decision |
|---|---|---|---|---|---|---|---|
| Tailwind CSS | 4.3.5 | MIT | Yes | n/a | Very active | n/a (our job) | **Adopt (web)** |
| shadcn/ui (pattern + CLI) | 4.24.1 | MIT | Yes | No | Very active | Via primitives | **Adopt pattern** |
| Base UI | 1.9.0 | MIT | Yes | No | Very active | Strong | **Adopt (primitive layer)**, see section 5 |
| Radix (`radix-ui`) | 1.8.4 | MIT | Yes | No | Active | Strong | Acceptable alternative, do not mix |
| React Aria Components | 1.23.0 | Apache-2.0 | Yes | No | Very active | Excellent | Not chosen (duplication) |
| class-variance-authority | 0.7.1 | Apache-2.0 | Yes | Works (pure TS) | Stable/frozen | n/a | **Adopt** |
| tailwind-merge | 3.7.3 | MIT | Yes | n/a | Active | n/a | **Adopt** |
| Motion | 15.0.2 | MIT | Yes (client only) | No (web) | Very active | Reduced-motion API | **Adopt: marketing only** |
| lucide-react / -native | 1.91.0 | ISC | Yes | Yes (via react-native-svg) | Very active | Labels needed | **Adopt** |
| Aceternity UI | n/a (snippets/paid) | Custom/paid | Yes | No | Unknown | Weak | **Reject** |
| Magic UI | n/a (registry) | MIT (+ paid Pro) | Yes | No | Active | Varies | **Reject as dep; inspiration** |
| NativeWind | 4.2.7 (v5 RC) | MIT | n/a | v4 yes; v5 RC | Active, in transition | n/a | **Defer** |
| Uniwind | 1.14.1 | MIT | n/a | Yes | New, active | n/a | Watch |
| Tamagui | 3.3.3 | MIT | Yes | Yes | Active | Moderate | **Reject** |
| RN Reusables | rn-primitives 1.5.2 | MIT | n/a | Yes (needs NativeWind) | Active | Good | **Defer** |
| Gluestack UI | core 5.0.18 | MIT (npm) | Yes | Yes | Active, high churn | Moderate | **Reject** |
| react-native-reanimated | 4.7.1 (Expo pin) | MIT | n/a | Yes | Very active | Reduced-motion API | **Adopt via Expo only** |
| react-native-unistyles | 3.9.1 | MIT | n/a | Yes | Active | n/a | Watch |
| UI/UX Pro Max skill | repo main | MIT | n/a (agent tool) | n/a | Very active | Checklist | **Optional dev tool** |

## 5. Recommended stack

### Web (`apps/web`, `packages/ui-web`)
- `next@16.5.x`, `react@19.3.x`
- `tailwindcss@4.3.x` with tokens imported from `packages/design-tokens` into `@theme`
- shadcn/ui **pattern**: components generated with `shadcn@4.x` and owned in `packages/ui-web`
- **Primitive layer: exactly one.** See the challenge below.
- `class-variance-authority@0.7.1` + `tailwind-merge@3.x` + `clsx`
- `lucide-react@1.x` (per-icon imports)
- `motion@15.x`: marketing routes only, inside `MotionConfig reducedMotion="user"` with `LazyMotion`. Product routes use CSS transitions with `motion-safe:` / `motion-reduce:`.

### Mobile (`apps/mobile`)
- Expo SDK 58 (RN 0.88.2, React 19.3.0), Expo Router
- React Native `StyleSheet` + `packages/design-tokens` (TS constants: colour, spacing on a 4dp scale, radii, type scale including Telugu line-heights, and touch-target minimums of 48dp)
- `lucide-react-native@1.x` + `react-native-svg` (Expo-pinned)
- `react-native-reanimated` / `react-native-worklets` **only at Expo-pinned versions**, through `npx expo install`, with no custom animation work in v1
- `expo-image`, `expo-sqlite` (offline outbox), `expo-localization`

### Shared
- `packages/design-tokens`: a single source (JSON/TS) that emits CSS variables for Tailwind `@theme` and TS objects for RN. Contrast pairs are validated in CI.

### Challenge to the intended choice: Radix vs Base UI
The intended stack names **Radix** as the primitive layer. Evidence from 2026 cuts both ways:
- **For switching to Base UI:** shadcn made Base UI the **default in July 2026**, its docs lead with Base UI, some new components are Base UI-only, and Base UI is very actively developed (1.9.0, commits daily). For a **greenfield** codebase that will repeatedly pull components from the shadcn registry, matching upstream's default lowers long-term friction.
- **For keeping Radix:** Radix is **not deprecated**. It released `radix-ui@1.8.4` on 2026-12-07, shadcn commits to shipping both, it has a larger installed base, and the shadcn team still runs Radix in production.

**Recommendation:** start the web UI package on **Base UI** (`npx shadcn init`, default base). Radix is an acceptable, low-risk alternative if the team already has Radix experience. Either way, **never install both**, and record the decision in an ADR under `docs/decisions/`. This is the only substantive deviation from the intended stack. Everything else in the intended choice is supported by the evidence.

## 6. Explicitly rejected (and why)

| Rejected | Why |
|---|---|
| **Aceternity UI** (as dependency or copied code) | No public OSS repo. Paid and per-author licence terms make provenance ambiguous. Heavy effects hurt low-end Android and often ignore reduced motion. Inspiration only. |
| **Magic UI** (as dependency) | Marketing-only effects. Adds Motion-heavy client code. We write our few effects ourselves for consistency and to control the bundle. MIT code may be studied, but not bulk-copied. |
| **Tamagui** | A second styling system that duplicates Tailwind on web. Compiler complexity. Not needed for our UI scope. |
| **Gluestack UI** | Repeated major re-architectures (churn). Depends on NativeWind. Overlaps with the in-repo component approach. |
| **NativeWind / RN Reusables / Uniwind (for now)** | The Tailwind-v4-on-native path is still at RC (NativeWind v5) or very new (Uniwind). Extra Babel/Metro layer. Revisit after v5 is stable. Tokens keep the switch cheap. |
| **Both Radix and Base UI** (or adding React Aria Components) | Duplicate primitive layers mean inconsistent behaviour and a larger bundle. |
| **Motion in product app routes** | Client JS cost on low-end devices. CSS transitions suffice. Product UX rule G9 limits animation. |
| **Custom Reanimated work in v1** | Not needed for the core jobs. Keep it to the Expo-managed version used by libraries. |
| **UI/UX Pro Max as a source of truth or CI step** | A trend-oriented style catalogue that runs local Python. Advisory only, and outputs are checked against UX_RESEARCH.md. |
| **MUI / Chakra / Mantine** | Runtime-styled kits that duplicate Tailwind and conflict with the owned-code model. |

## 7. Re-evaluation triggers
- NativeWind v5 or Uniwind reaches stable on the current Expo SDK, prompting a re-run of the mobile styling evaluation.
- `cva@1.0.0` stable, prompting migration from `class-variance-authority`.
- Expo SDK 59 release, prompting a bump of pinned RN, Reanimated, and SVG versions via `npx expo install --fix`.
- Any primitive-layer deprecation notice from shadcn, WorkOS (Radix), or MUI (Base UI).
