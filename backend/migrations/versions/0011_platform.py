"""Explicit platform grants. Only the migrator administers these grants."""

from alembic import op

revision = "0011_platform"
down_revision = "0010_outbox"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE platform_capabilities (
        account_id uuid NOT NULL REFERENCES platform_operators(account_id) ON DELETE CASCADE,
        capability text NOT NULL CHECK(capability IN (
            'clinics.manage','sessions.revoke','audit.read')),
        PRIMARY KEY(account_id,capability)
    );
    REVOKE ALL ON platform_capabilities FROM clinic_app, clinic_worker;
    GRANT SELECT ON platform_capabilities TO clinic_app;
    CREATE INDEX platform_recent_activity ON audit_events(event_time DESC) WHERE realm='platform';
    CREATE INDEX clinic_live_sessions ON login_sessions(account_id)
      WHERE realm='clinic' AND revoked_at IS NULL;
    """)


def downgrade() -> None:
    op.execute("""
    DROP INDEX clinic_live_sessions;
    DROP INDEX platform_recent_activity;
    DROP TABLE platform_capabilities;
    """)
