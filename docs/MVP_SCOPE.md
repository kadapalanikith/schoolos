# MVP Scope

The **MVP** is a complete, pilot-ready school management product, delivered across phases **P1–P3** and hardened in **P4**. P0 (this phase) is the foundation and contains no operational school features.

## In scope for the MVP

| Capability | Phase | Must have | Should have |
|---|---|---|---|
| School registration and platform approval | P1 | Register, review, approve or reject, activate | Rejection reasons, re-application |
| Authentication and sessions | P1 | Sign-in, sign-out, reset, sessions, admin MFA | Parent OTP sign-in |
| Users, memberships and roles | P1 | Invite, assign roles, multi-role switching | Bulk invite |
| Tenant isolation | P0 (foundation) → P1 | RLS on every tenant table, server-derived tenant | Cross-tenant automated test suite per table |
| Audit trail | P0 (table) → P1 | Sensitive actions logged | Audit viewer with filters |
| Academic years, classes, sections, subjects | P2 | CRUD, one active year | Year rollover / promotion |
| Timetable | P2 | Periods, teacher–subject assignment | Conflict detection |
| Students, staff, guardians | P2 | Profiles, enrolment, guardian links | Spreadsheet import |
| Attendance: manual | P2 | Default-present register, edit window, notifications | Offline queue on mobile |
| Attendance: QR | P2 | Signed short-lived tokens, replay and duplicate protection | Rotating QR display mode |
| Exams, marks, report cards | P3 (built in M3) | Exams, marks grid, publish, PDF report cards | Grade schemes per board |
| Fees | P3 | Structures, dues, manual receipts | Online payments (may move post-MVP) |
| Notices and notifications | P3 | Targeted notices, push, in-app | SMS/WhatsApp adapter |
| Parent, student and teacher portals | P2–P3 | Role home screens, child switcher | — |
| Localisation | P3 | i18n framework, English | Telugu |
| Reports | P4 | Attendance, results and fee reports | Exports with audit |
| Production readiness | P4 | E2E tests, monitoring, backups, security review | Load testing |

## Explicitly out of scope for the MVP

Transport and GPS, hostel, library, inventory, payroll, LMS/content, video, biometric or face attendance, AI features, third-party app marketplace, and multi-currency.

## Definition of done (every phase)

- Features work end to end on web and mobile where specified.
- Tenant isolation tests exist for every new tenant table.
- Lint, typecheck and unit tests pass; builds succeed; API tests run against real PostgreSQL.
- Accessibility checks pass (contrast tokens, keyboard navigation, labels).
- Docs updated: `IMPLEMENTATION_STATUS.md`, `TESTING_REPORT.md`, `HANDOFF.md`.
- No feature is described as available before it is.
