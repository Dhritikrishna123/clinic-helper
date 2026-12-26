"""Auth PKCE attempts and append-only audit events.

Revision ID: 0002_auth_and_audit
Revises: 0001_identity_and_tenancy
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_auth_and_audit"
down_revision: str | None = "0001_identity_and_tenancy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auth_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("state_digest", sa.Text(), nullable=False),
        sa.Column("cookie_digest", sa.Text(), nullable=False),
        sa.Column("nonce", sa.Text(), nullable=False),
        sa.Column("code_verifier", sa.Text(), nullable=False),
        sa.Column("realm", sa.Text(), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.UniqueConstraint("state_digest", name="uq_auth_attempts_state_digest"),
        sa.CheckConstraint("realm IN ('platform', 'clinic')", name="ck_auth_attempts_realm"),
    )

    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("clock_timestamp()"),
        ),
        sa.Column("actor_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("realm", sa.Text(), nullable=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("object_type", sa.Text(), nullable=True),
        sa.Column("object_id", sa.Text(), nullable=True),
        sa.Column("reason_code", sa.Text(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('ALLOWED', 'DENIED', 'ERROR')",
            name="ck_audit_events_outcome",
        ),
    )
    op.create_index("ix_audit_events_event_time", "audit_events", ["event_time"])
    op.create_index("ix_audit_events_org_branch", "audit_events", ["org_id", "branch_id"])

    # Least-privilege grants (S04, O01): audit_events is strictly append-only for clinic_app.
    op.execute("GRANT SELECT, INSERT, UPDATE ON auth_attempts TO clinic_app")
    op.execute("GRANT SELECT, INSERT ON audit_events TO clinic_app")
    op.execute("GRANT INSERT ON audit_events TO clinic_worker")


def downgrade() -> None:
    op.execute("REVOKE INSERT ON audit_events FROM clinic_worker")
    op.execute("REVOKE SELECT, INSERT ON audit_events FROM clinic_app")
    op.execute("REVOKE SELECT, INSERT, UPDATE ON auth_attempts FROM clinic_app")
    op.drop_index("ix_audit_events_org_branch", table_name="audit_events")
    op.drop_index("ix_audit_events_event_time", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("auth_attempts")
