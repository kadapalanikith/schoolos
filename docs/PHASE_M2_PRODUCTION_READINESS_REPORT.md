# M2 production readiness report

**Date:** 2026-12-15 · **Branch:** `feat/m2-production-readiness` (from `main` at `39a5df8`) · **Migration head:** `0005`
**Pull request:** [PR #3](https://github.com/kadapalanikith/schoolos/pull/3) (draft, not merged) · **Audit commit:** `9ed2d3e`
**Scope:** the whole application (P0, P1 and M2), audited after M2 was merged.

## 1. Verdict

**NOT SAFE FOR REAL STUDENT DATA.**

The application code has no known open critical or high finding. What is missing is around it: no hosted
environment, no running backups, no verified SMS or email delivery, no consent process, no legal review, and the
mobile app has never run on a phone. Section 9 lists what must change. Until then, use invented data only.

## 2. Baseline

| Fact | Verified value |
|---|---|
| M2 merge / M2 commit / P1 merge | `39a5df8` / `17c602c` / `8baee5f` |
| PR #2 | Opened 2026-12-14T19:52:35Z, merged 14 seconds later, before CI finished and without a review |
| CI on PR #2 and on `main` | Runs [49377883638](https://github.com/kadapalanikith/SchoolOS/actions/runs/49377883638) and [49377919742](https://github.com/kadapalanikith/SchoolOS/actions/runs/49377919742): all three jobs passed; the only annotations were Node 20 deprecations |
| Tests before any change | 201 API, 82 JS |

## 3. Findings fixed

Each finding was reproduced before it was fixed. Tests are in `apps/api/tests/test_production_readiness.py` unless stated.
Before the fixes, 26 of the first 28 reproduction tests failed.

| ID | Severity | Where | What was wrong, and how it showed | Fix |
|---|---|---|---|---|
| F-01 | High | `app/auth/service.py` | Authenticator codes could be guessed without limit by signing in again. 24 wrong codes were accepted with no lockout. Needs the password first. | 10 failures per account in 15 minutes, audited |
| F-05 | High | `app/core/ratelimit.py` and sign-in routes | Address limits counted successful sign-ins. The 31st person signing in from one school's connection was refused. | Successful attempts are refunded; failures still count |
| F-29 | High | migrations 0002, 0003; `alembic/env.py` | Migrations worked only with a superuser owner. On a managed database, 0003's copy of password hashes would have matched no rows, locking everyone out. | Scope is set inside the functions; verified with a non-superuser owner and data |
| F-02 | Medium | `api/v1/auth.py` | Invitation tokens were in a URL path, so they reached access logs. | `POST /auth/invitations/preview` with the token in the body; server access log disabled |
| F-03 | Medium | `api/v1/auth.py` | Accepting an invitation allowed unlimited password guesses for an existing account. | Per-account limit and audit |
| F-04 | Medium | `api/v1/auth.py` | Older reset links stayed valid after a password change, and response time showed which emails exist. | Other links are retired; email is sent after the response |
| F-08 | Medium | `db/session.py`, `core/logging.py` | Database errors logged personal data as query parameters. | Parameters hidden and exceptions scrubbed |
| F-10 | Medium | `core/middleware.py` | Request bodies had no size limit. | 1 MiB, or 8 MiB for import preview |
| F-12 | Medium | `core/config.py` | Production accepted plain-http URLs, unencrypted Redis and unencrypted database connections. | Production refuses to start |
| F-13 | Medium | `api/v1/leave.py` | A guardian whose link was revoked could still list and cancel the child's leave. | The link is checked on each request |
| F-14 | Medium | `services/retention.py` | Abandoned import previews kept children's data indefinitely. | Erased on expiry; `purge-expired` command |
| F-15 | Medium | `services/images.py` | Data after the end of a JPEG, and unknown WebP chunks, survived metadata removal. | Dropped; animations refused |
| F-16 | Medium | `api/v1/school.py` | Two administrators suspending each other at once left the school with none. | The school row is locked |
| F-17 | Medium | `api/v1/timetable.py`, migration 0005 | A published timetable could lose a lesson through a race. Reproduced by API and SQL. | Row locks and database triggers |
| F-18 | Medium | `api/v1/students.py` | Two concurrent enrolments fitted into one free place; promotion ignored capacity. | The section is locked and capacity enforced |
| F-19 | Medium | `api/v1/attendance.py` | The 7-day limit did not apply to a register left open. | It applies to marking and closing |
| F-21 | Medium | `api/v1/leave.py` | Six concurrent overlapping leave requests were all accepted. | The student is locked |
| F-25 | Medium | `api/v1/leave.py` | Leave approved while a register was closing left the child absent. | Registers are locked |
| F-26 | Medium | reports, dashboards, import | Query counts grew with school size. A 1,000-row import took 18 s; the web client gives up at 20 s. | Batched (section 5) |
| F-31 | Medium | guardians page | The parent list stopped at 100 with no search, so a larger school could not link most parents. | Search by name |
| F-32 | Medium | attendance page | Choosing another section discarded unsaved marks without asking. | Confirmation (E2E step 26) |
| F-06 | Low | `core/security.py` | Non-ASCII CSRF header caused a 500. | Safe comparison |
| F-07 | Low | `core/errors.py` | Refused requests were not audited. | `authz.denied`, at most once a minute per person and route |
| F-09 | Low | validation, CSV, QR | NUL bytes, odd digits, huge fields, unclosed quotes and extreme dates caused 500s. | Clear 4xx errors |
| F-11 | Low | `core/net.py` | Trusted proxies had to be fixed addresses, which load balancers do not have. | CIDR ranges |
| F-20 | Low | `api/v1/attendance.py` | The reason for adding a mark to a closed register was not in the audit trail. | Recorded |
| F-22 | Low | migration 0005 | One sign-in could be attached to two students. | Unique index |
| F-23 | Low | migration 0005 | School-scoped SQL could change the school's own suspension. No API route allowed it. | Trigger |
| F-24 | Low | `core/config.py` | A configuration error printed the secret value. | Input hidden |
| F-27 | Low | `api/v1/timetable.py` | Periods of a closed year could be edited. | Refused |
| F-28 | Low | `api/v1/auth.py`, forgot-password page | With email disabled, people were told a link had been sent. | Says that none was |
| F-30 | Low | `api/v1/attendance.py` | Totals read "2/1 marked" after a same-day transfer, and in period mode the section list showed a different register. | Totals include leavers; the list follows the period |
| F-33 | Low | people and guardians pages | Scrolled sideways at 360 px. | Controls wrap (E2E step 30) |
| F-34 | Low | `api.Dockerfile` | Build tool unpinned; uvicorn also interpreted proxy headers and logged URLs. | Pinned; both turned off |
| F-35 | Low | CI workflows | Actions used movable tags and the retired Node 20. | Pinned to release commits (section 8) |
| F-37 | Low | mobile app | A release build could use plain http; Android backup was allowed. | Release builds require https; backup off |
| F-38 | Low | web and marketing | No HSTS header. | Added |
| F-39 | Low | promotion page | Offered earlier years, and did not name students who were not moved. | Later years only; names and reasons shown |
| F-36 | Informational | `tests/test_onboarding.py` | The test that production hides the development outbox checked nothing. | Now checks the real route list |

## 4. Findings still open

| ID | Severity | What remains | Blocks a pilot? |
|---|---|---|---|
| O-01 | Medium | QR check-in can be cheated with a classmate's phone or a live relay. It does not prove presence or identity. See [security/ATTENDANCE_QR_SECURITY.md](./security/ATTENDANCE_QR_SECURITY.md). | No, if teachers confirm the roster |
| O-02 | Medium | No check against breached passwords; only a short common-password list. | Yes |
| O-03 | Medium | Sensitive administrator actions do not ask for the password or code again. | Yes |
| O-04 | Medium | Web scripts still allow `'unsafe-inline'` (TD-032). | No; fix before general release |
| O-05 | Low | Inviting an existing email or phone shows the inviting administrator that person's name. | No |
| O-06 | Low | Someone who knows a sign-in name can temporarily lock it out by failing on purpose. | No |
| O-07 | Low | Reuse of a stolen mobile refresh token is detected only for the token just before the current one. | No |
| O-08 | Low | A school administrator can start recovery for a colleague who is also an administrator. Audited. | No |
| O-09 | Low | Publishing a timetable does not recheck that its teachers are still active. | No |
| O-10 | Low | Five moderate advisories in mobile dependencies (section 8). | No |
| O-11 | Informational | Import warns about, but allows, going over a section's capacity. This is by design. | No |

## 5. Database and performance

- **Isolation:** every application table has row-level security enabled and forced. The runtime role owns nothing,
  cannot bypass RLS and cannot create objects. A catalogue test fails if a new table breaks this.
- **Migrations:** 0001 to 0005 were run upward with data, down to 0003 and back, and down to an empty database and
  back. They were run with a superuser owner and a non-superuser owner; the resulting schemas were identical.
- **Changed history:** 0002 and 0003 were edited. They had only run on development databases. 0005 brings a database that already ran the old versions to the same state.
- **Restore drill:** a dump restored into a new database with identical row counts in every table, RLS forced and
  the audit trail still append-only. See [guides/BACKUP_RESTORE_RUNBOOK.md](./guides/BACKUP_RESTORE_RUNBOOK.md).

Measured locally with 2,000 students, 50 sections and 240,000 attendance records:

| Operation | Queries before → after | Time before → after |
|---|---|---|
| Import commit, 1,000 rows | 9,030 → 28 | 18.0 s → 0.82 s |
| Class summary report | 377 → 21 | 1,652 → 179 ms |
| Absence report | 377 → 21 | 1,650 → 188 ms |
| Leave list, 300 requests | 615 → 17 | 1,070 → 74 ms |
| Administrator dashboard | 138 → 38 | 462 → 112 ms |
| Daily report | 119 → 19 | 412 → 69 ms |

These compare the same machine before and after. They are not a load test, and none has been done.

## 6. Web, accessibility and mobile

- Automated WCAG A/AA checks (axe) find no serious or critical problem on 25 staff, teacher and parent screens, in light and dark.
  17 administrator screens fit a 360 px viewport. Automated checks do not replace a screen-reader review, which has not been done.
- Promotion and period-mode attendance are now covered in a real browser.
- **Mobile is not verified on any device or emulator.** It type-checks, passes 20/20 expo-doctor checks and bundles for Android.
  Camera scanning, permissions and secure storage have never run.

## 7. SMS and email

- **SMS:** no message has been sent. MSG91 is tested only against a simulated service. There are no credentials and no DLT registration.
  Production refuses the development outbox; the country allow-list and spending limits are tested; codes are not logged.
- **Email:** no production provider exists. With email disabled, administrators pass one-time links on by hand.

## 8. Dependencies and CI

- **Python:** pip-audit finds no known vulnerabilities.
- **JavaScript:** five moderate advisories, none high or critical. All come through the mobile app.

| Package | Path | Used by the app? | Decision |
|---|---|---|---|
| `minimatch` 10.2.6 (2 advisories; fixed in 11.0.8) | `expo` → `@expo/fingerprint` | Build tool only | Wait for Expo; forcing a new major version risks the build |
| `css-what` 6.2.2 (3 advisories; fixed in 8.1.0) | `react-native-svg` → `css-select` | Our code does not use the CSS-in-SVG feature, and its parser text is absent from the Android bundle | Wait for `react-native-svg`, whose latest release still uses the old line |

- **Workflows:** actions are pinned to official release commits that run on Node 24. The three job names are unchanged.
  The API job now also runs migrations down and up.
- **Added:** CodeQL for Python, TypeScript and workflows, and Dependabot. CodeQL's first run reported no alerts in any of the three. Dependabot starts after this branch reaches `main`.

## 9. Required before real student data

| # | Requirement | Depends on |
|---|---|---|
| 1 | Legal review and a consent process ([compliance/INDIA_DATA_PRIVACY_READINESS.md](./compliance/INDIA_DATA_PRIVACY_READINESS.md)) | Legal counsel, the school |
| 2 | A hosted environment in India with TLS, secret storage, monitoring and alerts. Nothing is deployed. | AWS account, engineering |
| 3 | Automatic encrypted backups with a timed restore in that environment | Item 2 |
| 4 | SMS verified with real credentials and approved DLT templates | MSG91, DLT registration |
| 5 | A production email provider, or a written process for handing over links | Provider account |
| 6 | Mobile test on real Android phones, including QR scanning. Alternatively, pilot on web only. | Devices |
| 7 | O-02 and O-03 | Engineering |
| 8 | An incident and breach procedure with named people | The school, the operator |

An external penetration test is recommended before general release.

## 10. Branch protection

**Enabled on `main` on 2026-12-15** and read back from GitHub. Before that, GitHub reported the branch as not protected.

| Setting | Value confirmed by GitHub |
|---|---|
| Pull request required | Yes, with 0 required approvals, so the sole owner can merge |
| Required checks (from GitHub Actions only) | `JS/TS — lint, typecheck, test, build` · `API — ruff, mypy, pytest (with PostgreSQL + Redis)` · `Dependency audit — pnpm audit, pip-audit` |
| Branch must be up to date | Yes |
| Applies to administrators | Yes |
| Force pushes / deletion | Blocked / blocked |
| Conversations must be resolved | Yes |

CodeQL is not a required check. Renaming a required job blocks merging until this setting is updated.

## 11. Final verification

| Check | Baseline | Final |
|---|---|---|
| API tests, superuser database owner | 201 | **238 passed** |
| API tests, non-superuser owner | would not migrate | **238 passed** |
| JS unit tests | 82 | **82 passed** |
| P1 E2E | 20/20 | **20/20** |
| M2 E2E | 26/26 | **31/31** |
| ruff, mypy strict, ESLint, Prettier, TypeScript | pass | pass |
| Web and marketing builds, Android bundle, expo-doctor | pass | pass (doctor 20/20) |
| API container | not checked | builds, runs as non-root, refuses unsafe production settings |

**On GitHub**, for the audit commit `9ed2d3e` ([PR #3](https://github.com/kadapalanikith/schoolos/pull/3)):

| Job | Run | Result |
|---|---|---|
| JS/TS | [49568431919](https://github.com/kadapalanikith/schoolos/actions/runs/49568431919) | ✅ 82 tests passed; lint, types and builds passed |
| API | [49568431919](https://github.com/kadapalanikith/schoolos/actions/runs/49568431919) | ✅ 238 tests passed; ruff and mypy passed; migrations up, down and up |
| Dependency audit | [49568431919](https://github.com/kadapalanikith/schoolos/actions/runs/49568431919) | ✅ pip-audit: none known; pnpm: 5 moderate, 0 high or critical |
| CodeQL: Python, TypeScript, workflows | [49568432336](https://github.com/kadapalanikith/schoolos/actions/runs/49568432336) | ✅ 0 alerts |

No job reported a warning; the Node 20 deprecations are gone. The browser flows do not run in CI. Later commits have their own checks on the pull request page.

Two failures were seen on the way and explained. The accessibility step failed in 3 of 7 early runs because it measured colours
during a fade; it now waits, and passed in every run since. One P1 run failed because the marketing
server was still running an older build; it passed twice after a restart.
