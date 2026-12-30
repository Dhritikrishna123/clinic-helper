"""Invalidate sessions issued before LD10 or a change of local Keycloak stores."""

import psycopg
from seed_demo import CLINIC_ISSUER, PLATFORM_ISSUER

if __name__ == "__main__":
    with psycopg.connect(
        host="127.0.0.1",
        port=5432,
        dbname="clinic_dev",
        user="clinic_migrator",
        password="local_dev_only",
    ) as db:
        db.execute(
            """
            UPDATE login_sessions s SET revoked_at=clock_timestamp()
            FROM accounts a WHERE s.account_id=a.id AND s.revoked_at IS NULL
            AND a.issuer IN (%s, %s)
        """,
            (CLINIC_ISSUER, PLATFORM_ISSUER),
        )
