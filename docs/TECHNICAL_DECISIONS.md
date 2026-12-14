# Technical Decisions

Lightweight ADR log. Each entry records context, decision, alternatives and consequences. New ADRs are appended; superseded ones are marked, not deleted.

---

## TD-001: Monorepo with pnpm workspaces; Python managed separately with uv
**Status:** Accepted (P0)
**Decision:** One repository. JS/TS apps and packages use pnpm workspaces. `apps/api` is a uv project with its own `pyproject.toml` and `uv.lock`.
**Alternatives:** Turborepo or Nx (extra tooling; plain `pnpm -r` is enough at this size, and Turborepo can be added later for caching); Poetry (slower, less standard for new projects).
**Consequences:** Root scripts orchestrate JS; Python commands run inside `apps/api`. CI has separate JS and API jobs.

## TD-002: Shared-schema multi-tenancy with PostgreSQL Row-Level Security
**Status:** Accepted and implemented (P0)
**Decision:** Each tenant row carries `school_id`. The API sets a transaction-local `app.current_school_id`; RLS policies (`ENABLE` + `FORCE`, `USING` + `WITH CHECK`) enforce isolation. The app connects as a non-owner `NOBYPASSRLS` role.
**Alternatives:** schema-per-tenant (migration fan-out across thousands of schools); database-per-tenant (cost and operational load); application-only filtering (a single missed `WHERE` leaks data).
**Consequences:** Defence in depth; every tenant table needs a policy and a test; platform-wide queries need explicit, audited paths. Verified by 5 integration tests against real PostgreSQL.

## TD-003: Next.js App Router + Tailwind CSS v4 for marketing and web
**Status:** Accepted (P0)
**Decision:** Next.js 16.5 with Turbopack, React 19, Tailwind v4 (CSS-first `@theme`). Separate apps for marketing (static, SEO) and the authenticated product (noindex, different security posture and release cadence).
**Consequences:** Tailwind v4 needs modern engines (Chrome 111+). Very old Android WebViews may degrade, so test on low-end devices in P2.

## TD-004: Expo SDK 58 with Expo Router; pnpm `nodeLinker: hoisted`
**Status:** Accepted (P0)
**Decision:** Expo (managed workflow, CNG), Expo Router, React Native 0.88. pnpm uses a hoisted `node_modules` so Metro and native autolinking resolve reliably. A pnpm override pins `react`/`react-dom` 19.3.0 (the version Expo SDK 58 requires) across the repo so there is exactly one React.
**Consequences:** Expo doctor passes 20/20. When upgrading React on web, Expo's pinned version must be followed.

## TD-005: Radix primitives for web components (shadcn/ui pattern, owned in-repo)
**Status:** Accepted (P0); review in P2
**Context:** shadcn/ui moved its default primitives to Base UI in mid-2026; Radix is still maintained (release 2026-12-07).
**Decision:** Keep Radix via the unified `radix-ui` package; components live in `packages/ui`, so a later move to Base UI is contained.
**Alternatives:** Base UI (newer default, smaller community track record for our needs); MUI or Chakra (heavier, harder to give a distinctive identity).

## TD-006: No Aceternity UI / Magic UI / Motion dependency in P0
**Status:** Accepted (P0)
**Decision:** CSS keyframes and transitions cover current motion needs (pop-in, fade, shimmer) and respect `prefers-reduced-motion` globally. Effect-heavy component collections conflict with the "calm" brand and low-end device budgets.
**Revisit:** if choreographed transitions are needed, add `motion` to the marketing app only.

## TD-007: Mobile styling with StyleSheet + shared tokens (no NativeWind yet)
**Status:** Accepted (P0)
**Decision:** `@schoolos/tokens` exports TypeScript values consumed directly by React Native `StyleSheet`. NativeWind's Tailwind v4 version (v5) is still a release candidate.
**Consequences:** Some duplication of component styling between web (Tailwind classes) and mobile (StyleSheet); tokens keep values identical.

## TD-008: Tokens as TypeScript source of truth, CSS generated and checked
**Status:** Accepted and implemented (P0)
**Decision:** `packages/tokens/src/index.ts` is canonical; `css/tokens.css` is generated and committed; a test fails if it is stale or if any semantic colour pair falls below WCAG AA.

## TD-009: ESLint + Prettier instead of Biome
**Status:** Accepted (P0); supersedes the initial Biome choice
**Context:** Biome was first chosen for speed. On the primary development machine, Windows Application Control blocks unsigned native executables (`biome.exe`), so Biome cannot run locally.
**Decision:** ESLint 9 flat config (typescript-eslint, react-hooks, jsx-a11y, @next/next core-web-vitals) plus Prettier, all pure JavaScript. ESLint 9 rather than 10 because `eslint-plugin-jsx-a11y` does not yet declare ESLint 10 support.
**Consequences:** Slower than Biome, but adds Next.js- and a11y-specific rules. `pnpm lint` runs both with `--max-warnings=0`.

## TD-010: TypeScript 6.0 (not 7.0)
**Status:** Accepted (P0)
**Context:** `typescript@latest` resolved to 7.0 (the native Go port), which has no JS compiler API yet. Next.js and Expo tooling depend on that API, and its native binary would also be blocked by Application Control on the dev machine.
**Decision:** Pin `typescript ~6.0.3` everywhere; revisit when the frameworks support TS 7.

## TD-011: FastAPI + SQLAlchemy 2 async + asyncpg + Alembic; stdlib JSON logging
**Status:** Accepted (P0)
**Decision:** Async stack end to end. Structured logging uses a small stdlib JSON formatter (no extra dependency) with request-ID context and sensitive-key redaction. A single error envelope across the API.
**Consequences:** Alembic env uses the async engine; migrations run as the owner role (`SCHOOLOS_MIGRATION_DATABASE_URL`).

## TD-012: Local workaround: SQLAlchemy without C extensions on the dev machine
**Status:** Accepted (local only)
**Context:** Windows Application Control blocks SQLAlchemy's compiled Cython extension and uv-generated `.exe` launchers on the primary dev machine. Other compiled extensions (pydantic-core, asyncpg) load fine.
**Decision:** The venv is created with `python -m venv` (signed launcher). SQLAlchemy is reinstalled as pure Python (`DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"`). Tools are invoked via `uv run --no-sync python -m <tool>`. CI and Docker are unaffected and use normal wheels. Documented in HANDOFF.md.

## TD-013: Background jobs library deferred to P2
**Status:** Open
**Decision:** Redis is provisioned and health-checked now; the worker library (Celery, Dramatiq, arq, SAQ) will be chosen in P2 against requirements: async compatibility, retries, idempotency, scheduling, operational maturity, SQS option.

## TD-014: Deterministic, code-generated brand assets
**Status:** Accepted (P0)
**Decision:** The logo and icons are vector geometry in code (`scripts/brand`), with the wordmark outlined from Bricolage Grotesque (OFL) via opentype.js and rasterised with resvg. No image-generation skill was available. The code approach is reproducible, reviewable and verifiable (17 automated checks).

## TD-015: Non-default local ports
**Status:** Accepted (P0)
**Decision:** Marketing on 3100, web on 3200, API on 8000, PostgreSQL on 5442, Redis on 6389 (all overridable) to avoid collisions with other local projects on the standard ports.

## TD-016: Honest P0 surfaces
**Status:** Accepted (P0)
**Decision:** The registration-interest form opens the visitor's email app (`mailto:`) rather than pretending to submit to a backend. Workspace previews are labelled and show the phase in which each area becomes functional. The marketing attendance demo is labelled as a demonstration with fictional names.

## TD-017: Parent authentication by phone number + OTP
**Status:** Accepted 2026-12-14 (product decision); implementation P1
**Decision:** Parents sign in with phone number + 6-digit OTP (5-minute expiry, single-use, 60 s resend cooldown, max 5 attempts per code, per-phone/IP rate limits, enumeration-safe responses, hashed storage, never logged). Access to child data requires a **verified** guardian link. Full specification: SECURITY_REQUIREMENTS.md §3.1.
**Alternatives:** password (high reset burden for low-tech-literacy parents); WhatsApp OTP (possible later channel through the same abstraction).
**Consequences:** SMS cost per login, which is mitigated by long-lived mobile refresh tokens. DLT registration is a prerequisite for production.

## TD-018: MSG91 as initial SMS provider behind a provider abstraction
**Status:** Accepted 2026-12-14; implementation P1
**Decision:** `SmsProvider` protocol with `DevelopmentSmsProvider` (default, no real sends) and `Msg91SmsProvider` (Flow/template API with DLT-mapped templates). SchoolOS generates and verifies OTPs itself; the provider only delivers. Credentials only from environment or Secrets Manager; production refuses the development provider. Details and DLT requirements: `docs/integrations/SMS_PROVIDER_MSG91.md`.
**Consequences:** Switching or adding providers needs only a new adapter and a template mapping.
