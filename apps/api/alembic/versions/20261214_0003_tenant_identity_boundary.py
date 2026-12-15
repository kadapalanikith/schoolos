"""Tenant ↔ global-identity boundary for shared users.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-14

Problem (found in P1 review): `users` is global — one person can belong to several schools —
but migration 0002 let *any* school with a membership for a user UPDATE that user's whole
row (email, phone, password hash, TOTP secret, status) and SELECT its credential columns.
A school could therefore take over an account used at another school, or at the platform.
Membership rows were also mutable in ways that bypass the application's checks (user_id and
role could be repointed; a school could mark someone's membership accepted on their behalf).

Fix, enforced in PostgreSQL for the non-owner runtime role:

1. Credentials move to `user_credentials` (identity / platform scope only). A tenant
   transaction can neither read nor write a password hash or TOTP secret.
2. `users` is written only from the identity and platform scopes. A tenant may INSERT a new
   person only as an un-activated invitee (status 'invited', never signed in); it can never
   UPDATE or DELETE a users row. Tenant SELECT stays limited to people with a membership in
   the current school (profile columns only — the secrets are no longer in this table).
3. `memberships` gets `accepted_at` and a guard trigger:
   - school_id, user_id, role, created_by, created_at are immutable (no repointing a
     membership at another person, no in-place role change);
   - only the member themself (app.current_user_id() = user_id) or the platform scope may
     set accepted_at, and once set it never changes;
   - a non-parent membership can be 'active' only once accepted;
   - outside the platform scope a membership cannot be created for a platform staff account.
4. Composite foreign keys tie an invitation to its membership's user and role, and a
   guardian link to a membership whose role is 'parent'.

Multi-school users keep working: any school may invite an existing person (the membership
starts 'invited' and only that person can accept it, proving the existing password).
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"


def _sql(block: str) -> None:
    """Run statements one at a time (asyncpg prepares each); respects $$ bodies."""
    block = re.sub(r"--[^\n]*", "", block)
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


def upgrade() -> None:
    # The owner is subject to FORCE RLS too; the data copies below need to see every row.
    op.execute("SELECT set_config('app.scope', 'platform', true)")

    # ---- 1. credentials split out of users -------------------------------------------------
    _sql(
        """
        CREATE TABLE user_credentials (
          user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          password_hash text,
          password_changed_at timestamptz,
          totp_secret_enc text,
          totp_enabled_at timestamptz,
          totp_last_step integer,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT ck_user_credentials_totp_consistent
            CHECK ((totp_secret_enc IS NULL) = (totp_enabled_at IS NULL))
        );
        INSERT INTO user_credentials (user_id, password_hash, password_changed_at,
                                      totp_secret_enc, totp_enabled_at, totp_last_step)
          SELECT id, password_hash, password_changed_at, totp_secret_enc, totp_enabled_at, totp_last_step
          FROM users
          WHERE password_hash IS NOT NULL OR totp_secret_enc IS NOT NULL;
        ALTER TABLE users
          DROP COLUMN password_hash, DROP COLUMN password_changed_at,
          DROP COLUMN totp_secret_enc, DROP COLUMN totp_enabled_at, DROP COLUMN totp_last_step;
        ALTER TABLE user_credentials ENABLE ROW LEVEL SECURITY;
        ALTER TABLE user_credentials FORCE ROW LEVEL SECURITY;
        CREATE POLICY credentials_identity ON user_credentials
          USING (app.scope() IN ('identity', 'platform'))
          WITH CHECK (app.scope() IN ('identity', 'platform'));
        """
    )

    # ---- 2. users: tenants may read members and create invitees, never modify --------------
    _sql(
        """
        DROP POLICY users_update ON users;
        DROP POLICY users_insert ON users;
        CREATE POLICY users_update ON users FOR UPDATE
          USING (app.scope() IN ('identity', 'platform'))
          WITH CHECK (app.scope() IN ('identity', 'platform'));
        CREATE POLICY users_insert ON users FOR INSERT WITH CHECK (
          app.scope() IN ('identity', 'platform')
          OR (app.current_school_id() IS NOT NULL AND status = 'invited' AND last_login_at IS NULL));
        """
    )

    # ---- 3. memberships: acceptance + guard trigger -----------------------------------------
    _sql(
        """
        ALTER TABLE memberships ADD COLUMN accepted_at timestamptz;
        -- Backfill: an accepted invitation is the acceptance; an 'active' password-role
        -- membership without one predates this column (dev data) and is treated as accepted.
        UPDATE memberships m SET accepted_at = i.accepted_at
          FROM (SELECT membership_id, min(accepted_at) AS accepted_at FROM invitations
                WHERE accepted_at IS NOT NULL GROUP BY membership_id) i
          WHERE i.membership_id = m.id;
        UPDATE memberships SET accepted_at = updated_at
          WHERE accepted_at IS NULL AND status = 'active' AND role <> 'parent';

        -- The scope is set and restored in the body: a "SET app.scope" clause on the function
        -- would need a superuser, which a managed PostgreSQL service doesn't provide.
        CREATE OR REPLACE FUNCTION app.user_has_platform_role(p_user uuid) RETURNS boolean
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
          previous text := current_setting('app.scope', true);
          result boolean;
        BEGIN
          PERFORM set_config('app.scope', 'platform', true);
          SELECT EXISTS (SELECT 1 FROM platform_role_assignments WHERE user_id = p_user) INTO result;
          PERFORM set_config('app.scope', COALESCE(previous, ''), true);
          RETURN result;
        END $$;
        REVOKE ALL ON FUNCTION app.user_has_platform_role(uuid) FROM PUBLIC;

        CREATE OR REPLACE FUNCTION app.guard_membership() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        DECLARE
          privileged boolean := app.scope() = 'platform';
        BEGIN
          IF TG_OP = 'UPDATE' THEN
            IF NEW.school_id IS DISTINCT FROM OLD.school_id
               OR NEW.user_id IS DISTINCT FROM OLD.user_id
               OR NEW.role IS DISTINCT FROM OLD.role
               OR NEW.created_by IS DISTINCT FROM OLD.created_by
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
              RAISE EXCEPTION 'membership school, person and role are immutable'
                USING ERRCODE = 'insufficient_privilege';
            END IF;
            IF OLD.accepted_at IS NOT NULL AND NEW.accepted_at IS DISTINCT FROM OLD.accepted_at THEN
              RAISE EXCEPTION 'membership acceptance cannot be changed'
                USING ERRCODE = 'insufficient_privilege';
            END IF;
            IF OLD.accepted_at IS NULL AND NEW.accepted_at IS NOT NULL AND NOT privileged
               AND NEW.user_id IS DISTINCT FROM app.current_user_id() THEN
              RAISE EXCEPTION 'only the member can accept a membership'
                USING ERRCODE = 'insufficient_privilege';
            END IF;
          ELSE
            IF NOT privileged THEN
              IF NEW.accepted_at IS NOT NULL THEN
                RAISE EXCEPTION 'a school cannot accept a membership on the member''s behalf'
                  USING ERRCODE = 'insufficient_privilege';
              END IF;
              IF app.user_has_platform_role(NEW.user_id) THEN
                RAISE EXCEPTION 'platform staff accounts cannot be added by a school'
                  USING ERRCODE = 'insufficient_privilege';
              END IF;
            END IF;
          END IF;
          IF NEW.role <> 'parent' AND NEW.status = 'active' AND NEW.accepted_at IS NULL THEN
            RAISE EXCEPTION 'membership must be accepted by the member before it is active'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER memberships_guard BEFORE INSERT OR UPDATE ON memberships
          FOR EACH ROW EXECUTE FUNCTION app.guard_membership();
        """
    )

    # ---- 4. composite keys: invitation ↔ membership person/role; guardian ↔ parent role -----
    _sql(
        """
        ALTER TABLE memberships
          ADD CONSTRAINT uq_memberships_school_id_id_user_id_role UNIQUE (school_id, id, user_id, role),
          ADD CONSTRAINT uq_memberships_school_id_id_role UNIQUE (school_id, id, role);
        ALTER TABLE invitations DROP CONSTRAINT fk_invitations_school_id_memberships;
        ALTER TABLE invitations ADD CONSTRAINT fk_invitations_school_id_memberships
          FOREIGN KEY (school_id, membership_id, user_id, role)
          REFERENCES memberships (school_id, id, user_id, role);
        ALTER TABLE guardian_links
          ADD COLUMN parent_role varchar(20) NOT NULL DEFAULT 'parent',
          ADD CONSTRAINT ck_guardian_links_parent_role_valid CHECK (parent_role = 'parent');
        ALTER TABLE guardian_links DROP CONSTRAINT fk_guardian_links_school_id_memberships;
        ALTER TABLE guardian_links ADD CONSTRAINT fk_guardian_links_school_id_memberships
          FOREIGN KEY (school_id, parent_membership_id, parent_role)
          REFERENCES memberships (school_id, id, role);
        """
    )

    # ---- grants -------------------------------------------------------------------------------
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT SELECT, INSERT, UPDATE ON user_credentials TO {APP_ROLE};
            GRANT EXECUTE ON FUNCTION app.user_has_platform_role(uuid) TO {APP_ROLE};
            REVOKE DELETE, TRUNCATE ON users, memberships, user_credentials FROM {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("SELECT set_config('app.scope', 'platform', true)")
    _sql(
        """
        ALTER TABLE guardian_links DROP CONSTRAINT fk_guardian_links_school_id_memberships;
        ALTER TABLE guardian_links DROP CONSTRAINT ck_guardian_links_parent_role_valid,
          DROP COLUMN parent_role;
        ALTER TABLE guardian_links ADD CONSTRAINT fk_guardian_links_school_id_memberships
          FOREIGN KEY (school_id, parent_membership_id) REFERENCES memberships (school_id, id);
        ALTER TABLE invitations DROP CONSTRAINT fk_invitations_school_id_memberships;
        ALTER TABLE invitations ADD CONSTRAINT fk_invitations_school_id_memberships
          FOREIGN KEY (school_id, membership_id) REFERENCES memberships (school_id, id);
        ALTER TABLE memberships DROP CONSTRAINT uq_memberships_school_id_id_user_id_role,
          DROP CONSTRAINT uq_memberships_school_id_id_role;
        DROP TRIGGER memberships_guard ON memberships;
        DROP FUNCTION app.guard_membership();
        DROP FUNCTION app.user_has_platform_role(uuid);
        ALTER TABLE memberships DROP COLUMN accepted_at;

        DROP POLICY users_update ON users;
        DROP POLICY users_insert ON users;
        CREATE POLICY users_insert ON users FOR INSERT WITH CHECK (
          app.scope() IN ('identity', 'platform') OR app.current_school_id() IS NOT NULL);
        CREATE POLICY users_update ON users FOR UPDATE USING (
          app.scope() IN ('identity', 'platform')
          OR id = app.current_user_id()
          OR EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id
                     AND m.school_id = app.current_school_id()));

        ALTER TABLE users ADD COLUMN password_hash text, ADD COLUMN password_changed_at timestamptz,
          ADD COLUMN totp_secret_enc text, ADD COLUMN totp_enabled_at timestamptz,
          ADD COLUMN totp_last_step integer;
        UPDATE users u SET password_hash = c.password_hash, password_changed_at = c.password_changed_at,
          totp_secret_enc = c.totp_secret_enc, totp_enabled_at = c.totp_enabled_at,
          totp_last_step = c.totp_last_step
          FROM user_credentials c WHERE c.user_id = u.id;
        DROP TABLE user_credentials;
        """
    )
