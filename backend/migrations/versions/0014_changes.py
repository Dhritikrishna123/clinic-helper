"""M3-02. Immutable replacement chain and checked-in departures."""

from alembic import op

revision = "0014_changes"
down_revision = "0013_queue"

EVENTS = """'patient.created','appointment.confirmed','appointment.cancelled',
 'appointment.checked_in','appointment.in_consultation','appointment.completed','appointment.no_show',
 'session.delay'"""
VISITS = """(status='CONFIRMED' AND version=1) OR
 (status IN ('CHECKED_IN','NO_SHOW','CANCELLED') AND version=2) OR
 (status='IN_CONSULTATION' AND version=3) OR (status='COMPLETED' AND version=4)"""
HISTORY = """
 (version=1 AND previous_status IS NULL AND status='CONFIRMED' AND reason IS NULL)
 OR (version=2 AND previous_status IS NOT DISTINCT FROM 'CONFIRMED'
     AND status='CANCELLED' AND reason IS NOT NULL
     AND reason IN ('PATIENT_REQUEST','CLINIC_CLOSURE','DUPLICATE','OTHER'))
 OR (reason IS NULL AND previous_status IS NOT NULL AND (
     (version=2 AND previous_status='CONFIRMED' AND status IN ('NO_SHOW','CHECKED_IN'))
     OR (version=3 AND previous_status='CHECKED_IN' AND status='IN_CONSULTATION')
     OR (version=4 AND previous_status='IN_CONSULTATION' AND status='COMPLETED')))
"""


def constraints(enable: bool) -> None:
    released = "'CANCELLED','RESCHEDULED'" if enable else "'CANCELLED'"
    visits, history, events = VISITS, HISTORY, EVENTS
    if enable:
        visits += """ OR (status='RESCHEDULED' AND version IN (2,3))
                   OR (status='CANCELLED' AND version=3)"""
        history += """
        OR (version=3 AND previous_status IS NOT DISTINCT FROM 'CHECKED_IN'
            AND status='CANCELLED' AND reason IS NOT DISTINCT FROM 'LEFT_BEFORE_CALL')
        OR (status='RESCHEDULED' AND reason IS NULL AND previous_status IS NOT NULL AND (
             (version=2 AND previous_status='CONFIRMED') OR
             (version=3 AND previous_status='CHECKED_IN')))"""
        events += ",'appointment.rescheduled','session.paused','session.open','session.closed'"
    op.execute(f"""
      ALTER TABLE appointments DROP CONSTRAINT occupancy_claim,
        DROP COLUMN occupancy, DROP CONSTRAINT visit_progress;
      ALTER TABLE appointments ADD COLUMN occupancy text GENERATED ALWAYS AS
        (CASE WHEN status IN ({released}) THEN 'CANCELLED' ELSE 'CONFIRMED' END) STORED,
        ADD CONSTRAINT visit_progress CHECK ({visits}),
        ADD CONSTRAINT occupancy_claim FOREIGN KEY(claim_id,session_id,org_id,branch_id,occupancy)
         REFERENCES booking_claims(id,session_id,org_id,branch_id,state)
         DEFERRABLE INITIALLY DEFERRED;
      ALTER TABLE appointment_history DROP CONSTRAINT visit_history,
        ADD CONSTRAINT visit_history CHECK ({history});
      ALTER TABLE operation_outbox DROP CONSTRAINT operation_outbox_event_type_check,
        ADD CONSTRAINT operation_outbox_event_type_check CHECK(event_type IN ({events}));
    """)


def upgrade() -> None:
    constraints(True)
    op.execute("""
      ALTER TABLE appointments ADD COLUMN previous_appointment_id uuid UNIQUE,
        ADD CONSTRAINT predecessor_scope FOREIGN KEY(previous_appointment_id,org_id,branch_id)
          REFERENCES appointments(id,org_id,branch_id),
        ADD CONSTRAINT different_visit CHECK (previous_appointment_id<>id);
      ALTER TABLE appointment_history DROP CONSTRAINT appointment_history_operation_id_key,
        ADD CONSTRAINT history_operation_visit UNIQUE(operation_id,appointment_id);
    """)


def downgrade() -> None:
    # Old constraints must validate before removing the link.
    constraints(False)
    op.execute("""
      ALTER TABLE appointment_history DROP CONSTRAINT history_operation_visit,
        ADD CONSTRAINT appointment_history_operation_id_key UNIQUE(operation_id);
      ALTER TABLE appointments DROP COLUMN previous_appointment_id;
    """)
