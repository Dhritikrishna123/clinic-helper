"""P07 append-only outbox. No network delivery."""
from alembic import op

revision = "0010_outbox"
down_revision = "0009_workspace"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE operation_outbox (
      id uuid PRIMARY KEY,
      org_id uuid NOT NULL,
      branch_id uuid NOT NULL,
      aggregate_id uuid NOT NULL,
      aggregate_version integer NOT NULL CHECK (aggregate_version > 0),
      event_type text NOT NULL CHECK(event_type IN ('patient.created')),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      FOREIGN KEY (org_id, branch_id) REFERENCES branches(org_id,id),
      UNIQUE(org_id,branch_id,aggregate_id,aggregate_version,event_type)
    );
    ALTER TABLE operation_outbox ENABLE ROW LEVEL SECURITY;
    ALTER TABLE operation_outbox FORCE ROW LEVEL SECURITY;
    REVOKE ALL ON operation_outbox FROM clinic_app;
    GRANT INSERT ON operation_outbox TO clinic_app;
    CREATE POLICY outbox_append ON operation_outbox FOR INSERT TO clinic_app
      WITH CHECK (org_id::text=current_setting('app.org_id',true)
        AND org_id::text=current_setting('app.receipt_org',true)
        AND branch_id::text=current_setting('app.receipt_branch',true));
    CREATE POLICY outbox_admin ON operation_outbox TO clinic_migrator USING (true);
    """)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT 1 FROM operation_outbox) THEN
        RAISE EXCEPTION 'Archive and reconcile outstanding events before downgrade';
      END IF;
    END $$;
    DROP TABLE operation_outbox;
    """)
