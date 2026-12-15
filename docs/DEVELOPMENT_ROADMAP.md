# Development Roadmap

Five phases. Each is a coherent, independently verifiable milestone with its own definition of done (see [MVP_SCOPE.md](./MVP_SCOPE.md)).

| Phase | Theme | Status |
|---|---|---|
| **P0** | Product foundation, research, branding, UX system, repository, marketing website foundation | **Complete, approved 2026-12-14** |
| **P1** | Authentication, multi-tenancy, school onboarding, authorization, user management | **Complete, merged to `main` (PR #1, `8baee5f`)** |
| **P2 / M2** | Students, teachers, parents, attendance (manual + QR), academic years, classes, subjects, timetable, leave, dashboards, reports | **Complete, merged to `main` (PR #2, `39a5df8`)**; readiness audit in PHASE_M2_PRODUCTION_READINESS_REPORT.md |
| **P3 / M3** | Examinations, marks, report cards, fees, portals, notifications (+ M2 carry-overs below) | Planned, not started |
| **P4** | Analytics, reports, security hardening, E2E testing, deployment, production readiness | Planned |

## P1: Accounts and schools

- Users, sessions (web cookies, mobile tokens), Argon2id, rate limiting, password reset, admin MFA.
- **Parent phone + OTP login** (TD-017, SECURITY_REQUIREMENTS §3.1) with the **SMS provider abstraction**: development outbox + MSG91 adapter (TD-018). DLT registration runs in parallel (business task, see `docs/integrations/SMS_PROVIDER_MSG91.md`).
- Open school registration → `school_applications` → platform review → school activation.
- Memberships, invitations, role assignment, active-membership switching (multi-role, multi-school).
- `require(permission)` dependency, scope checks, authorization matrix tests; per-table RLS test helper.
- Platform admin console: applications, schools, audit log. School admin: staff invites, school settings.
- Web: sign-in, workspace routing `/[school]/[role]`, CSP. Mobile: sign-in, secure session, membership switcher.
- OpenAPI → generated TS client in `@schoolos/api-client`. CI with Dependabot and audit scanning.

## P2 / M2: The school day — implemented

> Built as planned except: **absence notifications and the background worker** (no worker yet), the **mobile offline queue**, and **consent capture** move to M3. The default-present register became an explicit "mark unmarked present" bulk action plus auto-absent on close; the edit window is 7 days for teachers (admins any time). See PHASE_M2_COMPLETION_REPORT.md §10.


- Academic years, terms, classes, sections, subjects, assignments, timetable.
- Students, staff profiles, guardians and guardian links, consent capture, spreadsheet import.
- Attendance: default-present registers, edit window, corrections with audit, absence notifications (worker).
- QR attendance per SECURITY_REQUIREMENTS §7. Mobile offline queue with idempotency keys.
- Today screens for teacher, school admin, parent and student. Background worker (library ADR).

## P3 / M3: Results, fees, communication

- **Carried over from M2:** background worker (TD-013), absence notifications to parents, auto-close of registers, mobile offline queue for registers, guardian consent capture, first physical-device test pass for the mobile app (QR scanning).

- Exams, grading schemes, marks grid, publish workflow, PDF report cards.
- Fee structures, dues, concessions, receipts; payment gateway evaluation.
- Notices with audiences and acknowledgements, push notifications, SMS/WhatsApp adapter.
- Parent and student portals complete. i18n framework with Telugu.

## P4: Production readiness

- Reports and exports (audited), ethical aggregate analytics.
- Playwright E2E (web), Maestro/Detox (mobile), load tests, accessibility audit.
- Infrastructure as code, staging and production, monitoring and alerting, backups and restore drills.
- OWASP ASVS L2 review, penetration test, DPDP legal review, incident runbook.
- Pilot onboarding: the first pilot school.
