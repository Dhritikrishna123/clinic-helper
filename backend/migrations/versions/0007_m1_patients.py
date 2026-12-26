"""M1-04 local branch-scoped patients table with FORCE ROW LEVEL SECURITY.

Revision ID: 0007_m1_patients
Revises: 0006_m1_scheduling
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_m1_patients"
down_revision: str | None = "0006_m1_scheduling"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "patients",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("local_ref", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("phone_normalized", sa.Text(), nullable=True),
        sa.Column("no_phone_reason", sa.Text(), nullable=True),
        sa.Column("birth_year", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_patients_branch_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("org_id", "branch_id", "local_ref", name="uq_patients_local_ref"),
        sa.UniqueConstraint("id", "org_id", "branch_id", name="uq_patients_id_org_branch"),
        sa.CheckConstraint(
            "phone_normalized IS NOT NULL OR "
            "(no_phone_reason IS NOT NULL AND length(btrim(no_phone_reason)) > 0)",
            name="ck_patients_phone_or_reason",
        ),
        sa.CheckConstraint(
            "birth_year IS NULL OR (birth_year >= 1900 AND birth_year <= 2100)",
            name="ck_patients_birth_year",
        ),
        sa.CheckConstraint("version >= 1", name="ck_patients_version"),
    )
    op.create_index(
        "ix_patients_scope_phone",
        "patients",
        ["org_id", "branch_id", "phone_normalized"],
    )

    op.execute("ALTER TABLE patients ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE patients FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY patients_tenant_isolation ON patients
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

    op.execute("GRANT SELECT, INSERT, UPDATE ON patients TO clinic_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT, INSERT, UPDATE ON patients FROM clinic_app")
    op.execute("DROP POLICY IF EXISTS patients_tenant_isolation ON patients")
    op.drop_index("ix_patients_scope_phone", table_name="patients")
    op.drop_table("patients")
