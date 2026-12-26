"""M1-02 practitioners, engagements, and branch assignments.

Revision ID: 0005_m1_practitioners
Revises: 0004_m1_provisioning
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_m1_practitioners"
down_revision: str | None = "0004_m1_provisioning"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "practitioners",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("registration_authority", sa.Text(), nullable=False),
        sa.Column("registration_number", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.Text(), nullable=False, server_default="PENDING"),
        sa.Column(
            "linked_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint(
            "registration_authority",
            "registration_number",
            name="uq_practitioners_reg",
        ),
        sa.UniqueConstraint("linked_account_id", name="uq_practitioners_linked_account"),
        sa.CheckConstraint(
            "verification_status IN ('PENDING', 'VERIFIED', 'SUSPENDED')",
            name="ck_practitioners_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_practitioners_version"),
    )

    op.create_table(
        "practitioner_engagements",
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
        sa.Column("fee_paise", sa.Integer(), nullable=False),
        sa.Column("default_mode", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="ACTIVE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint("org_id", "practitioner_id", name="uq_engagements_org_practitioner"),
        sa.UniqueConstraint("id", "org_id", name="uq_engagements_id_org"),
        sa.CheckConstraint("fee_paise >= 0", name="ck_engagements_fee_paise"),
        sa.CheckConstraint("default_mode IN ('SLOT', 'TOKEN')", name="ck_engagements_mode"),
        sa.CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_engagements_status"),
        sa.CheckConstraint("version >= 1", name="ck_engagements_version"),
    )

    op.create_table(
        "engagement_branch_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("engagement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["engagement_id", "org_id"],
            ["practitioner_engagements.id", "practitioner_engagements.org_id"],
            name="fk_eng_branch_eng_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_eng_branch_branch_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("engagement_id", "branch_id", name="uq_eng_branch_pair"),
    )

    for table in ("practitioner_engagements", "engagement_branch_assignments"):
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
        "practitioners, practitioner_engagements, engagement_branch_assignments "
        "TO clinic_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE ON "
        "practitioners, practitioner_engagements, engagement_branch_assignments "
        "FROM clinic_app"
    )
    for table in ("engagement_branch_assignments", "practitioner_engagements"):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
    op.drop_table("engagement_branch_assignments")
    op.drop_table("practitioner_engagements")
    op.drop_table("practitioners")
