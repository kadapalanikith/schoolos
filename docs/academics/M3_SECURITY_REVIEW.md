# M3 security and privacy review

**Date:** 2026-12-16 · **Scope:** migration 0006 and everything M3 adds to the API, web and mobile.
**Method:** code review of each endpoint by the team that built it, plus automated tests under the runtime database role (not the owner, `NOBYPASSRLS`). **This isn't an independent review or a penetration test.** Only invented records were used.

**Result:** no known critical or high finding. Six limits are accepted for now (§3). The open findings of the [M2 readiness report](../PHASE_M2_PRODUCTION_READINESS_REPORT.md) still apply, so the overall verdict is unchanged: **not safe for real student data yet.**

## 1. What was checked

| Area | Control | Evidence |
|---|---|---|
| School isolation | Forced RLS on all 20 tables; composite `(school_id, …)` foreign keys; unknown and foreign ids both give 404 | `test_m3_isolation_jobs_analytics.py`; browser step 17 (11 addresses as another school) |
| Ids guessed in the same school (IDOR) | Every read starts from the caller's own student, verified children, teaching pairs or class | `test_m3_assignments.py`, `test_m3_results.py`; browser steps 7, 12, 14 |
| Uploads | Type decided from the bytes, not the name. Macros refused. Image metadata removed. Size and count limits. Names cleaned | `test_m3_assignments.py` |
| Downloads | Always sent as attachments with `nosniff` and `no-store`; permission checked on each request; the address alone gives nothing | same; browser step 14 (signed out: 401) |
| Student work | Teachers can't see unsubmitted work. Parents see status and, if allowed, feedback, never the answer or files | same; browser step 12 |
| Exam confidentiality | Draft exams are visible to administrators only, including through registers and the agenda | `test_m3_exams.py`; browser step 4 |
| Unpublished marks | Students and parents read only publication snapshots, never the marks table | `test_m3_results.py`; browser steps 8 and 9 |
| Teacher scope | Checked against *active* teaching assignments on each request | `test_m3_results.py` |
| Tampering | Register lock, maximum, workflow steps and snapshot immutability are database triggers as well as API rules | same |
| Bulk and concurrent entry | All or nothing; row revisions; register row lock | same |
| Calculation integrity | Exact decimals; rules stored with each result | `test_m3_grading.py` |
| Report cards and PDFs | Only the student, verified parents, the class teacher and administrators. Drafts give families 404. 120 downloads an hour per person; downloads audited | browser steps 13 and 14 |
| Aggregates | Families get no class figures. Teachers get full results only as class teacher | `test_m3_isolation_jobs_analytics.py` |
| Notices and logs | No marks or student names in notices; links only inside the app; jobs store an error's type only | same |
| Phone sessions | The same endpoints and checks over bearer tokens; signing out ends access | `test_m3_mobile_sessions.py` |
| Accountability | Settings, publication, approval, corrections, withdrawals and downloads are audited; mark history can't be rewritten | `test_m3_results.py` |

## 2. Found and fixed during M3

| Finding | Effect | Fix |
|---|---|---|
| Papers without a date were treated as "always" by the clash constraint | Unscheduled papers clashed with each other | Only dated sittings take part |
| Issue and due days were compared in UTC | Work due soon after midnight in India was refused | School time zone; regression test fails without the fix |
| Two generated types shared a name | TypeScript silently dropped one | Renamed, with a test that names are unique |
| Sign-out left opened documents in the phone's cache | Report cards could stay on a shared phone | The folder is emptied on sign-out and before each download |
| "Saved" could disappear on the settings page | Staff might think a change was lost | The message is kept |

### Code scanning

CodeQL found nothing new in M3. Three alerts were already open on `main`. Two are fixed on this branch and one is a verified false positive: [CODEQL_TRIAGE.md](../security/CODEQL_TRIAGE.md). The same review found that the M3 seed script printed a fixed test password, which CodeQL hadn't reported. That is fixed too.

## 3. Accepted limits

| # | Limit | Level | Before real use |
|---|---|---|---|
| 1 | **No malware scanner.** Files are type-checked and only downloaded, but a harmful PDF would pass | Medium | Add a scanner before a school turns on file uploads for students |
| 2 | Files are stored in PostgreSQL (up to 5 MB each) | Low | Object storage with short-lived links before scale |
| 3 | No retention period for submissions, marks and cards | Medium | Legal advice on periods, then automatic deletion |
| 4 | A document opened on a phone can be shared onward by its owner | Low | Inherent; tell families |
| 5 | Report cards have no digital signature or verification code, so an edited PDF can't be detected from the file | Low | Check against SchoolOS; consider a signed code |
| 6 | Stored files and remarks aren't encrypted per column | Low | Encrypted disks and backups in production |

## 4. Children's data

M3 stores what the school needs to teach and report: work handed in, marks, remarks and feedback. It adds no tracking, scoring model or prediction. "May need support" is a list of failed subjects and, if set, a threshold. Only staff see it.

Engineering tests don't establish legal compliance. Consent, notice and retention still need legal advice ([INDIA_DATA_PRIVACY_READINESS.md](../compliance/INDIA_DATA_PRIVACY_READINESS.md)).
