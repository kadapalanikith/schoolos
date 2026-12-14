# P0 Handoff

**Phase:** P0 (Product foundation) · **Date:** 2026-12-14 · **State:** complete, awaiting review. **P1 has not been started.**
**Git:** initial commit on `main` (`chore: establish SchoolOS P0 foundation`); remote `origin` = `https://github.com/kadapalanikith/schoolos.git`. **Not pushed** (awaiting approval).

---

## 1. Work completed

The P0 scope covers research, brand, design system, architecture, documentation and four running foundations (marketing, web, mobile, API), all verified. See [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) for the line-by-line status.

## 2. Files and applications created

```
apps/marketing     Next.js public site            (port 3100)
apps/web           Next.js authenticated app      (port 3200)
apps/mobile        Expo app (Android/iOS)
apps/api           FastAPI + Alembic + tests      (port 8000)
packages/tokens    design tokens (TS + CSS) + WCAG contrast tests
packages/ui        17 web component modules (Radix + Tailwind)
packages/types     roles, permissions, navigation IA, API types + tests
packages/api-client typed HTTP client + tests
packages/config    tsconfig bases
scripts/brand      brand asset generator + verifier
assets/branding    77 generated brand files
infrastructure/    docker (compose, init.sql, api.Dockerfile), deployment (AWS plan), monitoring plan
docs/              specification, architecture, DB, security, roadmap, status, testing, decisions, research, branding
.github/workflows/ci.yml
```

## 3. Architecture implemented

- pnpm monorepo (hoisted layout for Expo) plus a uv-managed Python API.
- **Multi-tenancy foundation:** `schools` and `audit_events` with PostgreSQL RLS (ENABLE + FORCE, USING + WITH CHECK), a fail-closed `app.current_school_id()`, transaction-scoped tenant context, a non-owner `schoolos_app` role, and append-only audit grants. **Proven by 5 integration tests against real PostgreSQL.**
- API foundation: config validators, JSON logging, request IDs, error envelope, security headers, health and readiness.
- Shared IA: one navigation definition drives the web sidebar and the mobile tabs for all five roles.

## 4. Libraries and skills evaluated and selected

| Area | Selected | Rejected or deferred (reason) |
|---|---|---|
| Web UI | Tailwind v4, Radix (`radix-ui`), shadcn/ui pattern in-repo, CVA, tailwind-merge, lucide-react | Base UI (deferred, TD-005), Aceternity / Magic UI (decorative, weight, TD-006), Motion (CSS sufficient, TD-006) |
| Mobile UI | StyleSheet + `@schoolos/tokens`, lucide-react-native, react-native-svg, Expo Google Fonts | NativeWind (v5 still RC), Tamagui / Gluestack (weight, lock-in) |
| Lint/format | ESLint 9 + Prettier | Biome (binary blocked on dev machine, TD-009) |
| TypeScript | 6.0 | 7.0 (no JS API yet, TD-010) |
| Backend | FastAPI, SQLAlchemy 2 async, asyncpg, Alembic, pydantic-settings, redis | — |
| Brand tooling | resvg-js, opentype.js, Bricolage Grotesque (OFL) | — |

**Skills:** no UI/UX Pro Max, design or image-generation skills are installed in this environment, so UI/UX Pro Max was evaluated as a reference only (see `UI_LIBRARY_EVALUATION.md`). Two research subagents produced the research documents. Brand assets are deterministic vector code (TD-014).

## 5. Branding and icon assets

The "Day Grid" symbol (three timetable cells plus a marigold circle), the Bricolage Grotesque wordmark outlined to paths, and the "Chalkboard & Marigold" palette. Delivered as horizontal, vertical and symbol lockups in light, dark, mono and mono-white (SVG + PNG); an iOS AppIcon.appiconset; Android adaptive foreground, background, monochrome, legacy mipmaps (5 densities) and a Play Store icon; favicon.ico (16/32/48) and SVG; PWA icons including maskable; Apple touch icon; and an OG image (1200×630). All are integrated into the three apps. See [branding/BRAND_GUIDELINES.md](./branding/BRAND_GUIDELINES.md).

## 6–8. Surface status

- **Marketing:** complete foundation; builds statically (10 routes); responsive with no horizontal overflow at 390 px or 1440 px; light and dark; no console errors; working attendance demo. Forms use `mailto:` (honest, no backend).
- **Web:** foundation, app shell, role previews (30 SSG routes), design-system page; builds; responsive; light and dark. **No sign-in yet (P1).**
- **Mobile:** foundation; expo-doctor 20/20; Android and iOS Hermes bundles compile (5.3 MB each). **Not yet run on a device or emulator.**

## 9. How to run locally

```bash
pnpm install
docker compose -f infrastructure/docker/docker-compose.yml up -d --wait     # Postgres :5442, Redis :6389

cd apps/api && cp .env.example .env && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000                          # http://localhost:8000/docs
cd ../..

pnpm dev:marketing        # http://localhost:3100
pnpm dev:web              # http://localhost:3200  (/design-system, /preview/teacher, …)
pnpm dev:mobile           # Expo: press a / i, or scan the QR code with Expo Go
```

### Local environment notes

This machine's **Windows Application Control** blocks some unsigned native executables. Workarounds used (CI and Docker are unaffected):

```bash
cd apps/api
rm -rf .venv && python -m venv .venv          # signed launcher instead of uv's
uv sync
DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"
# then invoke tools as modules, without re-syncing:
uv run --no-sync python -m pytest -v -rs
uv run --no-sync python -m ruff check .
uv run --no-sync python -m mypy app
uv run --no-sync python -m alembic upgrade head
uv run --no-sync python -m uvicorn app.main:app --reload --port 8000
```

To run the RLS tests, export `SCHOOLOS_DATABASE_URL`, `SCHOOLOS_MIGRATION_DATABASE_URL` and `SCHOOLOS_REDIS_URL` (values in `apps/api/.env.example`). Without them the DB tests **skip and say so**.

Ports 3000, 5432 and 6379 are used by another local project on this machine, so SchoolOS uses 3100, 3200, 5442 and 6389 (overridable via `SCHOOLOS_PG_PORT`, `SCHOOLOS_REDIS_PORT` and `SCHOOLOS_API_PORT`).

## 10. Verification commands and results

See [TESTING_REPORT.md](./TESTING_REPORT.md). Summary: lint ✅, typecheck (7 projects) ✅, JS tests 77/77 ✅, API tests 14/14 ✅ (including 5 RLS tests on real PostgreSQL), ruff and mypy strict ✅, marketing and web builds ✅, expo-doctor 20/20 ✅, Android and iOS bundles ✅, brand verification 17/17 ✅, visual QA (20 screenshots, 0 console errors, 0 horizontal overflow), API Docker image builds and runs as non-root ✅.

## 11. Visual evidence

`docs/assets/screenshots/`: marketing desktop (full page) and mobile dark, the attendance demo after interaction, the design system in dark mode, and the teacher workspace on mobile (light) and desktop (dark).

## Known issues

1. **No production domain or contact email.** The marketing site uses the placeholder `hello@schoolos.example` (set `NEXT_PUBLIC_CONTACT_EMAIL` and `NEXT_PUBLIC_SITE_URL`).
2. **Mobile app not exercised on a device or emulator.** Only config validation and bundle compilation were verified. Run `pnpm dev:mobile` on an Android device or emulator before P1 mobile work.
3. **Registration and contact forms** open the email client; real registration is P1.
4. **Privacy page is a draft;** a DPDP legal review is required before any real student data.
5. **Local-only Windows workarounds** (venv launcher, pure-Python SQLAlchemy, ESLint instead of Biome).
6. **CI workflow not yet run on GitHub** (no commits or pushes made). It mirrors the commands verified locally.
7. `pnpm peers check` reports one unmet peer: `@react-native/metro-config` 0.89.0 installed where `@react-native/community-cli-plugin@0.88.2` wants 0.88.2 (pulled in by Expo tooling). expo-doctor passes and both native bundles compile; re-check at the next Expo patch release.
8. `pnpm add` hung twice in this environment after writing `package.json`, while `pnpm install` worked normally. If it recurs, edit `package.json` and run `pnpm install`.

## Deferred requirements

Authentication, authorization enforcement, school onboarding (P1); all operational modules (P2–P3); worker library selection (P2); CSP with nonces (P1); i18n and Telugu (P3); E2E tests, IaC, monitoring and penetration testing (P4); motion library (only if needed).

## 14. Recommended next phase: P1

1. Approve and make the initial commit; add the GitHub remote; let CI run.
2. ~~Decide the parent sign-in method and SMS provider~~ **Decided 2026-12-14:** phone + OTP (TD-017) and MSG91 behind a provider abstraction (TD-018). Start DLT registration early, because approvals take time.
3. Build P1 per [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md): users and sessions, school applications and approval, memberships and roles, the permission dependency with matrix tests, a per-table RLS test helper, sign-in on web and mobile, and the OpenAPI-generated client.
