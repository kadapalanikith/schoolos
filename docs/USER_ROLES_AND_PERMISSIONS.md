# User Roles and Permissions

**Status:** Built in P1. Server registry `apps/api/app/core/rbac.py`, mirrored in `packages/types/src/roles.ts` (client-side shaping only); parity is tested.

## 1. Model

```
User (a person, global)
 └─ Membership (user × school × role)   ← authorization is granted here
      ├─ school_id
      ├─ role: school_admin | teacher | student | parent
      ├─ status: invited | active | suspended | revoked
      └─ accepted_at: set only by the person themself (or platform scope)
PlatformRole (user × platform_super_admin) ← separate, never tied to a school
GuardianLink (parent membership × student, relationship, verified_at)
TeachingAssignment (teacher membership × section × subject × academic_year)
```

- A **user** can hold several memberships: a teacher who is also a parent at the same school has two; a parent with children in two schools has two.
- Every request runs under exactly one **active membership**. The server resolves `school_id` and `role` from the authenticated session and the membership record. **A `school_id` sent by a client is never trusted.** At most it selects among the user's own memberships, and it is validated.
- **Role changes:** a membership's school, person and role are immutable (database trigger, TD-028). To change a role, revoke the membership and invite the person with the new role; to grant an additional role, add a second membership. A school can't create a membership for a platform staff account, and can't activate a membership on the person's behalf: a staff/student membership becomes `active` only when the person accepts the invitation (an existing user proves it with their current password). Parent memberships are active on creation; parent data access still requires a **verified** guardian link.
- A school can **never modify a person's global identity** (name, email, phone, status, password, MFA), even for its own members, because that person may belong to other schools (TD-028).
- Platform administrators have **no implicit access to school data**. Support access to a tenant ("break-glass") requires an explicit, time-limited, reason-logged grant that is visible to the school (P1/P4).

## 2. Roles

| Role | Scope | Summary |
|---|---|---|
| Platform Admin | Platform | Review and approve schools, manage school lifecycle, read platform audit log (MFA required) |
| School Admin | One school | Configure the school, manage people and structure, approve finance actions, oversee operations & communication (MFA required) |
| Accountant | One school (finance only) | Draft fee plans, issue invoices, request concessions/credits/refunds, record offline payments, run finance reports (MFA required; cannot approve concessions/refunds or activate plans) |
| Teacher | Assigned sections and subjects | Mark attendance, enter marks, publish class notices, message verified guardians of assigned sections (no access to school finance) |
| Student | Self | Read own timetable, attendance, results, notices, and permitted fee summary if enabled by school (no direct messaging) |
| Parent | Linked children | Read linked children's attendance, results, fees, invoices, receipts; make online payments; view announcements; message school/teachers for verified children |

## 3. Permission matrix

Legend: ✅ allowed · 🔸 scoped (see notes) · — not allowed

| Permission | Platform Admin | School Admin | Teacher | Student | Parent |
|---|---|---|---|---|---|
| `platform.schools.review` | ✅ | — | — | — | — |
| `platform.schools.manage` | ✅ | — | — | — | — |
| `platform.audit.read` | ✅ | — | — | — | — |
| `school.settings.manage` | — | ✅ | — | — | — |
| `school.academic_structure.manage` | — | ✅ | — | — | — |
| `school.staff.manage` | — | ✅ | — | — | — |
| `school.students.manage` | — | ✅ | — | — | — |
| `school.guardians.manage` | — | ✅ | — | — | — |
| `school.audit.read` | — | ✅ | — | — | — |
| `attendance.mark` | — | ✅ | 🔸 assigned sections | — | — |
| `attendance.qr.issue` | — | ✅ | 🔸 assigned sections | — | — |
| `attendance.read.school` | — | ✅ | — | — | — |
| `attendance.read.assigned_classes` | — | — | 🔸 | — | — |
| `attendance.read.self` | — | — | — | 🔸 self | — |
| `attendance.read.linked_children` | — | — | — | — | 🔸 verified links |
| `attendance.qr.check_in` | — | — | — | 🔸 own enrollment only | — |
| `students.read.assigned_classes` | — | — | 🔸 assigned sections | — | — |
| `students.read.linked_children` | — | — | — | — | 🔸 verified links |
| `school.timetable.manage` | — | ✅ | — | — | — |
| `timetable.read.own` | — | — | 🔸 own lessons | 🔸 own section | — |
| `timetable.read.linked_children` | — | — | — | — | 🔸 verified links |
| `calendar.read` | — | ✅ | ✅ | ✅ | ✅ |
| `leave.request.self` | — | — | ✅ | — | — |
| `leave.request.linked_children` | — | — | — | — | 🔸 verified links |
| `leave.approve` | — | ✅ (never own) | — | — | — |
| `leave.approve.assigned_classes` | — | — | 🔸 class teacher, if the school allows | — | — |
| `school.reports.read` | — | ✅ | 🔸 class list + monthly register of own sections (scoped endpoints) | — | — |
| `assignments.manage.assigned` | — | — | 🔸 assigned subject × section | — | — |
| `assignments.read.school` | — | ✅ read only | — | — | — |
| `assignments.submit` | — | — | — | 🔸 own work | — |
| `assignments.read.linked_children` | — | — | — | — | 🔸 verified links: status and permitted feedback |
| `exams.manage` | — | ✅ | — | — | — |
| `marks.enter` | — | — | 🔸 assigned subject × section | — | — |
| `marks.publish` | — | ✅ | — | — | — |
| `marks.read.self` | — | — | — | 🔸 published only | — |
| `marks.read.linked_children` | — | — | — | — | 🔸 published only |
| `fees.manage` | — | ✅ | — | — | — |
| `fees.read.linked_children` | — | — | — | — | 🔸 |
| `notices.publish` | — | ✅ | 🔸 own classes | — | — |
| `notices.read` | — | ✅ | ✅ | 🔸 audience | 🔸 audience |

Invariants (unit-tested in `packages/types/test/navigation.test.ts`):
- Students and parents can never mark attendance, enter marks or publish marks.
- Platform admins hold no `school.*`, `attendance.*`, `marks.*` or `fees.*` permissions.

### M2 permission matrix {#m2-permission-matrix}

How the permissions above map to M2 actions (enforced in `require()` plus resource checks; full endpoint list in [API_M2.md](./API_M2.md)):

| Action | School Admin | Teacher | Student | Parent |
|---|---|---|---|---|
| Configure school, years, terms, calendar | ✅ | — | — | — |
| View calendar / today's context | ✅ | ✅ | ✅ | ✅ |
| Manage classes, sections, subjects, rooms, assignments | ✅ | — | — | — |
| Admit, edit, move, promote, transfer students; import CSV | ✅ | — | — | — |
| View class list | ✅ any | 🔸 assigned sections | — | — |
| View student photo | ✅ | 🔸 their sections | 🔸 self | 🔸 verified children |
| Staff directory, employee IDs | ✅ | — | — | — |
| Edit timetable, publish | ✅ | — | — | — |
| View timetable | ✅ any view | 🔸 own | 🔸 own section | 🔸 verified children |
| Open / mark / close register | ✅ any section | 🔸 assigned sections | — | — |
| Correct after closing (with reason) | ✅ any time | 🔸 own sections, 7 days | — | — |
| Show QR code | ✅ | 🔸 assigned sections | — | — |
| Scan QR (check in) | — | — | 🔸 own register only | — |
| View attendance | ✅ school | 🔸 assigned sections | 🔸 self | 🔸 verified children |
| Request leave | ✅ for anyone | ✅ for self | — | 🔸 verified children |
| Decide leave | ✅ (not own) | 🔸 class teacher for students, if enabled | — | — |
| Reports (all) | ✅ | 🔸 class list, monthly register of own sections | — | — |
| Dashboards | admin | teacher | student | parent |

Cross-school ids always return **404**. Parents see nothing through a pending or revoked link.

### M3 permission matrix {#m3-permission-matrix}

Endpoints are in [API_M3.md](./API_M3.md).

| Action | School Admin | Teacher | Student | Parent |
|---|---|---|---|---|
| Set, publish, close and mark assignments | — | 🔸 own section and subject | — | — |
| Read an assignment and submitted work | ✅ | 🔸 own section and subject | 🔸 own | 🔸 status and feedback, not answers or files |
| Hand in, take back, resubmit | — | — | 🔸 own, within the deadlines | — |
| Create exams, papers and timetables | ✅ | — | — | — |
| See an exam before publication | ✅ | — | — | — |
| See a published timetable | ✅ | 🔸 own papers and duties | 🔸 own | 🔸 verified children |
| Enter and submit marks | — | 🔸 own section and subject | — | — |
| Approve, reopen and publish marks | ✅ | — | — | — |
| See a section's full published results | ✅ | 🔸 class teacher | — | — |
| See published results and report cards | ✅ | 🔸 class teacher | 🔸 own | 🔸 verified children |
| Write report card remarks, send for review | ✅ | 🔸 class teacher | — | — |
| Generate and publish report cards | ✅ | — | — | — |
| Grades, pass rules, report card design | ✅ | 🔸 view grades | — | — |
| Analytics | ✅ school | 🔸 own subjects; own class | 🔸 own progress | 🔸 child's progress |
| Background jobs | ✅ | — | — | — |

### M4 permission matrix {#m4-permission-matrix}

Migration `0007` adds the `accountant` role (MFA required) and granular finance & communication permissions (`fees.manage`, `fees.record_payments`, `fees.approve`, `fees.reports.read`, `fees.gateway.manage`, `fees.read.self`, `fees.read.linked_children`, `fees.pay.linked_children`, `notices.manage`, `messages.oversee`, `messages.assigned_classes`, `messages.linked_children`, `communication.manage`).

| Action | School Admin | Accountant | Teacher | Student | Parent |
|---|---|---|---|---|---|
| Finance settings & payment gateway config | ✅ | — | — | — | — |
| Create/archive fee heads & draft fee plans | ✅ | ✅ | — | — | — |
| Activate fee plans | ✅ | — (`403`) | — | — | — |
| Assign fee plans, preview & issue invoices | ✅ | ✅ | — | — | — |
| Request concessions, credit notes & refunds | ✅ | ✅ | — | — | — |
| Approve/reject concessions, credits & refunds | ✅ (2nd person if enabled) | — (`403`) | — | — | — |
| Record manual payments & clear/bounce cheques | ✅ | ✅ | — | — | — |
| Daily close reconciliation & finance reports/CSV | ✅ | ✅ | — | — | — |
| View student ledger, invoices, receipts & PDFs | ✅ any | ✅ any | — (`403`) | 🔸 own summary only if school enables `students_see_fees` | 🔸 verified children only |
| Initiate online gateway payment | — | — | — | — | 🔸 verified children only |
| Manage school-wide announcements & archive | ✅ | — | — | — | — |
| Publish class-level announcements | ✅ | — | 🔸 assigned sections only | — | — |
| Read & acknowledge targeted announcements | ✅ | ✅ | ✅ targeted | 🔸 targeted | 🔸 targeted |
| Parent–school conversations | ✅ oversee / escalate / close | — | 🔸 verified guardians of assigned sections only | — (`403`, no child–adult DMs) | 🔸 own verified children only |
| Communication channels, reminders, worker & delivery logs | ✅ | — | — | — | — |
| Manage own contact/opt-in preferences | ✅ | ✅ | ✅ | ✅ | ✅ |

## 4. Enforcement layers (P1)

1. **Authentication:** session validated; user active.
2. **Membership resolution:** active membership loaded server-side; school must be `active`.
3. **Permission check:** a FastAPI dependency `require(permission)` against the role.
4. **Scope check:** resource-level (assigned section, verified guardian link, self).
5. **Database RLS and triggers:** `app.current_school_id` / `app.current_user_id` / `app.scope` set per transaction; policies reject cross-tenant rows, and the membership guard trigger rejects identity/role tampering, even if layers 1–4 have a bug (built and tested in P0/P1).
6. **Audit:** sensitive actions write to `audit_events` (append-only).

## 5. Sensitive actions that must be audited

Role or membership changes; guardian link creation or verification; student admission, transfer or deletion; attendance corrections after submission; marks changes after entry; marks publication; fee concessions and receipt cancellation; data exports (including DPDP personal data exports); school status changes; platform support access; attachment uploads, downloads (allowed and denied in `file_download_audits`), and deletions; verifiable parental consent grants/withdrawals; privacy request resolutions (step-up re-authentication required via `require_recent_auth`).

## 6. Navigation by role

Defined once in `packages/types/src/navigation.ts` and used by both web (sidebar) and mobile (bottom tabs, at most 5 per role). Each destination declares the phase in which it becomes functional.
