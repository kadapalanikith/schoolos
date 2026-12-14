# Development Roadmap

Five phases. Each is a coherent, independently verifiable milestone with its own definition of done (see [MVP_SCOPE.md](./MVP_SCOPE.md)).

| Phase | Theme | Status |
|---|---|---|
| **P0** | Product foundation, research, branding, UX system, repository, marketing website foundation | **Complete, approved 2026-12-14** |
| **P1** | Authentication, multi-tenancy, school onboarding, authorization, user management | **Implemented, awaiting review** (see PHASE_P1_COMPLETION_REPORT.md) |
| **P2** | Students, teachers, parents, attendance (manual + QR), academic years, classes, subjects, timetable | Planned |
| **P3** | Examinations, marks, report cards, fees, portals, notifications | Planned |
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

## P2: The school day

- Academic years, terms, classes, sections, subjects, assignments, timetable.
- Students, staff profiles, guardians and guardian links, consent capture, spreadsheet import.
- Attendance: default-present registers, edit window, corrections with audit, absence notifications (worker).
- QR attendance per SECURITY_REQUIREMENTS §7. Mobile offline queue with idempotency keys.
- Today screens for teacher, school admin, parent and student. Background worker (library ADR).

## P3: Results, fees, communication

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
