# Database Design

**Engine:** PostgreSQL 17 · **ORM:** SQLAlchemy 2 (async, asyncpg) · **Migrations:** Alembic

**Implemented in P0:** `schools`, `audit_events`, the `app` schema, `app.current_school_id()`, RLS policies, app-role grants (`apps/api/alembic/versions/20261214_0001_tenancy_foundation.py`). Everything else below is the **design** for P1–P3.

## 1. Conventions

| Rule | Detail |
|---|---|
| Names | `snake_case`, plural table names, singular column names |
| Keys | `id uuid` primary key, `gen_random_uuid()` server default (consider UUIDv7 for index locality in P1) |
| Timestamps | `created_at`, `updated_at` as `timestamptz`; all times stored in UTC; the school `timezone` is used for display and day boundaries |
| Tenancy | Every tenant-owned table has `school_id uuid NOT NULL REFERENCES schools(id)` plus an index, **and** RLS via `enable_tenant_rls(table)` in its migration |
| Constraints | Named via the SQLAlchemy naming convention (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`) |
| Enums | `text` + `CHECK` constraint (easy to extend; no `ALTER TYPE` migrations) |
| Soft delete | Not by default. Lifecycle status columns (`active` / `archived`) where the domain needs history; hard delete only via retention jobs |
| Composite uniqueness | Always includes `school_id` (e.g. `uq(school_id, admission_number)`) |
| Cross-tenant FKs | Child rows referencing another tenant table also carry `school_id`; composite FKs `(school_id, parent_id)` are used where practical so a row can't point into another school |
| Money | `numeric(12,2)` in INR, with a `currency` column reserved |
| PII | Kept in clearly identified columns, never in `audit_events.metadata`; encrypted-at-rest by RDS; column-level encryption for government identifiers if collected |

## 2. Migration standards

1. One logical change per revision; file name `YYYYMMDD_<rev>_<slug>.py`.
2. Every new tenant table calls `enable_tenant_rls()` **in the same migration** that creates it, and gets a cross-tenant test.
3. Migrations must be backward compatible with the running app version (expand, then migrate, then contract) so deploys need no downtime.
4. `downgrade()` is implemented for development; production rollbacks prefer a forward fix.
5. Migrations run as the **owner** role (`SCHOOLOS_MIGRATION_DATABASE_URL`) and grant least privilege to `schoolos_app`.
6. CI runs `alembic upgrade head` on a fresh database before the test suite.

## 3. Entity overview

```
schools ─┬─ academic_years ─┬─ terms
         │                  └─ section_enrolments ── students ── guardian_links ── memberships(parent)
         ├─ classes ── sections ─┬─ teaching_assignments ── memberships(teacher), subjects
         │                       ├─ timetable_slots
         │                       ├─ attendance_sessions ── attendance_records ── students
         │                       └─ qr_attendance_tokens
         ├─ subjects
         ├─ memberships ── users (global)
         ├─ exams ── exam_subjects ── marks ── students
         ├─ fee_structures ── fee_items ── student_fee_dues ── payments / receipts
         ├─ notices ── notice_audiences, notice_receipts
         ├─ consents (guardian × purpose)
         └─ audit_events
```

## 4. Tables

### 4.1 Platform (no RLS by school; platform code paths only)

| Table | Key columns | Notes |
|---|---|---|
| `users` *(P1)* | id, email (citext, unique, nullable), phone (E.164, unique, nullable), password_hash, status, mfa_secret_enc, last_login_at | Global identity. At least one of email or phone. No school_id |
| `platform_roles` *(P1)* | user_id, role (`platform_admin`), granted_by | |
| `school_applications` *(P1)* | id, school_name, contact, documents, status, reviewed_by, reviewed_at, decision_reason | Open registration queue |
| `sessions` *(P1)* | id, user_id, token_hash, active_membership_id, ip, user_agent, expires_at, revoked_at | Only hashes of tokens are stored |

### 4.2 Tenant registry (implemented)

**`schools`**: id, slug (unique), name, status (`pending_review|active|suspended|rejected|archived`), timezone (`Asia/Kolkata`), locale (`en-IN`), timestamps. RLS: a tenant sees only its own row.

### 4.3 Membership and people *(P1–P2)*

| Table | Key columns | Constraints |
|---|---|---|
| `memberships` | school_id, user_id, role, status, invited_by | uq(school_id, user_id, role) |
| `staff_profiles` | school_id, membership_id, employee_code, designation, joined_on | uq(school_id, employee_code) |
| `students` | school_id, admission_number, full_name, date_of_birth, gender, status, user_id (nullable), photo_file_id (nullable, opt-in) | uq(school_id, admission_number) |
| `guardian_links` | school_id, student_id, parent_membership_id, relationship, is_primary, verified_at | uq(school_id, student_id, parent_membership_id) |
| `consents` | school_id, guardian_link_id, purpose, granted_at, withdrawn_at, evidence | DPDP verifiable parental consent record |

### 4.4 Academic structure *(P2)*

| Table | Key columns | Constraints |
|---|---|---|
| `academic_years` | school_id, name, starts_on, ends_on, is_current | partial unique: one `is_current` per school |
| `terms` | school_id, academic_year_id, name, starts_on, ends_on | |
| `classes` | school_id, name, display_order | uq(school_id, name) |
| `sections` | school_id, class_id, academic_year_id, name, class_teacher_membership_id | uq(school_id, academic_year_id, class_id, name) |
| `subjects` | school_id, name, code | uq(school_id, code) |
| `teaching_assignments` | school_id, academic_year_id, section_id, subject_id, teacher_membership_id | |
| `section_enrolments` | school_id, academic_year_id, section_id, student_id, roll_number, status | uq(school_id, academic_year_id, student_id) |
| `timetable_slots` | school_id, section_id, weekday, period_number, starts_at, ends_at, subject_id, teacher_membership_id | |

### 4.5 Attendance *(P2)*

| Table | Key columns | Constraints and notes |
|---|---|---|
| `attendance_sessions` | school_id, section_id, date, period_number (nullable for daily mode), method (`manual|qr`), taken_by, submitted_at, locked_at | uq(school_id, section_id, date, period_number) |
| `attendance_records` | school_id, session_id, student_id, status (`present|absent|late|leave`), marked_by, marked_at, source (`teacher|qr|correction`), client_idempotency_key | uq(school_id, session_id, student_id): **duplicate prevention** |
| `qr_attendance_tokens` | school_id, session_id, nonce_hash, issued_by, issued_at, expires_at | Short TTL; nonce single-use per student via records uniqueness |

Corrections after `locked_at` require `attendance.mark` plus a reason and write an `audit_events` row. Partitioning `attendance_records` by month is planned when volume requires it.

### 4.6 Exams, fees, notices *(P3)*: outline

- `exams`, `exam_subjects` (max marks, date), `marks` (uq school, exam_subject, student; `entered_by`, `published_at`), `grading_schemes`, `report_cards` (file reference, generated_at).
- `fee_structures`, `fee_items`, `student_fee_dues`, `concessions`, `payments`, `receipts` (receipt number sequence per school, cancellation with reason and audit).
- `notices`, `notice_audiences` (school/class/section/student), `notice_receipts` (delivered, read, acknowledged), `notification_outbox` (for the worker).
- `files` (school_id, storage key, content type, size, sha256, uploaded_by, scan_status) for all uploads.

### 4.7 Audit (implemented)

**`audit_events`**: school_id, actor_user_id, action (`attendance.corrected`, …), entity_type, entity_id, ip_address, request_id, summary, metadata (jsonb: **field names and non-sensitive context only**), timestamps.
- RLS by school. The app role has **SELECT + INSERT only**; UPDATE and DELETE are denied (tested). Index on (school_id, created_at).
- The platform audit log *(P1)* is a separate table for platform-scoped events.

## 5. Indexing strategy

Every tenant table is indexed on `school_id` (RLS predicate), plus composite indexes that lead with `school_id` for the main access paths, e.g. `attendance_records(school_id, student_id, marked_at)` and `attendance_sessions(school_id, section_id, date)`. Query plans for the parent and teacher home screens are verified with `EXPLAIN` in P2.

## 6. Retention *(policy detail in SECURITY_REQUIREMENTS.md)*

Retention jobs delete or anonymise per school policy and legal requirements. Audit events are retained longer than operational data. Every deletion job is itself audited.
