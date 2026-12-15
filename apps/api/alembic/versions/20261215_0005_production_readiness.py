"""Production readiness: database guards and indexes found necessary by the M2 audit.

- A lesson can't change while its timetable version is being published: the slot trigger now
  waits for (and then sees) a concurrent publish. A published version can't go back to draft.
- A school can't change its own platform status (suspended, archived); only finish setup.
- The two cross-tenant checks no longer need a superuser-owned database.
- One sign-in belongs to at most one student of a school.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-15
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _sql(block: str) -> None:
    """Execute statements one at a time (asyncpg cannot run multi-statement strings).
    Semicolons inside $$ bodies are respected."""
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


_SLOT_GUARD = """
    CREATE OR REPLACE FUNCTION app.guard_timetable_slot() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE v_status text;
    BEGIN
      SELECT status INTO v_status FROM timetable_versions
       WHERE id = COALESCE(NEW.version_id, OLD.version_id) {lock};
      IF v_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'timetable version is not a draft' USING ERRCODE = '42501';
      END IF;
      IF TG_OP = 'UPDATE' AND NEW.version_id <> OLD.version_id THEN
        RAISE EXCEPTION 'slot version is immutable' USING ERRCODE = '42501';
      END IF;
      RETURN COALESCE(NEW, OLD);
    END $$
"""


def upgrade() -> None:
    _sql(_SLOT_GUARD.format(lock="FOR SHARE"))
    _sql(
        """
        CREATE FUNCTION app.guard_timetable_version() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.status <> OLD.status AND NOT (
               (OLD.status = 'draft' AND NEW.status IN ('published', 'archived'))
               OR (OLD.status = 'published' AND NEW.status = 'archived')) THEN
            RAISE EXCEPTION 'timetable version cannot go from % to %', OLD.status, NEW.status
              USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER timetable_versions_guard BEFORE UPDATE ON timetable_versions
          FOR EACH ROW EXECUTE FUNCTION app.guard_timetable_version();

        CREATE FUNCTION app.guard_school_status() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.status IS DISTINCT FROM OLD.status
             AND app.scope() IS DISTINCT FROM 'platform'
             AND NOT (OLD.status = 'approved' AND NEW.status = 'active') THEN
            RAISE EXCEPTION 'school status can only be changed by the platform'
              USING ERRCODE = '42501';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER schools_status_guard BEFORE UPDATE ON schools
          FOR EACH ROW EXECUTE FUNCTION app.guard_school_status();

        CREATE UNIQUE INDEX uq_students_user ON students (school_id, user_id)
          WHERE user_id IS NOT NULL;

        -- Same two functions as in 0002 and 0003, for databases created before those were
        -- made to work without a superuser.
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

        -- Keep PUBLIC off every function in the app schema, then grant what the role uses.
        REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app FROM PUBLIC;
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'schoolos_app') THEN
            GRANT EXECUTE ON FUNCTION app.guard_timetable_version(), app.guard_school_status()
              TO schoolos_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        """
        DROP INDEX uq_students_user;
        DROP TRIGGER schools_status_guard ON schools;
        DROP FUNCTION app.guard_school_status();
        DROP TRIGGER timetable_versions_guard ON timetable_versions;
        DROP FUNCTION app.guard_timetable_version()
        """
    )
    _sql(_SLOT_GUARD.format(lock=""))
