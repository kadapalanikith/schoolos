# M3 API reference

All paths are under `/api/v1`. Sessions, CSRF, strict inputs, the error envelope and 404 for foreign ids work as in [API_M2.md](./API_M2.md). Types are generated into `packages/types/src/academics.ts`. The client groups are `api.homework`, `exams`, `marks`, `grading`, `reportCards`, `analytics` and `notices`.

A **bold** permission is enforced by `require(...)`. *scoped* means the route checks the record in code: a teacher's active section and subject, a class teacher's section, a student's own record or a parent's verified child.

## Assignments

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/assignments/options` | **assignments.manage.assigned** | Section and subject pairs the teacher may use |
| GET | `/assignments` · `/assignments/{id}` | *scoped* | Filters: section, subject, status, year, title; paged. Includes completion counts |
| POST / PATCH / DELETE | `/assignments[/{id}]` | **assignments.manage.assigned** | Created as a draft; only drafts can be deleted |
| POST | `/assignments/{id}/publish` · `close` · `reopen` · `release` | **assignments.manage.assigned** | `release` is for marks shown together |
| POST / DELETE | `/assignments/{id}/files[/{file}]` | **assignments.manage.assigned** | Base64 JSON, up to 5 files |
| GET | `/academic-files/limits` · `/academic-files/{file}` | *scoped* | Downloads are always attachments |
| GET | `/assignments/{id}/submissions` · `/submissions/{id}` | *scoped* | Whole register, including those who haven't handed in |
| POST | `/submissions/{id}/review` | **assignments.manage.assigned** | `review` or `return`, with the attempt being reviewed (`submission_changed` if it moved on) |
| GET | `/me/assignments[/{id}]` | **assignments.submit** | Filters: subject, due |
| PUT | `/me/assignments/{id}/submission` | **assignments.submit** | Saves a draft answer |
| POST / DELETE | `/me/assignments/{id}/files[/{file}]` | **assignments.submit** | |
| POST | `/me/assignments/{id}/submit` · `withdraw` | **assignments.submit** | Deadlines are checked on the server clock |
| GET | `/me/children/{student}/assignments` | **assignments.read.linked_children** | Status and permitted feedback only |

## Examinations

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET / POST / PATCH | `/exam-types[/{id}]` | **exams.manage** | Named by the school |
| GET / POST / PATCH | `/exams[/{id}]` | **exams.manage** | |
| POST / PATCH / DELETE | `/exams/{id}/papers[/{paper}]` | **exams.manage** | Maximum marks lock once marks exist |
| PUT | `/exams/{id}/schedule` | **exams.manage** | All changes or none. A reason is needed once published |
| POST | `/exams/{id}/schedule/generate` | **exams.manage** | Fills empty dates, rooms and supervisors |
| POST | `/exams/{id}/publish` · `cancel` | **exams.manage** | |
| GET | `/me/exams` | *scoped* | Student: own papers. Teacher: own papers and duties |
| GET | `/me/children/{student}/exams` | **marks.read.linked_children** | |

## Marks and results

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/marks/registers[/{sitting}]` | *scoped* | Register, summary and history |
| PUT | `/marks/registers/{sitting}` | **marks.enter** + own pair | One entry or the whole class; all or nothing. `marks_changed` lists stale rows |
| POST | `/marks/registers/{sitting}/submit` | **marks.enter** + own pair | Every student needs an entry |
| POST | `/marks/registers/{sitting}/review` | **marks.publish** | `start_review`, `approve`, or `reopen` with a reason |
| POST | `/exams/{id}/results/publish` · `withdraw` | **marks.publish** | By section. A correction needs a reason and makes a new version |
| GET | `/exams/{id}/results/{section}?version=` | *scoped* | Administrators and the class teacher; any version |
| GET | `/me/results` · `/me/children/{student}/results` | **marks.read.self** · **marks.read.linked_children** | Current published versions |

## Grading and settings

| Method | Path | Permission |
|---|---|---|
| GET / PATCH | `/school/academic-settings` | **exams.manage** |
| GET / PUT / DELETE | `/school/academic-settings/logo` | **exams.manage** |
| GET | `/school/grading-schemes` | *scoped* (staff) |
| PUT | `/school/grading-schemes` · POST `/{id}/archive` | **exams.manage** |

## Report cards

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/report-cards/runs[/{id}]` | *scoped* | Administrators; class teacher for their section |
| POST | `/report-cards/runs` | **exams.manage** | One section, 1 to 6 exams with weights |
| PUT | `/report-cards/{card}/remarks` | *scoped* | With a revision |
| POST | `/report-cards/runs/{id}/send` | *scoped* | Draft to review |
| POST | `/report-cards/runs/{id}/return` · `publish` | **marks.publish** | Refused if the results changed since generation |
| POST | `/report-cards/runs/{id}/discard` · `revise` | **exams.manage** | `revise` starts a corrected version |
| GET | `/report-cards/{card}` · `/pdf` · `/report-cards/runs/{id}/pdf` | *scoped* | 120 PDFs an hour per person |
| GET | `/me/report-cards` · `/me/children/{student}/report-cards` | **marks.read.self** · **marks.read.linked_children** | Published cards |

## Analytics, notices, agenda, jobs

| Method | Path | Permission |
|---|---|---|
| GET | `/analytics/exams` · `/analytics/exams/{id}` · `/analytics/students/{id}` | *scoped* |
| GET | `/analytics/teacher` | **marks.enter** |
| GET | `/me/progress` · `/me/children/{student}/progress` | **marks.read.self** · **marks.read.linked_children** |
| GET / POST | `/me/notifications` · `/{id}/read` · `/read-all` | own membership |
| GET | `/me/agenda?from=&to=&student_id=` | **calendar.read** |
| GET / POST | `/school/jobs` · `/school/jobs/{id}/retry` | **school.settings.manage** |
