# M2 Handoff

**Phase:** M2 / P2 (school operations) · **Date:** 2026-12-15 · **State:** M2 **merged** to `main` (`39a5df8`, [PR #2](https://github.com/kadapalanikith/SchoolOS/pull/2)); production-readiness audit in [PR #3](https://github.com/kadapalanikith/schoolos/pull/3) (draft, from `feat/m2-production-readiness`, audit commit `9ed2d3e`). **M3 has not been started.**
**Verdict:** not safe for real student data yet. The reasons and the required steps are in [PHASE_M2_PRODUCTION_READINESS_REPORT.md](./PHASE_M2_PRODUCTION_READINESS_REPORT.md) §9.

Full report: [PHASE_M2_COMPLETION_REPORT.md](./PHASE_M2_COMPLETION_REPORT.md) · status: [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) · evidence: [TESTING_REPORT.md](./TESTING_REPORT.md#m2) · architecture: [architecture/M2_SCHOOL_OPERATIONS.md](./architecture/M2_SCHOOL_OPERATIONS.md) · API: [API_M2.md](./API_M2.md) · import: [guides/STUDENT_IMPORT_GUIDE.md](./guides/STUDENT_IMPORT_GUIDE.md) · QR: [security/ATTENDANCE_QR_SECURITY.md](./security/ATTENDANCE_QR_SECURITY.md) · decisions TD-033–041.

## 1. What M2 delivers

- **Configuration:** profile and timezone, academic years and terms (no overlap, one active), working days and hours, holidays and events, attendance rules, numbering, QR timings and leave approver. Everything is per school, and nothing is hard-coded for any school.
- **Structure:** classes, year-scoped sections (class teacher, room, capacity), subjects, rooms, class-subject links and teaching assignments. Rows are deactivated or ended, never deleted.
- **Students:** admission with concurrency-safe automatic numbers, a full profile, photos (metadata stripped), enrollment history, section moves, bulk promotion, transfer, withdrawal and graduation (sign-in suspended), and search, filter, sort and paging. CSV import has a template, preview, in-file and in-school duplicate detection, row errors, a re-validated all-or-nothing commit, and no retained copy.
- **Staff and guardians:** a staff directory with employee IDs and profiles, a guardian directory, and P1's link verify/revoke. Parents see only verified children.
- **Timetable:** a bell schedule; versioned weekly timetables (draft → published → archived, with immutable history); class, teacher, room and daily views; clash explanations; and database-enforced no double-booking.
- **Attendance:**
  - **Registers:** daily or period mode; bulk marking with notes; closing, with auto-absent and auto-excused; corrections with reasons (append-only).
  - **Rules and reporting:** school-timezone date rules; summaries and percentages (TD-038).
  - **QR check-in:** rotating HMAC tokens bound to school and session, authenticated students only, idempotent, rate-limited, denials audited, plus a teacher-assisted fallback.
- **Leave:** for students and staff; class-teacher or admin approval with a self-approval guard; approval excuses matching absences.
- **Dashboards:** for admin, teacher, student and parent, built from real data only.
- **Reports:** 10 reports, printable and as CSV (formula-safe, audited).
- **Clients:** every flow on web; on mobile, the teacher register and QR display, the student scanner (`expo-camera`), attendance, timetable and leave for each role, and role dashboards.

## 2. Notable decisions and fixes this phase

1. **Exclusive enrollment end dates** (TD-034). E2E found a same-day section move double-listing a student. This is now fixed and has a regression test.
2. **Photo metadata stripping** (TD-039). Phone photos can carry GPS. EXIF, XMP and text metadata are removed before storage, without an image library.
3. **QR tokens are derived, not stored** (TD-037). Each session has a nonce; **Restart** revokes all earlier tokens.
4. **Generated M2 contract types** (TD-040), with a sync test.
5. **Accessibility fix:** the classes page tab control was renamed to remove a duplicate "Section" accessible name.

## 3. How to run locally

```bash
pnpm install
docker compose -f infrastructure/docker/docker-compose.yml up -d --wait     # Postgres :5442, Redis :6389

cd apps/api && cp .env.example .env
uv run --no-sync python -m alembic upgrade head                            # → 0005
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
uv run --no-sync python -m pytest -q          # 238 tests; without the exports, DB tests fail/skip
cd ../.. && pnpm lint && pnpm typecheck && pnpm test
# E2E: API + web + marketing running; SCHOOLOS_SECRET_KEY must equal the API's key
pnpm e2e        # P1 (20 steps) then M2 (31 steps); `pnpm e2e:m2` runs M2 only
```

### Local environment notes

- **Windows Application Control** blocks unsigned executables (uv venv launcher, `.exe` shims, SQLAlchemy C extension, Biome). Use `python -m venv .venv`, pure-Python SQLAlchemy (`DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"`) and `uv run --no-sync python -m <tool>`. CI and Docker are unaffected.
- **Docker Desktop** is installed per-user (`%LOCALAPPDATA%\Programs\DockerDesktop`) and must be started before the compose services.
- Ports: 3100 marketing, 3200 web, 8000 API, 5442 Postgres, 6389 Redis.

## 4. Environment variables (P1; M2 adds none — every M2 rule is a per-school setting)

| Variable | Default | Notes |
|---|---|---|
| `SCHOOLOS_SECRET_KEY` | dev placeholder | ≥ 32 chars, unique, required in production; root for token hashes, OTP MACs, CSRF, TOTP encryption |
| `SCHOOLOS_WEB_APP_URL` | `http://localhost:3200` | base for invitation/activation/reset links |
| `SCHOOLOS_COOKIE_SECURE` / `SCHOOLOS_COOKIE_DOMAIN` | `true` / unset | |
| `SCHOOLOS_WEB_SESSION_IDLE_MINUTES` / `_ABSOLUTE_HOURS` | 120 / 12 | |
| `SCHOOLOS_MOBILE_SESSION_IDLE_DAYS` / `_ABSOLUTE_DAYS` / `SCHOOLOS_MOBILE_ACCESS_TOKEN_MINUTES` | 30 / 90 / 15 | |
| `SCHOOLOS_TRUSTED_PROXIES` | `["127.0.0.1","::1"]` | X-Forwarded-For trust; accepts CIDR ranges. Production refuses ranges broader than /8 |
| `SCHOOLOS_DATABASE_URL`, `SCHOOLOS_REDIS_URL` | local | Production refuses a remote database without `ssl=require` or stricter, and a remote Redis without `rediss://` |
| `EXPO_PUBLIC_API_URL` (mobile) | `http://localhost:8000` | Release builds refuse anything but `https://` |
| `SCHOOLOS_SMS_PROVIDER` | `development` | `msg91` in production (development refused) |
| `SCHOOLOS_MSG91_AUTH_KEY`, `_SENDER_ID`, `_TEMPLATES`, `_BASE_URL`, `_TIMEOUT_SECONDS` | — | see `docs/integrations/SMS_PROVIDER_MSG91.md` |
| `SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES` | `["91"]` | **new (0003 session)** spend guard |
| `SCHOOLOS_SMS_HOURLY_BUDGET` / `SCHOOLOS_SMS_DAILY_BUDGET` | 500 / 3000 | **new** global SMS caps |
| `SCHOOLOS_EMAIL_PROVIDER` | `development` | `development` refused in production; `disabled` shows one-time links to admins |
| Web/marketing `SCHOOLOS_API_URL` | `http://127.0.0.1:8000` | target of the same-origin `/api/v1` rewrite |
| E2E: `E2E_API_URL`, `E2E_WEB_URL`, `E2E_MARKETING_URL`, `E2E_SHOTS_DIR`, `E2E_BROWSER_CHANNEL`, `E2E_HEADED` | | test runner only |

## Known issues

1. **Mobile not run on a device or emulator.** Camera permission, QR scanning and every mobile screen are verified only by typecheck and the Android bundle.
2. **Production SMS is not verified** (P1, unchanged). Only the development outbox and a mocked MSG91 transport were used.
3. **No background worker or scheduler**, so `python -m app.cli purge-expired` must be scheduled daily by the host, and there are no absence notifications to parents and no scheduled jobs (for example, auto-closing registers at day end).
4. **No mobile offline queue.** The teacher register needs a connection, and failures are reported rather than queued.
5. **QR residual risks** (TD-037): a borrowed phone and live relay within one window. Device binding and proximity checks are not built.
6. **Photos are stored in PostgreSQL** (TD-039). Move them to object storage before scale.
7. **Not built:** guardian consent capture (roadmap P2 bullet); deferred to M3/P4 with the DPDP review.
8. **11 audit findings remain open** (4 medium, 6 low, 1 informational): readiness report §4. `main` is now protected (§10): changes need a pull request and three passing checks, for administrators too.
9. 5 moderate `pnpm audit` findings in mobile build tooling, unchanged from `main`.
10. **Still before production (from P1):** a nonce-based CSP, the breached-password check, step-up re-authentication, the production email provider and the privacy legal review.

## Next step

Review [PR #3](https://github.com/kadapalanikith/schoolos/pull/3), mark it ready and merge it once its checks pass. Then work through the readiness report §9. M3 starts only when requested.
