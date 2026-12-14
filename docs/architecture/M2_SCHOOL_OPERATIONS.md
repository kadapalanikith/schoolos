# M2 — School Operations: architecture

M2 (roadmap phase P2, "The school day") turns an onboarded school into a working one:
configuration, academic structure, students, staff, guardians, timetable, attendance (manual
and QR), leave, dashboards and reports. It builds on P1's identity, tenancy, RBAC and audit
foundations without changing their contracts.

Related: [API reference](../API_M2.md) · [database design](../DATABASE_DESIGN.md#m2-school-operations-migration-0004)
· [permission matrix](../USER_ROLES_AND_PERMISSIONS.md#m2-permission-matrix)
· [student import guide](../guides/STUDENT_IMPORT_GUIDE.md)
· [attendance & QR security](../security/ATTENDANCE_QR_SECURITY.md)
· TD-033–TD-040 in [TECHNICAL_DECISIONS.md](../TECHNICAL_DECISIONS.md).

## 1. Shape of the system

```
 web (Next.js)  ─┐                     ┌─ PostgreSQL 17 (RLS on every tenant table)
 mobile (Expo)  ─┼─ /api/v1 (FastAPI) ─┤
 marketing      ─┘                     └─ Redis (rate limits, MFA state, SMS budget)
```

- **One API, nine M2 routers** (`apps/api/app/api/v1/`): `config` (profile, settings, years,
  terms, calendar), `academics` (classes, sections, subjects, rooms, class-subject links,
  teaching assignments), `students` (admission, profile, enrollment, lifecycle, photos,
  import, promotion), `people` (staff directory, employee IDs, guardian directory),
  `timetable`, `attendance`, `leave`, `dashboard`, `reports`.
- **Contract types are generated**: `apps/api/scripts/gen_ops_types.py` writes
  `packages/types/src/operations.ts` from the Pydantic models in `app/schemas/ops.py`;
  `tests/test_m2_types_sync.py` fails the build if the file is stale (TD-040). The typed
  client in `@schoolos/api-client` is used by both web and mobile.
- **No school is special.** Every rule (working days, hours, timezone, admission number
  format, attendance mode, late threshold, minimum attendance, QR timings, who approves
  leave) lives in `school_settings` / `schools` and is edited through the UI. Nothing about
  any pilot school is hard-coded.

## 2. Request pipeline (unchanged from P1, applied to every M2 endpoint)

1. **Authentication**: session cookie + CSRF (web) or bearer token (mobile).
2. **Authorization**: `require(permission…)` against the active membership's role
   (`app/core/rbac.py`); resource-level checks follow (e.g. a teacher's assigned sections,
   a parent's *verified* guardian links).
3. **Tenant context**: `tenant(principal)` opens a transaction with
   `app.current_school_id` / `app.current_user_id` set; PostgreSQL RLS (`FORCE`, policy
   `tenant_isolation`) confines every statement to that school. The runtime role
   `schoolos_app` is not the table owner and has no `BYPASSRLS`.
4. **Validation**: strict Pydantic input models (`extra="forbid"`, bounded strings/numbers).
5. **Audit**: every state change writes an append-only `audit_events` row in the same
   transaction (`record_tenant`); denials are written in their own transaction.

Cross-school identifiers are answered with **404**, never 403, so ids cannot be probed.

## 3. Domain model in one page

- **Academic year** (one `active` per school; years and terms cannot overlap — GiST
  exclusion constraints). Closing a year ends its enrollments with reason `year_closed`.
- **Class** (e.g. "Class 6") is permanent; **section** ("A") belongs to a class *and a
  year*, so next year's 6-A is a new row and history is never rewritten. A section has an
  optional class teacher (must be an active teacher membership — role-bound FK) and room.
- **Class-subject links** say which subjects a class studies in a year; **teaching
  assignments** say which teacher teaches a subject to a section (one active per
  section+subject; ending keeps the row).
- **Student** is the person record; **enrollment** places them in a section for a year
  with a roll number. Enrollments are date ranges (`enrolled_on` inclusive, `ended_on`
  exclusive — TD-034), so the register for any past date is reconstructable after section
  changes, promotions, transfers and withdrawals. `student_status_events` is the
  append-only life story (admitted, section changed, promoted, transferred, …).
- **Timetable**: periods (bell schedule) per year; versions (`draft → published →
  archived`); slots (weekday × period × section → subject, teacher, room).
- **Attendance**: one session (register) per section per school-local date (daily mode) or
  per lesson period (period mode); one record per student per session; corrections after
  closing are append-only rows with a reason.
- **Leave**: student leave (requested by a parent or staff) and staff leave (requested by
  the teacher); approval excuses matching absences.

## 4. Timetable rules (TD-036)

| Rule | Where enforced |
|---|---|
| A **section** holds at most one lesson per (version, weekday, period) | unique constraint `uq_timetable_slots_section_busy` + pre-check |
| A **teacher** teaches at most one lesson per (version, weekday, period) | unique constraint `uq_timetable_slots_teacher_busy` + pre-check |
| A **room** hosts at most one lesson per (version, weekday, period) | partial unique index `uq_timetable_slots_room_busy` + pre-check |
| Teacher must be an active **teacher** membership | role-bound composite FK |
| Period, section, subject, room belong to the same school and the version's year | composite FKs |
| Only lesson periods (not breaks) can hold slots; weekday must be a working day | API validation |
| Published and archived versions are **immutable** | trigger `app.guard_timetable_slot` (every role) |
| One published version per year; publishing archives the previous one | partial unique index + transaction |
| Teacher not assigned the subject for that section | **warning**, not an error (substitutions are legitimate) |

The editor calls `POST /timetable/versions/{id}/check` as the form changes and shows each
clash in words ("Suresh Babu is already teaching Class 6 · A (Mathematics) on Tuesday,
Period 1"). The same checks run again inside the write transaction; if two people save
clashing lessons at the same instant, the database constraint rejects the second and the
API translates the violation into the same explanation (`test_concurrent_double_booking_is_impossible`).
To change a published timetable, create a draft copied from it, edit, and publish.

## 5. Attendance

- **Opening** a register is idempotent (`uq_attendance_sessions_daily` / `_period`); five
  concurrent opens yield one register.
- **Roster** = students whose enrollment covers the date (`enrolled_on ≤ d < ended_on`),
  with approved leave flagged.
- **Marking**: bulk "mark unmarked present" never overwrites existing marks or leave;
  writes serialise on the session row (`FOR UPDATE`), so concurrent saves can't lose a mark.
- **Closing** marks everyone still unmarked `absent` (`source=auto_absent`), or `excused`
  if on approved leave.
- **Corrections** after closing need a reason and append an `attendance_corrections` row;
  teachers may correct their own sections for 7 days, administrators any time.
- **Dates**: no registers for the future, outside the active year, on non-working days or
  holidays (the UI says why), all computed in the school's own timezone.
- **Percentage** = (present + late) / (present + late + absent); excused days are excluded
  (TD-038). Students below the school's minimum are flagged in section summaries and reports.
- **QR check-in** is described in [ATTENDANCE_QR_SECURITY.md](../security/ATTENDANCE_QR_SECURITY.md) (TD-037).

## 6. Leave

- Parents request leave for verified children; teachers request their own; administrators
  can record student leave. Overlapping pending/approved requests are refused.
- Student leave is decided by an administrator or — when the school allows it
  (`class_teacher_approves_leave`) — the student's class teacher. Staff leave is decided
  by an administrator; nobody can decide their own request.
- Approval converts matching `absent` records to `excused` through audited corrections;
  future registers show the student as on leave and close them as excused.

## 7. Dashboards and reports

Dashboards (`/dashboard/{admin,teacher,student,parent}`) are computed from live rows only;
an empty school shows zeros and a setup checklist, never sample numbers
(`test_empty_school_dashboard_has_no_invented_numbers`).

Reports (`/reports/*`) return JSON for the printable web layout (print stylesheet hides
navigation) and `?format=csv` for download. CSV cells are neutralised against formula
injection. Administrators see all reports; teachers can export class lists and monthly
registers for their own sections only. Every report request is audited (`report.generated`).

## 8. Clients

- **Web** (`apps/web/src/app/app/…`): role-aware home, attendance (register + QR display),
  timetable (admin editor with live clash check; read-only teacher/student/parent views),
  leave, calendar, reports, my classes, students (list, profile, import, promotion),
  classes & subjects, staff directory, guardians, year & settings. Every screen has
  loading, empty and error states; destructive actions confirm (with a reason where the
  record is permanent).
- **Mobile** (`apps/mobile/app/app/…`): teacher register (mark, save, close, show QR),
  student QR scanner (`expo-camera`, permission denial and "open settings" handled;
  success shown only after the server confirms), attendance history for students and
  parents, timetable, leave (request, approve/reject, cancel), role dashboards. Tabs are
  derived from permissions (`workspaceTabs`).

## 9. What M2 deliberately does not do

See the classification in [PHASE_M2_COMPLETION_REPORT.md](../PHASE_M2_COMPLETION_REPORT.md) §10:
no background worker or absence notifications, no mobile offline queue, no guardian
consent capture, no geofencing for QR, and no physical-device test run.
