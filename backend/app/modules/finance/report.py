"""P06 local-day projections. No patient identifiers in the owner report."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.identity.schemas import StrictModel

from .policy import Params, Split


class Totals(StrictModel):
    practitioner: str
    visits: int = 0
    completed: int = 0
    bookedPaise: int = 0
    outstandingPaise: int = 0
    collectedPaise: int = 0
    reversedPaise: int = 0
    netPaise: int = 0
    doctorPaise: int = 0
    clinicPaise: int = 0
    unallocatedPaise: int = 0
    unearnedPaise: int = 0
    reviewCount: int = 0


class Entry(StrictModel):
    id: UUID
    action: str
    method: str
    amountPaise: int
    postedAt: datetime
    practitioner: str
    collector: str


class Report(StrictModel):
    day: date
    rows: list[Totals]
    total: Totals
    entries: list[Entry]


def allocate(fee: int, split: Split) -> tuple[int, int, int]:
    if not fee or split.mode == "OFF":
        return 0, 0, fee
    if split.mode == "PERCENT":
        doctor = (fee * split.value + 5000) // 10000
    elif split.mode == "DOCTOR_FIXED":
        doctor = split.value
    else:
        doctor = fee - split.value
    return doctor, fee - doctor, 0


def report(db: Session, p: Params, day: date) -> Report:
    # One statement snapshot, including prior-day receipts recognized today.
    data = db.execute(
        text("""
      WITH zone AS (SELECT timezone AS tz FROM organizations WHERE id=:o),
      relevant AS (
         SELECT a.id FROM dated_sessions s JOIN appointments a ON a.session_id=s.id
          WHERE s.service_date=:day AND s.org_id=:o AND s.branch_id=:b
         UNION SELECT visit FROM payment_events WHERE org_id=:o AND branch_id=:b AND local_day=:day
         UNION SELECT visit FROM payment_events,zone
          WHERE org_id=:o AND branch_id=:b AND :day=(now() AT TIME ZONE tz)::date
           AND action IN ('REQUEST','REVERSE')
         UNION SELECT appointment_id FROM appointment_history,zone
          WHERE status='COMPLETED' AND org_id=:o AND branch_id=:b
           AND event_time >= CAST(:day AS date)::timestamp AT TIME ZONE tz
           AND event_time < (CAST(:day AS date)+1)::timestamp AT TIME ZONE tz
      )
      SELECT (now() AT TIME ZONE tz)::date AS today,
       a.status,a.money_terms,a.fee_paise,s.service_date,pr.id,pr.display_name,
       c.id cid,c.local_day paid,c.method cm,c.actor ca,c.posted_at ct,
       r.id rid,r.local_day refunded,r.method rm,r.actor ra,r.posted_at rt,
       (h.event_time AT TIME ZONE tz)::date done,
       (SELECT action FROM payment_events WHERE visit=a.id ORDER BY version DESC LIMIT 1) latest
      FROM relevant v JOIN appointments a ON a.id=v.id JOIN dated_sessions s ON s.id=a.session_id
      JOIN practitioners pr ON pr.id=s.practitioner_id
      LEFT JOIN payment_events c ON c.visit=a.id AND c.action='COLLECT'
      LEFT JOIN payment_events r ON r.visit=a.id AND r.action='REVERSE'
      LEFT JOIN LATERAL (SELECT event_time FROM appointment_history
       WHERE appointment_id=a.id AND status='COMPLETED' ORDER BY version LIMIT 1) h ON true
      CROSS JOIN zone WHERE a.org_id=:o AND a.branch_id=:b ORDER BY pr.display_name,pr.id
    """),
        {**p, "day": day},
    )
    rows: dict[UUID, Totals] = {}
    entries: list[Entry] = []
    for v in data:
        row = rows.setdefault(v.id, Totals(practitioner=v.display_name))
        fee = v.fee_paise
        terms = v.money_terms or {}
        payable = v.status not in ("CANCELLED", "RESCHEDULED", "NO_SHOW")
        if v.service_date == day:
            if payable:
                row.visits += 1
                row.bookedPaise += fee
            if v.status == "COMPLETED":
                row.completed += 1
                if not v.paid and terms.get("enabled", True):
                    row.outstandingPaise += fee
        open_review = v.latest in ("UNCERTAIN", "REQUEST", "APPROVE", "CLAIM", "RESUME")
        if day in (v.service_date, v.today, v.refunded) and (
            open_review or (v.refunded and payable)
        ):
            row.reviewCount += 1

        def entry(
            action: str,
            identity: UUID,
            method: str,
            actor: UUID,
            stamp: datetime,
            fee: int = fee,
            practitioner: str = row.practitioner,
        ) -> Entry:
            return Entry(
                id=identity,
                action=action,
                method=method,
                amountPaise=fee,
                postedAt=stamp,
                practitioner=practitioner,
                collector=str(actor),
            )

        if v.paid == day:
            row.collectedPaise += fee
            entries.append(entry("COLLECT", v.cid, v.cm, v.ca, v.ct))
        if v.refunded == day:
            row.reversedPaise += fee
            entries.append(entry("REVERSE", v.rid, v.rm, v.ra, v.rt))
        row.netPaise = row.collectedPaise - row.reversedPaise
        if v.done and v.paid and (not v.refunded or v.rt >= v.ct and v.refunded >= v.done):
            factor = int(max(v.done, v.paid) == day) - int(v.refunded == day)
            doctor, clinic, other = allocate(fee, Split.model_validate(terms.get("split", {})))
            row.doctorPaise += factor * doctor
            row.clinicPaise += factor * clinic
            row.unallocatedPaise += factor * other
        row.unearnedPaise = row.netPaise - row.doctorPaise - row.clinicPaise - row.unallocatedPaise
    total = Totals(practitioner="Branch total")
    for key in Totals.model_fields:
        if key != "practitioner":
            setattr(total, key, sum(getattr(t, key) for t in rows.values()))
    return Report(
        day=day,
        rows=list(rows.values()),
        total=total,
        entries=sorted(entries, key=lambda x: x.postedAt, reverse=True),
    )
