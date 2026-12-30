"""T17 F04. Simulated date boundary using migrator-only fixture backdating."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.modules.finance.policy import Split
from app.modules.finance.report import allocate
from tests.security.test_reservations import TZ, queue_command, serve_desk


@pytest.fixture
def money():
    yield from serve_desk()


def test_a17_half_paise():
    assert allocate(101, Split(mode="PERCENT", value=5000)) == (51, 50, 0)
    assert allocate(0, Split(mode="DOCTOR_FIXED", value=5)) == (0, 0, 0)
    assert allocate(101, Split(mode="CLINIC_FIXED", value=30)) == (71, 30, 0)


@pytest.mark.integration
def test_t17_reversal_across_posting_dates(money):
    d = money
    path = d.base + "/payments"

    def read(suffix):
        response = d.client.get(path + suffix, headers=d.headers(2))
        assert response.status_code == 200, response.text
        return response.json()

    change = dict(
        scope="BRANCH", expectedVersion=0, values={"split": {"mode": "PERCENT", "value": 7000}}
    )
    policy = d.post(change, path=path + "/settings", actor=2)
    assert policy.status_code == 200, policy.text
    booked = d.post(d.body(3))
    assert booked.status_code == 201, booked.text
    visit = booked.json()["appointmentId"]

    def event(action, version, actor=2, key=None, **kwargs):
        result = d.post(
            dict(
                action=action,
                expectedVersion=version,
                appointmentVersion=1 if not version else 4,
                amountPaise=50000,
                **kwargs,
            ),
            key=key,
            actor=actor,
            path=path + "/" + visit,
        )
        assert result.status_code == 200, result.text
        return result.json()

    key = str(uuid4())
    assert event("COLLECT", 0, 0, key, verified=True, method="CASH") == event(
        "COLLECT", 0, 0, key, verified=True, method="CASH"
    )
    assert read("?sessionId=" + str(d.sessions[3]))["items"][0]["state"] == "PAID"
    for version, action in enumerate(["CHECK_IN", "CALL_NEXT", "COMPLETE"], 1):
        assert queue_command(d, 3, action, visit, version).status_code == 200
    today = datetime.now(TZ).date()
    yesterday = today - timedelta(days=1)

    def totals(day):
        return read("/report?day=" + day.isoformat())["total"]

    assert totals(today)["doctorPaise"] == 35000
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""UPDATE payment_events SET posted_at=posted_at-interval '1 day',
            local_day=local_day-1 WHERE visit=:v"""),
            dict(v=visit),
        )
    assert totals(yesterday)["unearnedPaise"] == 50000
    assert totals(today)["unearnedPaise"] == -50000
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""UPDATE appointment_history SET event_time=event_time-interval '1 day'
          WHERE appointment_id=:v AND status='COMPLETED'"""),
            dict(v=visit),
        )
    change.update(expectedVersion=1, values={})
    assert d.post(change, path=path + "/settings", actor=2).status_code == 200
    event("REQUEST", 1, 0, reason="Test cancellation")
    event("APPROVE", 2, reason="Verified owner review")
    assert totals(today)["netPaise"] == 0
    claim = event("CLAIM", 3)
    event("REVERSE", 4, verified=True, method="CASH", claimId=claim["id"])
    assert totals(yesterday)["doctorPaise"] == 35000
    assert totals(yesterday)["netPaise"] == 50000
    assert totals(today)["doctorPaise"] == -35000
    assert totals(today)["clinicPaise"] == -15000
    assert totals(today)["netPaise"] == -50000
    assert totals(d.start + timedelta(days=3))["reviewCount"] == 1
