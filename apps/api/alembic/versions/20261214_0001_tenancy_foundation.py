"""Tenancy foundation: schools registry, audit trail and Row-Level Security.

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"


def enable_tenant_rls(table: str, column: str = "school_id") -> None:
    """Standard tenant policy. Reused by every tenant-owned table in later migrations.

    `current_setting(..., true)` returns NULL when unset, so a missing tenant context
    matches no rows (fail closed). FORCE applies the policy to the table owner too.
    """
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation ON {table}
        USING ({column} = app.current_school_id())
        WITH CHECK ({column} = app.current_school_id())
        """
    )


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS app")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app.current_school_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
          SELECT NULLIF(current_setting('app.current_school_id', true), '')::uuid
        $$
        """
    )

    op.create_table(
        "schools",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("slug", sa.String(63), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending_review"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("locale", sa.String(16), nullable=False, server_default="en-IN"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('pending_review', 'active', 'suspended', 'rejected', 'archived')",
            name=op.f("ck_schools_status_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schools")),
        sa.UniqueConstraint("slug", name=op.f("uq_schools_slug")),
    )

    op.create_table(
        "audit_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            ondelete="RESTRICT",
            name=op.f("fk_audit_events_school_id_schools"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index(op.f("ix_audit_events_school_id"), "audit_events", ["school_id"])
    op.create_index("ix_audit_events_school_created", "audit_events", ["school_id", "created_at"])

    # The tenant can see only its own school row; platform-level access (approval queue)
    # will use a separate, audited code path in P1 — never by disabling RLS for the app role.
    op.execute("ALTER TABLE schools ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE schools FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_isolation ON schools USING (id = app.current_school_id())")
    enable_tenant_rls("audit_events")

    # Grants for the non-owner application role (created by infrastructure, see
    # infrastructure/docker/postgres/init.sql). Audit events are append-only.
    op.execute(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT USAGE ON SCHEMA app TO {APP_ROLE};
            GRANT EXECUTE ON FUNCTION app.current_school_id() TO {APP_ROLE};
            GRANT SELECT, UPDATE ON schools TO {APP_ROLE};
            GRANT SELECT, INSERT ON audit_events TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("schools")
    op.execute("DROP FUNCTION IF EXISTS app.current_school_id()")
    op.execute("DROP SCHEMA IF EXISTS app")
