# SchoolOS Product Specification

**Status:** P0 baseline · **Owner:** Product · **Last updated:** 2026-12-14

## 1. Vision

SchoolOS is a multi-tenant School Management SaaS that brings school administration, students, teachers, parents, attendance, academics, examinations, fees and communication into one integrated platform on the web and on mobile.

It is a **generic SaaS first**: any school can register (subject to platform approval) and run independently on shared infrastructure. A real school pilot follows once the MVP is complete.

**Positioning:** *The whole school day, in one calm place.* SchoolOS competes on usability for low-tech-literacy users, mobile-first operation on low-end Android devices and weak networks, honest communication, and strong privacy for children's data. It does not compete on module count.

## 2. Users

| Role | Primary surface | Core need |
|---|---|---|
| **Platform Admin** (SchoolOS staff) | Web | Approve schools, support tenants, keep the platform safe |
| **School Admin** (principal, office staff) | Web (desktop/tablet), mobile for monitoring | Set up and run the school without spreadsheets |
| **Teacher** | Mobile first, web | Mark attendance and enter marks quickly; communicate with classes |
| **Student** | Mobile, web | See timetable, own attendance, results and notices |
| **Parent / Guardian** | Mobile first, web | Understand the child's attendance, marks, fees and notices at a glance |

A person may hold several roles (a teacher who is also a parent) and may belong to more than one school. Parents may have several children, possibly in different schools. See [USER_ROLES_AND_PERMISSIONS.md](./USER_ROLES_AND_PERMISSIONS.md).

## 3. Confirmed product decisions

- Roles: Platform Admin, School Admin, Teacher, Student, Parent.
- Attendance: manual and QR-based.
- Parents, students and teachers have both web and mobile access.
- School registration is open, subject to platform approval.
- Generic SaaS first, school pilot afterwards.
- Initial target: a complete school management MVP.
- A separate public marketing website.

## 4. Product principles

1. **Teachers teach, not type.** The most frequent tasks take the fewest interactions.
2. **Understand at a glance.** Each role's home screen answers "what needs me now?"
3. **Every school's data stays its own.** Tenant isolation is enforced in the application *and* the database.
4. **Works where schools are.** Low-end Android, intermittent connectivity, bilingual (English and Telugu first).
5. **Honest by default.** No dark patterns, no engagement loops for students, no overstated claims.
6. **Minimum necessary data.** Collect only what a feature needs; sensitive identifiers stay optional.

## 5. Functional scope (MVP: P1–P3)

### 5.1 Platform and tenancy (P1)
- Open school registration form, then `pending_review` status, then platform admin approval or rejection with reason, then activation.
- School lifecycle: pending_review → active → suspended → archived (rejected is terminal).
- Platform admin console: applications queue, school list, platform audit log.

### 5.2 Identity and access (P1)
- Sign-in with email or phone plus password; one-time passcode for parents (method finalised in P1).
- Invitations by school admins; role assignment per school membership.
- Active-membership switching (school and role) for multi-role users.
- Session management, password reset and admin MFA.

### 5.3 Academic structure (P2)
- Academic years (one active per school), terms, classes, sections, subjects, subject–teacher assignments, class teacher, periods and timetable.

### 5.4 People (P2)
- Students: admission, profile, section enrolment per academic year, guardians, status (active, transferred, alumni).
- Staff: profile, roles, assignments.
- Guardians: linked to one or more students, with relationship and contact preferences.
- Bulk import from spreadsheets with validation preview.

### 5.5 Attendance (P2)
- Daily or period-wise registers (configurable per school).
- Manual marking: everyone defaults to Present; the teacher marks exceptions (Absent, Late, On leave).
- QR attendance: a teacher or admin displays a short-lived signed QR; students scan in the app; the server validates; duplicates and replays are rejected.
- Edit window and audit trail for corrections; absence notifications to guardians.
- Offline marking with a sync queue on mobile.

### 5.6 Examinations and results (P3)
- Exam definitions, schedules, grading schemes (marks and grades), marks entry grid (mobile-friendly), moderation and publish workflow, report cards (PDF) with school branding.

### 5.7 Fees (P3)
- Fee heads and structures per class; instalments; concessions; dues; manual receipts (cash, cheque, UPI reference); receipt PDFs.
- Online payment gateway integration is evaluated in P3 and may move to post-MVP.
- **Unpaid fees never block a child's attendance or results.**

### 5.8 Communication (P3)
- Notices to school, class, section or individual guardians; acknowledgement; in-app and push notifications; SMS or WhatsApp channel adapters (provider chosen in P3).
- Quiet hours; no marketing notifications.

### 5.9 Portals (P2–P3)
- Parent: child switcher, today's attendance, attendance history, results, fees, notices.
- Student: today, timetable, attendance, results, notices.
- Teacher: today, attendance, my classes, marks entry, notices.

### 5.10 Reports and analytics (P4)
- Attendance summaries, defaulter lists, result analysis, fee collection reports, exports (audited, scoped, rate-limited).

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Performance | Teacher attendance screen interactive in < 2 s on a mid-range Android device over 3G; API p95 < 300 ms for common reads |
| Availability | 99.5% target for MVP; graceful degradation (readiness probes, retries) |
| Accessibility | WCAG 2.2 AA on web; platform accessibility APIs on mobile |
| Localisation | English at launch of MVP; Telugu in P3; architecture supports more Indian languages |
| Privacy | DPDP Act 2023 aligned: verifiable parental consent, purpose limitation, retention and deletion |
| Security | See [SECURITY_REQUIREMENTS.md](./SECURITY_REQUIREMENTS.md) |
| Data residency | Primary region AWS ap-south-1 (Mumbai) |

## 7. Out of scope for the MVP

Transport and GPS tracking, hostel, library, inventory, payroll, LMS or content delivery, video classes, biometric or face-recognition attendance, AI grading, and a marketplace of third-party apps. These may be revisited after the pilot.

## 8. Success measures (to be instrumented ethically in P4)

- Median time for a teacher to submit a class register (target < 60 s for 40 students).
- Share of absences that reach a guardian notification within 30 minutes.
- Parent first-screen comprehension in usability testing (target ≥ 90% correct answers to "Was your child present today?").
- Support tickets per active school per month.

No engagement metrics (time-in-app, streaks) are targets for students.
