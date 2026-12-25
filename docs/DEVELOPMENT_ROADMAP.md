# Development Roadmap

Five phases. Each is a coherent, independently verifiable milestone with its own definition of done (see [MVP_SCOPE.md](./MVP_SCOPE.md)).

| Phase | Theme | Status |
|---|---|---|
| **P0** | Product foundation, research, branding, UX system, repository, marketing website foundation | **Complete, approved 2026-12-14** |
| **P1** | Authentication, multi-tenancy, school onboarding, authorization, user management | **Complete, merged to `main` (PR #1, `8baee5f`)** |
| **P2 / M2** | Students, teachers, parents, attendance (manual + QR), academic years, classes, subjects, timetable, leave, dashboards, reports | **Complete, merged to `main` (PR #2, `39a5df8`)**; readiness audit merged in PR #3 (`4db8369`) |
| **P3 / M3** | Assignments, examinations, marks, grading, report cards, academic analytics, notices, background worker | **Complete, merged to `main` (PR #7, `5fd9a02`)** ([report](./PHASE_M3_COMPLETION_REPORT.md)) |
| **M4** | Finance & Communication OS: configurable fees, invoices, immutable ledger, payments, gateway abstraction, receipts, reconciliation, announcements, parent–school messaging, SMS/WhatsApp/Email adapters, scheduled reminders | **Complete on `feat/m4-finance-communications`, not merged** ([report](./PHASE_M4_COMPLETION_REPORT.md)) |
| **Next / P4** | Languages (Telugu i18n), mobile device runs, live provider sign-off, malware scanning, object storage, infrastructure & production readiness | Planned |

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

## P3 / M3: The academic experience — implemented

The M3 brief covered academics only, so the fee and communication items planned for P3 moved to the list below.

- Assignments from creation to feedback, with files, deadlines and resubmission.
- Examinations, clash-free timetables, marks with approval, configurable grading, versioned results.
- Report cards with remarks, review, print and PDF. Analytics from published results.
- In-app notices, due-date reminders and the background worker (TD-046).
- Teacher, student and parent flows on the mobile app. Not yet run on a phone.

## Next: planned after M3, not started

- **Fees:** structures, dues, concessions, receipts; payment gateway evaluation.
- **Communication:** announcements with audiences and acknowledgement, push notifications, WhatsApp evaluation, SMS templates.
- **Languages:** i18n framework with Telugu. Report card PDFs already print Indian scripts.
- **Carried over from M2:** absence notices to parents and automatic closing of registers (the worker now exists), a mobile offline queue for registers, guardian consent capture, and the first test on a physical phone.
- **From M3:** malware scanning and object storage for files, retention periods for academic records.

## P4: Production readiness

- Reports and exports (audited), ethical aggregate analytics.
- Playwright E2E (web), Maestro/Detox (mobile), load tests, accessibility audit.
- Infrastructure as code, staging and production, monitoring and alerting, backups and restore drills.
- OWASP ASVS L2 review, penetration test, DPDP legal review, incident runbook.
- Pilot onboarding: the first pilot school.

## M5 — Intelligence, Security, Scalability & Production Readiness (Implemented on `feat/m5-intelligence-security-launch`)

- Institutional intelligence dashboards (school admin, academic, authoritative ledger-based financial intelligence), explainable operational insights, and CSV/PDF report exports.
- Security hardening: per-request cryptographic nonce CSP (`apps/web/src/middleware.ts`), breached-password screening (offline denylist + HIBP k-anonymity), step-up re-authentication (`require_recent_auth`), Gitleaks/Trivy/CycloneDX SBOM CI.
- Secure attachment storage (`LocalEncryptedStorage` AES-256-GCM + `S3ObjectStorage` SSE-KMS), fail-closed malware scanning (`ClamAVScanner` + `SignatureScanner`), quarantine lifecycle, short-lived signed download URLs, and append-only `file_download_audits`.
- Observability (`X-Correlation-ID`, W3C `traceparent`, `/health/detailed`, Prometheus `/health/metrics`, 12 alert rules), tested encrypted backup & isolated restore drill, Terraform `ap-south-1` IaC, AWS cost estimate, DPDP Act/Rules 2025 consent & privacy-request workflows, and Sri Balmiki High School pilot runbook.
- **Launch status:** Engineering complete; real school data remains blocked pending Gate B (vendor approvals, physical mobile testing, AWS/ClamAV provisioning, DPDP legal sign-off, independent pentest) and Gate C (pilot training & approval).
