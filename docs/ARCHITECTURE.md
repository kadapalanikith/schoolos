# Architecture

**Status:** P1 (identity, tenancy, onboarding). Sections marked *(planned)* describe later phases; everything else is implemented.

## 1. System overview

```
                 ┌────────────────────┐     ┌────────────────────┐
  Public  ─────▶ │ apps/marketing     │     │ apps/mobile        │ ◀── Android / iOS
                 │ Next.js (static)   │     │ Expo + Expo Router │
                 └────────────────────┘     └─────────┬──────────┘
                 ┌────────────────────┐               │ HTTPS (JSON)
  Users   ─────▶ │ apps/web           │───────────────┤
                 │ Next.js App Router │               ▼
                 └────────────────────┘     ┌────────────────────┐
                                            │ apps/api           │
                                            │ FastAPI (async)    │
                                            └──┬─────────┬───────┘
                                               │         │
                                   ┌───────────▼──┐  ┌───▼────────┐   ┌──────────────┐
                                   │ PostgreSQL   │  │ Redis      │◀──│ Worker       │
                                   │ RLS per      │  │ cache /    │   │ (planned P2) │
                                   │ school       │  │ queue      │   └──────────────┘
                                   └──────────────┘  └────────────┘
```

## 2. Repository layout

| Path | What | Tooling |
|---|---|---|
| `apps/marketing` | Public website: landing, API-backed school registration and status check, contact, privacy | Next.js 16, Tailwind v4 |
| `apps/web` | Authenticated web app (role workspaces) | Next.js 16, Tailwind v4 |
| `apps/mobile` | Android/iOS app | Expo SDK 58, React Native 0.88, Expo Router |
| `apps/api` | REST API | Python 3.12+, FastAPI, SQLAlchemy 2 (async), Alembic, uv |
| `packages/tokens` | Design tokens → TS (mobile) + CSS variables (web) | TS, generated CSS |
| `packages/ui` | Web component library (Radix + Tailwind, shadcn pattern) | React 19 |
| `packages/types` | Roles, permissions, navigation, API contract types | TS |
| `packages/api-client` | Typed fetch client with error envelope handling | TS |
| `packages/config` | Shared tsconfig bases | — |
| `scripts/brand` | Deterministic logo/icon generator and verifier | resvg, opentype.js |
| `assets/branding` | Generated brand assets (committed) | — |
| `infrastructure/docker` | Local Postgres/Redis, API Dockerfile | Docker Compose |
| `infrastructure/deployment` | AWS deployment plan | — |
| `infrastructure/monitoring` | Observability plan | — |

**Deviations from the suggested structure:** `packages/tokens` was added so mobile and web share tokens without the web-only `ui` package; `scripts/brand` is a workspace package because it has its own dependencies. Internal packages are consumed as TypeScript source ("just-in-time" packages): Next.js transpiles them via `transpilePackages`, and Metro handles them natively, so there is no package build step.

## 3. Frontend architecture

- **Next.js App Router** with React Server Components by default; client components only where interaction requires it.
- **Styling:** Tailwind CSS v4 with `@theme inline` mapping to token CSS variables, so themes switch by changing `data-theme` on `<html>` with no re-render.
- **Components:** owned in-repo (`packages/ui`) on Radix primitives for accessibility; variants via class-variance-authority.
- **Navigation** is data-driven from `@schoolos/types` (one IA for web and mobile).
- **Web app routing (P1):** `/(auth)/login`, `/select-workspace`, `/invite`, `/activate`, `/forgot-password`, `/reset-password`; the workspace lives under `/app/…` (`platform/*`, `school/*`, `children`, `account`). `SessionProvider` loads `/auth/session` and redirects to sign-in on 401. Navigation comes from `workspaceNavigation(permissions)`; this is a UX aid only — the API enforces every permission.
- **API access (P1):** the browser calls the API same-origin through a Next.js rewrite of `/api/v1/*` (`SCHOOLOS_API_URL`), so the HttpOnly session cookie is first-party and CORS is not involved. Unsafe calls send `X-CSRF-Token`. Marketing proxies only `/api/v1/public/*`.

## 4. Mobile architecture

- **Expo Router** file-based routes; the root layout loads fonts (with a fallback if loading fails), the theme provider and safe areas.
- **Auth (P1):** `AuthProvider` restores the session from SecureStore; `/sign-in` (parent OTP, password, MFA/enrolment), `/select-workspace`, protected `/app/*` with a tab bar from `workspaceTabs(permissions)`. `lib/auth/tokens.ts` attaches the 15-minute bearer token and refreshes single-flight with the rotating refresh token. The P0 role previews remain, labelled as sample data.
- **Theme:** `useColorScheme` → tokens from `@schoolos/tokens`; `StyleSheet` only (no runtime CSS-in-JS).
- **Auth-ready:** `src/lib/auth/session-store.ts` persists the session in the OS keystore (`expo-secure-store`, `WHEN_UNLOCKED_THIS_DEVICE_ONLY`).
- **Offline *(planned P2)*:** local queue (SQLite) for attendance submissions with idempotency keys, replayed on reconnect.
- **Metro** watches the monorepo root; pnpm uses a hoisted `node_modules` layout (TD-004).

## 5. Backend architecture

```
app/
  main.py            create_app(): middleware, CORS, error handlers, routers
  core/config.py     Settings (env, SCHOOLOS_ prefix), production safety validators
  core/logging.py    JSON logs with request_id, PII key redaction
  core/middleware.py Request ID, security headers, access log
  core/errors.py     AppError hierarchy → {"error": {code, message, request_id, details}}
  db/base.py         Declarative base, naming conventions, Id/Timestamp/TenantScoped mixins
  db/session.py      Async engine, set_tenant(), tenant_session()
  core/security.py   Argon2id, key derivation, token hashing, TOTP, phone normalisation, masking
  core/rbac.py       Role/permission registry (mirrors packages/types; test-enforced)
  core/ratelimit.py  Redis fixed-window limits and locks
  auth/              sessions, OTP, MFA, cookies/CSRF, principal + require(), login service
  integrations/      sms/ (development outbox, MSG91), email/ (development outbox)
  services/          audit, invitations
  models/            ORM models (School, User, Membership, Session, …)
  schemas/           Pydantic request/response models
  api/v1/            health, auth, public (registration), platform, school, me, dev (dev/test only)
  cli.py             Operator CLI (create-platform-admin)
alembic/             Migrations (owner role)
tests/               pytest (app tests + real-Postgres RLS tests)
```

- **Layering *(P1+)*:** router → service (business rules, permission and scope checks) → repository/ORM. Routers never build queries directly.
- **Versioning:** URL prefix `/api/v1`. Breaking changes require `/api/v2`.
- **Errors:** one envelope for all failures; validation errors list field locations and messages, never submitted values; unhandled exceptions return a generic 500 and are logged with the request ID.
- **Health:** `/api/v1/health/live` (process only) and `/api/v1/health/ready` (DB and Redis, 503 when degraded).
- **OpenAPI:** enabled outside production; P1 generates the TS client from it.

## 6. Multi-tenancy

**Model:** shared database, shared schema, `school_id` column on every tenant-owned table, plus **PostgreSQL Row-Level Security** as a second, independent isolation layer.

1. The API resolves the tenant from the **active context stored on the server-side session** (a membership the user holds), never from request input.
2. Each unit of work runs in `scoped_session(school_id=…, user_id=…, scope=…)`, which sets `app.current_school_id`, `app.current_user_id` and `app.scope` with `set_config(…, true)`. The setting is transaction-scoped, so pooled connections can't leak context (tested).
3. Each tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY` and policy `tenant_isolation USING (school_id = app.current_school_id()) WITH CHECK (…)`.
4. Without a tenant context, `app.current_school_id()` is NULL and **no rows match** (fail closed; tested).
5. The application connects as `schoolos_app` (no table ownership, `NOBYPASSRLS`). Migrations run as the owner role.
6. Platform-level operations (approval, suspension) run in the audited `platform` scope; sign-in uses `identity`; public registration uses `registration`. Policies grant each scope only what it needs (DATABASE_DESIGN §4.0); RLS is never disabled for the app role.

**Why not schema-per-tenant or database-per-tenant?** Thousands of small schools make per-tenant schemas expensive to migrate and operate. Shared schema plus RLS gives strong isolation with one migration path. A very large tenant could later move to a dedicated database with the same schema. See TD-002.

## 7. Background jobs

Built in M3 (TD-046). Jobs are rows in PostgreSQL, written with the change they belong to. A separate process from the same codebase runs them: `python -m app.cli run-worker`. Each job runs in its school's own RLS context, is safe to repeat, is retried with growing delays, and stays visible to administrators if it fails. Today it delivers academic notices and due-date reminders. See [M3_ACADEMIC_EXPERIENCE.md](./architecture/M3_ACADEMIC_EXPERIENCE.md#8-notices-and-background-work).

## 8. Configuration and environments

- Every setting comes from the environment (`SCHOOLOS_*` for the API, `NEXT_PUBLIC_*` / `EXPO_PUBLIC_*` for clients). `.env.example` files document them; real `.env` files are gitignored.
- In production/staging, settings validation **refuses development credentials, wildcard CORS, a missing/weak `SCHOOLOS_SECRET_KEY`, the development SMS and email providers, and non-Secure cookies**; docs/OpenAPI and the `/dev` outbox endpoints are disabled.
- Environments: development → test (CI) → staging → production.

## 9. Deployment (AWS-ready)

See [infrastructure/deployment/AWS.md](../infrastructure/deployment/AWS.md). Summary: ECS Fargate (API and worker), RDS PostgreSQL (Multi-AZ), ElastiCache Redis, S3 + CloudFront for files and static assets, Secrets Manager, ALB with WAF, region ap-south-1. The marketing site is static and can be served from any CDN. Mobile builds use EAS.

## 10. Observability

Structured JSON logs with request IDs (built). Metrics, tracing and error reporting are planned in [infrastructure/monitoring/README.md](../infrastructure/monitoring/README.md).
