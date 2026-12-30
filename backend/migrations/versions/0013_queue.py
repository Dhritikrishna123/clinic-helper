"""M3-01. Distinguish visit progress from inventory ownership."""

from alembic import op

revision = "0013_queue"
down_revision = "0012_reservations"

ORIGINAL_HISTORY = """
  (version=1 AND previous_status IS NULL AND status='CONFIRMED' AND reason IS NULL)
  OR (version=2 AND previous_status IS NOT DISTINCT FROM 'CONFIRMED'
      AND status='CANCELLED' AND reason IS NOT NULL
      AND reason IN ('PATIENT_REQUEST','CLINIC_CLOSURE','DUPLICATE','OTHER'))
"""
ORIGINAL_EVENTS = "'patient.created','appointment.confirmed','appointment.cancelled'"


def upgrade() -> None:
    op.execute(f"""
    ALTER TABLE dated_sessions ADD CONSTRAINT session_doctor UNIQUE(id,practitioner_id);
    ALTER TABLE appointments DROP CONSTRAINT appointments_check1,
      DROP CONSTRAINT appointments_claim_id_session_id_org_id_branch_id_status_fkey,
      ADD COLUMN occupancy text GENERATED ALWAYS AS
        (CASE WHEN status='CANCELLED' THEN 'CANCELLED' ELSE 'CONFIRMED' END) STORED,
      ADD COLUMN active_practitioner uuid,
      ADD CONSTRAINT visit_progress CHECK (
        (status='CONFIRMED' AND version=1) OR
        (status IN ('CHECKED_IN','NO_SHOW','CANCELLED') AND version=2) OR
        (status='IN_CONSULTATION' AND version=3) OR (status='COMPLETED' AND version=4)),
      ADD CONSTRAINT active_identity CHECK
        ((status='IN_CONSULTATION')=(active_practitioner IS NOT NULL)),
      ADD CONSTRAINT active_assignment FOREIGN KEY(session_id,active_practitioner)
        REFERENCES dated_sessions(id,practitioner_id),
      ADD CONSTRAINT occupancy_claim FOREIGN KEY(claim_id,session_id,org_id,branch_id,occupancy)
        REFERENCES booking_claims(id,session_id,org_id,branch_id,state)
        DEFERRABLE INITIALLY DEFERRED;
    CREATE UNIQUE INDEX one_consultation ON appointments(active_practitioner)
      WHERE active_practitioner IS NOT NULL;
    GRANT UPDATE(active_practitioner) ON appointments TO clinic_app;
    ALTER TABLE appointment_history DROP CONSTRAINT appointment_history_check,
      ADD CONSTRAINT visit_history CHECK ({ORIGINAL_HISTORY}
        OR (reason IS NULL AND previous_status IS NOT NULL AND (
          (version=2 AND previous_status='CONFIRMED' AND status IN ('NO_SHOW','CHECKED_IN'))
          OR (version=3 AND previous_status='CHECKED_IN' AND status='IN_CONSULTATION')
          OR (version=4 AND previous_status='IN_CONSULTATION' AND status='COMPLETED'))));
    ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
      ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type IN
        ({ORIGINAL_EVENTS},'appointment.checked_in','appointment.in_consultation',
         'appointment.completed','appointment.no_show','session.delay'));
    """)


def downgrade() -> None:
    # Restoring constraints fails transactionally if queue history exists. Never erase it.
    op.execute(f"""
    ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
      ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type IN ({ORIGINAL_EVENTS}));
    ALTER TABLE appointment_history DROP CONSTRAINT visit_history,
      ADD CONSTRAINT appointment_history_check CHECK ({ORIGINAL_HISTORY});
    ALTER TABLE appointments DROP CONSTRAINT visit_progress,
      DROP CONSTRAINT active_identity, DROP CONSTRAINT active_assignment,
      DROP CONSTRAINT occupancy_claim, DROP COLUMN active_practitioner, DROP COLUMN occupancy,
      ADD CONSTRAINT appointments_check1 CHECK ((status='CONFIRMED' AND version=1) OR
        (status='CANCELLED' AND version=2)),
      ADD CONSTRAINT appointments_claim_id_session_id_org_id_branch_id_status_fkey
        FOREIGN KEY(claim_id,session_id,org_id,branch_id,status)
        REFERENCES booking_claims(id,session_id,org_id,branch_id,state)
        DEFERRABLE INITIALLY DEFERRED;
    ALTER TABLE dated_sessions DROP CONSTRAINT session_doctor;
    """)
