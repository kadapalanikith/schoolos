# Phase M2 completion report: complete school operations

**Date:** 2026-12-15 · **Branch:** `feat/m2-school-operations` (from `main` at `8baee5f`) · **Migration head:** `0004`
**State:** merged to `main` as `39a5df8` ([PR #2](https://github.com/kadapalanikith/SchoolOS/pull/2), 2026-12-14T19:52:49Z). CI passed on the PR and on `main` (runs 49377883638 and 49377919742). M3 not started.
**Later audit:** [PHASE_M2_PRODUCTION_READINESS_REPORT.md](./PHASE_M2_PRODUCTION_READINESS_REPORT.md) found and fixed defects in this milestone, and lists what is still needed before a pilot. The figures below are those of the original milestone.

## 1. Executive summary

M2 turns an onboarded school into a working one: configuration, academic structure,
students (with CSV import), staff, guardians, a conflict-safe timetable, manual and QR
attendance, leave, role dashboards and reports. The work spans the API, web and mobile.

- **Isolation:** all 22 new tables enforce row-level security under the non-owner runtime role.
- **Database guarantees:** the database itself prevents double-booking, duplicate attendance and history rewrites.
- **Automated tests:** 201 API tests and 82 JS unit tests pass.
- **E2E:** 26 E2E steps (25 acceptance flows) pass in real Chrome against the real API, and the P1 E2E (20 steps) still passes.
- **Not done:** the mobile app has **not** been run on a device. Absence notifications, the offline queue and consent capture are deferred, with reasons (§10).

## 2. Scope delivered (master prompt A–J)

| § | Area | Delivered |
|---|---|---|
| A | School configuration | Profile with an IANA timezone; academic years (no overlap, one active, close) and terms; working days and hours; holidays and events; attendance mode, late threshold and minimum %; admission and employee numbering; QR timings; leave approver. All per school, all audited, with history preserved (TD-033, TD-041). |
| B | Academic structure | Classes, year-scoped sections (class teacher, room, capacity), subjects, rooms, class-subject links, teaching assignments; activate/deactivate; enrollment. |
| C | Students | Admission (concurrency-safe automatic numbers), profile, photos (sniffed, metadata stripped), enrollment history, section moves, bulk promotion, transfer/withdraw/graduate/deactivate (sign-in suspended), status history; search, filter, sort and pagination. CSV import: template, preview, duplicates, row errors, re-validated all-or-nothing commit (TD-035). |
| D | Staff | Directory with masked contacts, employee IDs (sequence, unique), profiles, assignment and weekly-period view. |
| E | Guardians | Directory with every link state; P1 verify/revoke; verified-only access for parents. |
| F | Timetable | Bell schedule; versions (draft → published → archived, immutable); class, teacher, room, daily and weekly views; live clash explanations; database-enforced no double-booking, including under concurrency (TD-036). |
| G | Attendance | Daily or period registers; bulk and individual marking with notes; close (auto-absent, auto-excused); corrections with reasons (append-only); summaries and % (TD-038). QR check-in: rotating HMAC bound to school and session, authenticated enrolled students only, idempotent, rate-limited, denials audited, restart revokes, teacher-assisted fallback (TD-037). Expo camera scanner. |
| H | Leave | Student leave (parent/admin) and staff leave (self/admin); class-teacher or admin approval; nobody approves their own; approval excuses matching absences; cancel. |
| I | Dashboards | Admin, teacher, student and parent, from live data only. An empty school shows zeros and a setup checklist. |
| J | Reports | 10 reports (student directory, class list, teacher assignments, daily, monthly register, student, class summary, absence, leave, timetable). Printable layouts and formula-safe CSV; every report audited. |

## 3. Commits and working tree

- **Commit:** one milestone commit on `feat/m2-school-operations`: `feat: complete M2 school operations`.
- **Size:** 107 files changed versus `main`.
- **Working tree:** clean after the commit.
- **Push:** pushed and merged through PR #2; no force-push or history rewrite.

## 4. Architecture

See [architecture/M2_SCHOOL_OPERATIONS.md](./architecture/M2_SCHOOL_OPERATIONS.md).

- **API:** nine routers on P1's unchanged pipeline (authentication → RBAC → RLS tenant transaction → strict validation → audit).
- **Contract types:** generated from the API schemas, with a sync test (TD-040).
- **Clients:** web and mobile share the typed client and the permission-derived navigation.

## 5. Database

Migration `0004` adds **22 tables**. All have forced RLS and composite tenant foreign keys, with role-bound foreign keys for teachers and parents. Protections:
- GiST exclusion constraints prevent overlapping years and terms.
- Partial unique indexes allow one active year, one active enrollment per year, one published timetable and one register per section and date.
- Unique constraints stop double-booking and duplicate attendance records.
- A trigger makes published timetables immutable.
- Append-only grants protect the history tables.

**Data preservation:**
- The migration only adds tables and columns, and widens one column; P1 rows are untouched.
- Downgrade restores the P1 schema.
- The upgrade → downgrade → upgrade round trip was verified with data.

Details: [DATABASE_DESIGN.md §4.4–4.5](./DATABASE_DESIGN.md).

## 6. API

98 endpoints (including the 3 new `/me` routes). The full reference, with the permission for each endpoint, is in [API_M2.md](./API_M2.md).
- **Unknown or other-school ids:** always 404.
- **Conflicts:** explained with specific error codes.
- **Route enumeration:** the P1 test (`test_rbac.py`) covers every new route, so an unprotected route fails the build.

## 7. Permissions

Eleven new permissions:
- QR check-in
- assigned-class and linked-children reads
- timetable manage and read
- calendar read
- leave request and approve
- reports read

The matrix by role and action is in [USER_ROLES_AND_PERMISSIONS.md](./USER_ROLES_AND_PERMISSIONS.md#m2-permission-matrix). Teachers are scoped to their assigned sections, parents to verified children and students to themselves. All of this is checked on the server.

## 8. Clients

**Web** has every M2 screen, with loading, empty and error states and confirmation dialogs; permanent changes require a reason. Its pages:
- role home pages
- attendance (register and QR panel)
- timetable (editor and read-only views)
- leave, calendar and reports (with a print stylesheet)
- my classes
- students (list, profile, import, promotion)
- classes and subjects, staff, guardians
- year and settings

**Mobile** has:
- the teacher register and QR display
- the student QR scanner (handles a denied permission and offers **Open settings**; rejects non-SchoolOS codes; shows success only after the server confirms)
- attendance for each role
- timetable and leave
- role dashboards

**Verified** by typecheck and the Android bundle only.

## 9. Testing

Full evidence is in [TESTING_REPORT.md §M2](./TESTING_REPORT.md#m2).

- **Lint and types:** ruff, mypy strict, ESLint, Prettier and typecheck all pass in every project.
- **API:** pytest 201/201 against real PostgreSQL and Redis as the non-owner role.
- **JS unit tests:** 82/82.
- **Builds:** web and marketing production builds pass; the Android bundle exports.
- **E2E:** M2 26/26 and P1 20/20.
- **Audits:** pip-audit is clean. `pnpm audit` shows 0 high, and 5 moderate findings that are unchanged from `main`.

**Defects found and fixed during verification:**
1. **Same-day section move:** the student appeared on two registers (TD-034).
2. **Photo metadata:** GPS and device data were stored (TD-039).
3. **Accessible names:** a tab control and a field both had the name "Section".
4. **Ordering bug:** a check-constraint failure when ending a teaching assignment.
5. **Column too short:** for the `transferred` student status.
6. **JSON null stored in place of SQL NULL** in import batches.
7. **QR mode skipped:** a register opened in QR mode was saved as manual.
8. **Past registers:** they excluded newly admitted students.

## 10. Status of every item

The full table is in [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md).

**Implemented and tested:** everything in §2 except as listed below.

**Implemented, verification partial:**
- Mobile screens and the camera scanner: built, typechecked and bundled; **not run on a device or emulator**.
- The bulk promotion web page: the API is tested, but the page is not covered by E2E.
- Period-mode attendance: the API is tested; the UI is not E2E-tested in period mode.
- Responsive design and accessibility: exercised at two viewports, with no systematic audit.

**Mocked:** production SMS (the P1 MSG91 adapter against a mocked transport). M2 adds no external providers.

**Unverified:** mobile camera permission flows and QR scanning on real hardware. (CI has since passed on GitHub: runs 49377883638 and 49377919742.)

**Deferred, with reasons:**
- **Background worker, absence notifications and auto-closing registers.** These need the worker decision (TD-013) and a notification channel.
- **Mobile offline queue.** It needs a sync design. Registers work online only, and failures are reported, never faked.
- **Guardian consent capture.** It belongs with the DPDP review.
- **QR device binding and proximity checks.** These need a privacy review.
- **Photo object storage** (TD-039) and **attendance partitioning.** Neither is needed at pilot scale.

## 11. Security review

| Area | Result |
|---|---|
| Tenant isolation | FORCE RLS plus composite FKs on all new tables; cross-school ids return 404; tested as `schoolos_app` (`test_m2_rls.py`) |
| Authorization | `require()` on every route (enumeration test) plus resource scoping (assigned sections, verified children, self) |
| QR | HMAC tokens bound to school and session, rotating, revocable; never identity; idempotent; rate-limited; denials audited. Residual risks documented ([security/ATTENDANCE_QR_SECURITY.md](./security/ATTENDANCE_QR_SECURITY.md)) |
| Integrity under concurrency | admission numbers, employee IDs, register opening, QR scans, timetable slots: each has a concurrency test or a database guarantee |
| History | corrections and student events are append-only (grants); published timetables are immutable (trigger); nothing is hard-deleted |
| Input | strict schemas; CSV size and row limits; photo type sniffed from the bytes, size-limited, metadata stripped |
| Output | CSV formula-injection neutralised; photos served `private, no-store, nosniff`; contact details masked in directories |
| Privacy | parents see only verified children; transfer suspends sign-in immediately; import keeps no second copy of personal data |
| Dependencies | `expo-camera`, `qrcode`, `tzdata` added; no new high or critical advisories |

## 12. Documentation

- **New documents:**
  - [architecture/M2_SCHOOL_OPERATIONS.md](./architecture/M2_SCHOOL_OPERATIONS.md), including the timetable rules
  - [API_M2.md](./API_M2.md)
  - [guides/STUDENT_IMPORT_GUIDE.md](./guides/STUDENT_IMPORT_GUIDE.md)
  - [security/ATTENDANCE_QR_SECURITY.md](./security/ATTENDANCE_QR_SECURITY.md)
- **Updated documents:** DATABASE_DESIGN, USER_ROLES_AND_PERMISSIONS (M2 matrix), SECURITY_REQUIREMENTS (§6–7 status), TECHNICAL_DECISIONS (**TD-033–TD-041**), TESTING_REPORT, IMPLEMENTATION_STATUS, HANDOFF and DEVELOPMENT_ROADMAP.

## 13. Screenshots

All are in `docs/assets/screenshots/m2/` and were captured by the E2E run from synthetic data.

| File | Shows |
|---|---|
| `m2-01-admin-empty-dashboard.png` | Fresh school: setup checklist, zero counts, nothing invented |
| `m2-02-settings.png` | Year, terms and school rules |
| `m2-03-structure.png` | Classes, sections, subjects, assignments |
| `m2-04-import-preview.png` | CSV preview with row errors and ready rows |
| `m2-05-student-profile.png` | Profile, placement, history |
| `m2-06-timetable-clash.png` | Clash explained before saving |
| `m2-07-teacher-timetable.png` | A teacher's weekly timetable |
| `m2-08-register.png` | Register after marking |
| `m2-09-qr-display.png` | QR check-in panel with live roster |
| `m2-10-parent-dashboard.png` | Parent home at a mobile viewport |
| `m2-11-monthly-report.png` | Printable monthly register |
| `m2-12-admin-dashboard.png` | Admin dashboard with real activity |

## 14. Pilot readiness (no hard-coding)

Nothing in the code or the data names or assumes a specific school. The pilot school configures its own:
- timezone and working week
- hours, attendance mode and thresholds
- admission and employee number formats
- classes, sections and subjects
- leave approver

It does this entirely through the UI, and every rule is a `school_settings` value (TD-041).

**Before real student data:** the DPDP legal review, a production SMS provider (DLT), a production email provider, and a device test pass of the mobile app.

## 15. Next steps

1. Done: merged through PR #2. Next: the production-readiness PR.
2. Run the mobile app on an Android device: sign-in, teacher register, QR display and scan, and the camera permission flows.
3. **M3** (only when requested): exams and report cards, fees, notices and notifications, plus the M2 carry-overs (worker, absence notifications, offline queue, consent).
