# Architecture

**Status:** P0. Sections marked *(planned)* describe later phases; everything else is implemented.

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
| `apps/marketing` | Public website: landing, register-interest, contact, privacy | Next.js 16, Tailwind v4 |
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
- **Web app routing *(planned P1)*:** `/(auth)/sign-in`, `/[schoolSlug]/[role]/…` workspaces, guarded by server-side session checks in middleware and layouts. P0 ships `/preview/[role]/…` (static, labelled previews).
- **Data fetching *(planned P1)*:** server components call the API with the session cookie; client mutations go through `@schoolos/api-client`; TanStack Query is to be evaluated for client caching.

## 4. Mobile architecture

- **Expo Router** file-based routes; the root layout loads fonts (with a fallback if loading fails), the theme provider and safe areas.
- **Role-driven tab bar:** `app/preview/[role]/_layout.tsx` renders a custom accessible tab bar from `mobileTabs(role)`. P1 replaces `preview/[role]` with the authenticated membership workspace.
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
  models/            ORM models (P0: School, AuditEvent)
  schemas/           Pydantic request/response models
  api/v1/            Versioned routers (P0: health)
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

1. The API resolves the tenant from the **authenticated membership** (P1), never from request input.
2. Each unit of work runs in `tenant_session(school_id)`, which executes `set_config('app.current_school_id', …, is_local => true)`. The setting is transaction-scoped, so pooled connections can't leak context (tested).
3. Each tenant table has `ENABLE` + `FORCE ROW LEVEL SECURITY` and policy `tenant_isolation USING (school_id = app.current_school_id()) WITH CHECK (…)`.
4. Without a tenant context, `app.current_school_id()` is NULL and **no rows match** (fail closed; tested).
5. The application connects as `schoolos_app` (no table ownership, `NOBYPASSRLS`). Migrations run as the owner role.
6. Platform-level operations (approval queue) will use dedicated, audited code paths in P1, never by disabling RLS for the app role.

**Why not schema-per-tenant or database-per-tenant?** Thousands of small schools make per-tenant schemas expensive to migrate and operate. Shared schema plus RLS gives strong isolation with one migration path. A very large tenant could later move to a dedicated database with the same schema. See TD-002.

## 7. Background jobs *(planned P2/P3)*

Redis is provisioned now and checked by readiness. The worker runs as a separate process from the same codebase for absence notifications, report-card PDFs, imports and SMS/push fan-out. The library choice (Celery, Dramatiq, arq, SAQ) is deferred to P2 and will be recorded as an ADR. Requirements: retries with backoff, idempotent tasks, tenant context passed explicitly and re-validated, dead-letter visibility.

## 8. Configuration and environments

- Every setting comes from the environment (`SCHOOLOS_*` for the API, `NEXT_PUBLIC_*` / `EXPO_PUBLIC_*` for clients). `.env.example` files document them; real `.env` files are gitignored.
- In production, settings validation **refuses development credentials and wildcard CORS**, and the docs/OpenAPI endpoints are disabled.
- Environments: development → test (CI) → staging → production.

## 9. Deployment (AWS-ready)

See [infrastructure/deployment/AWS.md](../infrastructure/deployment/AWS.md). Summary: ECS Fargate (API and worker), RDS PostgreSQL (Multi-AZ), ElastiCache Redis, S3 + CloudFront for files and static assets, Secrets Manager, ALB with WAF, region ap-south-1. The marketing site is static and can be served from any CDN. Mobile builds use EAS.

## 10. Observability

Structured JSON logs with request IDs (built). Metrics, tracing and error reporting are planned in [infrastructure/monitoring/README.md](../infrastructure/monitoring/README.md).
