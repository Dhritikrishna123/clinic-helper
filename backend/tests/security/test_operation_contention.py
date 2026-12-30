"""T03a. Competing PostgreSQL transactions, independent runtime sessions."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.infrastructure.db_guards import run_with_retry


@pytest.mark.integration
def test_t03a_cycle_restarts_after_rollback() -> None:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    first, second = uuid4(), uuid4()
    meet = Barrier(2, timeout=10)

    def worker(order: tuple[int, int]) -> list[int]:
        attempts: list[int] = []
        with Session(engine) as db:

            def command() -> None:
                attempts.append(db.scalar(text("SELECT txid_current()")))
                # Deliberately invert two test-only locks once. Production always sorts.
                locks = order if len(attempts) == 1 else tuple(sorted(order))
                for i, lock in enumerate(locks):
                    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock})
                    if i == 0 and len(attempts) == 1:
                        meet.wait()
                db.commit()

            run_with_retry(db, command)
        return attempts

    try:
        keys = (first.int >> 65, second.int >> 65)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, [keys, keys[::-1]]))
        assert max(map(len, results)) >= 2
        for attempts in results:
            assert len(attempts) == len(set(attempts)) <= 3
        with engine.connect() as conn:
            for key in keys:
                assert conn.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": key})
    finally:
        engine.dispose()
