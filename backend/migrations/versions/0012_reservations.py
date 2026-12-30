"""M2-02. One committed claim per occupied place, immutable serial and history."""

from alembic import op

revision = "0012_reservations"
down_revision = "0011_platform"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE dated_sessions ADD COLUMN last_serial bigint NOT NULL DEFAULT 0
      CHECK(last_serial>=0), ADD CONSTRAINT session_scope UNIQUE(id,org_id,branch_id);
    ALTER TABLE session_places ADD CONSTRAINT place_scope
      UNIQUE(id,session_id,org_id,branch_id),
      ADD CONSTRAINT place_parent FOREIGN KEY(session_id,org_id,branch_id)
        REFERENCES dated_sessions(id,org_id,branch_id);
    CREATE TABLE booking_claims (
      id uuid PRIMARY KEY, org_id uuid NOT NULL, branch_id uuid NOT NULL,
      patient_id uuid NOT NULL, session_id uuid NOT NULL, place_id uuid NOT NULL,
      state text NOT NULL CHECK(state IN ('CONFIRMED','CANCELLED')),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      FOREIGN KEY(place_id,session_id,org_id,branch_id)
        REFERENCES session_places(id,session_id,org_id,branch_id),
      FOREIGN KEY(patient_id,org_id,branch_id) REFERENCES patients(id,org_id,branch_id),
      UNIQUE(id,session_id,org_id,branch_id,state)
    );
    CREATE UNIQUE INDEX current_place ON booking_claims(place_id) WHERE state='CONFIRMED';
    CREATE UNIQUE INDEX current_patient ON booking_claims(session_id,patient_id)
      WHERE state='CONFIRMED';
    CREATE TABLE appointments (
      id uuid PRIMARY KEY, org_id uuid NOT NULL, branch_id uuid NOT NULL,
      session_id uuid NOT NULL, claim_id uuid NOT NULL UNIQUE,
      source text NOT NULL CHECK(source IN ('PHONE','WALK_IN')),
      fee_paise integer NOT NULL CHECK(fee_paise>=0),
      token_number bigint CHECK(token_number>0), slot_start timestamptz,
      status text NOT NULL, version integer NOT NULL,
      CHECK ((token_number IS NULL) <> (slot_start IS NULL)),
      CHECK ((status='CONFIRMED' AND version=1) OR (status='CANCELLED' AND version=2)),
      FOREIGN KEY(claim_id,session_id,org_id,branch_id,status)
        REFERENCES booking_claims(id,session_id,org_id,branch_id,state)
        DEFERRABLE INITIALLY DEFERRED,
      UNIQUE(session_id,token_number), UNIQUE(id,org_id,branch_id)
    );
    ALTER TABLE booking_claims ADD CONSTRAINT claim_visit FOREIGN KEY(id)
      REFERENCES appointments(claim_id) DEFERRABLE INITIALLY DEFERRED;
    CREATE TABLE appointment_history (
      appointment_id uuid NOT NULL, org_id uuid NOT NULL, branch_id uuid NOT NULL,
      actor_id uuid NOT NULL REFERENCES accounts(id), version integer NOT NULL,
      previous_status text, status text NOT NULL,
      reason text, operation_id uuid NOT NULL UNIQUE,
      event_time timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(appointment_id,version),
      FOREIGN KEY(appointment_id,org_id,branch_id) REFERENCES appointments(id,org_id,branch_id),
      CHECK ((version=1 AND previous_status IS NULL AND status='CONFIRMED' AND reason IS NULL)
         OR (version=2 AND previous_status IS NOT DISTINCT FROM 'CONFIRMED'
             AND status='CANCELLED' AND reason IS NOT NULL
             AND reason IN ('PATIENT_REQUEST','CLINIC_CLOSURE','DUPLICATE','OTHER')))
    );
    ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
      ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type IN
        ('patient.created','appointment.confirmed','appointment.cancelled'));
    GRANT UPDATE(state) ON booking_claims TO clinic_app;
    GRANT UPDATE(status,version) ON appointments TO clinic_app;
    """)
    for table in ("booking_claims", "appointments", "appointment_history"):
        op.execute(f"""
          ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
          ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
          GRANT SELECT,INSERT ON {table} TO clinic_app;
          CREATE POLICY booking_scope ON {table} TO clinic_app USING (
             org_id::text=current_setting('app.org_id',true)
             AND branch_id::text=current_setting('app.booking_branch',true)
          );
          CREATE POLICY booking_admin ON {table} TO clinic_migrator USING(true);
        """)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN IF EXISTS(SELECT FROM appointments) THEN
        RAISE EXCEPTION 'Cannot drop appointment history';
    END IF; END $$;
    ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
      ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type='patient.created');
    DROP TABLE appointment_history;
    ALTER TABLE booking_claims DROP CONSTRAINT claim_visit;
    DROP TABLE appointments;
    DROP TABLE booking_claims;
    ALTER TABLE session_places DROP CONSTRAINT place_parent, DROP CONSTRAINT place_scope;
    ALTER TABLE dated_sessions DROP CONSTRAINT session_scope, DROP COLUMN last_serial;
    """)
