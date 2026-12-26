"""M1-03 schedule templates, leaves, dated sessions with GiST overlap exclusion, and places.

Revision ID: 0006_m1_scheduling
Revises: 0005_m1_practitioners
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_m1_scheduling"
down_revision: str | None = "0005_m1_practitioners"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCOPED_TABLES = ("schedule_templates", "practitioner_leaves", "dated_sessions", "session_places")


def upgrade() -> None:
    op.create_table(
        "schedule_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_time_local", sa.Text(), nullable=False),
        sa.Column("end_time_local", sa.Text(), nullable=False),
        sa.Column("breaks_json", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("slot_minutes", sa.Integer(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.Text(), nullable=False, server_default="ACTIVE"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_templates_branch_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["engagement_id", "org_id"],
            ["practitioner_engagements.id", "practitioner_engagements.org_id"],
            name="fk_templates_engagement_org",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("weekday >= 0 AND weekday <= 6", name="ck_templates_weekday"),
        sa.CheckConstraint("mode IN ('SLOT', 'TOKEN')", name="ck_templates_mode"),
        sa.CheckConstraint("capacity >= 1 AND capacity <= 500", name="ck_templates_capacity"),
        sa.CheckConstraint(
            "(mode = 'TOKEN' AND slot_minutes IS NULL) OR "
            "(mode = 'SLOT' AND slot_minutes >= 5 AND slot_minutes <= 240)",
            name="ck_templates_slot_minutes",
        ),
    )

    op.create_table(
        "practitioner_leaves",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "practitioner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("practitioners.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.CheckConstraint("ends_at > starts_at", name="ck_leaves_interval"),
    )

    op.create_table(
        "dated_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "practitioner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("practitioners.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("template_revision", sa.Integer(), nullable=True),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("breaks_json", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("slot_minutes", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="OPEN"),
        sa.Column("delay_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("availability_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_sessions_branch_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["engagement_id", "org_id"],
            ["practitioner_engagements.id", "practitioner_engagements.org_id"],
            name="fk_sessions_engagement_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "org_id", name="uq_dated_sessions_id_org"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_sessions_interval"),
        sa.CheckConstraint("mode IN ('SLOT', 'TOKEN')", name="ck_sessions_mode"),
        sa.CheckConstraint("capacity >= 1 AND capacity <= 500", name="ck_sessions_capacity"),
        sa.CheckConstraint("status IN ('OPEN', 'PAUSED', 'CLOSED')", name="ck_sessions_status"),
        sa.CheckConstraint("delay_minutes >= 0", name="ck_sessions_delay"),
        sa.CheckConstraint("version >= 1", name="ck_sessions_version"),
    )

    # Generated half-open range + GiST exclusion prevents cross-tenant overlap (I01, A03).
    op.execute(
        "ALTER TABLE dated_sessions "
        "ADD COLUMN time_range tstzrange "
        "GENERATED ALWAYS AS (tstzrange(starts_at, ends_at, '[)')) STORED"
    )
    op.execute(
        """
        ALTER TABLE dated_sessions
        ADD CONSTRAINT ex_dated_sessions_practitioner_overlap
        EXCLUDE USING gist (
            practitioner_id WITH =,
            time_range WITH &&
        ) WHERE (status IN ('OPEN', 'PAUSED'))
        """
    )

    op.create_table(
        "session_places",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("slot_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("slot_end", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["session_id", "org_id"],
            ["dated_sessions.id", "dated_sessions.org_id"],
            name="fk_places_session_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_places_branch_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("session_id", "ordinal", name="uq_session_places_ordinal"),
        sa.CheckConstraint("ordinal >= 1", name="ck_places_ordinal"),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_session_places_slot_start "
        "ON session_places (session_id, slot_start) WHERE slot_start IS NOT NULL"
    )

    for table in _SCOPED_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
            USING (
                NULLIF(current_setting('app.org_id', true), '') IS NOT NULL
                AND org_id::text = NULLIF(current_setting('app.org_id', true), '')
            )
            WITH CHECK (
                NULLIF(current_setting('app.org_id', true), '') IS NOT NULL
                AND org_id::text = NULLIF(current_setting('app.org_id', true), '')
            )
            """
        )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON "
        "schedule_templates, practitioner_leaves, dated_sessions, session_places "
        "TO clinic_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE ON "
        "schedule_templates, practitioner_leaves, dated_sessions, session_places "
        "FROM clinic_app"
    )
    for table in reversed(_SCOPED_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
    op.drop_index("uq_session_places_slot_start", table_name="session_places")
    op.drop_table("session_places")
    op.drop_table("dated_sessions")
    op.drop_table("practitioner_leaves")
    op.drop_table("schedule_templates")
