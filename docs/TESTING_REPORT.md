# Testing Report

**Rule:** a check is reported as passing only if it actually ran and passed in the stated session. Mocked or simulated components are labelled as such.

# M5 (intelligence, security, scalability & production readiness) {#m5}

**Date:** 2026-12-25 · **Branch:** `feat/m5-intelligence-security-launch` (from `origin/main` at `c353f2e`) · **Migration head:** `0008` · **Database:** PostgreSQL 17 (`FORCE RLS`, `schoolos_app`), Redis 7

| Check | Result |
|---|---|
| Backend `ruff check .`, `ruff format --check .`, `mypy app` (126 files strict) | ✅ 0 warnings, 0 errors |
| Backend pytest suite (real PostgreSQL 17 + Redis 7 on CI-equivalent `localhost`, `schoolos_app`) | ✅ **438 collected, 438 passed, 0 failed, 0 skipped, 0 deselected** (11m36s) |
| Live Playwright browser audit (Chrome, production web + marketing + live M5 API) | ✅ Marketing + Web password/TOTP login + 8 authenticated routes incl. `/app/analytics`; per-request nonce CSP verified, **0 CSP violations**, **0 page errors**, cross-tenant `404` |
| Live dependency audit + expiry enforcement (`pnpm audit`, `pip-audit`, `evaluate_dependency_audit.mjs`) | ✅ `2026-12-25`: `blocking=0, excepted=3, moderate_npm=9` (`EXIT=0`); `2027-01-06`: fails closed on expired Pillow (`EXIT=1`) |
| Workflow lint (`actionlint` on `ci.yml`, `codeql.yml`, `security.yml`) | ✅ 0 errors |
| JS/TS lint (`pnpm lint`: ESLint `--max-warnings=0` + Prettier) & `pnpm typecheck` | ✅ 0 warnings, 0 errors across all 9 workspaces |
| JS unit tests (`pnpm test`) + dependency audit gate tests | ✅ **92 passed** + **9 passed** (101 JS tests) |
| Web & marketing production builds (`next build` with nonce CSP middleware) | ✅ 91 web routes + 13 marketing routes built |
| Mobile `expo-doctor` & Android/iOS Hermes exports | ✅ 20/20 checks; Android (5.8 MB, 3,622 modules) & iOS (5.8 MB, 3,627 modules) exported · **physical device testing not run** |
| Encrypted backup & isolated restore drill (`scripts/ops/backup_and_restore_drill.ps1`) | ✅ 10.35 MB dump (`2.30s`), AES-256-CBC + PBKDF2, SHA-256 match, isolated restore (`12.18s`), 91/91 `FORCE RLS` tables & ledger intact (local drill only; cloud PITR/RPO/RTO unverified) |
| Query profiling (`EXPLAIN ANALYZE`) & local load benchmarks (`run_load_and_profile.py`) | ✅ 6 queries `0.05–1.47 ms`; 50-VU probes **152.4 RPS**, p50 `71.0 ms`, p95 `895.0 ms` (-48.3%); 25-VU authenticated endpoints p95 `731–1,494 ms`, 0% errors (100-VU 15-min staging k6 test not run locally) |

# M4 (finance and communication) {#m4}

**Date:** 2026-12-24 · **Branch:** `feat/m4-finance-communications` (from `main` at `5fd9a02`) · **Migration head:** `0007` · **Machine:** Windows 11, Node 24.18, pnpm 11.22, Python 3.14, PostgreSQL 17, Redis 7 · synthetic records only

| Check | Result |
|---|---|
| Full API suite against real PostgreSQL + Redis, as runtime role `schoolos_app` (`NOBYPASSRLS`) | ✅ **423 passed, 0 failed, 0 skipped** (84 new M4 tests + 339 P1/M2/M3 regression tests) |
| ruff (`ruff check .`), mypy strict (`mypy app` — 115 source files) | ✅ 0 issues |
| ESLint (`--max-warnings=0`), Prettier (`--check .`), TypeScript (`pnpm typecheck` across 9 workspaces) | ✅ 0 warnings, 0 errors |
| JS unit tests (`pnpm test`) | ✅ **92 passed** (tokens 39, types 26, brand 17, api-client 10) |
| Web and marketing production builds (`pnpm build`, Next.js 16.5.1 Turbopack) | ✅ 91 web routes + 13 marketing routes built |
| Mobile Android & iOS Hermes bundles (`expo export --platform android --platform ios`) | ✅ Android (3,620 modules, 5.8 MB) & iOS (3,625 modules, 5.8 MB) built · **not run on a device or emulator** |
| **M4 browser E2E** (`tests/e2e/m4-flow.mjs`, production web build + live FastAPI, Chrome) | ✅ **25/25 steps passed** (0 uncaught page errors; 14 synthetic accounts retired automatically) |
| Accessibility scan (axe WCAG 2.0/2.1/2.2 A & AA) across all M4 screens & roles, light and dark | ✅ 0 serious or critical violations |
| Small-screen responsive layout check (`360 px` width) across all M4 screens & roles | ✅ 0 sideways scroll |
| Development database upgrade `0006 → 0007` | ✅ Verified pre-M4 `pg_dump -Fc` backup taken first (7.38 MB); existing 4,890 synthetic local accounts preserved unmodified |

### M4 API test files (84 tests)

| File | Covers |
|---|---|
| `test_m4_billing.py` | Finance settings, fee heads, versioned fee plans, admin-only activation, bulk & single assignments, concession approval & revocation (including `second_approver` four-eyes), integer minor-unit fee calculation & tax, single/bulk invoice generation & idempotency |
| `test_m4_ledger.py` | Append-only ledger & derived balance invariants, partial & multi-invoice allocations, over-allocation prevention, cheque pending/cleared/bounced lifecycle, credit notes, refunds & reversal entries, reproducible PDF receipts/invoices/statements, daily close reconciliation, formula-safe CSV reports |
| `test_m4_gateway.py` | Built-in Simulator & Razorpay Payment Links adapter (mocked HTTP), hosted checkout creation, raw-body HMAC-SHA256 webhook verification, forged/replayed/duplicate webhook rejection, declined payment non-crediting, lost-webhook reconciliation polling, idempotent refunds, `SCHOOLOS_PAYMENTS_LIVE_ENABLED=false` guard |
| `test_m4_communication.py` | Announcement targeting, scheduling, immutability, attachments, read/acknowledgement tracking; controlled parent–school conversations (teacher-section boundary, admin escalation/closure, students blocked `403`); in-app notification center, contact preferences, scheduled reminder rules & idempotent worker execution |
| `test_m4_isolation.py` | `FORCE ROW LEVEL SECURITY` on all 32 M4 tables under `schoolos_app`, cross-school `404` isolation on invoices/payments/receipts/statements/announcements/conversations/files, unauthorized role refusals (`accountant` cannot approve/activate, `teacher` blocked from finance, `student` blocked from messaging, `parent` restricted to verified children) |
| `test_m4_providers.py` | Amazon SES v2 SigV4 + SNS X.509 bounce/delivery verification (mocked), Meta WhatsApp Cloud API approved-template & `X-Hub-Signature-256` verification (mocked), dev-mode zero-real-send guarantee |

### M4 E2E acceptance flows (`tests/e2e/m4-flow.mjs`, 25/25 passed)

1. All 6 roles sign in (admin MFA, accountant MFA, teacher, outsider teacher, student, parent OTP).
2. Admin configures school fee rules (partial online, two-person approval, cheque, categories) and connects the payment simulator.
3. Accountant defines fee heads and drafts a two-installment plan; accountant is refused activation (`403`); admin activates.
4. Accountant assigns the plan to the whole class.
5. Accountant requests a sibling concession; accountant cannot approve; admin approves.
6. Accountant previews and issues Term 1 invoices; re-running bills nobody twice.
7. Concession appears on the invoice; parent opens linked child's invoice only.
8. Parent initiates partial online payment; browser return is NOT treated as confirmation.
9. Provider's signed webhook confirms payment; ledger updates once; receipt generated.
10. Repeated, replayed, and forged webhooks change nothing.
11. Declined payment credits nothing; lost-webhook payment recovered via provider reconciliation.
12. Accountant records cash and cheque; cheque counts only after bank clearance.
13. Refund requires administrator approval and creates a new ledger entry without altering the original payment.
14. Admin completes daily close matching payments less refunds and downloads all reports.
15. Admin creates section-targeted parent announcement with PDF attachment and publishes.
16. Announcement reaches only the chosen audience.
17. Parent reads and acknowledges; admin sees acknowledgement reach.
18. Parent messages child's teacher, teacher replies; outsider teacher and students blocked.
19. Admin enables SMS and a 3-day pre-due fee reminder rule.
20. Worker sends reminder once, records delivery state, and leaves all balances untouched.
21. Teachers, students, and parents cannot access office finance operations.
22. School B's admin and accountant cannot reach any School A financial or communication record (`404`; signed-out PDF `401`).
23. WCAG 2.0/2.1/2.2 A/AA axe scan across all M4 screens of all roles (light & dark): 0 serious/critical violations.
24. 360 px responsive check across all M4 screens: 0 sideways scroll.
25. 0 uncaught page errors across all browser contexts.

Screenshots: `docs/assets/screenshots/m4/` (25 images).

**Not verified in M4 (stated plainly):**
- Mobile app not executed on a physical device or emulator (typechecked + Android/iOS bundles exported only).
- Razorpay, MSG91, Meta WhatsApp Cloud API, and Amazon SES v2 were verified only against development outboxes and mocked HTTP transports — not live vendor accounts.
- Load testing at multi-thousand-student scale, manual screen-reader audit, and independent penetration testing remain P4 work.

# M3 (academic experience) {#m3}

**Date:** 2026-12-16 · **Branch:** `feat/m3-academic-experience` · **Migration head:** `0006` · **Machine:** Windows 11, PostgreSQL 17, Redis 7 · invented records only

| Check | Result |
|---|---|
| API suite on a fresh database, as the runtime role `schoolos_app` | ✅ 297 passed (59 new) |
| ruff, mypy strict (85 files), ESLint, Prettier, TypeScript | ✅ |
| JS unit tests | ✅ 82 passed |
| Web and marketing production builds | ✅ |
| Browser flows in Chrome, production web build | ✅ P1 20/20 · M2 31/31 · M3 20/20 |
| Migration 0006 up, down and up; also as a non-superuser owner | ✅ |
| Development database 0005 → 0006 | ✅ backup restored first; all 41,607 rows kept |
| API Docker image: `run-worker` command, fonts, PDF module | ✅ |
| expo-doctor, Android and iOS bundles | ✅ 20/20, both built · **not run on a device or emulator** |
| pip-audit / pnpm audit | ✅ none known / 5 moderate, 0 high or critical |
| GitHub CI, CodeQL for `386cbe8` | ✅ runs [49836032582](https://github.com/kadapalanikith/schoolos/actions/runs/49836032582) and [49836032608](https://github.com/kadapalanikith/schoolos/actions/runs/49836032608); no new alerts |

| Tests | Cover |
|---|---|
| `test_m3_assignments.py` | Creation to feedback, access by role, deadlines on the server clock, file checks, photo location removed, school time zone |
| `test_m3_exams.py` | Clashes by API and database, two administrators at once, changes after publication, generated timetables |
| `test_m3_grading.py` | Grade limits, rounding, absent, exempt, missing, pass rules, ranks, weights |
| `test_m3_results.py` | Marks to published results, corrections, withdrawal, concurrent saves, database refusals, report cards |
| `test_m3_isolation_jobs_analytics.py` | Two schools, RLS on every table, notices, retries, worker takeover, analytics, agenda |
| `test_m3_mobile_sessions.py` | The mobile app's paths over bearer sessions, including sign-out |
| `tests/e2e/m3-flow.mjs` | The whole year in a browser: setup, exam, marks, approval, results, assignment, report card, PDF, correction, analytics, another school, accessibility, 360 px |

**Not covered:** the mobile interface, a real email provider, load at realistic volumes, a manual screen-reader review, and an independent penetration test.

Run the browser flow with `SCHOOLOS_E2E_SEED=1 pnpm e2e:m3` while the API, web and marketing are running. The flow runs the worker itself.

## Security triage before the merge

**Date:** 2026-12-16 · Why and what changed: [CODEQL_TRIAGE.md](./security/CODEQL_TRIAGE.md)

| Check | Before (`386cbe8`) | After |
|---|---|---|
| API suite on a fresh database, as `schoolos_app` | 297 passed | ✅ 331 passed (34 new, in `test_e2e_seed_safety.py`) |
| JS unit tests | 82 passed | ✅ 85 passed (3 new, in the API client) |
| P1, M2 and M3 browser flows, production builds | 20, 31, 20 | ✅ 20/20, 31/31, 20/20 |
| ruff, mypy strict, ESLint, Prettier, TypeScript | ✅ | ✅ |
| Migrations up, down and up | ✅ | ✅ |
| Web and marketing builds, expo-doctor, Android and iOS bundles | ✅ | ✅ still not run on a device |

After the three flows, every account in the E2E database was suspended, with no password and no open session left. The results for this commit on GitHub are in [PR #7](https://github.com/kadapalanikith/schoolos/pull/7).

# Production readiness: final verification

**Date:** 2026-12-15 · **Branch:** `feat/m2-production-readiness` · **Migration head:** `0005`

| Check | Result |
|---|---|
| API suite, superuser database owner | ✅ 238 passed (baseline 201) |
| API suite, non-superuser database owner | ✅ 238 passed |
| Migrations up, down and up again with data, both owners | ✅ schemas identical |
| JS unit tests | ✅ 82 passed |
| P1 E2E / M2 E2E, production builds | ✅ 20/20 · 31/31 |
| ruff, mypy strict (69 files), ESLint, Prettier, TypeScript | ✅ |
| Web and marketing builds; Android bundle; expo-doctor | ✅ · bundle only, **no device** · 20/20 |
| Backup and restore drill | ✅ local, invented data |
| pip-audit / pnpm audit | ✅ none known / 5 moderate, 0 high or critical |

**GitHub CI** for audit commit `9ed2d3e`, [PR #3](https://github.com/kadapalanikith/schoolos/pull/3): run [49568431919](https://github.com/kadapalanikith/schoolos/actions/runs/49568431919) passed all three jobs (238 API tests, 82 JS tests, dependency audits). CodeQL run [49568432336](https://github.com/kadapalanikith/schoolos/actions/runs/49568432336) reported 0 alerts. The browser flows run locally only.

`tests/test_production_readiness.py` (37 tests) covers the audit's findings, including races against a real database.
The M2 browser flow gained five steps: unsaved marks, promotion, period mode, accessibility and 360 px layout.
After rebuilding web or marketing, restart its server before an E2E run; a stale server fails at the first form.

# M2 (school operations) — final verification {#m2}

**Date:** 2026-12-15 · **Branch:** `feat/m2-school-operations` · **Machine:** Windows 11, Node 24.18, pnpm 11.22, Python 3.14 · **Database:** PostgreSQL 17 · **Redis:** 7 (Docker, `infrastructure/docker/docker-compose.yml`) · **Migration head:** `0004`

## Summary

| # | Check | Command | Result |
|---|---|---|---|
| 1 | API lint / format | `ruff check app scripts tests alembic` · `ruff format --check` | ✅ all checks passed · 101 files formatted |
| 2 | API types (mypy strict) | `mypy app` | ✅ 68 source files, 0 issues |
| 3 | **API suite against real PostgreSQL + Redis** (runtime role `schoolos_app`: non-owner, `NOBYPASSRLS`) | `pytest -q` | ✅ **201 passed, 0 failed, 0 skipped** |
| 4 | Migration 0004 round trip with data | `alembic downgrade 0003` → `upgrade head` | ✅ verified during M2 development (`students.status` widened/narrowed; P1 rows intact); migration unchanged since |
| 5 | Generated contract types in sync | `test_m2_types_sync.py` | ✅ |
| 6 | JS lint (ESLint 0 warnings + Prettier) | `pnpm lint` | ✅ |
| 7 | Typecheck (types, api-client, ui, web, marketing, mobile) | `pnpm typecheck` | ✅ |
| 8 | JS unit tests | `pnpm test` | ✅ **82/82**: tokens 39, types 20 (+2 M2 navigation), brand 17, api-client 6 |
| 9 | Web + marketing production builds | `pnpm build` | ✅ (web includes every M2 route) |
| 10 | Mobile Android bundle (incl. `expo-camera`, QR rendering) | `pnpm --filter @schoolos/mobile export:check` | ✅ Hermes bundle 5.5 MB — **bundle only; not run on a device or emulator** |
| 11 | **M2 browser E2E** (real API, production web build, system Chrome, 3–4 concurrent browser contexts) | `pnpm e2e:m2` | ✅ **26/26 steps** (25 acceptance flows + no page errors) |
| 12 | P1 browser E2E (regression, updated for the new admission dialog and navigation label) | `node tests/e2e/p1-flow.mjs` | ✅ **20/20 steps** |
| 13 | Dependency audit (JS) | `pnpm audit` | 🟡 5 moderate, 0 high/critical — **same packages and versions as `main`** (`minimatch` via `expo/@expo/fingerprint`, `css-what` via `react-native-svg/css-select`); M2's new packages (`expo-camera`, `qrcode`) add none. CI gate `--audit-level high` passes |
| 14 | Dependency audit (Python) | `uvx pip-audit -r <uv export --no-dev>` | ✅ no known vulnerabilities |

**Totals:** 201 API tests + 82 JS unit tests = **283 automated tests passing**, plus 46 E2E steps (P1 20 + M2 26).

### M2 API tests per file

| File | Tests | Covers |
|---|---|---|
| `test_m2_rls.py` | 8 | FORCE RLS + `tenant_isolation` on all 22 tables; minimal grants (append-only tables have no UPDATE/DELETE); no-context invisibility; cross-school reads/writes; composite and role-bound FKs; settings per school |
| `test_m2_config_structure.py` | 8 | settings validation + audit; real IANA timezones; non-admins refused; overlapping years refused, one active; closing a year ends enrollments; holidays close the school; structure uniqueness and teacher-role FKs; teachers see only their own teaching |
| `test_m2_students.py` | 10 | concurrent auto admission numbers; search/filter/sort/pagination; section change keeps history **and puts the student on exactly one register that day**; promotion; transfer suspends sign-in; photos sniffed, **metadata stripped**, access-controlled; teacher class lists scoped; CSV preview/commit; all-or-nothing commit; cross-school 404 |
| `test_m2_people.py` | 3 | staff directory (masked contacts), concurrent employee-ID allocation unique, case-insensitive clash refused, profile validation and strict input, teachers/parents refused, guardian directory, cross-school 404 |
| `test_images.py` | 9 | EXIF/XMP/text metadata removed from JPEG, PNG, WebP; image segments kept; idempotent; malformed files rejected |
| `test_m2_timetable.py` | 4 | explained conflicts (section, teacher, room); **concurrent double-booking: exactly one 201**; published versions immutable (API and trigger); role-scoped views |
| `test_m2_attendance.py` | 6 | assigned-section scoping; concurrent open → one register; date rules (future, outside year, non-working day, holiday); bulk mark, close (auto-absent), corrections with reasons; summaries and visibility; period mode |
| `test_m2_qr.py` | 9 | token signature, window and tampering; check-in once; **6 concurrent scans → 1 record**; not-on-register refused and audited; cross-school token useless; teachers/parents/garbage refused; closed/restarted sessions; expired window; teacher-assisted fallback |
| `test_m2_leave_dash_reports.py` | 5 | parent request → class teacher approval → absence becomes excused; staff leave and self-approval guard; dashboards from real data; **empty school shows no invented numbers**; reports JSON/CSV and access |
| `test_m2_types_sync.py` | 1 | generated TypeScript matches the Pydantic schemas |

### M2 E2E acceptance flows (`tests/e2e/m2-flow.mjs`)

Identities only are seeded (`tests/e2e/m2_seed.py`: one active school, admin with TOTP, three teachers, a parent). **Every school record is created through the product.**

| # | Flow | # | Flow |
|---|---|---|---|
| 1 | Admin MFA sign-in; empty dashboard with setup checklist, zero counts | 14 | Teacher sees today's classes and published timetable |
| 2 | Create + activate academic year, add term | 15 | Bulk + individual marking; persists after reload |
| 3 | Configure week and rules | 16 | Teacher refused on a section they don't teach (403) |
| 4 | Holiday on the calendar | 17 | QR shown; signed-in student checks in; duplicate idempotent |
| 5 | Class, sections, subjects, room, class-subject links | 18 | Forged token and teacher scan refused |
| 6 | Class teacher, assignments; duplicate assignment refused | 19 | Close register; correction requires a reason; kept in history |
| 7 | Admit 3 students (auto numbers, section, roll) | 20 | Parent OTP sign-in; sees only the verified child; other child 404 |
| 8 | CSV import: preview errors, nothing saved, commit valid rows only | 21 | Parent leave → class teacher approves → absence becomes excused |
| 9 | Search, filter by section | 22 | Teacher's own leave; can't self-approve; admin approves |
| 10 | Profile edit; section move with reason; history | 23 | Monthly register (printable) + CSV is `text/csv` and formula-safe |
| 11 | Student sign-in created; invitation accepted; login | 24 | Admin dashboard reflects real activity |
| 12 | Parent linked and verified | 25 | Transfer out: enrollment ends, sign-in blocked immediately |
| 13 | Bell schedule; draft; **live clash explanation**; publish | 26 | No uncaught page errors in any browser |

Screenshots: `docs/assets/screenshots/m2/` (12 images).

**Defects found by the E2E run and fixed:**
- **Same-day section move:** a student moved to another section that day appeared on both registers, and the admin dashboard counted "3 of 7" for 6 students. Fixed with exclusive enrollment ends (TD-034), plus an API regression test.
- **Duplicate accessible name:** the classes page's tab control and the "Section" field had the same accessible name. The control was renamed "Show".

The other failures during development were test-script issues: debounce waits, and the student invitation page wording.

### How to run the M2 E2E

```bash
docker compose -f infrastructure/docker/docker-compose.yml up -d
# API (development mode, the same SCHOOLOS_SECRET_KEY as the runner; web URL = the web origin)
SCHOOLOS_SECRET_KEY=… SCHOOLOS_WEB_APP_URL=http://localhost:3200 uv run uvicorn app.main:app --port 8000   # in apps/api
pnpm --filter @schoolos/web build && pnpm --filter @schoolos/web start                                   # port 3200
SCHOOLOS_E2E_SEED=1 SCHOOLOS_SECRET_KEY=… pnpm e2e:m2      # E2E_WEB_URL / E2E_API_URL / E2E_SHOTS_DIR to override
```

### Not verified in M2 (stated plainly)
- **Mobile:** no physical device or emulator run. Camera permission flows, QR scanning and every mobile screen are verified only by typecheck and the Android bundle.
- **Not run:** screen-reader and accessibility audits, load and performance tests, and production SMS (still the development outbox; MSG91 is tested only against a mocked transport).
- **CI:** passed on GitHub for PR #2 and `main` (runs 49377883638 and 49377919742).

# P1 (identity, tenancy, onboarding) — final verification

**Date:** 2026-12-14 · **Branch:** `feat/p1-identity-school-infrastructure` · **Machine:** Windows 11, Node 24.18, pnpm 11.22, Python 3.14, Docker 29.9.3 · **Database:** PostgreSQL 17 (`postgres:17-alpine`) · **Redis:** 7 (`redis:7-alpine`), both via `infrastructure/docker/docker-compose.yml`
**Migration head:** `0003`

## Summary

| # | Check | Command | Result |
|---|---|---|---|
| 1 | API lint / format | `ruff check .` · `ruff format --check .` | ✅ all checks passed · 73 files formatted |
| 2 | API types (mypy strict) | `mypy app` | ✅ 53 source files, 0 issues |
| 3 | **API suite against real PostgreSQL + Redis** (runtime role `schoolos_app`: non-owner, `NOBYPASSRLS`) | `pytest -q` with `SCHOOLOS_DATABASE_URL`, `SCHOOLOS_MIGRATION_DATABASE_URL`, `SCHOOLOS_REDIS_URL` exported | ✅ **138 passed, 0 failed, 0 skipped** (125 s) |
| 4 | Migrations on the dev database (with data) | `alembic downgrade 0002` → `alembic upgrade head` | ✅ `0003 (head)`; credentials copied back and forth |
| 5 | Migrations on an empty database | `upgrade head` → `downgrade base` → `upgrade head` | ✅ 14 tables at head; only `alembic_version` at base |
| 6 | JS lint (ESLint 0 warnings + Prettier) | `pnpm lint` | ✅ |
| 7 | Typecheck (all projects incl. web, marketing, mobile) | `pnpm typecheck` | ✅ |
| 8 | JS unit tests | `pnpm test` | ✅ **80/80**: tokens 39, types 18, brand 17, api-client 6 |
| 9 | Web + marketing production builds | `pnpm --filter @schoolos/marketing --filter @schoolos/web build` | ✅ marketing 13 static pages, web 56 |
| 10 | Mobile Android bundle | `npx expo export --platform android` | ✅ Hermes bundle 5.4 MB |
| 11 | **P1 browser E2E** (real API in development mode, **production** builds of web and marketing, system Chrome) | `pnpm e2e` | ✅ **20/20 steps** |
| 12 | CSP violations on key pages (web `/login`, `/invite`, `/reset-password`; marketing `/`, `/register`) | Playwright console capture (script outside repo) | ✅ 0 violations |
| 13 | Dependency audit (JS) | `pnpm audit` | 🟡 5 moderate, 0 high/critical — all transitive in mobile build tooling (see below) |
| 14 | Dependency audit (Python) | `uvx pip-audit -r <uv export --no-dev> --disable-pip --no-deps` | ✅ no known vulnerabilities |
| 15 | **Shared-user attack reproduced, then shown fixed** | probe as `schoolos_app` at revision 0002 and at 0003 (script outside repo) | ✅ see "Tenant ↔ identity boundary" |

**Totals:** 138 API tests + 80 JS unit tests = **218 automated tests passing**, plus the 20-step E2E.

### API tests per file

| File | Tests | Covers |
|---|---|---|
| `test_app.py` | 8 | app factory, error envelope, security headers incl. API CSP |
| `test_audit.py` | 7 | append-only audit (app role **and** owner), metadata filtering, denial records |
| `test_auth_otp.py` | 18 | parent OTP: expiry, single use, attempts, cooldown, limits, enumeration, logging |
| `test_auth_sessions.py` | 21 | password + MFA, cookie/CSRF, mobile rotation + reuse detection, expiry, revocation, hashes only |
| `test_guardians.py` | 10 | guardian link lifecycle; parents see only verified links |
| **`test_identity_boundary.py`** | **19** | **new:** tenant ↔ global identity boundary (below) |
| `test_onboarding.py` | 9 | registration, duplicates, approval/rejection, concurrency, suspension |
| `test_rbac.py` | 9 | registry parity, deny by default, route enumeration, role boundaries |
| **`test_sms_guard.py`** | **6** | **new:** SMS destination allow-list, hourly/daily budget, audit, invite-time check |
| `test_sms_provider.py` | 15 | MSG91 adapter contract (HTTP **mocked**), error classes, no-retry on timeout, no secret logging, production config |
| `test_tenancy_p1.py` | 10 | RLS on every P1 table under the non-owner role; cross-school API attempts |
| `test_tenant_isolation.py` | 6 | P0 RLS foundation |

### Tenant ↔ identity boundary (migration 0003)

Reproduction with the runtime role inside school A's transaction, for a teacher who is a member of schools A and B:

| Attempt | At 0002 | At 0003 |
|---|---|---|
| `UPDATE users SET email=…, status=…` on the shared teacher | `UPDATE 1` (**succeeded**) | `UPDATE 0` |
| `SELECT password_hash FROM users` | returned the hash | column no longer exists in `users`; `user_credentials` returns 0 rows to a tenant |
| `UPDATE memberships SET role='school_admin'` | allowed | rejected by `memberships_guard` |

`test_identity_boundary.py` (all as `schoolos_app`, real PostgreSQL):
- no identity column of a shared member can be updated from a school transaction (email, phone, name, status, login ID, last login), not even the acting admin's own row;
- `user_credentials` is invisible and unwritable to tenants; secret columns are gone from `users`;
- tenants can create only un-activated invitees (not `active`, `suspended`, or with a sign-in time), and nothing without a school context;
- no DELETE on `users`, `user_credentials`, `memberships` from tenant **or** identity scope;
- school A cannot see, suspend, revoke, re-role or un-accept school B's membership of the shared person;
- membership `role`, `user_id`, `school_id`, `created_by` and `accepted_at` are immutable (5 parametrized cases);
- a school can't create an already-accepted or `active` staff membership, set or force acceptance, or activate an unaccepted one; the person themself can;
- a school can't add a platform staff account (DB error and a clean API `409 member_not_allowed`, not a 500);
- an invitation can't name a different person or role than its membership; a guardian link can't target a teacher or admin membership;
- even platform scope can't change a membership's role; identity scope can't modify memberships;
- **legitimate multi-school use** works end to end through the API: school B invites a teacher from school A by email, the existing person is reused (name not overwritten), suspend → reactivate before acceptance returns to `invited` (regression for the old global-password check), school B can't start recovery for them, acceptance requires the existing password, and the teacher then signs in with both schools as workspaces.

### E2E steps (`tests/e2e/p1-flow.mjs`)

Marketing registration · duplicate refused · status pending · registration grants no access · operator CLI super admin + activation + MFA enrolment · approval · platform audit · school admin accepts invitation + MFA · approved school only reaches setup · setup → active · add parent, student, pending guardian link · parent OTP sign-in (dev SMS outbox) · pending link shows no data · parent blocked from admin APIs · verify link → child visible · revoke → access removed · school audit shows lifecycle · suspend school → members locked out · sign-out invalidates session · no uncaught page errors. **20/20 passed.**

How to run: start Postgres/Redis (compose), the API (`python -m uvicorn app.main:app --port 8000`, development mode), and web/marketing (`pnpm --filter @schoolos/web start`, `pnpm --filter @schoolos/marketing start` after building, or the `dev` scripts). Export `SCHOOLOS_SECRET_KEY` with the **same value the API uses** (the script runs the operator CLI); the API's built-in development default applies if `apps/api/.env` sets none. Then `pnpm e2e`. Screenshots go to `E2E_SHOTS_DIR` (default: OS temp).

### Dependency audit detail

| Severity | Package | Path | Assessment |
|---|---|---|---|
| moderate ×2 | `minimatch` <11.0.8 | `apps/mobile › expo › @expo/fingerprint` | build-time tooling only; not shipped in web/API; update with the next Expo patch |
| moderate ×3 | `css-what` <8.1.0 | `apps/mobile › react-native-svg › css-select` (also via `lucide-react-native`) | parses SVG CSS selectors from bundled icon assets, not user input; update when `react-native-svg` bumps `css-select` |

CI now runs `pnpm audit --audit-level high` and `pip-audit` (TD-031); it has passed on GitHub since PR #2.

## What was mocked or not verified

| Item | Status |
|---|---|
| **Production SMS (MSG91)** | **Not verified.** All OTP delivery in tests and E2E used the development outbox; the MSG91 adapter is tested only against a **mocked** HTTP transport built from the official API reference. No real SMS was sent. Staging verification with DLT-approved templates is required (`docs/integrations/SMS_PROVIDER_MSG91.md` §6) |
| Production email | No provider exists; dev outbox in tests/E2E (TD-025) |
| GitHub Actions CI (incl. the new dependency-audit job) | Not run at the time; since passed on `main` |
| Mobile on a device/emulator | Not run; typecheck and Android bundle only |
| iOS bundle | Not rebuilt in this session |
| Screen-reader walkthrough, Lighthouse | Not run |

## Problems found and fixed during P1 verification

1. **Shared-users tenant isolation (security):** migration 0002 let a school update or read the credentials of a person shared with another school, repoint memberships and change roles in place. Fixed by migration 0003 (TD-028).
2. **Reactivation logic:** reactivating a suspended, never-accepted membership made it `active` if the person had a password from **another** school. Now based on per-school `accepted_at`.
3. **SMS spend:** no global cap and international numbers accepted for parents (TD-029).
4. **No CSP** on web/marketing/API (TD-032).
5. **No dependency scanning** in CI (TD-031).
6. Test environment: integration tests need the DB/Redis URLs **exported** (the API reads `.env`, but the tests read `os.environ`); without them 11 tests fail with `KeyError` and 5 skip. Documented in HANDOFF.

---

## P0 report (historical, 2026-12-14)

**Date:** 2026-12-14 · **Machine:** Windows 11, Node 24.18, pnpm 11.22, Python 3.14.7, uv 0.12.5, Docker 29.9
**Rule:** a check is reported as passing only if it actually ran and passed in this session.

## Summary

| # | Check | Command | Result |
|---|---|---|---|
| 1 | Frozen install | `pnpm install --frozen-lockfile` | ✅ |
| 2 | Lint (ESLint, 0 warnings) + format (Prettier) | `pnpm lint` | ✅ (after fixing 2 errors, 2 warnings, and formatting drift found during the run) |
| 3 | Typecheck: 7 projects | `pnpm typecheck` | ✅ tokens, types, api-client, ui, marketing, web, mobile |
| 4 | Design tokens: WCAG AA contrast (light + dark), role parity, CSS in sync | `pnpm --filter @schoolos/tokens test` | ✅ 39/39 |
| 5 | Roles, permissions, navigation invariants | `pnpm --filter @schoolos/types test` | ✅ 17/17 |
| 6 | API client: success, error envelope, network error, timeout | `pnpm --filter @schoolos/api-client test` | ✅ 4/4 |
| 7 | Brand assets: sizes, ICO, iOS opacity, Android safe zone, appiconset, a11y names | `pnpm --filter @schoolos/brand-tools test` | ✅ 17/17 |
| 8 | Marketing production build | `pnpm --filter @schoolos/marketing build` | ✅ 10 static routes |
| 9 | Web production build | `pnpm --filter @schoolos/web build` | ✅ 6 static + 30 SSG routes |
| 10 | API lint / format | `ruff check .` / `ruff format --check .` | ✅ |
| 11 | API types (mypy strict) | `mypy app` | ✅ 18 files, 0 issues |
| 12 | Migrations | `alembic downgrade base` → `alembic upgrade head` → `alembic current` | ✅ `0001 (head)` |
| 13 | API tests incl. **RLS on real PostgreSQL 17** | `pytest -v -rs` | ✅ 14/14, 0 skipped |
| 14 | RLS flags in the database | `pg_class.relrowsecurity/relforcerowsecurity`, `pg_roles.rolbypassrls` | ✅ both tables t/t; `schoolos_app` bypassrls = f |
| 15 | Live readiness (API → Postgres + Redis) | `GET /api/v1/health/ready` | ✅ `{"status":"ok", database ok, redis ok}` |
| 16 | Mobile config and dependency health | `npx expo-doctor` | ✅ 20/20 (after fixing 2 issues) |
| 17 | Mobile Android bundle | `npx expo export --platform android` | ✅ Hermes bytecode 5.3 MB |
| 18 | Mobile iOS bundle | `npx expo export --platform ios` | ✅ Hermes bytecode 5.3 MB |
| 19 | API Docker image | `docker build -f infrastructure/docker/api.Dockerfile` then run | ✅ builds (309 MB), `/health/live` OK, runs as user `schoolos` |
| 20 | Visual QA: rendered UI | Playwright + Chrome (script outside repo) | ✅ see below |
| 21 | Secret hygiene | `git add -A --dry-run` scan; `git check-ignore` | ✅ only `.env.example` files tracked; `.env`, `.venv` ignored |

**Totals:** 77 JS unit tests + 14 API tests = **91 automated tests, all passing.**

## API test detail

```
test_liveness                                          PASSED
test_request_id_and_security_headers                   PASSED
test_unsafe_request_id_is_replaced                     PASSED
test_unknown_route_uses_error_envelope                 PASSED
test_validation_errors_do_not_echo_input               PASSED
test_app_errors_and_unhandled_errors                   PASSED
test_production_rejects_dev_credentials                PASSED
test_production_rejects_wildcard_cors                  PASSED
test_no_tenant_context_sees_nothing                    PASSED   (RLS, real Postgres)
test_tenant_sees_only_own_rows                         PASSED   (RLS)
test_cannot_write_into_another_tenant                  PASSED   (RLS WITH CHECK)
test_audit_events_are_append_only                      PASSED   (grants)
test_tenant_context_does_not_leak_across_transactions  PASSED   (pooled connection)
test_set_tenant_rejects_untrusted_strings              PASSED
```

## Visual QA

Pages: marketing home and register; web home, design system, teacher workspace and parent results. Viewports: 1440×900 and 390×844, in light and dark themes (20 screenshots).

| Check | Result |
|---|---|
| Browser console errors / page errors | ✅ 0 on every page |
| Horizontal overflow at 390 px and 1440 px | ✅ 0 px (after fixes: the hero headline, role tab strip and attendance grid were overflowing by 18 px on mobile; fixed with `min-w-0` on grid children and responsive headline sizing) |
| Attendance demo interaction (mark Absent, then Submit; confirmation shown) | ✅ |
| Theme bootstrap (no flash; dark tokens applied) | ✅ by inspection |
| Mobile badge stretching on web previews | ✅ fixed (`self-start`) |
| Brand assets inspected visually (logo, app icon, dark vertical lockup, OG image) | ✅ OG image recomposed after first review |

Selected screenshots: `docs/assets/screenshots/`.

## Problems found and fixed during validation

1. Token test script passed a directory to `node --test`, so the glob was fixed.
2. Brand generator read a pooled `Buffer`'s whole backing `ArrayBuffer`; fixed by slicing by offset.
3. Brand verifier measured the safe zone with symbol padding; corrected to the visible artwork extent.
4. `@schoolos/tokens` was missing from the web app's dependencies (typecheck caught it).
5. Expo doctor: removed the obsolete `android.edgeToEdgeEnabled`; deduplicated `react-dom` with a pnpm override.
6. A settings test read the developer's `.env`; isolated with `_env_file=None`.
7. Lint: an unused catch binding; a heading-content a11y finding (CardTitle now renders children explicitly).
8. Mobile overflow on the marketing home (three causes, above).

## Skipped or not verified

| Item | Reason |
|---|---|
| Running the mobile app on a device or emulator | No Android emulator or iOS simulator in this environment; config and bundles were verified instead |
| Screen-reader walkthrough (NVDA / TalkBack / VoiceOver) | Not available here; semantic roles and labels were reviewed in code and enforced by jsx-a11y lint |
| GitHub Actions CI run | Not run at the time; since passed on `main`. The workflow mirrors the locally verified commands |
| Lighthouse / Core Web Vitals | Not run in P0; recommended for P4 |
| Docker Compose `full` profile (API container plus deps together) | The image was built and smoke-tested standalone; the compose `api` service was not started |

## Environment-specific notes

Windows Application Control on this machine blocks some unsigned executables (uv's venv launcher, pytest/uvicorn `.exe` shims, SQLAlchemy's Cython extension, `biome.exe`). Workarounds are in HANDOFF.md §Local environment notes. They do not change project configuration for CI or Docker.
