# M3 architecture: the academic experience

Assignments, examinations, marks, results, report cards, analytics and notices. M3 adds no second system for anything M2 already owns: it uses the same memberships, years, terms, sections, teaching assignments, enrollments, attendance, guardian links and calendar.

Related: [API_M3.md](../API_M3.md) · [GRADING_AND_REPORT_CARDS.md](../academics/GRADING_AND_REPORT_CARDS.md) · [M3_SECURITY_REVIEW.md](../academics/M3_SECURITY_REVIEW.md) · [DATABASE_DESIGN.md](../DATABASE_DESIGN.md#m3-academics) · decisions TD-046 to TD-055.

## 1. Shape

| Layer | Where | What it holds |
|---|---|---|
| Routers | `apps/api/app/api/v1/{academic_settings,assignments,exams,marks,report_cards,analytics,notifications}.py` | Permission, school context, resource checks, transactions |
| Services | `apps/api/app/services/` | `grading` (pure calculation), `report_cards`, `report_pdf`, `academics` (rosters, teaching pairs), `files`, `jobs`, `notices` |
| Database | migration `0006` | 20 tenant tables, forced RLS, exclusion constraints, guard triggers |
| Contracts | `packages/types/src/academics.ts` | Generated from the Pydantic schemas; a test fails when stale or when two files export one name |
| Web | `apps/web/src/app/app/{assignments,exams,marks,report-cards,results,analytics,notices}` and `school/academic-settings` | All roles |
| Mobile | `apps/mobile/app/app/{assignments,marks,exams,results,notices}` | Teacher, student and parent tasks |

## 2. Assignments

```mermaid
stateDiagram-v2
  [*] --> draft: teacher creates
  draft --> published: publish
  published --> closed: close
  closed --> published: reopen
  draft --> [*]: delete (drafts only)
```

```mermaid
stateDiagram-v2
  [*] --> draft: student saves
  draft --> submitted: hand in
  submitted --> draft: take back (before the due date)
  submitted --> returned: teacher asks for changes
  returned --> submitted: hand in again (next attempt)
  submitted --> reviewed: feedback and marks
  reviewed --> reviewed: review updated
```

- Teachers set work only for a section and subject they currently teach. Administrators can read assignments but not set or mark them.
- An issue date in the future delays both visibility and the notice.
- "As reviewed" shows each student their marks at once. "Together" holds them until the teacher releases them.
- After publication only the instructions, dates and late rules can change, so nobody's work is judged by new terms.
- Every hand-in, return, review and release is kept in `submission_events`, including the text of earlier attempts.

## 3. Examinations

1. An administrator creates an exam (type, year, term, dates), then adds papers: a class, its subjects, maximum and pass marks, and the sections that sit them. Each section's paper is a **sitting**.
2. Sittings get a date, time, room and supervising teacher. `generate` fills empty dates on the exam's working days.
3. The API explains clashes. PostgreSQL exclusion constraints make them impossible: a section, a room or a supervisor can't be in two overlapping sittings, even with concurrent requests.
4. Publishing shows the timetable to students, verified parents and teachers. Drafts are visible to administrators only.
5. Later changes need a reason. They are applied together or not at all, recorded in `exam_schedule_changes`, and announced.

Two sections sharing one hall at the same time need two room entries. Combined halls aren't modelled.

## 4. Marks, approval and publication

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> submitted: teacher, every student entered
  submitted --> under_review: administrator
  submitted --> approved: administrator
  under_review --> approved: administrator
  submitted --> reopened: administrator, with a reason
  under_review --> reopened
  approved --> reopened
  approved --> published: results published
  published --> reopened: administrator, with a reason
  reopened --> submitted: teacher, each change with a reason
```

- **Who:** only the teacher assigned to that section and subject enters marks. Administrators approve but can't enter marks, so no one person controls a result.
- **Registers are locked** outside `draft` and `reopened`. A database trigger enforces this, as well as the maximum.
- **Concurrent edits:** each mark carries a revision. A stale save is refused as a whole, with the affected students named.
- **Approval is configurable.** If a school turns it off, submitting approves the marks. Publication stays a separate, deliberate step.
- **Publication** takes a whole section, calculates every result and stores an immutable snapshot with the rules that produced it.
- **Corrections** never edit a snapshot. The register is reopened, corrected, approved and published as a new version. Families keep seeing the earlier version until then, unless the school withdraws it.

## 5. Report cards

```mermaid
flowchart LR
  A[Published results] --> B[Generate cards<br/>draft]
  B --> C[Class teacher adds remarks]
  C --> D[Sent for review]
  D -->|return with reason| C
  D --> E[Administrator publishes]
  E --> F[Student and verified parents<br/>view, print, PDF]
  E -->|correction| G[New version<br/>old one stays until replaced]
```

A card stores every figure, name, remark and the logo it shows. PDFs are drawn from that record on request and are byte-for-byte repeatable. Fonts for English, Telugu and Hindi are bundled (Noto, OFL). A class of 60 cards took 7 to 12 seconds on the development machine.

## 6. Analytics

All figures come from the current published results. Nothing is estimated, and drafts are never counted.

| Viewer | Sees |
|---|---|
| Administrator | Every section and subject, grade spread, pass and fail, the same class across exams, students who may need support, publication status |
| Teacher | Subject figures for the pairs they teach; full results only for the section they are class teacher of; their pending marks and reviews |
| Student, parent | One student's own record. No class averages, so nobody else's result can be worked out |

Classes are listed in school order, never ranked. A student's rank appears only if the school turns it on.

## 7. Agenda

`GET /me/agenda` merges the school calendar with the viewer's assignments, papers and supervision duties when asked. Nothing is copied into the calendar, so nothing can go stale.

## 8. Notices and background work

```mermaid
sequenceDiagram
  participant API
  participant DB as PostgreSQL
  participant W as Worker
  API->>DB: change + job (same transaction)
  W->>DB: claim due jobs (SKIP LOCKED)
  W->>DB: write notices + mark done (same transaction)
  Note over W,DB: failure: retry after 1, 5, 15, 60 and 240 minutes, then "failed"
```

- Run `python -m app.cli run-worker` beside the API. Several can run at once. `--once` does what is due and exits. In Docker: `docker compose --profile full up`.
- A notice exists only if its change was committed, and a unique key stops duplicates.
- Jobs record the type of an error, never its message, because messages can contain personal data.
- Administrators see waiting, overdue and failed jobs on the Notices page and can retry them. If the worker isn't running, the page says so.
- Notices name the assignment or exam, never marks or students. Email is off unless `SCHOOLOS_ACADEMIC_EMAILS=true` and an email provider is set. SMS isn't used: each message type needs an approved DLT template.

Delivery covers new assignments, due-date reminders, reviewed work, exam timetables and changes, results, and report cards.
