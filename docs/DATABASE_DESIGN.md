# Database Design

**Engine:** PostgreSQL 17 · **ORM:** SQLAlchemy 2 (async, asyncpg) · **Migrations:** Alembic

**Implemented:**
- **P0** (`20261214_0001_tenancy_foundation.py`): `schools`, `audit_events`, the `app` schema, `app.current_school_id()`, RLS, app-role grants.
- **P1** (`20261214_0002_identity_onboarding.py`): `users`, `platform_role_assignments`, `sessions`, `account_tokens`, `school_applications`, `memberships`, `invitations`, `students` (minimal), `guardian_links`, `platform_audit_events`; school lifecycle and profile columns; audit hardening; scope functions; append-only triggers. Upgrade → downgrade → upgrade verified.
- **P1 security review** (`20261214_0003_tenant_identity_boundary.py`): `user_credentials` split out of `users`; tenant may no longer update people; `memberships.accepted_at` + `memberships_guard` trigger; composite FKs tying invitations to their membership's person/role and guardian links to parent memberships; `app.user_has_platform_role()`. Upgrade/downgrade verified with data, and on an empty database (base → head → base → head). See TD-028.

Everything marked *(P2)* / *(P3)* below is still design.

## 1. Conventions

| Rule | Detail |
|---|---|
| Names | `snake_case`, plural table names, singular column names |
| Keys | `id uuid` primary key, `gen_random_uuid()` server default. Tables whose rows are inserted from a scope that cannot then SELECT them (`users`, `school_applications`, audit tables) get a client-generated uuid via `InsertOnlyIdMixin`, because `INSERT … RETURNING` needs SELECT visibility under RLS |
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

### 4.0 Database context and scopes (P1)

Every request runs in a transaction that sets **transaction-local** settings with `set_config(..., true)` (`app/db/session.py::scoped_session`), so nothing leaks across pooled connections:

| Setting | Read by | Set when |
|---|---|---|
| `app.current_school_id` → `app.current_school_id()` | tenant policies | the session's active school context (from the server-side session row, **never** from the client) |
| `app.current_user_id` → `app.current_user_id()` | self-access policies (own user row, own sessions) | any authenticated request |
| `app.scope` → `app.scope()` | non-tenant tables | `identity` (sign-in, activation, invitation acceptance), `platform` (super admin endpoints, operator CLI), `registration` (public application submit) |

No scope and no school means zero rows (fail closed). The app role `schoolos_app` is `NOBYPASSRLS`, owns no table, and has no `DELETE` grant on any P1 table.

`app.user_has_platform_role(user)` (0003) is the same kind of boolean-only `SECURITY DEFINER` helper, used by the membership guard trigger.

`app.user_is_exclusive_to_school(user, school)` is a narrow `SECURITY DEFINER` function (runs with `app.scope='platform'` internally, returns only a boolean). It lets a school admin start account recovery only for a person who belongs to no other school and holds no platform role.

### 4.1 Identity and platform (non-tenant; scope-restricted RLS)

| Table | Key columns | Constraints / policy |
|---|---|---|
| `users` | full_name, email (lower-case), phone (E.164), login_id (students), status (`invited|active|suspended`), last_login_at | unique email / phone / login_id; at least one identifier. **Read:** identity/platform scope, the user themself, or members of the current school. **Insert:** identity/platform scope, or a tenant context only as an un-activated invitee (`status='invited'`, `last_login_at IS NULL`). **Update:** identity/platform scope only (0003). **Delete:** not granted |
| `user_credentials` *(0003)* | user_id (PK, FK users ON DELETE CASCADE), password_hash (Argon2id), password_changed_at, totp_secret_enc (AES-GCM), totp_enabled_at, totp_last_step (replay guard) | CHECK: TOTP secret and enrolment time are both set or both null. **Every operation:** identity/platform scope only, so no school transaction can read or write a credential. Row created on first password/TOTP set |
| `platform_role_assignments` | user_id, role (`platform_super_admin` only), granted_by | uq(user_id, role). Writable only in platform scope; school code paths can never create one |
| `sessions` | token_hash, previous_token_hash (refresh-reuse detection), access_token_hash, access_expires_at, client (`web|mobile`), auth_method (`password|otp`), mfa_verified_at, active_membership_id, active_school_id, platform_active, idle/absolute expiry, revoked_at/reason, ip, user_agent | only hashes stored; identity/platform scope or the owning user |
| `account_tokens` | user_id, purpose (`activation|password_reset`), token_hash, expires_at, used_at, created_by | single use; identity/platform scope only |
| `school_applications` | reference_code, status (`pending|approved|rejected`), school + address fields, normalized_name, board, udise_code, estimated_students, contact fields, submitted_ip, reviewed_by/at, decision_reason, school_id | Insert only as `pending` in `registration` scope; read/update in `platform` scope. **Duplicates:** partial unique indexes on (normalized_name, postal_code) and on udise_code for open (pending/approved) applications, and on contact_email while pending. Decided rows must have a reviewer; approved rows must have a school |
| `platform_audit_events` | actor_user_id, actor_role, action, outcome, entity, school_id, ip, request_id, summary, metadata | insert from any scope (so failed sign-ins are recorded), read in platform scope; append-only triggers |

### 4.2 Tenant registry (`schools`)

Status lifecycle: **`approved`** (created atomically by the approval, setup pending) → **`active`** (school admin completed setup) ⇄ **`suspended`** (platform) → `archived`. Application statuses `pending` / `rejected` live on `school_applications`, so a school row exists only after approval. Profile columns: address, city, district, state, postal_code, board, udise_code (unique), contact_email, contact_phone, application_id, onboarding_completed_at, suspended_at, suspension_reason. RLS: a tenant reads/updates only its own row; platform scope reads all and inserts (approval); identity scope reads (to show context names).

### 4.3 Membership and people

| Table | Key columns | Constraints |
|---|---|---|
| `memberships` *(P1)* | school_id, user_id, role (`school_admin|teacher|student|parent`), status (`invited|active|suspended|revoked`), created_by, suspended_at, accepted_at *(0003)* | uq(school_id, user_id, role); uq(school_id, id), uq(school_id, id, user_id, role), uq(school_id, id, role) as composite-FK targets. Tenant RLS; identity scope sees only the current user's own rows; platform scope creates the first admin and counts members. **`memberships_guard` trigger (0003, all scopes):** school_id/user_id/role/created_by/created_at immutable; accepted_at set only by the member (`app.current_user_id() = user_id`) or platform scope, never changed once set; non-parent rows can be `active` only when accepted; outside platform scope, no membership for a platform staff account |
| `invitations` *(P1)* | school_id, membership_id, user_id, role, token_hash, expires_at (7 days), accepted_at, revoked_at, superseded_at, sent_count | at most one open invitation per membership (partial unique index); resending supersedes the old token. **FK (school_id, membership_id, user_id, role) → memberships** (0003): an invitation can't name another person or role |
| `students` *(P1, minimal)* | school_id, admission_number, full_name, user_id (optional login), status | uq(school_id, admission_number). Full admissions profile arrives in P2 |
| `guardian_links` *(P1)* | school_id, student_id, parent_membership_id, relationship, status (`pending|verified|revoked`), created_by, verified_by/at, revoked_by/at, revocation_reason | **Composite FKs** `(school_id, student_id)` and `(school_id, parent_membership_id, parent_role)` make a cross-school link, or a link to a non-parent membership, impossible (`parent_role` is constant `'parent'`, 0003); one live link per pair (partial unique); verified/revoked rows must name the actor and time. Parents read only `verified` links |
| `staff_profiles` *(P2)* | school_id, membership_id, employee_code, designation, joined_on | uq(school_id, employee_code) |
| `consents` *(P2)* | school_id, guardian_link_id, purpose, granted_at, withdrawn_at, evidence | DPDP verifiable parental consent record |

**Shared users (resolved in 0003, TD-028):** `users` is global, so a school must not be able to change a person who also belongs elsewhere. Migration 0002 allowed it; 0003 removes every tenant write path to `users` except creating a new invitee, moves secrets to `user_credentials`, and guards memberships with a trigger. Proven by `tests/test_identity_boundary.py` under the non-owner role. Remaining by design: a school picks the display name of a brand-new invitee it creates.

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
- P1 added `outcome` (`success|denied|failure`), `actor_membership_id`, `actor_role`.
- RLS by school; platform scope may read (school detail audit trail). The app role has **SELECT + INSERT only**, and `BEFORE UPDATE/DELETE/TRUNCATE` triggers reject mutation for **every** role, owner and superuser included (tested). Index on (school_id, created_at).
- `platform_audit_events` (§4.1) holds platform and sign-in events with the same append-only protection.
- Metadata passes through `clean_metadata`, which drops sensitive keys (passwords, codes, tokens, secrets).

## 5. Indexing strategy

Every tenant table is indexed on `school_id` (RLS predicate), plus composite indexes that lead with `school_id` for the main access paths, e.g. `attendance_records(school_id, student_id, marked_at)` and `attendance_sessions(school_id, section_id, date)`. Query plans for the parent and teacher home screens are verified with `EXPLAIN` in P2.

## 6. Retention *(policy detail in SECURITY_REQUIREMENTS.md)*

Retention jobs delete or anonymise per school policy and legal requirements. Audit events are retained longer than operational data. Every deletion job is itself audited.
