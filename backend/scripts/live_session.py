"""LD12 fixtures. Change only a real synthetic login on the fixed local database."""

import re
import sys

import psycopg
from seed_demo import CLINIC_ISSUER, OP_SUB, PLATFORM_ISSUER, RECEP_SUNRISE_SUB


def main() -> None:
    digest = sys.stdin.read().strip()
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Expected a session digest")
    action = sys.argv[1]
    with psycopg.connect(
        host="127.0.0.1",
        port=5432,
        dbname="clinic_dev",
        user="clinic_migrator",
        password="local_dev_only",
    ) as db:
        if action == "expire":
            result = db.execute(
                """
                UPDATE login_sessions s SET idle_expires_at=clock_timestamp()-interval '1 second'
                FROM accounts a WHERE a.id=s.account_id AND s.session_digest=%s
                AND a.issuer=%s AND a.subject=%s AND s.revoked_at IS NULL
            """,
                (digest, PLATFORM_ISSUER, OP_SUB),
            )
        elif action == "revoke":
            db.execute(
                """
                SELECT set_config('app.org_id',active_org_id::text,true)
                FROM login_sessions WHERE session_digest=%s
            """,
                (digest,),
            )
            result = db.execute(
                """
                UPDATE memberships m SET revocation_epoch=m.revocation_epoch+1
                FROM login_sessions s JOIN accounts a ON a.id=s.account_id
                WHERE s.session_digest=%s AND a.issuer=%s AND a.subject=%s
                AND m.account_id=s.account_id AND m.org_id=s.active_org_id
                AND s.revoked_at IS NULL AND m.revocation_epoch=s.membership_revocation_epoch
            """,
                (digest, CLINIC_ISSUER, RECEP_SUNRISE_SUB),
            )
        else:
            raise ValueError("Unknown fixture")
        if result.rowcount != 1:
            raise RuntimeError("Expected one synthetic target")


if __name__ == "__main__":
    main()
