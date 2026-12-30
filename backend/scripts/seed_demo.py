"""Idempotent synthetic demo data seeder for local development (M1-LOCAL, LD04-LD06).

SAFETY:
- Refuses to run without --confirm-dev.
- Refuses any non-loopback host or any database not named exactly 'clinic_dev'.
- Uses synthetic data only. Zero real patient details or production credentials.
- Re-running creates zero duplicates (deterministic UUIDs + ON CONFLICT DO NOTHING).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

NS = UUID("8b7d4e12-3f6a-4c9b-9a21-5d6e7f8a9b0c")
TZ_NAME = "Asia/Kolkata"
TZ = ZoneInfo(TZ_NAME)

CLINIC_ISSUER = "http://localhost:8080/realms/clinic-local"
PLATFORM_ISSUER = "http://localhost:8080/realms/platform-local"

OP_SUB = "10000000-0000-4000-8000-000000000001"

OWNER_SUNRISE_SUB = "20000000-0000-4000-8000-000000000001"
OWNER_HARBOR_SUB = "20000000-0000-4000-8000-000000000002"
RECEP_SUNRISE_SUB = "20000000-0000-4000-8000-000000000011"
RECEP_HARBOR_SUB = "20000000-0000-4000-8000-000000000012"

DOCTORS = [
    ("20000000-0000-4000-8000-000000000101", "Dr. Asha Rao", "SMC-DEMO", "D-1001", "SLOT", 60000),
    (
        "20000000-0000-4000-8000-000000000102",
        "Dr. Vikram Nair",
        "SMC-DEMO",
        "D-1002",
        "TOKEN",
        50000,
    ),
    ("20000000-0000-4000-8000-000000000103", "Dr. Meera Iyer", "SMC-DEMO", "D-1003", "SLOT", 70000),
    (
        "20000000-0000-4000-8000-000000000104",
        "Dr. Rohan Desai",
        "SMC-DEMO",
        "D-1004",
        "TOKEN",
        45000,
    ),
    ("20000000-0000-4000-8000-000000000105", "Dr. Kavita Sen", "SMC-DEMO", "D-1005", "SLOT", 65000),
    (
        "20000000-0000-4000-8000-000000000106",
        "Dr. Arjun Mehta",
        "SMC-DEMO",
        "D-1006",
        "TOKEN",
        50000,
    ),
    (
        "20000000-0000-4000-8000-000000000107",
        "Dr. Neha Kapoor",
        "SMC-DEMO",
        "D-1007",
        "SLOT",
        55000,
    ),
    (
        "20000000-0000-4000-8000-000000000108",
        "Dr. Siddharth Bose",
        "SMC-DEMO",
        "D-1008",
        "TOKEN",
        40000,
    ),
    (
        "20000000-0000-4000-8000-000000000109",
        "Dr. Priya Menon",
        "SMC-DEMO",
        "D-1009",
        "SLOT",
        60000,
    ),
    (
        "20000000-0000-4000-8000-000000000110",
        "Dr. Karan Verma",
        "SMC-DEMO",
        "D-1010",
        "TOKEN",
        50000,
    ),
]


def _uid(key: str) -> UUID:
    return uuid5(NS, key)


def validate_dev_database_url(url: str) -> None:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    db_name = parsed.path.lstrip("/")
    if parsed.query or parsed.fragment or parsed.scheme != "postgresql+psycopg":
        raise SystemExit("REFUSED: use the local PostgreSQL URL without overrides.")
    if host not in ("127.0.0.1", "localhost"):
        raise SystemExit(f"REFUSED: seed_demo.py allows loopback hosts only, got '{host}'.")
    if db_name != "clinic_dev":
        raise SystemExit(
            f"REFUSED: seed_demo.py allows database 'clinic_dev' only, got '{db_name}'."
        )


def _upsert_account(conn: Connection, key: str, issuer: str, subject: str) -> UUID:
    aid = _uid(f"acct:{key}")
    conn.execute(
        text(
            """
            INSERT INTO accounts (id, issuer, subject, status, revocation_epoch)
            VALUES (:id, :iss, :sub, 'ACTIVE', 0)
            ON CONFLICT (issuer, subject) DO NOTHING
            """
        ),
        {"id": aid, "iss": issuer, "sub": subject},
    )
    row = conn.execute(
        text("SELECT id FROM accounts WHERE issuer = :iss AND subject = :sub"),
        {"iss": issuer, "sub": subject},
    ).scalar_one()
    return UUID(str(row))


def _ensure_membership_grant(
    conn: Connection, org_id: UUID, branch_id: UUID, account_id: UUID, role: str, key: str
) -> UUID:
    mid = _uid(f"mem:{key}")
    conn.execute(
        text(
            """
            INSERT INTO memberships (id, org_id, account_id, status, revocation_epoch, version)
            VALUES (:id, :o, :a, 'ACTIVE', 0, 1)
            ON CONFLICT (org_id, account_id) DO NOTHING
            """
        ),
        {"id": mid, "o": org_id, "a": account_id},
    )
    actual_mid = UUID(
        str(
            conn.execute(
                text("SELECT id FROM memberships WHERE org_id = :o AND account_id = :a"),
                {"o": org_id, "a": account_id},
            ).scalar_one()
        )
    )
    gid = _uid(f"grant:{org_id}:{branch_id}:{actual_mid}")
    conn.execute(
        text(
            """
            INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role, status)
            VALUES (:id, :o, :b, :m, :r, 'ACTIVE')
            ON CONFLICT (membership_id, branch_id) DO NOTHING
            """
        ),
        {"id": gid, "o": org_id, "b": branch_id, "m": actual_mid, "r": role},
    )
    return actual_mid


def _insert_session_with_places(
    conn: Connection,
    *,
    key: str,
    org_id: UUID,
    branch_id: UUID,
    engagement_id: UUID,
    practitioner_id: UUID,
    template_id: UUID | None,
    service_day: date,
    start_t: time,
    end_t: time,
    break_pair: tuple[time, time] | None,
    mode: str,
    capacity: int,
    slot_minutes: int | None,
    status: str = "OPEN",
) -> UUID:
    sid = _uid(f"session:{key}")
    starts_at = datetime.combine(service_day, start_t, tzinfo=TZ)
    ends_at = datetime.combine(service_day, end_t, tzinfo=TZ)
    breaks: list[dict[str, str]] = []
    if break_pair is not None:
        bs = datetime.combine(service_day, break_pair[0], tzinfo=TZ)
        be = datetime.combine(service_day, break_pair[1], tzinfo=TZ)
        breaks.append({"startsAt": bs.isoformat(), "endsAt": be.isoformat()})

    # Generate places deterministically.
    places: list[tuple[datetime | None, datetime | None]] = []
    if mode == "TOKEN":
        places = [(None, None) for _ in range(capacity)]
    else:
        assert slot_minutes is not None
        step = timedelta(minutes=slot_minutes)
        segments: list[tuple[datetime, datetime]] = []
        if break_pair is not None:
            bs = datetime.combine(service_day, break_pair[0], tzinfo=TZ)
            be = datetime.combine(service_day, break_pair[1], tzinfo=TZ)
            if bs > starts_at:
                segments.append((starts_at, bs))
            if be < ends_at:
                segments.append((be, ends_at))
        else:
            segments.append((starts_at, ends_at))
        for seg_s, seg_e in segments:
            cur = seg_s
            while cur + step <= seg_e and len(places) < capacity:
                places.append((cur, cur + step))
                cur += step

    exists = conn.execute(
        text("SELECT id FROM dated_sessions WHERE id = :id AND org_id = :o"),
        {"id": sid, "o": org_id},
    ).scalar_one_or_none()
    if exists is not None:
        return sid

    conn.execute(
        text(
            """
            INSERT INTO dated_sessions (
                id, org_id, branch_id, engagement_id, practitioner_id,
                template_id, template_revision, service_date, timezone,
                starts_at, ends_at, breaks_json, mode, capacity, slot_minutes,
                status, delay_minutes, version, availability_revision
            ) VALUES (
                :id, :o, :b, :e, :p,
                :tmpl, :trev, :sd, :tz,
                :st, :et, CAST(:br AS jsonb), :mode, :cap, :sm,
                :status, 0, 1, 1
            )
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {
            "id": sid,
            "o": org_id,
            "b": branch_id,
            "e": engagement_id,
            "p": practitioner_id,
            "tmpl": template_id,
            "trev": 1 if template_id is not None else None,
            "sd": service_day,
            "tz": TZ_NAME,
            "st": starts_at,
            "et": ends_at,
            "br": json.dumps(breaks),
            "mode": mode,
            "cap": len(places),
            "sm": slot_minutes,
            "status": status,
        },
    )
    for ordinal, (ss, se) in enumerate(places, start=1):
        conn.execute(
            text(
                """
                INSERT INTO session_places (
                    id, org_id, branch_id, session_id, ordinal, slot_start, slot_end
                ) VALUES (:id, :o, :b, :s, :ord, :ss, :se)
                ON CONFLICT (session_id, ordinal) DO NOTHING
                """
            ),
            {
                "id": _uid(f"place:{sid}:{ordinal}"),
                "o": org_id,
                "b": branch_id,
                "s": sid,
                "ord": ordinal,
                "ss": ss,
                "se": se,
            },
        )
    return sid


FIRST = "Aarav Anika Dev Ishaan Kavya Leela Nikhil Priya Rohan Tara".split()
LAST = "Bose Das Iyer Joshi Khan Nair Rao Sen Shah Verma".split()
CLINICS = (
    "Cedar Family Clinic",
    "Lotus Medical Hall",
    "Lakeside Health Centre",
    "Meadow Pharmacy",
    "Orchid Polyclinic",
    "Riverbend Medical Store",
    "Hillview Clinic",
    "Maple Care Pharmacy",
)


def _scale_clinics(conn: Connection, today: date) -> list[tuple[UUID, UUID, str, int]]:
    groups: list[tuple[UUID, UUID, str, int]] = []
    for n, name in enumerate(CLINICS):
        key = f"scale:{n}"
        org = _uid(key)
        conn.execute(
            text("""
            INSERT INTO organizations(id,display_name,timezone,appointments_enabled,version)
            VALUES (:o,:name,:tz,true,1) ON CONFLICT(id) DO NOTHING
        """),
            {"o": org, "name": name, "tz": TZ_NAME},
        )
        conn.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(org)})
        owner = _upsert_account(conn, key + ":owner", CLINIC_ISSUER, str(_uid(key + ":owner-sub")))
        for side, location in enumerate(("Market Road", "Station Road")):
            prefix = f"{n}{side}"
            bid = _uid("branch:" + prefix)
            groups.append((org, bid, prefix, 0))
            conn.execute(
                text("""
              INSERT INTO branches(id,org_id,code,display_name,status)
              VALUES(:b,:o,:code,:n,'ACTIVE') ON CONFLICT(id) DO NOTHING
            """),
                {"b": bid, "o": org, "code": "DEMO-" + prefix, "n": f"{name} - {location}"},
            )
            _ensure_membership_grant(conn, org, bid, owner, "OWNER", key + ":owner")
            for j in range(side, 5, 2):
                i = n * 5 + j
                doc = f"scale:doctor:{i}"
                account = _upsert_account(conn, doc, CLINIC_ISSUER, str(_uid(doc + ":sub")))
                _ensure_membership_grant(conn, org, bid, account, "DOCTOR", doc)
                pid, eid = _uid(doc + ":prac"), _uid(doc + ":eng")
                mode = "TOKEN" if j in (1, 2) else "SLOT"
                params = {
                    "id": pid,
                    "o": org,
                    "b": bid,
                    "e": eid,
                    "a": account,
                    "mode": mode,
                    "name": f"Dr. {FIRST[i%10]} {LAST[i//10+5]}",
                    "reg": f"D-{1011+i}",
                    "fee": (0, 35000, 50000, 60000, 85000)[j],
                    "assign": _uid(doc + ":assign"),
                }
                conn.execute(
                    text("""
                  INSERT INTO practitioners(id,display_name,registration_authority,
                    registration_number,verification_status,linked_account_id,version)
                  VALUES(:id,:name,'SMC-DEMO',:reg,'VERIFIED',:a,1)
                  ON CONFLICT(id) DO NOTHING
                """),
                    params,
                )
                conn.execute(
                    text("""
                  INSERT INTO practitioner_engagements(id,org_id,practitioner_id,fee_paise,
                    default_mode,status,version)
                  VALUES(:e,:o,:id,:fee,:mode,'ACTIVE',1) ON CONFLICT(id) DO NOTHING
                """),
                    params,
                )
                conn.execute(
                    text("""
                  INSERT INTO engagement_branch_assignments(id,org_id,engagement_id,branch_id)
                  VALUES(:assign,:o,:e,:b) ON CONFLICT(id) DO NOTHING
                """),
                    params,
                )
                for delta in (0, 1, 2):
                    day = today + timedelta(days=delta)
                    hour = 8 + j * 2
                    _insert_session_with_places(
                        conn,
                        key=f"{doc}:{day}",
                        org_id=org,
                        branch_id=bid,
                        engagement_id=eid,
                        practitioner_id=pid,
                        template_id=None,
                        service_day=day,
                        start_t=time(hour),
                        end_t=time(hour + 2),
                        break_pair=(time(hour + 1), time(hour + 1, 15)) if mode == "SLOT" else None,
                        mode=mode,
                        capacity=7 if mode == "SLOT" else 15,
                        slot_minutes=15 if mode == "SLOT" else None,
                    )
    return groups


def seed(url: str) -> dict[str, int]:
    validate_dev_database_url(url)
    engine = create_engine(url, pool_pre_ping=True)
    today = datetime.now(tz=TZ).date()

    org_sun = _uid("org:sunrise")
    org_hbr = _uid("org:harbor")
    br_sun_main = _uid("branch:sun-main")
    br_sun_north = _uid("branch:sun-north")
    br_hbr_east = _uid("branch:hbr-east")
    br_hbr_west = _uid("branch:hbr-west")

    try:
        with engine.begin() as conn:
            # 1. Platform operator account
            op_acct = _upsert_account(conn, "op.local", PLATFORM_ISSUER, OP_SUB)
            conn.execute(
                text(
                    """
                    INSERT INTO platform_operators (account_id, status)
                    VALUES (:a, 'ACTIVE')
                    ON CONFLICT (account_id) DO NOTHING
                    """
                ),
                {"a": op_acct},
            )

            # Grant only on the first bootstrap. A deliberate removal survives reruns.
            bootstrap = conn.scalar(
                text("""
                INSERT INTO audit_events(id,actor_account_id,realm,action,outcome,request_id)
                VALUES (:id,:a,'platform','demo.bootstrap','ALLOWED','local-seed')
                ON CONFLICT(id) DO NOTHING RETURNING id
            """),
                {"id": _uid("platform:bootstrap"), "a": op_acct},
            )
            if bootstrap:
                conn.execute(
                    text("""
                    INSERT INTO platform_capabilities(account_id,capability) VALUES
                      (:a,'clinics.manage'),(:a,'sessions.revoke'),(:a,'audit.read')
                    ON CONFLICT DO NOTHING
                """),
                    {"a": op_acct},
                )

            # 2. Organizations and branches
            for oid, name in (
                (org_sun, "Sunrise Care Clinic"),
                (org_hbr, "Harbor Pharmacy Clinic"),
            ):
                conn.execute(
                    text(
                        """
                        INSERT INTO organizations (
                            id, display_name, timezone, appointments_enabled, version
                        ) VALUES (:id, :name, :tz, true, 1)
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {"id": oid, "name": name, "tz": TZ_NAME},
                )
            for bid, oid, code, name in (
                (br_sun_main, org_sun, "SUN-MAIN", "Sunrise Main Desk"),
                (br_sun_north, org_sun, "SUN-NORTH", "Sunrise North Annexe"),
                (br_hbr_east, org_hbr, "HBR-EAST", "Harbor East Clinic"),
                (br_hbr_west, org_hbr, "HBR-WEST", "Harbor West Clinic"),
            ):
                conn.execute(
                    text(
                        """
                        INSERT INTO branches (id, org_id, code, display_name, status)
                        VALUES (:id, :o, :c, :n, 'ACTIVE')
                        ON CONFLICT (org_id, code) DO NOTHING
                        """
                    ),
                    {"id": bid, "o": oid, "c": code, "n": name},
                )

            # 3. Owners and receptionists
            own_sun_acct = _upsert_account(conn, "owner.sunrise", CLINIC_ISSUER, OWNER_SUNRISE_SUB)
            own_hbr_acct = _upsert_account(conn, "owner.harbor", CLINIC_ISSUER, OWNER_HARBOR_SUB)
            rec_sun_acct = _upsert_account(
                conn, "reception.sunrise", CLINIC_ISSUER, RECEP_SUNRISE_SUB
            )
            rec_hbr_acct = _upsert_account(
                conn, "reception.harbor", CLINIC_ISSUER, RECEP_HARBOR_SUB
            )

            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_sun)})
            _ensure_membership_grant(conn, org_sun, br_sun_main, own_sun_acct, "OWNER", "own_sun")
            _ensure_membership_grant(conn, org_sun, br_sun_north, own_sun_acct, "OWNER", "own_sun")
            _ensure_membership_grant(
                conn, org_sun, br_sun_main, rec_sun_acct, "RECEPTION", "rec_sun"
            )

            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_hbr)})
            _ensure_membership_grant(conn, org_hbr, br_hbr_east, own_hbr_acct, "OWNER", "own_hbr")
            _ensure_membership_grant(conn, org_hbr, br_hbr_west, own_hbr_acct, "OWNER", "own_hbr")
            _ensure_membership_grant(
                conn, org_hbr, br_hbr_east, rec_hbr_acct, "RECEPTION", "rec_hbr"
            )

            # 4. Ten verified practitioners, accounts, engagements, templates, and sessions
            eng_map: dict[tuple[UUID, str], UUID] = {}
            prac_map: dict[str, UUID] = {}
            for idx, (doc_sub, name, auth, reg, mode, fee) in enumerate(DOCTORS, start=1):
                doc_key = f"doctor.{idx:02d}"
                doc_acct = _upsert_account(conn, doc_key, CLINIC_ISSUER, doc_sub)
                pid = _uid(f"prac:{doc_key}")
                prac_map[doc_key] = pid
                conn.execute(
                    text(
                        """
                        INSERT INTO practitioners (
                            id, display_name, registration_authority, registration_number,
                            verification_status, linked_account_id, version
                        ) VALUES (:id, :name, :auth, :reg, 'VERIFIED', :acct, 1)
                        ON CONFLICT (registration_authority, registration_number) DO NOTHING
                        """
                    ),
                    {"id": pid, "name": name, "auth": auth, "reg": reg, "acct": doc_acct},
                )

                # doctor.01 visits both Sunrise and Harbor; 02..06 Sunrise; 07..10 Harbor
                targets: list[tuple[UUID, UUID]] = []
                if idx == 1:
                    targets = [(org_sun, br_sun_main), (org_hbr, br_hbr_east)]
                elif idx <= 6:
                    b = br_sun_main if idx % 2 == 0 else br_sun_north
                    targets = [(org_sun, b)]
                else:
                    b = br_hbr_east if idx % 2 == 0 else br_hbr_west
                    targets = [(org_hbr, b)]

                for oid, bid in targets:
                    conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                    _ensure_membership_grant(conn, oid, bid, doc_acct, "DOCTOR", f"{doc_key}:{oid}")
                    eid = _uid(f"eng:{doc_key}:{oid}")
                    eng_map[(oid, doc_key)] = eid
                    conn.execute(
                        text(
                            """
                            INSERT INTO practitioner_engagements (
                                id, org_id, practitioner_id, fee_paise,
                                default_mode, status, version
                            ) VALUES (:id, :o, :p, :fee, :mode, 'ACTIVE', 1)
                            ON CONFLICT (org_id, practitioner_id) DO NOTHING
                            """
                        ),
                        {"id": eid, "o": oid, "p": pid, "fee": fee, "mode": mode},
                    )
                    conn.execute(
                        text(
                            """
                            INSERT INTO engagement_branch_assignments (
                                id, org_id, engagement_id, branch_id
                            ) VALUES (:id, :o, :e, :b)
                            ON CONFLICT (engagement_id, branch_id) DO NOTHING
                            """
                        ),
                        {"id": _uid(f"eba:{eid}:{bid}"), "o": oid, "e": eid, "b": bid},
                    )

            # 5. Recurring templates + dated sessions relative to today (Asia/Kolkata)
            def _seed_template(
                oid: UUID,
                bid: UUID,
                eid: UUID,
                key: str,
                weekday: int,
                st: str,
                et: str,
                mode: str,
                cap: int,
                sm: int | None,
            ) -> UUID:
                tid = _uid(f"tmpl:{key}")
                conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                conn.execute(
                    text(
                        """
                        INSERT INTO schedule_templates (
                            id, org_id, branch_id, engagement_id, weekday,
                            start_time_local, end_time_local, breaks_json,
                            mode, capacity, slot_minutes, revision, status
                        ) VALUES (
                            :id, :o, :b, :e, :wd, :st, :et, '[]'::jsonb,
                            :mode, :cap, :sm, 1, 'ACTIVE'
                        )
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    {
                        "id": tid,
                        "o": oid,
                        "b": bid,
                        "e": eid,
                        "wd": weekday,
                        "st": st,
                        "et": et,
                        "mode": mode,
                        "cap": cap,
                        "sm": sm,
                    },
                )
                return tid

            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_sun)})
            t_d01_sun = _seed_template(
                org_sun,
                br_sun_main,
                eng_map[(org_sun, "doctor.01")],
                "d01-sun",
                today.weekday(),
                "09:00",
                "12:00",
                "SLOT",
                12,
                15,
            )
            t_d02_sun = _seed_template(
                org_sun,
                br_sun_main,
                eng_map[(org_sun, "doctor.02")],
                "d02-sun",
                today.weekday(),
                "17:00",
                "20:00",
                "TOKEN",
                20,
                None,
            )
            for offset in (0, 1, 2):
                day = today + timedelta(days=offset)
                _insert_session_with_places(
                    conn,
                    key=f"d01-sun-{day.isoformat()}",
                    org_id=org_sun,
                    branch_id=br_sun_main,
                    engagement_id=eng_map[(org_sun, "doctor.01")],
                    practitioner_id=prac_map["doctor.01"],
                    template_id=t_d01_sun if offset == 0 else None,
                    service_day=day,
                    start_t=time(9, 0),
                    end_t=time(10, 0),
                    break_pair=(time(9, 20), time(9, 30)),
                    mode="SLOT",
                    capacity=10,
                    slot_minutes=15,
                    status="PAUSED" if offset == 2 else "OPEN",
                )
                _insert_session_with_places(
                    conn,
                    key=f"d02-sun-{day.isoformat()}",
                    org_id=org_sun,
                    branch_id=br_sun_main,
                    engagement_id=eng_map[(org_sun, "doctor.02")],
                    practitioner_id=prac_map["doctor.02"],
                    template_id=t_d02_sun if offset == 0 else None,
                    service_day=day,
                    start_t=time(17, 0),
                    end_t=time(20, 0),
                    break_pair=None,
                    mode="TOKEN",
                    capacity=20,
                    slot_minutes=None,
                )

            # Leave matching doctor.01 paused session at today+2
            leave_day = today + timedelta(days=2)
            conn.execute(
                text(
                    """
                    INSERT INTO practitioner_leaves (
                        id, org_id, branch_id, practitioner_id, starts_at, ends_at, reason
                    ) VALUES (:id, :o, :b, :p, :st, :et, 'Scheduled conference (demo)')
                    ON CONFLICT (id) DO NOTHING
                    """
                ),
                {
                    "id": _uid(f"leave:d01-sun:{leave_day.isoformat()}"),
                    "o": org_sun,
                    "b": br_sun_main,
                    "p": prac_map["doctor.01"],
                    "st": datetime.combine(leave_day, time(8, 30), tzinfo=TZ),
                    "et": datetime.combine(leave_day, time(11, 0), tzinfo=TZ),
                },
            )

            # Non-overlapping afternoon session for visiting doctor.01 at Harbor!
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_hbr)})
            t_d01_hbr = _seed_template(
                org_hbr,
                br_hbr_east,
                eng_map[(org_hbr, "doctor.01")],
                "d01-hbr",
                today.weekday(),
                "15:00",
                "17:00",
                "SLOT",
                8,
                15,
            )
            t_d07_hbr = _seed_template(
                org_hbr,
                br_hbr_west,
                eng_map[(org_hbr, "doctor.07")],
                "d07-hbr",
                today.weekday(),
                "18:00",
                "20:00",
                "TOKEN",
                15,
                None,
            )
            for offset in (0, 1):
                day = today + timedelta(days=offset)
                _insert_session_with_places(
                    conn,
                    key=f"d01-hbr-{day.isoformat()}",
                    org_id=org_hbr,
                    branch_id=br_hbr_east,
                    engagement_id=eng_map[(org_hbr, "doctor.01")],
                    practitioner_id=prac_map["doctor.01"],
                    template_id=t_d01_hbr if offset == 0 else None,
                    service_day=day,
                    start_t=time(15, 0),
                    end_t=time(16, 0),
                    break_pair=(time(15, 20), time(15, 30)),
                    mode="SLOT",
                    capacity=8,
                    slot_minutes=15,
                )
                _insert_session_with_places(
                    conn,
                    key=f"d07-hbr-{day.isoformat()}",
                    org_id=org_hbr,
                    branch_id=br_hbr_west,
                    engagement_id=eng_map[(org_hbr, "doctor.07")],
                    practitioner_id=prac_map["doctor.07"],
                    template_id=t_d07_hbr if offset == 0 else None,
                    service_day=day,
                    start_t=time(18, 0),
                    end_t=time(20, 0),
                    break_pair=None,
                    mode="TOKEN",
                    capacity=15,
                    slot_minutes=None,
                )

            # The first four prefixes and 14 patients in each are legacy interactive fixtures.
            patient_groups = [
                (org_sun, br_sun_main, "SM", 14),
                (org_sun, br_sun_north, "SN", 14),
                (org_hbr, br_hbr_east, "HE", 14),
                (org_hbr, br_hbr_west, "HW", 14),
            ]
            extra = _scale_clinics(conn, today)
            patient_groups.extend(extra)
            receptionist_ids: set[UUID] = set()
            for index, (oid, bid, prefix, _) in enumerate(patient_groups):
                conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                # Legacy desks 0 and 2 already have an interactive receptionist.
                for shift in range(1 if index in (0, 2) else 0, 2 if index % 2 == 0 else 1):
                    key = f"scale:reception:{prefix}:{shift}"
                    account = _upsert_account(conn, key, CLINIC_ISSUER, str(_uid("sub:" + key)))
                    _ensure_membership_grant(conn, oid, bid, account, "RECEPTION", key)
                    receptionist_ids.add(account)
            fixture_patients = 0
            receptionists: set[UUID] = set()
            covered = 0
            receptionist_ids.update([rec_sun_acct, rec_hbr_acct])
            for oid, bid, prefix, count in patient_groups:
                conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                rows = []
                grants = conn.execute(
                    text("""
                    SELECT g.role,m.account_id FROM branch_grants g
                    JOIN memberships m ON g.membership_id=m.id AND g.org_id=m.org_id
                    WHERE g.org_id=:o AND g.branch_id=:b
                    AND g.status='ACTIVE' AND m.status='ACTIVE'
                """),
                    {"o": oid, "b": bid},
                ).all()
                if {"OWNER", "RECEPTION", "DOCTOR"}.issubset({r.role for r in grants}):
                    covered += 1
                receptionists.update(
                    r.account_id
                    for r in grants
                    if r.role == "RECEPTION" and r.account_id in receptionist_ids
                )
                for i in range(1, 101):
                    pid = _uid(f"patient:{prefix}:{i:03d}")
                    local_ref = f"PT-{prefix}{i:04d}"
                    name = f"Patient Demo {prefix}-{i:02d}"
                    if i > count:
                        name = f"{FIRST[(i-1)%10]} {LAST[(i-1)//10]} (Demo)"
                    phone: str | None
                    reason: str | None
                    if i > count:
                        family = i - 1 if i % 10 == 2 else i
                        phone = (
                            None
                            if i % 17 == 0
                            else f"000{ord(prefix[0]):02d}{ord(prefix[1]):02d}{family:03d}"
                        )
                        reason = "No mobile (demo)" if phone is None else None
                    elif i in (1, 2):
                        # Shared family phone (never merged!).
                        phone = f"90000{ord(prefix[0]):02d}001"[:10]
                        reason = None
                    elif i == 14:
                        phone = None
                        reason = "Walk-in without phone (demo)"
                    else:
                        phone = f"91000{ord(prefix[0]):02d}{i:03d}"[:10]
                        reason = None
                    birth_year = 1965 + (i * 3) % 50
                    rows.append(
                        {
                            "id": pid,
                            "o": oid,
                            "b": bid,
                            "ref": local_ref,
                            "name": name,
                            "ph": phone,
                            "rsn": reason,
                            "by": birth_year,
                        },
                    )
                conn.execute(
                    text(
                        """
                            INSERT INTO patients (
                                id, org_id, branch_id, local_ref, display_name,
                                phone_normalized, no_phone_reason, birth_year, version
                            ) VALUES (:id, :o, :b, :ref, :name, :ph, :rsn, :by, 1)
                            ON CONFLICT (org_id, branch_id, local_ref) DO NOTHING
                            """
                    ),
                    rows,
                )

                fixture_patients += int(
                    conn.execute(
                        text("""
                    SELECT count(*) FROM patients WHERE org_id=:o AND branch_id=:b AND id=ANY(:ids)
                """),
                        {"o": oid, "b": bid, "ids": [r["id"] for r in rows]},
                    ).scalar_one()
                )
            # Summary counts across all seeded organizations
            counts: dict[str, int] = {}
            counts["organizations"] = int(
                conn.execute(text("SELECT count(*) FROM organizations")).scalar_one()
            )
            counts["branches"] = int(
                conn.execute(text("SELECT count(*) FROM branches")).scalar_one()
            )
            counts["platform_operators"] = int(
                conn.execute(text("SELECT count(*) FROM platform_operators")).scalar_one()
            )
            counts["practitioners_verified"] = int(
                conn.execute(
                    text("SELECT count(*) FROM practitioners WHERE verification_status='VERIFIED'")
                ).scalar_one()
            )
            for tbl in ("patients", "dated_sessions", "schedule_templates", "practitioner_leaves"):
                total = 0
                for oid in sorted({group[0] for group in patient_groups}):
                    conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                    total += int(conn.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one())
                counts[tbl] = total
            counts["fixture_receptionists"] = len(receptionists)
            counts["fixture_patients"] = fixture_patients
            counts["branches_with_all_roles"] = covered
            return counts
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed synthetic local dev data into clinic_dev.")
    parser.add_argument(
        "--confirm-dev",
        action="store_true",
        help="Required safety flag confirming target is local clinic_dev only.",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get(
            "MIGRATION_DATABASE_URL",
            "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5432/clinic_dev",
        ),
    )
    args = parser.parse_args()
    if not args.confirm_dev:
        sys.exit("REFUSED: pass --confirm-dev to seed local clinic_dev database.")
    summary = seed(args.database_url)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
