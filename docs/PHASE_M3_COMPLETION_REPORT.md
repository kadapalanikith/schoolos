# Phase M3 completion report: the academic experience

**Date:** 2026-12-16 · **Branch:** `feat/m3-academic-experience` (from `main` at `4db8369`) · **Migration head:** `0006`
**State:** in [PR #7](https://github.com/kadapalanikith/schoolos/pull/7), not merged. M4 not started.

## 1. Executive summary

A school can now set and mark homework, run examinations from timetable to published results, issue report cards and follow progress, on one set of records shared by staff, students and parents.

- Families see only published results that belong to them.
- Every school sets its own grades and pass rules. None are built in.
- Published results and report cards never change; a correction is a new version with a reason.
- 331 API tests, 85 JavaScript tests and 71 browser steps pass locally.
- **Not proven:** the mobile app on a phone, and email delivery through a real provider.
- **Not safe for real student data yet.** The hosting, consent and legal work in the [readiness report](./PHASE_M2_PRODUCTION_READINESS_REPORT.md) §9 is still needed.

## 2. Features

| Area | Delivered |
|---|---|
| Assignments | Drafts, attachments, issue and due dates, late rules, hand in, take back, return, resubmit, review, marks shown at once or together |
| Examinations | School-named types, papers by class and section, generated timetables, clash checks, supervisors and rooms, change history |
| Marks | Whole-class entry by keyboard, absent and exempt, revisions, submit, review, approve, reopen, full history |
| Grading | Schemes by year and subject, pass rules, absence handling, optional rank |
| Results | Published by section, versions, corrections, withdrawal |
| Report cards | One to six weighted exams, attendance, remarks, review, logo and signatory, print, single and whole-class PDF |
| Analytics | School, class, subject, teacher and student views, from published results only |
| Calendar and notices | Assignments, papers and duties in the calendar; in-app notices and due-date reminders |

Rules and diagrams: [architecture](./architecture/M3_ACADEMIC_EXPERIENCE.md) and [grading rules](./academics/GRADING_AND_REPORT_CARDS.md).

## 3. Database and API

- Migration `0006` adds 20 tables with forced row-level security. It changes no existing row.
- The database itself blocks double bookings, marks above the maximum, changes to locked registers and changes to published results.
- The migration ran up, down and up again, and as a non-superuser owner.
- The local development database went from 0005 to 0006 after a backup whose restore was tested. All 41,607 existing rows were kept.
- Seven new API modules, documented in [API_M3.md](./API_M3.md). TypeScript types are generated and checked for staleness.

## 4. Web and mobile

**Web:** every flow for every role, in light and dark, down to 360 px.

**Mobile:** teachers set and review assignments and enter marks. Students hand in work with files. Students and parents see exams, results, report cards (opened through the share sheet), progress and notices. Administrators use the web for examinations, results and report cards.

Mobile was checked by types, lint, expo-doctor (20/20), and Android and iOS bundles. The API paths it uses were tested over phone sessions. **It has not run on a phone, emulator or simulator, and there are no mobile interface tests.**

## 5. Security and isolation

No known critical or high finding. This is the team's own review, not an independent one: [M3_SECURITY_REVIEW.md](./academics/M3_SECURITY_REVIEW.md). Tests run as the runtime role, which can't bypass row-level security. The two medium limits are no malware scanner for uploads and no retention period for academic records.

## 6. Evidence

| Check | Result |
|---|---|
| API suite on a fresh database | ✅ 331 passed |
| ruff, mypy strict, ESLint, Prettier, TypeScript | ✅ |
| JavaScript unit tests | ✅ 85 passed |
| Web and marketing production builds | ✅ |
| Browser flows on production builds | ✅ P1 20/20, M2 31/31, M3 20/20 |
| Accessibility scan (axe) and 360 px layout on M3 screens | ✅ no serious violation, no sideways scroll |
| API Docker image: worker command and fonts | ✅ |
| pip-audit / pnpm audit | ✅ none known / 5 moderate, 0 high or critical (unchanged, mobile build tools) |
| Mobile bundles | ✅ built, **not run** |
| GitHub CI and CodeQL | ✅ passed for `386cbe8`; later commits: see PR #7. [Three older alerts](./security/CODEQL_TRIAGE.md) triaged |

**Report card accuracy:** calculations use exact decimals and are tested at grade limits, with rounding, absences, exemptions, missing marks and weights. In the browser flow, 45/50 and 30/50 gave 75% and grade A on the result, the report card and the analytics. After a correction, the earlier card's PDF was unchanged.

Details: [TESTING_REPORT.md](./TESTING_REPORT.md#m3).

## 7. Definition of done

| # | Item | Status |
|---|---|---|
| 1 | Assignments work end to end | ✅ |
| 2 | Exam scheduling works | ✅ |
| 3 | Marks and approvals work | ✅ |
| 4 | Grading is configurable | ✅ |
| 5 | Report cards are correct | ✅ |
| 6 | Families see only published, authorised results | ✅ |
| 7 | Analytics use real data | ✅ |
| 8 | Mobile is implemented | 🟡 built; not run on a device |
| 9 | Tenant isolation is tested | ✅ |
| 10 | Migrations are verified | ✅ |
| 11 | Tests and builds pass | ✅ locally and on GitHub |
| 12 | Documentation is complete | ✅ |
| 13 | No unresolved critical or high finding | ✅ none known |
| 14 | Unverified work is stated | ✅ sections 4, 6 and 8 |

## 8. Limitations

1. Mobile never run on a device; no mobile interface tests.
2. Notices need the worker to be kept running. Email copies weren't tested with a real provider. SMS isn't used.
3. Uploaded files aren't scanned for malware and are stored in PostgreSQL.
4. Submissions, marks and report cards have no retention period yet.
5. Two sections sharing a hall need two room entries.
6. Report cards carry no digital signature or verification code.
7. A whole-class PDF of 60 cards took 7 to 12 seconds on the development machine.
8. Load wasn't tested with realistic volumes.
9. Fees, announcements, push, languages, absence notices and automatic closing of registers weren't part of this brief ([roadmap](./DEVELOPMENT_ROADMAP.md)).

## 9. Screenshots

From the browser test, with invented records, in [`assets/screenshots/m3`](./assets/screenshots/m3):

| | |
|---|---|
| ![Grading setup](./assets/screenshots/m3/m3-01-grading-setup.png) | ![Exam clash explained](./assets/screenshots/m3/m3-02-exam-clash.png) |
| ![Marks register](./assets/screenshots/m3/m3-07-marks-register.png) | ![Report card](./assets/screenshots/m3/m3-16-report-card.png) |
| ![Analytics](./assets/screenshots/m3/m3-17-analytics.png) | ![Student results on a small screen](./assets/screenshots/m3/m3-21-student-results-360.png) |

## 10. Release readiness

Ready for review in PR #7. The three required checks must pass on GitHub before it can merge. It isn't ready for a school's real records.
