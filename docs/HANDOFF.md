# P1 Handoff

**Phase:** P1 (accounts, tenancy, school onboarding) · **Date:** 2026-12-14 · **State:** implementation complete, **awaiting review**. **P2 has not been started.**
**Git:** branch `feat/p1-identity-school-infrastructure` off `main` (`495bcdf`, P0, pushed). P1 commits `c1945c0`, `50f0ed4`, `39d10e8` and the final commit `feat: complete P1 identity and school infrastructure` (security review + documentation). **Nothing is pushed; `main` is unchanged.**

Full report: [PHASE_P1_COMPLETION_REPORT.md](./PHASE_P1_COMPLETION_REPORT.md). Status table: [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md). Evidence: [TESTING_REPORT.md](./TESTING_REPORT.md).

## 1. What P1 delivers

- **Identity:** global users (TD-019) with per-school memberships; credentials in a separate identity-scope-only table (TD-028).
- **Auth:** Argon2id passwords, TOTP MFA for platform and school admins, parent phone OTP, web cookie sessions with CSRF, mobile rotating refresh tokens, invitation / activation / reset / admin recovery, session management.
- **Onboarding:** public application → platform review → school `approved` → setup → `active`; suspend/reactivate.
- **Authorization:** central RBAC registry, deny by default, route-enumeration test; RLS on every table with transaction-local scopes; membership guard trigger.
- **People:** staff/parent invitations, student records (minimal) with school-issued logins, guardian links (pending → verified → revoked); parents see only verified children.
- **Audit:** append-only school and platform trails enforced by triggers.
- **Clients:** web (all flows), marketing (registration + status), mobile (sign-in, parent children, read-only admin lists).

## 2. Changes made in the final P1 session (security review)

1. **Migration `0003` — tenant ↔ global identity boundary** (TD-028). Fixes a real cross-school account-takeover path in 0002 (a school could update the email/password hash/MFA/status of a person shared with another school and read their credential columns, and could repoint or re-role memberships).
2. **Per-school acceptance** (`memberships.accepted_at`) for reactivation and recovery.
3. **SMS spend guard** (TD-029) and invite-time rejection of unsupported parent numbers.
4. **Baseline CSP** on web, marketing and API (TD-032).
5. **Dependency audit** job in CI (TD-031).
6. Docs: TD-019–032, security requirements, database design, roles, MSG91 config, testing report, status, this handoff, completion report.

## 3. How to run locally

```bash
pnpm install
docker compose -f infrastructure/docker/docker-compose.yml up -d --wait     # Postgres :5442, Redis :6389

cd apps/api && cp .env.example .env
uv run --no-sync python -m alembic upgrade head                            # → 0003
uv run --no-sync python -m uvicorn app.main:app --reload --port 8000
uv run --no-sync python -m app.cli create-platform-admin --email you@example.com --name "Your Name"   # prints a one-time activation link
cd ../..
pnpm dev:marketing        # http://localhost:3100  (/register)
pnpm dev:web              # http://localhost:3200  (/login)
pnpm dev:mobile
```

### Tests

```bash
cd apps/api
export SCHOOLOS_DATABASE_URL=postgresql+asyncpg://schoolos_app:schoolos_app_dev@localhost:5442/schoolos
export SCHOOLOS_MIGRATION_DATABASE_URL=postgresql+asyncpg://schoolos:schoolos_dev@localhost:5442/schoolos
export SCHOOLOS_REDIS_URL=redis://localhost:6389/15
uv run --no-sync python -m pytest -q          # 138 tests; without the exports, DB tests fail/skip
cd ../.. && pnpm lint && pnpm typecheck && pnpm test
# E2E: API + web + marketing running; SCHOOLOS_SECRET_KEY must equal the API's key
pnpm e2e
```

### Local environment notes

- **Windows Application Control** blocks unsigned executables (uv venv launcher, `.exe` shims, SQLAlchemy C extension, Biome). Use `python -m venv .venv`, pure-Python SQLAlchemy (`DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"`) and `uv run --no-sync python -m <tool>`. CI and Docker are unaffected.
- **Docker Desktop** is installed per-user (`%LOCALAPPDATA%\Programs\DockerDesktop`) and must be started before the compose services.
- Ports: 3100 marketing, 3200 web, 8000 API, 5442 Postgres, 6389 Redis.

## 4. Environment variables added in P1

| Variable | Default | Notes |
|---|---|---|
| `SCHOOLOS_SECRET_KEY` | dev placeholder | ≥ 32 chars, unique, required in production; root for token hashes, OTP MACs, CSRF, TOTP encryption |
| `SCHOOLOS_WEB_APP_URL` | `http://localhost:3200` | base for invitation/activation/reset links |
| `SCHOOLOS_COOKIE_SECURE` / `SCHOOLOS_COOKIE_DOMAIN` | `true` / unset | |
| `SCHOOLOS_WEB_SESSION_IDLE_MINUTES` / `_ABSOLUTE_HOURS` | 120 / 12 | |
| `SCHOOLOS_MOBILE_SESSION_IDLE_DAYS` / `_ABSOLUTE_DAYS` / `SCHOOLOS_MOBILE_ACCESS_TOKEN_MINUTES` | 30 / 90 / 15 | |
| `SCHOOLOS_TRUSTED_PROXIES` | `["127.0.0.1","::1"]` | X-Forwarded-For trust |
| `SCHOOLOS_SMS_PROVIDER` | `development` | `msg91` in production (development refused) |
| `SCHOOLOS_MSG91_AUTH_KEY`, `_SENDER_ID`, `_TEMPLATES`, `_BASE_URL`, `_TIMEOUT_SECONDS` | — | see `docs/integrations/SMS_PROVIDER_MSG91.md` |
| `SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES` | `["91"]` | **new (0003 session)** spend guard |
| `SCHOOLOS_SMS_HOURLY_BUDGET` / `SCHOOLOS_SMS_DAILY_BUDGET` | 500 / 3000 | **new** global SMS caps |
| `SCHOOLOS_EMAIL_PROVIDER` | `development` | `development` refused in production; `disabled` shows one-time links to admins |
| Web/marketing `SCHOOLOS_API_URL` | `http://127.0.0.1:8000` | target of the same-origin `/api/v1` rewrite |
| E2E: `E2E_API_URL`, `E2E_WEB_URL`, `E2E_MARKETING_URL`, `E2E_SHOTS_DIR`, `E2E_BROWSER_CHANNEL`, `E2E_HEADED` | | test runner only |

## Known issues

1. **Production SMS is not verified.** Only the development outbox and a mocked MSG91 transport were exercised. DLT registration, template approval and staging verification are pending.
2. **No production email provider** (TD-025); one-time links are shown to admins when email can't be delivered.
3. **Mobile app not run on a device or emulator** (typecheck + Android bundle only).
4. **CI not run on GitHub** (nothing pushed), including the new dependency-audit job.
5. Breached-password check, nonce-based CSP, step-up re-authentication, Dependabot/Renovate: **required before production** (completion report §10).
6. 5 moderate `pnpm audit` findings in mobile build tooling (TESTING_REPORT).
7. API client is hand-written, not generated from OpenAPI.
8. Privacy policy still a draft; DPDP legal review needed before real student data.
9. No production domain/contact email (placeholders).

## Next step

On approval: push the feature branch, let CI run, then merge to `main`. P2 starts only when requested.
