# Implementation Status

**Phase:** P0, P1 (PR #1), M2 (PR #2), the production-readiness audit (PR #3, `4db8369`), M3 (PR #7, `5fd9a02`), and M4 (merged to `main` at `c353f2e343ede9735f5b55f7314e98487db34bc9`) are merged to `main`. **M5, Intelligence, Security, Scalability & Production Readiness, is implemented on `feat/m5-intelligence-security-launch` and not yet merged** ([report](./M5_COMPLETION_REPORT.md)).
**Branch:** `feat/m5-intelligence-security-launch` · **Verdict:** **NOT READY FOR REAL SCHOOL DATA** — Engineering complete, external/legal Gate B & pilot Gate C blockers remain ([Go/No-Go checklist](./PRODUCTION_GO_NO_GO_CHECKLIST.md)) · **Migration head:** `0008`

Legend: ✅ Implemented **and tested** (automated test and/or E2E) · 🟡 Implemented, verification partial (e.g. built/typechecked, not run on a device) · 🧪 Mocked · ❔ Unverified · ⏭ Deferred (not built in this phase, with reason) · ⛔ Blocked / external dependency

## M5 deliverables

| Item | Status | Evidence |
|---|---|---|
| Institutional intelligence APIs (admin, academic, authoritative finance) + explainable operational insights + CSV/PDF reports | ✅ | `test_m5_intelligence.py`; web `/app/analytics` (`InstitutionalIntelligencePanel`) |
| Nonce-based Content Security Policy (`apps/web/src/middleware.ts` + `layout.tsx`) | ✅ | `pnpm --filter @schoolos/web build` (91 routes); removes static `'unsafe-inline'` in production `script-src` |
| Step-up re-authentication (`POST /api/v1/auth/reauthenticate`, `require_recent_auth`) & breached-password screening | ✅ | `test_m5_security_storage_privacy.py` (offline denylist + HIBP k-anonymity range check) |
| Encrypted object storage (`LocalEncryptedStorage` AES-256-GCM + `S3ObjectStorage` SSE-KMS) & fail-closed malware scanning (`ClamAVScanner` + `SignatureScanner`), signed URLs & `file_download_audits` | ✅ / ⛔ | `test_m5_security_storage_privacy.py` (EICAR, executables, ClamAV fail-closed, cross-tenant `404`); production `clamd` + AWS S3 pending Gate B |
| Structured observability (`X-Correlation-ID`, W3C `traceparent`, `/health/detailed`, Prometheus `/health/metrics`, 12 alert rules) | ✅ | `test_m5_security_storage_privacy.py`; `infrastructure/monitoring/alerts.yml` |
| Automated encrypted PostgreSQL backup & isolated restore drill | ✅ | `scripts/ops/backup_and_restore_drill.ps1` verified (`12.18s` restore, 91/91 `FORCE RLS`, ledger intact) |
| Performance profiling (`EXPLAIN ANALYZE`) & load testing (`run_load_and_profile.py`, `load_test.js`) | 🟡 | Local 50-VU benchmark (80 RPS, 0% errors, p50 improved `-38.3%`); 15-min 100-VU staging k6 test pending staging infra |
| AWS `ap-south-1` Terraform IaC, security/SBOM CI (`security.yml`), cost model & deployment/incident runbooks | ✅ / ⛔ | `infrastructure/terraform/`, `.github/workflows/security.yml`, `docs/INFRASTRUCTURE_COST_ESTIMATE.md`; no paid resources provisioned |
| DPDP Act 2023 / Rules 2025 technical capabilities (`guardian_consents`, `privacy_requests`, `/me/privacy-export`) & readiness report | ✅ / ⛔ | `test_m5_security_storage_privacy.py`; qualified legal counsel sign-off pending Gate B |
| Mobile readiness (`expo-doctor`, Android/iOS Hermes bundles) | 🟡 ⛔ | `expo-doctor` 20/20, Android & iOS 5.8 MB bundles exported; physical device testing pending Gate B |
| Pilot readiness runbook (Sri Balmiki High School, Kadiri — generic multi-tenant workflow) | ✅ / ⛔ | `docs/SCHOOL_PILOT_RUNBOOK.md`; real-data onboarding blocked until Gates A+B+C pass |

## M4 deliverables

| Item | Status | Evidence |
|---|---|---|
| Finance settings (currency, prefixes, fiscal year, tax label, payment methods, dual approval) | ✅ | `test_m4_billing.py`; E2E step 2 |
| Fee heads, versioned fee plans, installments, late-fee rules, admin-only activation | ✅ | `test_m4_billing.py`; E2E step 3 |
| Student/bulk fee assignments & concession approval workflow (reason, approver, audit) | ✅ | `test_m4_billing.py`; E2E steps 4–5 |
| Single & bulk invoice generation, concurrency-safe numbering, idempotency, snapshots | ✅ | `test_m4_billing.py`; E2E steps 6–7 |
| Append-only student ledger, derived balances, partial payments, allocations, cheques, credits, refunds | ✅ | `test_m4_ledger.py`; E2E steps 8–13 |
| Payment gateway abstraction + Built-in Simulator (hosted checkout, signed HMAC webhook, replay protection, reconciliation, refund) | ✅ | `test_m4_gateway.py`; E2E steps 2, 8–11 |
| Razorpay Payment Links adapter (`SCHOOLOS_PAYMENTS_LIVE_ENABLED=false` gate) | 🧪 | `test_m4_gateway.py` (mocked HTTP transport; **not exercised against live/sandbox Razorpay**) |
| Reproducible PDF invoices, receipts, ledgers, annual statements, refund receipts & formula-safe CSV reports | ✅ | `test_m4_ledger.py`, `test_m4_isolation.py`; E2E step 14 |
| Daily close reconciliation & financial dashboards from real transaction data | ✅ | `test_m4_ledger.py`; E2E step 14 |
| Announcements (targeting, scheduling, immutability, attachments, acknowledgements, audit) | ✅ | `test_m4_communication.py`; E2E steps 15–17 |
| Controlled parent–school conversations (teacher-section boundary, admin oversight, no child–adult DMs) | ✅ | `test_m4_communication.py`; E2E step 18 |
| In-app notification center, contact preferences & WhatsApp opt-in consent | ✅ | `test_m4_communication.py`; E2E steps 19–21 |
| Scheduled reminder rules, idempotent outbox worker, retries, failure visibility & manual retry | ✅ | `test_m4_communication.py`; E2E steps 19–20 |
| Outbound SMS (MSG91), WhatsApp (Meta Cloud API), Email (Amazon SES v2 + SNS) adapters | 🧪 | `test_m4_providers.py`, `test_sms_provider.py` (dev outbox + mocked HTTP transports; **not verified against live vendor accounts**) |
| Forced RLS, composite FKs, `accountant` MFA role & tenant isolation on all 32 tables | ✅ | `test_m4_isolation.py`, `test_rbac.py`; E2E steps 21–22 |
| Web: admin, accountant, teacher, student & parent finance + communication workflows (light/dark, WCAG AA, 360 px) | ✅ | `tests/e2e/m4-flow.mjs` (25/25 steps, 0 serious axe violations, 0 sideways scroll) |
| Mobile: parent fees/checkout/receipts, announcements, messages, notices, preferences | 🟡 ❔ | Typecheck + Android & iOS Hermes bundles built; **never run on a device or emulator** |

## M3 deliverables (merged in PR #7, `5fd9a02`)

| Item | Status | Evidence |
|---|---|---|
| Assignments: create, files, publish, hand in, return, resubmit, review, release | ✅ | `test_m3_assignments.py` (8); E2E 11–12 |
| Deadlines, late work, file type and size enforced by the server | ✅ | same |
| Exam types, exams, papers, sittings, generated timetable | ✅ | `test_m3_exams.py` (6); E2E 2–3 |
| Clashes refused, also with two administrators saving at once | ✅ | same |
| Timetable changes after publication: reason, history, notice | ✅ | same |
| Marks: bulk entry, validation, revisions, approval workflow, history | ✅ | `test_m3_results.py` (12); E2E 6–9 |
| Configurable grading with exact decimals | ✅ | `test_m3_grading.py` (13) |
| Results: versions, corrections, withdrawal; families see published ones only | ✅ | `test_m3_results.py`; E2E 8–10, 15 |
| Report cards: one or several exams, remarks, review, print, PDF, bulk PDF, history | ✅ | same; E2E 13–15 |
| Analytics for administrators, teachers, students and parents | ✅ | `test_m3_isolation_jobs_analytics.py` (11); E2E 16 |
| Agenda in the calendar and on dashboards | ✅ | same |
| In-app notices and the worker: retries, no duplicates, takeover after a crash | ✅ | same; E2E 5 |
| Email copies of notices | 🧪 | Off by default. Tested with the development outbox; no provider verified |
| Forced RLS and tenant isolation on all 20 tables | ✅ | same; E2E 17 |
| Web: responsive, light and dark, accessible | ✅ | axe scan and 360 px checks, E2E 18–19. No manual screen-reader review |
| Mobile: assignments, marks, exams, results, report cards, notices | 🟡 ❔ | Typecheck, Android and iOS bundles; the API paths over phone sessions in `test_m3_mobile_sessions.py`. **Never run on a device or emulator**; no mobile interface tests |

### Deferred

| Item | Why |
|---|---|
| Fees, announcements, push, languages | Outside the M3 brief ([roadmap](./DEVELOPMENT_ROADMAP.md)) |
| Absence notices, automatic closing of registers | Outside the M3 brief; the worker they need now exists |
| Malware scanning, object storage | Needs hosted infrastructure |
| One entry for an exam hall shared by several sections | Two room entries work today |
| Exams, results and report card administration on the phone | Better on a large screen; available on the web |

## M2 deliverables (master prompt sections A–J)

| § | Item | Status | Evidence |
|---|---|---|---|
| A | School profile incl. timezone (IANA-validated) | ✅ | `test_profile_update_accepts_real_timezones_only`; E2E 1–3 |
| A | Academic years (no overlap, one active, close ends enrollments), terms | ✅ | `test_years_cannot_overlap_and_only_one_is_active`, `test_closing_a_year…`; E2E 2 |
| A | Working days, school hours, attendance mode/rules, numbering, QR timings, leave approver | ✅ | `test_settings_update_is_validated_and_audited`; E2E 3 |
| A | Holidays and calendar events (holiday closes the school) | ✅ | `test_holidays_close_the_school`; E2E 4 |
| A | Historical preservation (year-scoped rows, deactivate/end never delete, append-only history) | ✅ | TD-033; `test_m2_rls.py` grants + append-only |
| B | Classes, sections, subjects, rooms; activate/deactivate | ✅ | `test_structure_uniqueness_and_teacher_roles`; E2E 5 |
| B | Class-subject links, teaching assignments (one active per section+subject), class teachers (role-bound FK) | ✅ | same + E2E 6 |
| B | Enrollment | ✅ | `test_m2_students.py`; E2E 7, 10 |
| C | Admission, auto admission numbers (concurrency-safe), profile | ✅ | `test_auto_admission_numbers…`; E2E 7, 10 |
| C | Photos (sniffed, ≤ 512 KB, metadata stripped, scoped access) | ✅ | `test_photos_are_sniffed_and_access_controlled`, `test_images.py` |
| C | Section change, promotion, transfer/withdrawal (sign-in suspended), history | ✅ | `test_section_change…`, `test_promotion_to_next_year`, `test_transfer…`; E2E 10, 25 |
| C | Search, filter, sort, pagination | ✅ | `test_search_filter_sort_and_pagination`; E2E 9 |
| C | CSV import: template, preview, duplicates, row errors, transaction safety | ✅ | `test_csv_import_preview…`, `test_csv_commit_is_all_or_nothing`; E2E 8 |
| C | Promotion UI (bulk), capacity enforced | ✅ | E2E 27 |
| D | Staff directory, employee IDs (concurrency-safe sequence, case-insensitive uniqueness), profiles, assignments view | ✅ | `test_m2_people.py` (3); E2E 6 |
| E | Guardian directory, multiple links, verify/revoke, verified-only access | ✅ | P1 `test_guardians.py`, `test_guardian_directory_is_admin_only_and_shows_links`; E2E 12, 20 |
| F | Periods, versions, slots, publish, history | ✅ | `test_published_versions_are_immutable_history`; E2E 13 |
| F | Conflict detection inside transactions, with explanations | ✅ | `test_conflicts_are_explained_before_saving`, `test_concurrent_double_booking_is_impossible`; E2E 13 |
| F | Weekly / daily / class / teacher / room views | ✅ | `test_role_scoped_timetable_views`; E2E 14 |
| G | Manual attendance: bulk, statuses, notes, close, corrections with reasons, summaries | ✅ | `test_bulk_mark_close_and_corrections`, `test_summaries_and_visibility`; E2E 15, 19 |
| G | Teachers limited to assigned sections | ✅ | `test_teachers_take_attendance_only_for_assigned_sections`; E2E 16 |
| G | Period-mode attendance | ✅ | `test_period_mode_needs_a_lesson_period` (API); web E2E 28; mobile not run on a device |
| G | QR: signed short-lived token bound to school+session, authenticated student, enrollment check, idempotent, expiry, close, audit | ✅ | `test_m2_qr.py` (9); E2E 17–18 |
| G | QR live roster, teacher-assisted fallback | ✅ | `test_teacher_assisted_fallback_in_qr_session`; web QR panel in E2E 17 |
| G | Expo camera scanner, permission handling | 🟡 ❔ | Built, typechecked, in the Android bundle; **never run on a device** |
| H | Student + teacher leave, approval, self-approval guard, attendance integration | ✅ | `test_parent_requests…`, `test_staff_leave…`; E2E 21–22 |
| I | Admin / teacher / student / parent dashboards from real data only | ✅ | `test_dashboards_reflect_real_data_only`, `test_empty_school_dashboard_has_no_invented_numbers`; E2E 1, 14, 20, 24 |
| J | Reports: 10 kinds, CSV (formula-safe) + printable | ✅ | `test_reports_json_csv_and_access`; E2E 23 |
| — | RLS on every new table under the non-owner role | ✅ | `test_m2_rls.py` (8) |
| — | Migration preserves data | ✅ | round trip with data (TESTING_REPORT §M2) |
| — | Auth, RBAC, tenant context, validation, audit on every endpoint | ✅ | `test_rbac.py` route enumeration (covers new routes) + per-area tests |
| — | Web: responsive, empty/loading/error/confirmation states | ✅ | Automated WCAG A/AA scan of 25 screens in light and dark, and 360 px layout (E2E 29–30); no manual screen-reader review |
| — | Mobile teacher/student/parent flows, network failures, success only after server confirmation | 🟡 ❔ | Code review + typecheck + bundle; **no device run** |
| — | 25 E2E acceptance flows | ✅ | `tests/e2e/m2-flow.mjs` 31/31 (25 flows plus readiness checks) |
| — | Docs | ✅ | architecture, API, DB, permissions, import guide, QR security, TD-033–041, testing, handoff, completion report |

### Deferred (not built in M2)

| Item | Why | Where next |
|---|---|---|
| Absence notifications; auto-close registers at day end | The worker was built in M3 (TD-046); these uses of it were not | later |
| Mobile offline queue with idempotency keys | needs the worker/sync design; registers are online-only, and failures are reported, never faked | M3/P4 |
| Guardian consent capture | belongs with the DPDP legal review and the notices/communication module | M3/P4 |
| QR device binding / proximity | privacy review required (TD-037) | later |
| Photo object storage | not needed at pilot scale (TD-039) | before scale |
| Attendance partitioning | volume not yet relevant | P4 |

## P1 deliverables (DEVELOPMENT_ROADMAP.md §P1): merged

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
| 18 | CI with audit scanning | 🟡 | `dependency-audit` job runs and passes on GitHub (run 49377919742). CodeQL added; its first scan of `main` opened 3 alerts, now [triaged](./security/CODEQL_TRIAGE.md). Dependabot configured; starts once merged |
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
| Background worker | ✅ M3 (TD-046) |

### Web, marketing, mobile
| Item | Status |
|---|---|
| Marketing: API-backed registration with validation, duplicate handling, reference code, status check; CSP | ✅ |
| Web: all P1 flows above; permission-derived navigation; CSP | ✅ (E2E) |
| Mobile: P1 sign-in and read-only admin lists | 🟡 bundle only, not run on device |

## Known gaps

See [HANDOFF.md](./HANDOFF.md#known-issues) and the classification in [PHASE_P1_COMPLETION_REPORT.md](./PHASE_P1_COMPLETION_REPORT.md) §10.
