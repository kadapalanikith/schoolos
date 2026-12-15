# Phase P1 Completion Report — Accounts, Tenancy and School Onboarding

**Date:** 2026-12-14 · **Branch:** `feat/p1-identity-school-infrastructure` · **Migration head:** `0003` · **Status:** **merged to `main`** (`8baee5f`, PR #1). Nothing pushed; `main` unchanged.

---

## 1. Executive summary

P1 delivers global user identity with per-school memberships, password + TOTP MFA sign-in for staff and admins, phone-OTP sign-in for parents, school registration → platform approval → setup → activation, a central deny-by-default RBAC, guardian links, append-only audit, and the web, marketing and mobile clients for these flows.

The final session found and fixed a **real cross-school account-takeover risk** in the shared `users` table (migration `0003`, TD-028). It also added an SMS spend guard, a baseline CSP and CI dependency scanning. Verification: **138/138 API tests** against real PostgreSQL 17 and Redis 7 under the non-owner role, **80/80 JS unit tests**, lint, typecheck and production builds clean, and the **P1 browser E2E 20/20**.

**Production SMS has not been verified.** All OTP delivery used the development outbox, and the MSG91 adapter has been tested only against a mocked HTTP transport.

## 2. Scope delivered against the roadmap

| Roadmap item | Result |
|---|---|
| Users, sessions, Argon2id, rate limiting, password reset, admin MFA | ✅ |
| Parent phone + OTP; SMS abstraction (dev outbox + MSG91) | ✅ dev / 🟡 MSG91 mocked only |
| Registration → applications → review → activation | ✅ |
| Memberships, invitations, roles, multi-school switching | ✅ (+ DB-enforced identity boundary) |
| `require(permission)`, scope checks, matrix tests, per-table RLS tests | ✅ |
| Platform console; school admin invites and settings | ✅ |
| Web sign-in and workspaces; CSP | ✅ / 🟡 baseline CSP (nonces before production) |
| Workspace routing `/[school]/[role]` | 🟡 deliberately implemented as `/app/...` with the context held server-side (no school id in URLs) |
| Mobile sign-in, secure session, membership switcher | 🟡 built; not run on a device |
| OpenAPI-generated TS client | 🟡 hand-written typed client instead |
| CI with Dependabot and audit scanning | 🟡 audit job added (not run on GitHub); Dependabot not added |

## 3. Commits and working-tree state

| Commit | Message |
|---|---|
| `495bcdf` (main, pushed) | chore: establish SchoolOS P0 foundation |
| `c1945c0` | feat(api): P1 identity, tenancy, onboarding, RBAC, guardians and audit |
| `50f0ed4` | feat(clients): P1 sign-in, workspaces, onboarding and registration UIs |
| `39d10e8` | docs: P1 security, database, architecture and MSG91 integration updates (partial) |

| _this commit_ | feat: complete P1 identity and school infrastructure — the security review and final documentation (27 modified, 6 new files) |

Files in the final commit:
- New (6): `alembic/versions/20261214_0003_tenant_identity_boundary.py`, `app/auth/credentials.py`, `app/integrations/sms/guard.py`, `tests/test_identity_boundary.py`, `tests/test_sms_guard.py`, and this report.
- Modified: auth, school, service, cli, config, middleware, models, SMS base/factory, test helpers, web/marketing `next.config.ts`, CI workflow, `.env.example` and docs.

Committed with approval on 2026-12-14; since merged through PR #1 (`8baee5f`).

## 4. Architecture and data model

- **Identity:** `users` (global profile) + `user_credentials` (secrets, identity/platform scope only) + `platform_role_assignments`; `memberships` (school × user × role) is the unit of authorization (TD-019, TD-028).
- **Tenancy:** shared schema with PostgreSQL RLS (`ENABLE` + `FORCE`) on every table; transaction-local context; runtime role `schoolos_app` is non-owner, `NOBYPASSRLS`, with no DELETE (TD-002, TD-020).
- **Sessions:** server-side, hashed tokens only; web cookie + CSRF behind a same-origin proxy; mobile rotating refresh tokens (TD-021).
- **Onboarding:** `school_applications` are separate from `schools`; approval creates the school, the first admin membership and an invitation atomically (TD-024).
- **Integrity in the database:** composite FKs (school-safe; invitation ↔ membership person/role; guardian ↔ parent membership), the membership guard trigger, and append-only audit triggers.

## 5. Database migrations

| Revision | File | Content | Verified |
|---|---|---|---|
| `0001` | `20261214_0001_tenancy_foundation.py` | `schools`, `audit_events`, `app.current_school_id()`, RLS, grants | P0 |
| `0002` | `20261214_0002_identity_onboarding.py` | users, platform roles, sessions, account tokens, applications, memberships, invitations, students, guardian links, platform audit; scope functions; append-only triggers | P1 |
| `0003` | `20261214_0003_tenant_identity_boundary.py` | **new.** `user_credentials` (data copied, columns dropped from `users`); new `users` insert/update policies; `memberships.accepted_at` (backfilled from accepted invitations, else `updated_at` for active staff rows); `app.user_has_platform_role()`; `app.guard_membership()` + `memberships_guard` trigger; unique keys `(school_id,id,user_id,role)` and `(school_id,id,role)`; invitation FK on `(school_id,membership_id,user_id,role)`; `guardian_links.parent_role` + FK on `(school_id,parent_membership_id,parent_role)`; grants; DELETE/TRUNCATE revoked | dev DB `0003 → 0002 → 0003` with data; empty DB `base → head → base → head` |

## 6. Database scopes and policies

| Setting | Meaning |
|---|---|
| `app.current_school_id` | tenant context from the server-side session |
| `app.current_user_id` | authenticated user (own rows; **membership acceptance**) |
| `app.scope = identity` | sign-in, activation, invitation acceptance, password flows |
| `app.scope = platform` | super admin endpoints, operator CLI, approval |
| `app.scope = registration` | public application insert only |

| Table | Tenant (school context) | identity | platform |
|---|---|---|---|
| `users` | SELECT members of this school; INSERT only `invited` + never signed in; **no UPDATE/DELETE** | read/write | read/write |
| `user_credentials` | **nothing** | read/write | read/write |
| `memberships` | own school, subject to the guard trigger | own rows (read) | read/write (trigger still applies) |
| `invitations`, `students`, `guardian_links`, `audit_events` | own school | invitation lookup by token | approval paths / audit read |
| `sessions`, `account_tokens` | own sessions only | read/write | read/write |

SECURITY DEFINER helpers return booleans only: `app.user_is_exclusive_to_school`, `app.user_has_platform_role`.

## 7. Roles, permissions and role changes

Roles: `platform_super_admin` (platform only); `school_admin`, `teacher`, `student`, `parent` (per school). Changes in this session (TD-026, TD-028, USER_ROLES_AND_PERMISSIONS.md):
- A membership's **role, person and school are immutable**. Changing a role means revoking the membership and inviting the person again. A second role is a second membership.
- A staff or student membership becomes **active only when the person accepts**. Only the person (or the platform scope) can record acceptance, and an existing user proves it with their current password.
- A school **cannot add a platform staff account** and **cannot modify any person's global identity**.
- Reactivation returns a never-accepted membership to `invited`. Admin recovery requires an accepted membership and a person exclusive to the school.

## 8. Authentication and password requirements

- Passwords: **Argon2id** (t=3, m=64 MiB, p=4); **10–128 characters**; rejected if common or made of fewer than 4 distinct characters; no composition rules; constant-work verification; rehash on login (TD-022). Stored only in `user_credentials`.
- MFA: TOTP required for platform super admins and school admins; enrolment at first sign-in; secret AES-GCM encrypted; single use per step (TD-023).
- Parents: phone OTP (6 digits, 5 minutes, single use, 5 attempts, 60 s cooldown, per-phone/IP limits, enumeration-safe, HMAC-stored) (TD-017).
- Tokens: activation 24 h, invitation 7 days, self-service reset 30 min, admin recovery 24 h, all single use and hash-stored. Web session 120 min idle / 12 h absolute; mobile 15 min access, 30 days idle / 90 days absolute refresh.

## 9. Shared-users tenant isolation: investigation and resolution

**Finding (0002):**
- `users_update` allowed any school with a membership for a person to UPDATE the whole global row, and tenant SELECT exposed `password_hash` and `totp_secret_enc`.
- Memberships could be repointed (`user_id`), re-roled in place, or marked active without the person's consent.
- Invitations weren't bound to their membership's person, and guardian links weren't bound to parent memberships.
- Reactivation trusted the person's global password state.

**Proof:** a probe as `schoolos_app` in school A's context against a teacher shared with school B gave, at 0002, `UPDATE users … → UPDATE 1`, a readable password hash and an in-place role escalation. At 0003 the results were `UPDATE 0`, no credential column, and the escalation refused.

**Resolution:** migration 0003 (§5, TD-028). This is a database-level fix, not an application-only check, and it holds even if application code is wrong. Multi-school membership is preserved and tested end to end.

**Tests:** `test_identity_boundary.py`, 19 tests on real PostgreSQL as the non-owner role. They cover cross-school updates, deletes, role changes, membership modifications, credential access, invitee-only inserts, platform-staff protection, composite-FK binding and the full legitimate multi-school API flow (§12).

## 10. Security gap review and classification

| Gap | Classification | Action in P1 |
|---|---|---|
| Shared-users tenant isolation | **Required before P1 completion** | ✅ Fixed (0003) |
| Reactivation using global password state | **Required before P1 completion** | ✅ Fixed (`accepted_at`) |
| SMS spending limits (no global cap; international parent numbers) | **Required before P1 completion** (correctness of the OTP design once MSG91 is on) | ✅ Built: allow-list + hourly/daily budget, audited (TD-029). MSG91 panel spend alerts still required before production |
| CSP | Baseline **required before P1 completion**; nonce-based **required before production** | ✅ Baseline on web, marketing and API (TD-032); 0 violations; E2E passes under the production policy. Nonces and reporting are open |
| Dependency scanning | **Required before production** (CI job added now) | ✅ CI job added (TD-031); local scan: pip-audit clean, pnpm 5 moderate in mobile build tooling. Dependabot/Renovate open |
| Breached-password checking | **Required before production** | Not built; common-password list only (TD-022). Plan: HIBP k-anonymity range API with fail-open timeout, or an offline top-N list |
| Sensitive-action re-authentication (step-up) | **Required before production** | Not built. Existing: current password for password change; existing password to accept an invitation; MFA at admin sign-in; 120-min idle timeout. Plan: recent-auth (≤ 10 min) TOTP/password for recovery, granting `school_admin`, platform approve/suspend |
| Production SMS verification (MSG91 + DLT) | **Required before production** | Not verified; mocked only |
| Production email provider | **Required before production** | Not built (TD-025) |
| Platform break-glass support access | **Deferred** (P2+) | Platform scope has no access to student data today |
| Alerting on OTP/SMS abuse spikes | **Deferred** (P4 monitoring) | Events are audited and logged (`sms_guard_refused`) |
| Separate DB roles per scope | **Deferred** (optional hardening) | Not needed after 0003; noted in TD-028 |

## 11. Environment variables

New in this session: `SCHOOLOS_SMS_ALLOWED_COUNTRY_CODES` (default `["91"]`), `SCHOOLOS_SMS_HOURLY_BUDGET` (500) and `SCHOOLOS_SMS_DAILY_BUDGET` (3000). The full P1 list (secret key, web URL, cookie, session lifetimes, trusted proxies, SMS/MSG91, email provider, web `SCHOOLOS_API_URL`, E2E variables) is in HANDOFF.md §4 and `apps/api/.env.example`. The integration tests read `SCHOOLOS_DATABASE_URL`, `SCHOOLOS_MIGRATION_DATABASE_URL` and `SCHOOLOS_REDIS_URL` from the process environment, and the E2E needs `SCHOOLOS_SECRET_KEY` equal to the API's.

## 12. Test results (exact, this session)

| Check | Result |
|---|---|
| Baseline before changes (same suite, env exported) | 113 passed |
| API suite after changes, real PostgreSQL 17 + Redis 7, non-owner role | **138 passed, 0 failed, 0 skipped** (125.05 s) |
| — per file | app 8 · audit 7 · auth_otp 18 · auth_sessions 21 · guardians 10 · **identity_boundary 19** · onboarding 9 · rbac 9 · **sms_guard 6** · sms_provider 15 · tenancy_p1 10 · tenant_isolation 6 |
| ruff check / ruff format --check / mypy app | passed / 73 files formatted / 53 files, 0 issues |
| Migrations | dev DB 0003→0002→0003 with data ✅; empty DB base→head→base→head ✅ |
| `pnpm lint` (ESLint 0 warnings + Prettier) | ✅ |
| `pnpm typecheck` | ✅ all projects |
| `pnpm test` | **80/80** (tokens 39, types 18, brand 17, api-client 6) |
| Web + marketing production builds | ✅ (web 56 pages, marketing 13) |
| Mobile Android bundle (`expo export`) | ✅ 5.4 MB Hermes |
| **P1 E2E** (`pnpm e2e`, production web/marketing builds, real API in development mode, Chrome) | **20/20 steps passed** |
| CSP console violations (5 key pages) | 0 |
| `pnpm audit` / `pip-audit` | 5 moderate (mobile build tooling), 0 high/critical / no known vulnerabilities |

## 13. Mocked or not verified

- **Production SMS (MSG91): not verified.** The development outbox was used everywhere, and the adapter was tested only against mocked HTTP. No real SMS was sent.
- Production email: none (development outbox).
- GitHub Actions CI, including the new audit job: not run at the time; it has since passed on `main`.
- Mobile app on a device or emulator; iOS bundle in this session; screen-reader and Lighthouse checks: not run.

## 14. Known limitations and security limitations

1. CSP still allows inline scripts (`'unsafe-inline'`) until nonces are added.
2. No breached-password corpus check; no step-up re-authentication beyond the cases in §10.
3. A school sets the display name of a brand-new invitee it creates (it can't rename existing people).
4. Parent memberships are active on creation (data still requires a verified guardian link); OTP proves phone possession only.
5. The SMS budget is global, so one abusive school can exhaust it for all until the window rolls over. Budgets need tuning to the pilot, plus alerting.
6. The invitation token is the only proof of email ownership for a brand-new person (standard; tokens are hashed, single use, 7 days).
7. 5 moderate JS advisories in mobile build tooling.
8. Privacy policy is a draft; DPDP legal review is pending. No production domain or contact email.

## 15. Remaining work

**Before P1 sign-off (reviewer actions):** push the branch (on approval) and confirm CI (including `dependency-audit`) passes on GitHub; then merge to `main`.

**Before production:**
- DLT registration and MSG91 staging verification, with panel spend alerts.
- A production email provider (SPF, DKIM, DMARC).
- Nonce-based CSP with reporting.
- Breached-password check.
- Step-up re-authentication.
- Dependabot or Renovate.
- Device testing of the mobile app.
- HSTS and a WAF at the edge.
- Legal review.

**Deferred / P2+:** break-glass support access, abuse-spike alerting (P4), OpenAPI-generated client, background worker (TD-013), full student management and the P2 school-day features.

## 16. Review checklist and next step

- [ ] Migration 0003 policies and trigger (`apps/api/alembic/versions/20261214_0003_tenant_identity_boundary.py`)
- [ ] `tests/test_identity_boundary.py` covers the attack surface you care about
- [ ] SMS budget defaults (500/h, 3000/day) and the India-only allow-list suit the pilot
- [ ] Baseline CSP acceptable for P1; nonce CSP before production
- [ ] Security classification in §10
- [x] Commit on `feat/p1-identity-school-infrastructure` (approved 2026-12-14)
- [ ] Approve push and merge

**Stopping here for review. P2 has not been started.**
