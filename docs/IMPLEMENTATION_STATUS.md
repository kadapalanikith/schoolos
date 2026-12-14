# Implementation Status

**Phase:** P0 complete and approved (2026-12-14). **P1 implementation complete, awaiting review** (2026-12-14). P2 not started.
**Branch:** `feat/p1-identity-school-infrastructure` (not pushed; `main` untouched) · **Migration head:** `0003`

Legend: ✅ Completed and verified · 🟡 Partially completed · 📐 Planned (designed, not built) · ⛔ Blocked / external dependency

The P0 deliverable table is in git history (commit `495bcdf`); everything in it remains ✅.

## P1 deliverables (DEVELOPMENT_ROADMAP.md §P1)

| # | Deliverable | Status | Evidence / notes |
|---|---|---|---|
| 1 | Users, sessions (web cookie + CSRF, mobile rotating tokens), Argon2id, rate limiting, password reset, admin MFA | ✅ | TD-021–023; `test_auth_sessions.py` (21) |
| 2 | Parent phone + OTP login | ✅ (development SMS) | TD-017; `test_auth_otp.py` (18); E2E |
| 3 | SMS provider abstraction: development outbox + MSG91 adapter | 🟡 | Adapter built and tested against a **mocked** HTTP transport only. **Production SMS not verified**; DLT registration and staging verification pending (⛔ business dependency) |
| 4 | SMS spend guard (country allow-list, global hourly/daily budget) | ✅ | TD-029; `test_sms_guard.py` (6) — added in the P1 security review |
| 5 | Registration → `school_applications` → platform review → school activation | ✅ | TD-024; `test_onboarding.py` (9); E2E |
| 6 | Memberships, invitations, role assignment, workspace switching (multi-role, multi-school) | ✅ | TD-019; multi-school flow proven in `test_identity_boundary.py` |
| 7 | **Tenant ↔ global identity boundary** for shared users | ✅ | Migration 0003, TD-028; `test_identity_boundary.py` (19) |
| 8 | `require(permission)`, scope checks, authorization matrix and route-enumeration tests | ✅ | TD-026; `test_rbac.py` (9) |
| 9 | Per-table RLS tests under the non-owner role | ✅ | `test_tenancy_p1.py` (10), `test_identity_boundary.py` |
| 10 | Append-only audit (school + platform) | ✅ | TD-027; `test_audit.py` (7) |
| 11 | Platform console: applications, schools (suspend/reactivate), audit, dashboard | ✅ | web `/app/platform/*`; E2E |
| 12 | School admin: setup, people/invitations, students (minimal), guardian links, audit | ✅ | web `/app/school/*`; E2E |
| 13 | Web sign-in, MFA enrolment, invitation/activation/reset, workspace selection, account security | ✅ | E2E 20/20 |
| 14 | Web CSP | 🟡 | Baseline CSP built (TD-032), 0 violations; nonce-based policy is before-production work |
| 15 | Workspace routing `/[school]/[role]` (roadmap wording) | 🟡 changed | Implemented as `/app/...` with the active school/role held in the **server-side session**, so no school id ever appears in, or is trusted from, the URL. Recorded as a deliberate deviation |
| 16 | Mobile sign-in (OTP/password/MFA), SecureStore tokens, single-flight refresh, workspace switcher, parent children, account | 🟡 | Typecheck and Android bundle ✅; **not run on a device or emulator** |
| 17 | OpenAPI → generated TS client | 🟡 | `@schoolos/api-client` is a **hand-written** typed client with contract types in `@schoolos/types` (6 tests). Generation from OpenAPI is not built |
| 18 | CI with audit scanning | 🟡 | `dependency-audit` job added (TD-031); **not run on GitHub** (nothing pushed). Dependabot/Renovate not added |
| 19 | Documentation | ✅ | TECHNICAL_DECISIONS TD-019–032, SECURITY_REQUIREMENTS, DATABASE_DESIGN, USER_ROLES_AND_PERMISSIONS, SMS_PROVIDER_MSG91, TESTING_REPORT, HANDOFF, PHASE_P1_COMPLETION_REPORT |

## Built code: what works

### API (`apps/api`)
| Item | Status |
|---|---|
| Migrations 0001–0003 (tenancy, identity/onboarding, identity boundary); upgrade/downgrade verified with data and on an empty DB | ✅ |
| Auth endpoints: password login, MFA verify/enrol, OTP request/verify, session, context selection, logout (one/all), sessions list/revoke, refresh (mobile), invitation preview/accept, activation, forgot/reset password, change password | ✅ |
| Public: school application submit, status check | ✅ |
| Platform: applications list/detail/approve/reject, schools list/detail/suspend/reactivate, audit, dashboard | ✅ |
| School: profile, setup, members (list/invite/suspend/reactivate/resend/revoke/recovery), students (list/create/issue login), guardian links (list/create/verify/revoke), audit; `/me/children` | ✅ |
| Operator CLI: provision platform super admin (activation link) | ✅ |
| Development outboxes (SMS, email) and their routes — development/test only | ✅ |
| Production email provider | 📐 before production (TD-025) |
| Background worker | 📐 P2 (TD-013) |

### Web, marketing, mobile
| Item | Status |
|---|---|
| Marketing: API-backed registration with validation, duplicate handling, reference code, status check; CSP | ✅ |
| Web: all P1 flows above; permission-derived navigation; CSP | ✅ (E2E) |
| Mobile: P1 sign-in and read-only admin lists | 🟡 bundle only, not run on device |

## Known gaps

See [HANDOFF.md](./HANDOFF.md#known-issues) and the classification in [PHASE_P1_COMPLETION_REPORT.md](./PHASE_P1_COMPLETION_REPORT.md) §10.
