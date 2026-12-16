# Handoff

**Date:** 2026-12-16 · **Branch:** `feat/m3-academic-experience` · **Migration head:** `0006`
**State:** P1, M2 and the readiness audit are merged to `main` (`4db8369`). M3 is complete on its branch, with a security-triage commit, and not merged ([PR #7](https://github.com/kadapalanikith/schoolos/pull/7)). **M4 has not been started.**
**Verdict:** not safe for real student data yet. See the [readiness report](./PHASE_M2_PRODUCTION_READINESS_REPORT.md) §9 and the [M3 security review](./academics/M3_SECURITY_REVIEW.md) §3.

**M3:** [report](./PHASE_M3_COMPLETION_REPORT.md) · [architecture and workflows](./architecture/M3_ACADEMIC_EXPERIENCE.md) · [API](./API_M3.md) · [grading rules](./academics/GRADING_AND_REPORT_CARDS.md) · [security review](./academics/M3_SECURITY_REVIEW.md) · decisions TD-046–055
**M2:** [report](./PHASE_M2_COMPLETION_REPORT.md) · [architecture](./architecture/M2_SCHOOL_OPERATIONS.md) · [API](./API_M2.md) · [import guide](./guides/STUDENT_IMPORT_GUIDE.md) · [QR security](./security/ATTENDANCE_QR_SECURITY.md) · decisions TD-033–041
**Both:** [status](./IMPLEMENTATION_STATUS.md) · [test evidence](./TESTING_REPORT.md)

## M3 in short

- Teachers set assignments, students hand them in, teachers give feedback, and parents follow progress.
- Administrators plan exams without clashes. Teachers enter marks, administrators approve and publish.
- Each school sets its own grades and pass rules. Report cards come from published results and never change.
- **Run the worker.** Notices and reminders wait in the database until `python -m app.cli run-worker` is running.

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

## 2. Notable M2 decisions and fixes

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
uv run --no-sync python -m alembic upgrade head                            # → 0006
uv run --no-sync python -m uvicorn app.main:app --reload --port 8000
uv run --no-sync python -m app.cli run-worker                              # notices and reminders, in its own terminal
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
uv run --no-sync python -m pytest -q          # 331 tests; without the exports, DB tests fail/skip
cd ../.. && pnpm lint && pnpm typecheck && pnpm test
# E2E: API + web + marketing running; SCHOOLOS_SECRET_KEY must equal the API's key. It creates accounts
# in the local database, so it needs SCHOOLOS_E2E_SEED=1; they are suspended again at the end.
SCHOOLOS_E2E_SEED=1 pnpm e2e        # P1 (20 steps), M2 (31), M3 (20); `pnpm e2e:m2` or `pnpm e2e:m3` runs one
```

### Local environment notes

- **Windows Application Control** blocks unsigned executables (uv venv launcher, `.exe` shims, SQLAlchemy C extension, Biome). Use `python -m venv .venv`, pure-Python SQLAlchemy (`DISABLE_SQLALCHEMY_CEXT=1 uv pip install --reinstall --no-binary sqlalchemy "sqlalchemy[asyncio]"`) and `uv run --no-sync python -m <tool>`. CI and Docker are unaffected.
- **Docker Desktop** is installed per-user (`%LOCALAPPDATA%\Programs\DockerDesktop`) and must be started before the compose services.
- Ports: 3100 marketing, 3200 web, 8000 API, 5442 Postgres, 6389 Redis.

## 4. Environment variables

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
| `SCHOOLOS_ACADEMIC_EMAILS` | `false` | M3: also email academic notices. Needs an email provider and the worker |
| Web/marketing `SCHOOLOS_API_URL` | `http://127.0.0.1:8000` | target of the same-origin `/api/v1` rewrite |
| E2E: `SCHOOLOS_E2E_SEED`, `E2E_API_URL`, `E2E_WEB_URL`, `E2E_MARKETING_URL`, `E2E_SHOTS_DIR`, `E2E_BROWSER_CHANNEL`, `E2E_HEADED` | | test runner only |

## Known issues

1. **Mobile not run on a device or emulator.** Camera permission, QR scanning and every mobile screen are verified only by typecheck and the Android bundle.
2. **Production SMS is not verified** (P1, unchanged). Only the development outbox and a mocked MSG91 transport were used.
3. **The worker must be kept running by the host**, and `python -m app.cli purge-expired` must be scheduled daily. Absence notices to parents and automatic closing of registers aren't built.
4. **No mobile offline queue.** The teacher register needs a connection, and failures are reported rather than queued.
5. **QR residual risks** (TD-037): a borrowed phone and live relay within one window. Device binding and proximity checks are not built.
6. **Photos and assignment files are stored in PostgreSQL** (TD-039, TD-047), and files aren't scanned for malware.
7. **Not built:** guardian consent capture (roadmap P2 bullet); deferred until the DPDP review.
8. **11 audit findings remain open** (4 medium, 6 low, 1 informational): readiness report §4. `main` is now protected (§10): changes need a pull request and three passing checks, for administrators too.
9. 5 moderate `pnpm audit` findings in mobile build tooling, unchanged from `main`.
10. **Still before production (from P1):** a nonce-based CSP, the breached-password check, step-up re-authentication, the production email provider and the privacy legal review.

## Next step

Review M3, then push the branch and open a pull request into `main`. The three required checks must pass before it can merge. After that, work through the readiness report §9. M4 starts only when requested.
