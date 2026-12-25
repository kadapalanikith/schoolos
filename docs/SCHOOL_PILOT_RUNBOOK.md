# School Pilot Readiness Runbook (Workstream K)

**Intended First Pilot School:** Sri Balmiki High School, Kadiri (onboarded strictly via the generic multi-tenant SaaS workflow — **zero school-specific logic is hard-coded** in SchoolOS).

> [!CAUTION]
> **Real-data onboarding is BLOCKED** until Gates A, B, and C in `docs/PRODUCTION_GO_NO_GO_CHECKLIST.md` are formally signed off. Use synthetic data only during staging rehearsals.

## 1. School Onboarding Checklist

1. **Application & Provisioning:** School submits `/register` → Platform Super Admin approves in `/app/platform/applications` → School Admin activates account and enrols TOTP MFA.
2. **School Setup (`/app/school/settings`, `/app/school/setup`):** Configure timezone (`Asia/Kolkata`), working days, bell schedule, attendance mode, admission number prefix, and activate the current Academic Year & Terms.
3. **Academic Structure (`/app/school/classes`):** Create classes, sections, subjects, rooms, class-subject links, and assign class teachers / subject teachers.
4. **Staff & Accountant Onboarding (`/app/school/people`):** Invite teachers and the school `accountant` (TOTP MFA mandatory for admin & accountant).
5. **Student Import (`/app/school/students/import`):** Download CSV template, populate student roster, run **Import Preview** to resolve duplicate/format errors, commit atomically.
6. **Guardian Links & Parent Invitations (`/app/school/guardians`):** Link parents to children, verify guardian relationships, and send parent OTP sign-in instructions + DPDP Privacy Notice.
7. **Fee Setup (`/app/fees/settings`, `/app/fees/plans`):** Configure INR currency, invoice/receipt numbering, fee heads, versioned fee plans, installments, and test-mode gateway credentials (keep live payments disabled until Razorpay KYC & sign-off complete).
8. **Communication Setup (`/app/school/communication`):** Verify approved DLT SMS / WhatsApp templates, quiet hours (`20:00–08:00`), and parent opt-in preferences.

## 2. Full 7-Role Journey Verification (Synthetic Data)

1. **Platform Super Admin:** Reviews & approves school application, monitors `/api/v1/health/detailed` & platform audit.
2. **School Admin:** Completes setup checklist, imports students, approves concessions/leave, reviews `/app/analytics` institutional intelligence & privacy requests.
3. **Accountant:** Generates invoices, records payments, completes daily close reconciliation, reviews financial intelligence (denied admin-only operational dashboards).
4. **Teacher:** Marks daily/QR attendance for assigned sections, creates assignments, enters marks, messages parents of assigned sections only.
5. **Parent:** Signs in via phone OTP, views linked child's attendance/results/fees, records DPDP parental consent, downloads receipts, acknowledges announcements.
6. **Student:** Signs in with credentials, checks timetable/assignments/published results, uses QR check-in (blocked from parent-school DMs & other students' data).
7. **Background Worker:** Delivers scheduled announcements, reminders, and outbox notifications reliably.

## 3. Support, Issue Reporting & Rollback

- **Support Channel:** Dedicated pilot WhatsApp/email triage desk with `X-Request-ID` / `X-Correlation-ID` capture from error banners.
- **Pilot Rollback:** School retains parallel paper/spreadsheet fee & attendance registers for the first 30 days of pilot; full school data export (CSV/PDF + JSON) is available at any time.
