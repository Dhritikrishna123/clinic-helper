"""Integration tests for M0-05: RLS enforcement and pooled connection isolation (T10)."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError


@pytest.mark.integration
@pytest.mark.security
def test_t10_pooled_reuse_fails_closed_without_scope() -> None:
    """T10 / IDN20 / S04: clinic_app sees zero scoped rows without SET LOCAL app.org_id,
    cannot write mismatched org rows, and loses context after ROLLBACK."""
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."

    org_east = uuid4()
    org_west = uuid4()
    acct_east = uuid4()
    acct_west = uuid4()
    mem_east = uuid4()
    mem_west = uuid4()

    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)
    app_engine = create_engine(app_url, pool_size=1, max_overflow=0, pool_pre_ping=True)

    try:
        # Seed two isolated organizations via migrator (bypassing app role setup).
        with migrator_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject) VALUES "
                    "(:a1, 'https://idp.test.example', :s1), "
                    "(:a2, 'https://idp.test.example', :s2)"
                ),
                {
                    "a1": acct_east,
                    "s1": f"sub_{acct_east.hex}",
                    "a2": acct_west,
                    "s2": f"sub_{acct_west.hex}",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO organizations (id, display_name, timezone) VALUES "
                    "(:o1, 'East', 'Asia/Kolkata'), "
                    "(:o2, 'West', 'Asia/Kolkata')"
                ),
                {"o1": org_east, "o2": org_west},
            )
            conn.execute(
                text("SELECT set_config('app.org_id', :o1, true)"),
                {"o1": str(org_east)},
            )
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m1, :o1, :a1)"),
                {"m1": mem_east, "o1": org_east, "a1": acct_east},
            )
            conn.execute(
                text("SELECT set_config('app.org_id', :o2, true)"),
                {"o2": str(org_west)},
            )
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m2, :o2, :a2)"),
                {"m2": mem_west, "o2": org_west, "a2": acct_west},
            )

        # 1. Without scope, clinic_app sees zero memberships (fail closed).
        with app_engine.begin() as conn:
            count = conn.execute(text("SELECT count(*) FROM memberships")).scalar_one()
            assert count == 0

        # 2. Scoped to East, clinic_app sees only East, and rollback clears scope on pool reuse.
        with app_engine.connect() as conn:
            trans = conn.begin()
            conn.execute(text("SELECT set_config('app.org_id', :o1, true)"), {"o1": str(org_east)})
            visible = conn.execute(text("SELECT id FROM memberships")).scalars().all()
            assert visible == [mem_east]
            trans.rollback()

        # Next checkout on the same pooled connection has NO leaked scope.
        with app_engine.begin() as conn:
            count_after = conn.execute(text("SELECT count(*) FROM memberships")).scalar_one()
            assert count_after == 0

        # 3. Scoped to East, writing a West membership is rejected by RLS WITH CHECK.
        with app_engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.org_id', :o1, true)"), {"o1": str(org_east)})
            with pytest.raises(ProgrammingError):
                conn.execute(
                    text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o2, :a2)"),
                    {"m": uuid4(), "o2": org_west, "a2": acct_east},
                )
    finally:
        with migrator_engine.begin() as conn:
            for oid in (org_east, org_west):
                conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": oid})
            conn.execute(
                text("DELETE FROM organizations WHERE id IN (:o1, :o2)"),
                {"o1": org_east, "o2": org_west},
            )
            conn.execute(
                text("DELETE FROM accounts WHERE id IN (:a1, :a2)"),
                {"a1": acct_east, "a2": acct_west},
            )
        app_engine.dispose()
        migrator_engine.dispose()
