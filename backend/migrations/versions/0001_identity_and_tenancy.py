"""Initial identity and tenancy schema with FORCE ROW LEVEL SECURITY.

Revision ID: 0001_identity_and_tenancy
Revises:
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_identity_and_tenancy"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_SCOPED_TABLES = ("memberships", "branch_grants", "invitations")


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column("revocation_epoch", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint("issuer", "subject", name="uq_accounts_issuer_subject"),
        sa.CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_accounts_status"),
        sa.CheckConstraint("revocation_epoch >= 0", name="ck_accounts_revocation_epoch"),
    )

    op.create_table(
        "organizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("appointments_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.CheckConstraint("version >= 1", name="ck_organizations_version"),
    )

    op.create_table(
        "branches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="ACTIVE"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint("org_id", "code", name="uq_branches_org_code"),
        sa.UniqueConstraint("id", "org_id", name="uq_branches_id_org"),
        sa.CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_branches_status"),
    )

    op.create_table(
        "memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default="ACTIVE"),
        sa.Column("revocation_epoch", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint("org_id", "account_id", name="uq_memberships_org_account"),
        sa.UniqueConstraint("id", "org_id", name="uq_memberships_id_org"),
        sa.CheckConstraint("status IN ('ACTIVE', 'REVOKED')", name="ck_memberships_status"),
        sa.CheckConstraint("revocation_epoch >= 0", name="ck_memberships_revocation_epoch"),
        sa.CheckConstraint("version >= 1", name="ck_memberships_version"),
    )

    op.create_table(
        "branch_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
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
            name="fk_branch_grants_branch_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["membership_id", "org_id"],
            ["memberships.id", "memberships.org_id"],
            name="fk_branch_grants_membership_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "membership_id", "branch_id", name="uq_branch_grants_membership_branch"
        ),
        sa.CheckConstraint(
            "role IN ('OWNER', 'RECEPTION', 'DOCTOR')",
            name="ck_branch_grants_role",
        ),
        sa.CheckConstraint("status IN ('ACTIVE', 'REVOKED')", name="ck_branch_grants_status"),
    )

    op.create_table(
        "invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_digest", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="PENDING"),
        sa.Column("issued_by_membership_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "accepted_by_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_invitations_branch_org",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["issued_by_membership_id", "org_id"],
            ["memberships.id", "memberships.org_id"],
            name="fk_invitations_issuer_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("token_digest", name="uq_invitations_token_digest"),
        sa.CheckConstraint("role IN ('OWNER', 'RECEPTION', 'DOCTOR')", name="ck_invitations_role"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'ACCEPTED', 'REVOKED', 'SUPERSEDED')",
            name="ck_invitations_status",
        ),
    )

    op.create_table(
        "login_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("session_digest", sa.Text(), nullable=False),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("realm", sa.Text(), nullable=False),
        sa.Column("active_org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("active_branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("scope_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("account_revocation_epoch", sa.Integer(), nullable=False),
        sa.Column("membership_revocation_epoch", sa.Integer(), nullable=True),
        sa.Column("mfa_strength", sa.Text(), nullable=False),
        sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("csrf_token_digest", sa.Text(), nullable=False),
        sa.Column("last_user_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.ForeignKeyConstraint(
            ["active_branch_id", "active_org_id"],
            ["branches.id", "branches.org_id"],
            name="fk_login_sessions_branch_org",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("session_digest", name="uq_login_sessions_digest"),
        sa.CheckConstraint("realm IN ('platform', 'clinic')", name="ck_login_sessions_realm"),
        sa.CheckConstraint(
            "mfa_strength IN ('phishing_resistant', 'standard')",
            name="ck_login_sessions_mfa_strength",
        ),
        sa.CheckConstraint("scope_version >= 1", name="ck_login_sessions_scope_version"),
        sa.CheckConstraint(
            "(active_branch_id IS NULL) = (active_org_id IS NULL)",
            name="ck_login_sessions_scope_pair",
        ),
    )

    # Enable and force row-level security with fail-closed org scope (S04).
    for table in _TENANT_SCOPED_TABLES:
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

    # Least-privilege runtime grants (S04): no DELETE, no TRUNCATE, no DDL.
    op.execute("GRANT USAGE ON SCHEMA public TO clinic_app, clinic_worker")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON "
        "accounts, organizations, branches, memberships, "
        "branch_grants, invitations, login_sessions "
        "TO clinic_app"
    )
    op.execute(
        "GRANT SELECT ON organizations, branches, memberships, branch_grants TO clinic_worker"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT ON organizations, branches, memberships, branch_grants FROM clinic_worker"
    )
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE ON "
        "accounts, organizations, branches, memberships, "
        "branch_grants, invitations, login_sessions "
        "FROM clinic_app"
    )
    for table in _TENANT_SCOPED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
    op.drop_table("login_sessions")
    op.drop_table("invitations")
    op.drop_table("branch_grants")
    op.drop_table("memberships")
    op.drop_table("branches")
    op.drop_table("organizations")
    op.drop_table("accounts")
