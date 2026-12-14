# M2 API reference

All paths are under `/api/v1`. Every endpoint requires an authenticated session in an
**active school workspace**: a web cookie plus `X-CSRF-Token` on writes, or a mobile bearer
token. It runs inside the school's RLS tenant context and audits every change. Input
models are strict, so unknown fields give `422`. Request and response types are generated
into `packages/types/src/operations.ts` (TD-040), and the typed client is
`@schoolos/api-client` (`api.config`, `api.academics`, `api.students`, `api.people`,
`api.timetable`, `api.attendance`, `api.leave`, `api.dashboard`, `api.reports`, `api.me`).

**Errors** use the P1 envelope `{ "error": { "code", "message", "details"? } }`.
- `401`: not signed in.
- `403`: permission or resource scope.
- `404`: unknown id, **or an id from another school**.
- `409`: a state or uniqueness conflict, with a specific `code` such as `roll_number_taken`, `timetable_conflict`, `leave_overlap` or `year_already_active`.
- `422`: validation.

**Permission column:**
- A **bold** permission is enforced by `require(...)`.
- *scoped* means the route requires only an active membership and then checks the resource in code: a teacher's assigned sections, a parent's *verified* children, or a student's own record.

## Configuration (`/school`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| PATCH | `/school/profile` | **school.settings.manage** | Profile fields; `timezone` must be a real IANA zone |
| GET / PATCH | `/school/settings` | **school.settings.manage** | Working days, hours, attendance mode, late threshold, minimum %, admission/employee numbering, QR timings, leave approver |
| GET | `/school/context` | **calendar.read** | Today (school timezone), active year and term, whether today is a school day and why not |
| GET / POST | `/school/academic-years` | read: **calendar.read**; create: **school.settings.manage** | Years cannot overlap |
| PATCH | `/school/academic-years/{id}` | **school.settings.manage** | |
| POST | `/school/academic-years/{id}/activate` | **school.settings.manage** | One active year at a time: close the current year first (`year_already_active`); a closed year can't be reopened |
| POST | `/school/academic-years/{id}/close` | **school.settings.manage** | Ends remaining enrollments (`year_closed`) |
| POST | `/school/academic-years/{id}/terms` · PATCH `/school/terms/{id}` | **school.settings.manage** | Terms inside the year, no overlap |
| GET / POST | `/school/calendar` | read: **calendar.read**; write: **school.settings.manage** | Holidays (close the school) and events |
| PATCH | `/school/calendar/{id}` · POST `/school/calendar/{id}/cancel` | **school.settings.manage** | Cancel keeps the row |

## Academic structure (`/school`)
| Method | Path | Permission |
|---|---|---|
| GET / POST / PATCH | `/school/classes[/{id}]`, `/school/subjects[/{id}]`, `/school/rooms[/{id}]`, `/school/sections[/{id}]` | **school.academic_structure.manage** |
| GET / PUT | `/school/class-subjects` | **school.academic_structure.manage** |
| GET / POST | `/school/teaching-assignments` · POST `/school/teaching-assignments/{id}/end` | **school.academic_structure.manage** |
| GET | `/school/structure` | *scoped*: admins get everything; teachers, students and parents get the read-only structure they need for their views |
| GET | `/me/teaching` | **attendance.read.assigned_classes**: the teacher's sections, subjects and class-teacher roles |

## Students (`/school`)
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/school/students` | **school.students.manage** | `q`, `section_id`, `class_id`, `status`, `sort`, `page`, `page_size` |
| POST | `/school/students` | **school.students.manage** | Admission; number auto-generated if the school uses automatic numbers (concurrency-safe) |
| GET / PATCH | `/school/students/{id}` | **school.students.manage** | Profile, enrollments, history, guardians, attendance summary |
| POST | `/school/students/{id}/enrollment` | **school.students.manage** | Place/move section, roll number, reason |
| POST | `/school/students/{id}/lifecycle` | **school.students.manage** | `transfer`, `withdraw`, `graduate`, `deactivate`, `reactivate`; ends enrollments and suspends the student's sign-in |
| PUT / GET | `/school/students/{id}/photo` | PUT: **school.students.manage**; GET: *scoped* | JPEG/PNG/WebP sniffed by content, ≤ 512 KB |
| GET | `/school/sections/{id}/students` | *scoped*: admin, or a teacher of that section | Class list |
| POST | `/school/students/promote` | **school.students.manage** | Bulk promote/detain/graduate into next year's section; per-student skip reasons |
| GET | `/school/students/import/template` | **school.students.manage** | CSV template |
| POST | `/school/students/import/preview` | **school.students.manage** | Validates without saving; returns a batch id (24 h) |
| GET | `/school/students/import/{batch}` · POST `…/discard` · POST `…/commit` | **school.students.manage** | Commit re-validates and is all-or-nothing — see the [import guide](./guides/STUDENT_IMPORT_GUIDE.md) |

## Staff and guardians (`/school`)
| Method | Path | Permission |
|---|---|---|
| GET | `/school/staff` · `/school/staff/{membership}` | **school.staff.manage** |
| PATCH | `/school/staff/{membership}/profile` · POST `/school/staff/{membership}/employee-id` | **school.staff.manage** |
| GET | `/school/guardians` | **school.guardians.manage** |

Guardian link create/verify/revoke remain the P1 endpoints (`/school/guardian-links…`).

## Timetable (`/school/timetable`)
| Method | Path | Permission |
|---|---|---|
| GET | `/school/timetable/periods` | *scoped*: any reader of timetables |
| POST / PATCH | `/school/timetable/periods[/{id}]` | **school.timetable.manage** |
| GET / POST | `/school/timetable/versions` (create may copy from another version) | **school.timetable.manage** |
| POST | `/school/timetable/versions/{id}/publish` | **school.timetable.manage** |
| POST | `/school/timetable/versions/{id}/check` | **school.timetable.manage**: dry-run clash check with explanations |
| GET / POST | `/school/timetable/versions/{id}/slots` | **school.timetable.manage** |
| PUT / DELETE | `/school/timetable/slots/{id}` | **school.timetable.manage** (draft versions only) |
| GET | `/school/timetable/view` | *scoped*: admins or report readers; any section, teacher or room view |
| GET | `/me/timetable[?student_id=]` | *scoped*: a teacher's own, a student's own, or a parent's verified child |

## Attendance (`/attendance`)
| Method | Path | Permission |
|---|---|---|
| POST | `/attendance/sessions` | **attendance.mark**, plus the section must be assigned to the teacher |
| GET | `/attendance/sessions` · `/attendance/sessions/{id}` | *scoped*: `attendance.read.school`, or a teacher's own sections |
| PUT | `/attendance/sessions/{id}/records` | **attendance.mark**: bulk marks; after closing, a `reason` is required (correction) |
| POST | `/attendance/sessions/{id}/close` | **attendance.mark** |
| POST | `/attendance/records/{id}/correct` | **attendance.mark**: single correction with a reason |
| GET | `/attendance/sessions/{id}/qr` · POST `…/qr/restart` | **attendance.qr.issue** |
| POST | `/attendance/qr/check-in` | **attendance.qr.check_in** (students only) |
| GET | `/attendance/overview` | *scoped*: today's registers per section |
| GET | `/attendance/sections/{id}/summary` | *scoped* |
| GET | `/attendance/students/{id}` | *scoped*: admin, teacher of the section, verified parent |
| GET | `/me/attendance` | student's own record |

## Leave (`/leave`)
| Method | Path | Permission |
|---|---|---|
| POST | `/leave` | *scoped*: parent for a verified child (`leave.request.linked_children`), teacher for themselves (`leave.request.self`), admin for anyone (`leave.approve`) |
| GET | `/leave` | *scoped*: own requests, children's, those the user can decide (`?mine=`, `?status=`, `?from=`) |
| POST | `/leave/{id}/decide` | `leave.approve`, or `leave.approve.assigned_classes` for the class teacher's students when the school allows it; never one's own |
| POST | `/leave/{id}/cancel` | the requester, while pending (or approved and not yet started) |

## Dashboards and reports
| Method | Path | Permission |
|---|---|---|
| GET | `/dashboard/admin` | **attendance.read.school** |
| GET | `/dashboard/teacher` | **attendance.read.assigned_classes** |
| GET | `/dashboard/student` | **attendance.read.self** |
| GET | `/dashboard/parent` | **students.read.linked_children** |
| GET | `/reports/{students, teacher-assignments, attendance/daily, attendance/student, attendance/class-summary, attendance/absence, leave, timetable}` | **school.reports.read** |
| GET | `/reports/{class-list, attendance/monthly}?section_id=` | *scoped*: report readers, or a teacher of that section |

Every report accepts `format=json` (default, for the printable web layout) or `format=csv`
(`text/csv` attachment, formula-injection-safe). Every report request, JSON or CSV, is audited as `report.generated`, with the kind and format.
