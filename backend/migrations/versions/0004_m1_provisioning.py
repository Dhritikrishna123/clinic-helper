"""M1-01 provisioning, platform operators, invitation branches, and idempotency receipts.

Revision ID: 0004_m1_provisioning
Revises: 0003_branch_discovery
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_m1_provisioning"
down_revision: str | None = "0003_branch_discovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_operators",
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="ACTIVE"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'REVOKED')",
            name="ck_platform_operators_status",
        ),
    )

    op.create_table(
        "operation_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "actor_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("api_version", sa.Text(), nullable=False),
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("idempotency_key_digest", sa.Text(), nullable=False),
        sa.Column("request_fingerprint", sa.Text(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "actor_account_id",
            "api_version",
            "operation",
            "idempotency_key_digest",
            name="uq_operation_receipts_scope_key",
        ),
    )

    op.create_unique_constraint("uq_invitations_id_org", "invitations", ["id", "org_id"])
    op.add_column("invitations", sa.Column("intended_recipient_hint", sa.Text(), nullable=True))
    op.alter_column("invitations", "issued_by_membership_id", nullable=True)

    op.create_table(
        "invitation_branches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invitation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["invitation_id", "org_id"],
            ["invitations.id", "invitations.org_id"],
            name="fk_inv_branches_invitation_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_inv_branches_branch_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "invitation_id",
            "branch_id",
            name="uq_invitation_branches_pair",
        ),
    )

    op.execute("ALTER TABLE invitation_branches ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitation_branches FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY invitation_branches_tenant_isolation ON invitation_branches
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

    # Allow single-use invitation lookup by SHA-256 digest during authenticated redemption.
    op.execute(
        """
        CREATE POLICY invitations_redeem_by_digest ON invitations FOR SELECT TO clinic_app
        USING (
            NULLIF(current_setting('app.invitation_digest', true), '') IS NOT NULL
            AND token_digest = NULLIF(current_setting('app.invitation_digest', true), '')
        )
        """
    )

    op.execute("GRANT SELECT ON platform_operators TO clinic_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON operation_receipts TO clinic_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON invitation_branches TO clinic_app")


def downgrade() -> None:
    op.execute("REVOKE SELECT, INSERT, UPDATE ON invitation_branches FROM clinic_app")
    op.execute("REVOKE SELECT, INSERT, UPDATE ON operation_receipts FROM clinic_app")
    op.execute("REVOKE SELECT ON platform_operators FROM clinic_app")
    op.execute("DROP POLICY IF EXISTS invitations_redeem_by_digest ON invitations")
    op.execute("DROP POLICY IF EXISTS invitation_branches_tenant_isolation ON invitation_branches")
    op.drop_table("invitation_branches")
    op.alter_column("invitations", "issued_by_membership_id", nullable=False)
    op.drop_column("invitations", "intended_recipient_hint")
    op.drop_constraint("uq_invitations_id_org", "invitations", type_="unique")
    op.drop_table("operation_receipts")
    op.drop_table("platform_operators")
