"""Account-owned applications, reviewed by platform operators."""
from alembic import op

revision="0009_workspace"
down_revision="0008_m1_integrity"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE workspace_requests (
      id uuid PRIMARY KEY, account_id uuid NOT NULL REFERENCES accounts(id),
      kind text NOT NULL CHECK(kind IN ('CLINIC','DOCTOR')),
      name text NOT NULL, detail text NOT NULL, reference text NOT NULL,
      status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','APPROVED','DECLINED')),
      result_id uuid, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE UNIQUE INDEX one_open_request ON workspace_requests(account_id,kind)
      WHERE status <> 'DECLINED';
    ALTER TABLE workspace_requests ENABLE ROW LEVEL SECURITY;
    ALTER TABLE workspace_requests FORCE ROW LEVEL SECURITY;
    GRANT SELECT, INSERT, UPDATE(status,result_id) ON workspace_requests TO clinic_app;
    CREATE POLICY applicant_read ON workspace_requests FOR SELECT TO clinic_app
      USING(account_id::text=current_setting('app.applicant',true));
    CREATE POLICY applicant_insert ON workspace_requests FOR INSERT TO clinic_app
      WITH CHECK(account_id::text=current_setting('app.applicant',true)
        AND status='PENDING' AND result_id IS NULL);
    CREATE POLICY reviewer_read ON workspace_requests FOR SELECT TO clinic_app
      USING(EXISTS(SELECT 1 FROM platform_operators p WHERE p.status='ACTIVE'
        AND p.account_id::text=current_setting('app.reviewer',true)));
    CREATE POLICY reviewer_decide ON workspace_requests FOR UPDATE TO clinic_app
      USING(status='PENDING' AND EXISTS(SELECT 1 FROM platform_operators p
        WHERE p.status='ACTIVE' AND p.account_id::text=current_setting('app.reviewer',true)))
      WITH CHECK(status IN ('APPROVED','DECLINED') AND EXISTS(SELECT 1 FROM platform_operators p
        WHERE p.status='ACTIVE' AND p.account_id::text=current_setting('app.reviewer',true)));
    """)


def downgrade() -> None:
    op.execute("""
      ALTER TABLE workspace_requests NO FORCE ROW LEVEL SECURITY;
      DO $$ BEGIN IF EXISTS(SELECT FROM workspace_requests) THEN
        RAISE EXCEPTION 'Archive workspace requests before downgrade'; END IF; END $$;
      DROP TABLE workspace_requests;
    """)
