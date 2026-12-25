"""M5: secure object storage, malware scanning lifecycle, DPDP privacy/consent tables,
and performance indexes for institutional analytics.

All new tenant-scoped tables enforce FORCE ROW LEVEL SECURITY, composite (school_id, ...)
foreign keys, and least-privilege grants to schoolos_app. Existing attachment BYTEA data
in academic_files and communication_files is preserved untouched (additive migration).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-25
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"

TABLES = (
    "stored_objects",
    "file_download_audits",
    "guardian_consents",
    "privacy_requests",
)
APPEND_ONLY = ("file_download_audits",)

TS = """
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
"""
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"
ID = "id uuid NOT NULL PRIMARY KEY DEFAULT gen_random_uuid()"
SCHOOL = "school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT"


def _sql(block: str) -> None:
    parts = re.split(r";(?=(?:[^$]*\$\$[^$]*\$\$)*[^$]*$)", block)
    for stmt in parts:
        cleaned = stmt.strip()
        if cleaned:
            op.execute(cleaned)


def upgrade() -> None:
    _sql(
        f"""
        -- Secure attachment object storage & malware-scan lifecycle
        CREATE TABLE stored_objects (
          {ID}, {SCHOOL},
          storage_backend varchar(24) NOT NULL DEFAULT 'local_encrypted',
          object_key varchar(255) NOT NULL,
          encryption_key_id varchar(120) NOT NULL DEFAULT 'local-v1',
          original_name varchar(255) NOT NULL,
          content_type varchar(120) NOT NULL,
          size_bytes integer NOT NULL,
          sha256 varchar(64) NOT NULL,
          scan_status varchar(20) NOT NULL DEFAULT 'quarantined',
          scan_engine varchar(32) NOT NULL DEFAULT 'signature',
          scan_detail varchar(500),
          scanned_at timestamptz,
          uploaded_by_user_id uuid,
          entity_type varchar(32) NOT NULL DEFAULT 'other',
          entity_id uuid,
          retention_until timestamptz,
          deleted_at timestamptz,
          {TS},
          CONSTRAINT uq_stored_objects_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_stored_objects_school_key UNIQUE (school_id, object_key),
          CONSTRAINT ck_stored_objects_backend CHECK (
            storage_backend IN ('local_encrypted', 's3')),
          CONSTRAINT ck_stored_objects_size CHECK (size_bytes > 0 AND size_bytes <= 26214400),
          CONSTRAINT ck_stored_objects_scan_status CHECK (
            scan_status IN ('uploaded', 'quarantined', 'scanning', 'clean', 'infected', 'scan_failed')),
          CONSTRAINT ck_stored_objects_entity_type CHECK (
            entity_type IN ('academic_file', 'communication_file', 'student_photo', 'other'))
        );
        CREATE INDEX ix_stored_objects_scan_status
          ON stored_objects (school_id, scan_status, created_at DESC);
        CREATE INDEX ix_stored_objects_entity
          ON stored_objects (school_id, entity_type, entity_id);

        -- Append-only download audit trail for stored objects
        CREATE TABLE file_download_audits (
          {ID}, {SCHOOL},
          stored_object_id uuid NOT NULL,
          actor_user_id uuid,
          actor_role varchar(32),
          ip varchar(64),
          outcome varchar(32) NOT NULL,
          {CREATED},
          CONSTRAINT fk_file_download_audits_object FOREIGN KEY (school_id, stored_object_id)
            REFERENCES stored_objects (school_id, id) ON DELETE RESTRICT,
          CONSTRAINT ck_file_download_audits_outcome CHECK (
            outcome IN ('allowed', 'denied_quarantine', 'denied_infected', 'denied_permission', 'denied_expired'))
        );
        CREATE INDEX ix_file_download_audits_object
          ON file_download_audits (school_id, stored_object_id, created_at DESC);

        -- Additive references on existing attachment tables (existing BYTEA data preserved)
        ALTER TABLE academic_files
          ADD COLUMN stored_object_id uuid,
          ADD COLUMN scan_status varchar(20) NOT NULL DEFAULT 'clean';
        ALTER TABLE academic_files
          ADD CONSTRAINT fk_academic_files_stored_object FOREIGN KEY (school_id, stored_object_id)
            REFERENCES stored_objects (school_id, id) ON DELETE RESTRICT,
          ADD CONSTRAINT ck_academic_files_scan_status CHECK (
            scan_status IN ('uploaded', 'quarantined', 'scanning', 'clean', 'infected', 'scan_failed'));

        ALTER TABLE communication_files
          ADD COLUMN stored_object_id uuid,
          ADD COLUMN scan_status varchar(20) NOT NULL DEFAULT 'clean';
        ALTER TABLE communication_files
          ADD CONSTRAINT fk_communication_files_stored_object FOREIGN KEY (school_id, stored_object_id)
            REFERENCES stored_objects (school_id, id) ON DELETE RESTRICT,
          ADD CONSTRAINT ck_communication_files_scan_status CHECK (
            scan_status IN ('uploaded', 'quarantined', 'scanning', 'clean', 'infected', 'scan_failed'));

        -- Verifiable parental consent records (DPDP Act 2023 / DPDP Rules 2025 Rule 10)
        CREATE TABLE guardian_consents (
          {ID}, {SCHOOL},
          guardian_user_id uuid NOT NULL,
          student_id uuid NOT NULL,
          purpose varchar(40) NOT NULL,
          policy_version varchar(32) NOT NULL,
          status varchar(16) NOT NULL DEFAULT 'granted',
          verification_method varchar(32) NOT NULL DEFAULT 'verified_guardian_link',
          granted_at timestamptz NOT NULL DEFAULT now(),
          withdrawn_at timestamptz,
          ip varchar(64),
          {TS},
          CONSTRAINT fk_guardian_consents_student FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id) ON DELETE RESTRICT,
          CONSTRAINT ck_guardian_consents_purpose CHECK (purpose IN (
            'core_education', 'health_emergency', 'communication_sms',
            'communication_whatsapp', 'communication_email', 'academic_analytics', 'photo_directory')),
          CONSTRAINT ck_guardian_consents_status CHECK (status IN ('granted', 'withdrawn')),
          CONSTRAINT ck_guardian_consents_verification CHECK (
            verification_method IN ('verified_guardian_link', 'otp_confirmed', 'in_person_school'))
        );
        CREATE INDEX ix_guardian_consents_lookup
          ON guardian_consents (school_id, student_id, guardian_user_id, purpose, created_at DESC);

        -- Data Principal rights requests: access/export, correction, erasure, grievance
        CREATE TABLE privacy_requests (
          {ID}, {SCHOOL},
          requester_user_id uuid NOT NULL,
          student_id uuid,
          request_type varchar(24) NOT NULL,
          status varchar(16) NOT NULL DEFAULT 'submitted',
          description varchar(2000) NOT NULL,
          resolution_note varchar(2000),
          handled_by_user_id uuid,
          due_on date,
          resolved_at timestamptz,
          {TS},
          CONSTRAINT fk_privacy_requests_student FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id) ON DELETE RESTRICT,
          CONSTRAINT ck_privacy_requests_type CHECK (
            request_type IN ('access_export', 'correction', 'erasure', 'grievance')),
          CONSTRAINT ck_privacy_requests_status CHECK (
            status IN ('submitted', 'in_review', 'completed', 'rejected')),
          CONSTRAINT ck_privacy_requests_desc CHECK (length(btrim(description)) >= 5)
        );
        CREATE INDEX ix_privacy_requests_school_status
          ON privacy_requests (school_id, status, created_at DESC);

        -- Step-up re-authentication timestamp on sessions
        ALTER TABLE sessions
          ADD COLUMN last_reauth_at timestamptz;

        -- Analytics & pilot-scale performance indexes
        CREATE INDEX ix_attendance_records_school_session_status
          ON attendance_records (school_id, session_id, status);
        CREATE INDEX ix_fee_ledger_entries_school_type_date
          ON fee_ledger_entries (school_id, entry_type, occurred_on);
        CREATE INDEX ix_fee_payments_school_status_confirmed
          ON fee_payments (school_id, status, confirmed_on);
        CREATE INDEX ix_fee_invoices_school_status_due
          ON fee_invoices (school_id, status, due_on);
        CREATE INDEX ix_enrollments_school_year_status
          ON enrollments (school_id, academic_year_id, status);
        CREATE INDEX ix_background_jobs_status_run_at
          ON background_jobs (status, run_at);
        """
    )

    for table in TABLES:
        _sql(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation ON {table}
              USING (school_id = app.current_school_id())
              WITH CHECK (school_id = app.current_school_id());
            """
        )

    mutable = ", ".join(t for t in TABLES if t not in APPEND_ONLY)
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT SELECT, INSERT, UPDATE ON {mutable} TO {APP_ROLE};
            GRANT SELECT, INSERT ON {", ".join(APPEND_ONLY)} TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        f"""
        DROP INDEX IF EXISTS ix_background_jobs_status_run_at;
        DROP INDEX IF EXISTS ix_enrollments_school_year_status;
        DROP INDEX IF EXISTS ix_fee_invoices_school_status_due;
        DROP INDEX IF EXISTS ix_fee_payments_school_status_confirmed;
        DROP INDEX IF EXISTS ix_fee_ledger_entries_school_type_date;
        DROP INDEX IF EXISTS ix_attendance_records_school_session_status;
        ALTER TABLE sessions DROP COLUMN IF EXISTS last_reauth_at;
        ALTER TABLE communication_files
          DROP CONSTRAINT IF EXISTS fk_communication_files_stored_object,
          DROP CONSTRAINT IF EXISTS ck_communication_files_scan_status,
          DROP COLUMN IF EXISTS stored_object_id,
          DROP COLUMN IF EXISTS scan_status;
        ALTER TABLE academic_files
          DROP CONSTRAINT IF EXISTS fk_academic_files_stored_object,
          DROP CONSTRAINT IF EXISTS ck_academic_files_scan_status,
          DROP COLUMN IF EXISTS stored_object_id,
          DROP COLUMN IF EXISTS scan_status;
        DROP TABLE IF EXISTS {", ".join(reversed(TABLES))};
        """
    )
