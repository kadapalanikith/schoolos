"""P1 identity, onboarding, RBAC memberships, guardian links and audit hardening.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

Database access scopes (all transaction-local, see app/db/session.py):
  app.current_school_id  tenant context (memberships, invitations, students, guardian links, audit)
  app.current_user_id    the authenticated user (own identity rows)
  app.scope              'identity'  - authentication code paths (users, sessions, tokens)
                         'platform'  - platform super admin code paths (cross-tenant registry)
                         'registration' - public school application submission (insert only)
With no context set, every protected table returns no rows (fail closed).
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"

TS = """
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
"""


def _sql(block: str) -> None:
    """Execute a block of statements one at a time (asyncpg prepares each statement, so
    multi-statement strings are not allowed). Semicolons inside $$ bodies are respected."""
    block = re.sub(r"--[^\n]*", "", block)  # drop SQL comments (they may contain ';')
    statements, current, in_dollar = [], [], False
    for part in re.split(r"(\$\$|;)", block):
        if part == "$$":
            in_dollar = not in_dollar
        if part == ";" and not in_dollar:
            statements.append("".join(current))
            current = []
            continue
        current.append(part)
    statements.append("".join(current))
    for stmt in statements:
        if stmt.strip():
            op.execute(stmt)


def _force_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def upgrade() -> None:
    # ---- context helpers ------------------------------------------------------------------
    _sql(
        """
        CREATE OR REPLACE FUNCTION app.current_user_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
          SELECT NULLIF(current_setting('app.current_user_id', true), '')::uuid
        $$;
        CREATE OR REPLACE FUNCTION app.scope() RETURNS text
        LANGUAGE sql STABLE AS $$
          SELECT COALESCE(NULLIF(current_setting('app.scope', true), ''), 'none')
        $$;
        """
    )

    # ---- schools: lifecycle change + profile columns ----------------------------------------
    op.execute("ALTER TABLE schools DROP CONSTRAINT ck_schools_status_valid")
    op.execute(
        "UPDATE schools SET status = 'approved' WHERE status IN ('pending_review', 'rejected')"
    )
    op.execute("ALTER TABLE schools ALTER COLUMN status SET DEFAULT 'approved'")
    op.execute(
        "ALTER TABLE schools ADD CONSTRAINT ck_schools_status_valid "
        "CHECK (status IN ('approved', 'active', 'suspended', 'archived'))"
    )
    _sql(
        """
        ALTER TABLE schools
          ADD COLUMN address_line1 varchar(200), ADD COLUMN address_line2 varchar(200),
          ADD COLUMN city varchar(100), ADD COLUMN district varchar(100), ADD COLUMN state varchar(100),
          ADD COLUMN postal_code varchar(10), ADD COLUMN contact_email varchar(254),
          ADD COLUMN contact_phone varchar(16), ADD COLUMN board varchar(40),
          ADD COLUMN udise_code varchar(11) CONSTRAINT uq_schools_udise_code UNIQUE,
          ADD COLUMN application_id uuid, ADD COLUMN onboarding_completed_at timestamptz,
          ADD COLUMN suspended_at timestamptz, ADD COLUMN suspension_reason text
        """
    )
    op.execute("DROP POLICY tenant_isolation ON schools")
    _sql(
        """
        CREATE POLICY school_read ON schools FOR SELECT
          USING (id = app.current_school_id() OR app.scope() IN ('platform', 'identity'));
        CREATE POLICY school_update ON schools FOR UPDATE
          USING (id = app.current_school_id() OR app.scope() = 'platform')
          WITH CHECK (id = app.current_school_id() OR app.scope() = 'platform');
        CREATE POLICY school_insert ON schools FOR INSERT WITH CHECK (app.scope() = 'platform');
        """
    )

    # ---- users (global identity) ------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE users (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          full_name varchar(120) NOT NULL,
          email varchar(254) CONSTRAINT uq_users_email UNIQUE,
          phone varchar(16) CONSTRAINT uq_users_phone UNIQUE,
          login_id varchar(80) CONSTRAINT uq_users_login_id UNIQUE,
          password_hash text,
          status varchar(12) NOT NULL DEFAULT 'invited',
          totp_secret_enc text,
          totp_enabled_at timestamptz,
          totp_last_step integer,
          last_login_at timestamptz,
          password_changed_at timestamptz,
          {TS},
          CONSTRAINT ck_users_status_valid CHECK (status IN ('invited', 'active', 'suspended')),
          CONSTRAINT ck_users_has_identifier CHECK (email IS NOT NULL OR phone IS NOT NULL OR login_id IS NOT NULL),
          CONSTRAINT ck_users_email_lower CHECK (email = lower(email)),
          CONSTRAINT ck_users_phone_e164 CHECK (phone ~ '^\\+[1-9][0-9]{{7,14}}$')
        )
        """
    )

    # ---- platform roles, sessions, account tokens -------------------------------------------
    _sql(
        f"""
        CREATE TABLE platform_role_assignments (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
          role varchar(40) NOT NULL,
          granted_by uuid,
          {TS},
          CONSTRAINT uq_platform_role_assignments_user_id_role UNIQUE (user_id, role),
          CONSTRAINT ck_platform_role_assignments_role_valid CHECK (role IN ('platform_super_admin'))
        );
        CREATE TABLE sessions (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          token_hash varchar(64) NOT NULL CONSTRAINT uq_sessions_token_hash UNIQUE,
          previous_token_hash varchar(64) CONSTRAINT uq_sessions_previous_token_hash UNIQUE,
          access_token_hash varchar(64) CONSTRAINT uq_sessions_access_token_hash UNIQUE,
          access_expires_at timestamptz,
          client varchar(10) NOT NULL,
          auth_method varchar(10) NOT NULL,
          mfa_verified_at timestamptz,
          active_membership_id uuid,
          active_school_id uuid,
          platform_active boolean NOT NULL DEFAULT false,
          last_seen_at timestamptz NOT NULL DEFAULT now(),
          idle_expires_at timestamptz NOT NULL,
          absolute_expires_at timestamptz NOT NULL,
          rotated_at timestamptz,
          revoked_at timestamptz,
          revoked_reason varchar(40),
          ip_address inet,
          user_agent varchar(300),
          {TS},
          CONSTRAINT ck_sessions_client_valid CHECK (client IN ('web', 'mobile')),
          CONSTRAINT ck_sessions_auth_method_valid CHECK (auth_method IN ('password', 'otp'))
        );
        CREATE INDEX ix_sessions_user_active ON sessions (user_id) WHERE revoked_at IS NULL;
        CREATE TABLE account_tokens (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          purpose varchar(20) NOT NULL,
          token_hash varchar(64) NOT NULL CONSTRAINT uq_account_tokens_token_hash UNIQUE,
          expires_at timestamptz NOT NULL,
          used_at timestamptz,
          created_by uuid,
          {TS},
          CONSTRAINT ck_account_tokens_purpose_valid CHECK (purpose IN ('activation', 'password_reset'))
        );
        CREATE INDEX ix_account_tokens_user_id ON account_tokens (user_id);
        """
    )

    # ---- school applications --------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE school_applications (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          reference_code varchar(20) NOT NULL CONSTRAINT uq_school_applications_reference_code UNIQUE,
          status varchar(20) NOT NULL DEFAULT 'pending',
          school_name varchar(200) NOT NULL,
          normalized_name varchar(200) NOT NULL,
          address_line1 varchar(200) NOT NULL,
          address_line2 varchar(200),
          city varchar(100) NOT NULL,
          district varchar(100),
          state varchar(100) NOT NULL,
          postal_code varchar(10) NOT NULL,
          board varchar(40),
          udise_code varchar(11),
          estimated_students integer,
          contact_name varchar(120) NOT NULL,
          contact_role varchar(80) NOT NULL,
          contact_email varchar(254) NOT NULL,
          contact_phone varchar(16) NOT NULL,
          submitted_ip inet,
          reviewed_by uuid REFERENCES users(id),
          reviewed_at timestamptz,
          decision_reason text,
          school_id uuid REFERENCES schools(id),
          {TS},
          CONSTRAINT ck_school_applications_status_valid CHECK (status IN ('pending', 'approved', 'rejected')),
          CONSTRAINT ck_school_applications_decided CHECK (
            status = 'pending' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)),
          CONSTRAINT ck_school_applications_approved_has_school CHECK (
            status <> 'approved' OR school_id IS NOT NULL)
        );
        -- Duplicate / conflicting registrations: at most one open application per school
        -- identity, and none for a school that is already approved.
        CREATE UNIQUE INDEX uq_school_applications_open_name
          ON school_applications (normalized_name, postal_code) WHERE status IN ('pending', 'approved');
        CREATE UNIQUE INDEX uq_school_applications_open_udise
          ON school_applications (udise_code) WHERE status IN ('pending', 'approved') AND udise_code IS NOT NULL;
        CREATE UNIQUE INDEX uq_school_applications_pending_email
          ON school_applications (contact_email) WHERE status = 'pending';
        CREATE INDEX ix_school_applications_status_created ON school_applications (status, created_at);
        """
    )

    # ---- tenant tables ---------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE memberships (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          school_id uuid NOT NULL REFERENCES schools(id) ON DELETE RESTRICT,
          user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
          role varchar(20) NOT NULL,
          status varchar(12) NOT NULL DEFAULT 'invited',
          created_by uuid,
          suspended_at timestamptz,
          {TS},
          CONSTRAINT uq_memberships_school_id_user_id_role UNIQUE (school_id, user_id, role),
          CONSTRAINT uq_memberships_school_id_id UNIQUE (school_id, id),
          CONSTRAINT ck_memberships_role_valid CHECK (role IN ('school_admin', 'teacher', 'student', 'parent')),
          CONSTRAINT ck_memberships_status_valid CHECK (status IN ('invited', 'active', 'suspended', 'revoked'))
        );
        CREATE INDEX ix_memberships_school_id ON memberships (school_id);
        CREATE INDEX ix_memberships_user_id ON memberships (user_id);

        CREATE TABLE invitations (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          school_id uuid NOT NULL REFERENCES schools(id) ON DELETE RESTRICT,
          membership_id uuid NOT NULL,
          user_id uuid NOT NULL REFERENCES users(id),
          role varchar(20) NOT NULL,
          token_hash varchar(64) NOT NULL CONSTRAINT uq_invitations_token_hash UNIQUE,
          expires_at timestamptz NOT NULL,
          accepted_at timestamptz,
          revoked_at timestamptz,
          superseded_at timestamptz,
          created_by uuid,
          sent_count integer NOT NULL DEFAULT 1,
          {TS},
          CONSTRAINT fk_invitations_school_id_memberships FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id)
        );
        CREATE INDEX ix_invitations_school_id ON invitations (school_id);
        CREATE INDEX ix_invitations_membership ON invitations (school_id, membership_id);
        CREATE UNIQUE INDEX uq_invitations_one_open ON invitations (membership_id)
          WHERE accepted_at IS NULL AND revoked_at IS NULL AND superseded_at IS NULL;

        CREATE TABLE students (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          school_id uuid NOT NULL REFERENCES schools(id) ON DELETE RESTRICT,
          admission_number varchar(40) NOT NULL,
          full_name varchar(120) NOT NULL,
          user_id uuid REFERENCES users(id),
          status varchar(10) NOT NULL DEFAULT 'active',
          created_by uuid,
          {TS},
          CONSTRAINT uq_students_school_id_admission_number UNIQUE (school_id, admission_number),
          CONSTRAINT uq_students_school_id_id UNIQUE (school_id, id),
          CONSTRAINT ck_students_status_valid CHECK (status IN ('active', 'inactive'))
        );
        CREATE INDEX ix_students_school_id ON students (school_id);

        CREATE TABLE guardian_links (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          school_id uuid NOT NULL REFERENCES schools(id) ON DELETE RESTRICT,
          student_id uuid NOT NULL,
          parent_membership_id uuid NOT NULL,
          relationship varchar(20) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'pending',
          created_by uuid,
          verified_by uuid,
          verified_at timestamptz,
          revoked_by uuid,
          revoked_at timestamptz,
          revocation_reason text,
          {TS},
          CONSTRAINT fk_guardian_links_school_id_students FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id),
          CONSTRAINT fk_guardian_links_school_id_memberships FOREIGN KEY (school_id, parent_membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_guardian_links_status_valid CHECK (status IN ('pending', 'verified', 'revoked')),
          CONSTRAINT ck_guardian_links_relationship_valid
            CHECK (relationship IN ('mother', 'father', 'guardian', 'grandparent', 'other')),
          CONSTRAINT ck_guardian_links_verified_has_actor
            CHECK (status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)),
          CONSTRAINT ck_guardian_links_revoked_has_actor
            CHECK (status <> 'revoked' OR (revoked_by IS NOT NULL AND revoked_at IS NOT NULL))
        );
        CREATE INDEX ix_guardian_links_school_id ON guardian_links (school_id);
        CREATE UNIQUE INDEX uq_guardian_links_live
          ON guardian_links (school_id, student_id, parent_membership_id) WHERE status <> 'revoked';
        CREATE INDEX ix_guardian_links_parent ON guardian_links (school_id, parent_membership_id, status);
        """
    )

    # ---- audit hardening ----------------------------------------------------------------------
    _sql(
        """
        ALTER TABLE audit_events
          ADD COLUMN outcome varchar(10) NOT NULL DEFAULT 'success',
          ADD COLUMN actor_membership_id uuid,
          ADD COLUMN actor_role varchar(40),
          ADD CONSTRAINT ck_audit_events_outcome_valid CHECK (outcome IN ('success', 'denied', 'failure'));
        CREATE TABLE platform_audit_events (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          actor_user_id uuid,
          action varchar(100) NOT NULL,
          entity_type varchar(60) NOT NULL,
          entity_id varchar(64),
          school_id uuid,
          outcome varchar(10) NOT NULL DEFAULT 'success',
          ip_address inet,
          request_id varchar(64),
          summary text,
          metadata jsonb NOT NULL DEFAULT '{}',
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT ck_platform_audit_events_outcome_valid CHECK (outcome IN ('success', 'denied', 'failure'))
        );
        CREATE INDEX ix_platform_audit_events_created ON platform_audit_events (created_at);
        CREATE INDEX ix_platform_audit_events_action ON platform_audit_events (action, created_at);
        CREATE INDEX ix_platform_audit_events_school ON platform_audit_events (school_id, created_at);

        -- Append-only, enforced in the database for every role (including the owner).
        CREATE OR REPLACE FUNCTION app.reject_audit_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'audit records are append-only' USING ERRCODE = 'insufficient_privilege';
        END $$;
        CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events
          FOR EACH ROW EXECUTE FUNCTION app.reject_audit_mutation();
        CREATE TRIGGER audit_events_no_truncate BEFORE TRUNCATE ON audit_events
          FOR EACH STATEMENT EXECUTE FUNCTION app.reject_audit_mutation();
        CREATE TRIGGER platform_audit_events_append_only BEFORE UPDATE OR DELETE ON platform_audit_events
          FOR EACH ROW EXECUTE FUNCTION app.reject_audit_mutation();
        CREATE TRIGGER platform_audit_events_no_truncate BEFORE TRUNCATE ON platform_audit_events
          FOR EACH STATEMENT EXECUTE FUNCTION app.reject_audit_mutation();
        """
    )

    # ---- Row-Level Security --------------------------------------------------------------------
    for t in (
        "users",
        "platform_role_assignments",
        "sessions",
        "account_tokens",
        "school_applications",
        "memberships",
        "invitations",
        "students",
        "guardian_links",
        "platform_audit_events",
    ):
        _force_rls(t)

    _sql(
        """
        -- users: identity/platform code paths, the user themself, or members of the current school.
        CREATE POLICY users_read ON users FOR SELECT USING (
          app.scope() IN ('identity', 'platform')
          OR id = app.current_user_id()
          OR EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id
                     AND m.school_id = app.current_school_id()));
        CREATE POLICY users_insert ON users FOR INSERT WITH CHECK (
          app.scope() IN ('identity', 'platform') OR app.current_school_id() IS NOT NULL);
        CREATE POLICY users_update ON users FOR UPDATE USING (
          app.scope() IN ('identity', 'platform')
          OR id = app.current_user_id()
          OR EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id
                     AND m.school_id = app.current_school_id()));

        CREATE POLICY platform_roles_access ON platform_role_assignments
          USING (app.scope() IN ('identity', 'platform')) WITH CHECK (app.scope() = 'platform');
        CREATE POLICY sessions_access ON sessions
          USING (app.scope() IN ('identity', 'platform') OR user_id = app.current_user_id())
          WITH CHECK (app.scope() IN ('identity', 'platform') OR user_id = app.current_user_id());
        CREATE POLICY account_tokens_access ON account_tokens
          USING (app.scope() IN ('identity', 'platform'))
          WITH CHECK (app.scope() IN ('identity', 'platform'));

        CREATE POLICY applications_read ON school_applications FOR SELECT USING (app.scope() = 'platform');
        CREATE POLICY applications_insert ON school_applications FOR INSERT
          WITH CHECK (app.scope() IN ('registration', 'platform') AND status = 'pending');
        CREATE POLICY applications_update ON school_applications FOR UPDATE
          USING (app.scope() = 'platform') WITH CHECK (app.scope() = 'platform');

        -- memberships: tenant; identity paths see only the current user's own memberships;
        -- platform paths may create the first school admin during approval.
        CREATE POLICY memberships_tenant ON memberships
          USING (school_id = app.current_school_id())
          WITH CHECK (school_id = app.current_school_id());
        CREATE POLICY memberships_self ON memberships FOR SELECT
          USING (app.scope() = 'identity' AND user_id = app.current_user_id());
        CREATE POLICY memberships_platform ON memberships
          USING (app.scope() = 'platform') WITH CHECK (app.scope() = 'platform');

        -- invitations: tenant; identity paths look one up by token hash during acceptance.
        CREATE POLICY invitations_tenant ON invitations
          USING (school_id = app.current_school_id())
          WITH CHECK (school_id = app.current_school_id());
        CREATE POLICY invitations_identity_read ON invitations FOR SELECT USING (app.scope() = 'identity');
        CREATE POLICY invitations_platform ON invitations
          USING (app.scope() = 'platform') WITH CHECK (app.scope() = 'platform');

        CREATE POLICY tenant_isolation ON students
          USING (school_id = app.current_school_id()) WITH CHECK (school_id = app.current_school_id());
        CREATE POLICY tenant_isolation ON guardian_links
          USING (school_id = app.current_school_id()) WITH CHECK (school_id = app.current_school_id());

        -- audit: tenants read/write their own; platform reads all tenant events.
        CREATE POLICY audit_platform_read ON audit_events FOR SELECT USING (app.scope() = 'platform');
        CREATE POLICY audit_platform_insert ON audit_events FOR INSERT WITH CHECK (app.scope() = 'platform');
        CREATE POLICY platform_audit_insert ON platform_audit_events FOR INSERT WITH CHECK (true);
        CREATE POLICY platform_audit_read ON platform_audit_events FOR SELECT USING (app.scope() = 'platform');
        """
    )

    # Narrow cross-tenant check for account recovery: may a school admin reset this
    # user's credentials? Only if the person belongs to no other school and holds no
    # platform role. Returns a boolean only; runs with the platform scope internally.
    _sql(
        """
        -- The scope is set and restored in the body: a "SET app.scope" clause on the function
        -- would need a superuser, which a managed PostgreSQL service doesn't provide.
        CREATE OR REPLACE FUNCTION app.user_is_exclusive_to_school(p_user uuid, p_school uuid) RETURNS boolean
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
          previous text := current_setting('app.scope', true);
          result boolean;
        BEGIN
          PERFORM set_config('app.scope', 'platform', true);
          SELECT NOT EXISTS (SELECT 1 FROM memberships WHERE user_id = p_user AND school_id <> p_school)
             AND NOT EXISTS (SELECT 1 FROM platform_role_assignments WHERE user_id = p_user) INTO result;
          PERFORM set_config('app.scope', COALESCE(previous, ''), true);
          RETURN result;
        END $$;
        REVOKE ALL ON FUNCTION app.user_is_exclusive_to_school(uuid, uuid) FROM PUBLIC;
        """
    )

    # ---- grants for the non-owner runtime role -------------------------------------------------
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT EXECUTE ON FUNCTION app.current_user_id(), app.scope() TO {APP_ROLE};
            GRANT EXECUTE ON FUNCTION app.user_is_exclusive_to_school(uuid, uuid) TO {APP_ROLE};
            GRANT INSERT ON schools TO {APP_ROLE};
            GRANT SELECT, INSERT, UPDATE ON users, platform_role_assignments, sessions, account_tokens,
              school_applications, memberships, invitations, students, guardian_links TO {APP_ROLE};
            GRANT SELECT, INSERT ON platform_audit_events TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        """
        DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events;
        DROP TRIGGER IF EXISTS audit_events_no_truncate ON audit_events;
        DROP TABLE IF EXISTS platform_audit_events;
        DROP POLICY IF EXISTS audit_platform_read ON audit_events;
        DROP POLICY IF EXISTS audit_platform_insert ON audit_events;
        ALTER TABLE audit_events DROP CONSTRAINT IF EXISTS ck_audit_events_outcome_valid,
          DROP COLUMN IF EXISTS outcome, DROP COLUMN IF EXISTS actor_membership_id,
          DROP COLUMN IF EXISTS actor_role;
        DROP FUNCTION IF EXISTS app.reject_audit_mutation();
        DROP FUNCTION IF EXISTS app.user_is_exclusive_to_school(uuid, uuid);
        DROP TABLE IF EXISTS guardian_links, students, invitations, memberships,
          school_applications, account_tokens, sessions, platform_role_assignments, users;
        DROP POLICY IF EXISTS school_read ON schools;
        DROP POLICY IF EXISTS school_update ON schools;
        DROP POLICY IF EXISTS school_insert ON schools;
        CREATE POLICY tenant_isolation ON schools USING (id = app.current_school_id());
        ALTER TABLE schools DROP CONSTRAINT ck_schools_status_valid;
        ALTER TABLE schools DROP COLUMN address_line1, DROP COLUMN address_line2, DROP COLUMN city,
          DROP COLUMN district, DROP COLUMN state, DROP COLUMN postal_code, DROP COLUMN contact_email,
          DROP COLUMN contact_phone, DROP COLUMN board, DROP COLUMN udise_code, DROP COLUMN application_id,
          DROP COLUMN onboarding_completed_at, DROP COLUMN suspended_at, DROP COLUMN suspension_reason;
        UPDATE schools SET status = 'pending_review' WHERE status = 'approved';
        ALTER TABLE schools ALTER COLUMN status SET DEFAULT 'pending_review';
        ALTER TABLE schools ADD CONSTRAINT ck_schools_status_valid
          CHECK (status IN ('pending_review', 'active', 'suspended', 'rejected', 'archived'));
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schoolos_app') THEN
            REVOKE INSERT ON schools FROM schoolos_app;
          END IF;
        END $$;
        DROP FUNCTION IF EXISTS app.current_user_id();
        DROP FUNCTION IF EXISTS app.scope();
        """
    )
