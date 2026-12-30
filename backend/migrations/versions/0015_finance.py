"""Manual money. Append-only policy and payment events, immutable booking terms."""

from alembic import op

revision = "0015_finance"
down_revision = "0014_changes"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE appointments ADD COLUMN money_terms jsonb;
    CREATE TABLE payment_policy (
      id uuid PRIMARY KEY, org_id uuid NOT NULL, branch_id uuid NOT NULL,
      actor uuid NOT NULL REFERENCES accounts(id), revision int NOT NULL CHECK(revision>0),
      scope text NOT NULL CHECK(scope IN ('CLINIC','BRANCH','DOCTOR')),
      target uuid NOT NULL, settings jsonb NOT NULL,
      posted_at timestamptz DEFAULT clock_timestamp(),
      FOREIGN KEY(org_id,branch_id) REFERENCES branches(org_id,id),
      UNIQUE(org_id,revision)
    );
    CREATE INDEX policy_lookup ON payment_policy(org_id,scope,target,revision DESC);
    CREATE TABLE payment_events (
      id uuid PRIMARY KEY, org_id uuid NOT NULL, branch_id uuid NOT NULL,
      visit uuid NOT NULL, actor uuid NOT NULL REFERENCES accounts(id),
      version int NOT NULL CHECK(version>0), appointment_version int NOT NULL,
      action text NOT NULL CHECK(action IN ('COLLECT','REQUEST','APPROVE','REJECT','CLAIM',
       'REVERSE','UNCERTAIN','RESUME')),
      amount int NOT NULL CHECK(amount>0), method text CHECK(method IN ('CASH','UPI')),
      reference text, reason text, collection uuid, posted_at timestamptz NOT NULL,
      local_day date NOT NULL, rules jsonb NOT NULL,
      original_action text GENERATED ALWAYS AS ('COLLECT'::text) STORED,
      UNIQUE(visit,version), UNIQUE(id,visit,amount,action),
      FOREIGN KEY(visit,org_id,branch_id) REFERENCES appointments(id,org_id,branch_id),
      FOREIGN KEY(collection,visit,amount,original_action)
        REFERENCES payment_events(id,visit,amount,action),
      CHECK((action='COLLECT')=(collection IS NULL)),
      CHECK((action='COLLECT')=(version=1)),
      CHECK((action IN ('COLLECT','REVERSE'))=(method IS NOT NULL)),
      CHECK((method IS NOT DISTINCT FROM 'UPI')=(reference IS NOT NULL))
    );
    CREATE UNIQUE INDEX single_posting ON payment_events(visit,action)
      WHERE action IN ('COLLECT','REVERSE');
    CREATE UNIQUE INDEX external_reference ON payment_events(org_id,reference)
      WHERE reference IS NOT NULL;
    CREATE INDEX posting_day ON payment_events(org_id,branch_id,local_day);
    CREATE INDEX completed_for_finance ON appointment_history(org_id,branch_id,event_time)
      WHERE status='COMPLETED';
    DO $$ DECLARE old_check text;
    BEGIN
      SELECT pg_get_expr(conbin,conrelid) INTO old_check FROM pg_constraint
       WHERE conrelid='operation_outbox'::regclass AND conname='operation_outbox_event_type_check';
      ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check;
      EXECUTE 'ALTER TABLE operation_outbox ADD CONSTRAINT operation_outbox_event_type_check
        CHECK (event_type IN (''payment.event'',''payment.settings'') OR '||old_check||')';
    END $$;
    """)
    for name in ("payment_policy", "payment_events"):
        branch = (
            "AND branch_id::text=current_setting('app.booking_branch',true)"
            if name == "payment_events"
            else ""
        )
        op.execute(f"""
        ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE {name} FORCE ROW LEVEL SECURITY;
        REVOKE ALL ON {name} FROM clinic_app;
        GRANT SELECT,INSERT ON {name} TO clinic_app;
        CREATE POLICY money_scope ON {name} TO clinic_app
          USING(org_id::text=current_setting('app.org_id',true) {branch})
          WITH CHECK(org_id::text=current_setting('app.org_id',true)
            AND branch_id::text=current_setting('app.booking_branch',true));
        CREATE POLICY money_admin ON {name} TO clinic_migrator USING(true);
        """)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM payment_policy) OR EXISTS(SELECT FROM payment_events)
       OR EXISTS(SELECT FROM appointments WHERE money_terms IS NOT NULL) THEN
        RAISE EXCEPTION 'Cannot discard financial terms or postings';
      END IF;
    END $$;
    DROP INDEX completed_for_finance;
    DROP TABLE payment_events,payment_policy;
    ALTER TABLE appointments DROP COLUMN money_terms;
    ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
      ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type IN (
      'patient.created','appointment.confirmed','appointment.cancelled','appointment.checked_in',
      'appointment.in_consultation','appointment.completed','appointment.no_show','session.delay',
      'appointment.rescheduled','session.paused','session.open','session.closed'));
    """)
