"""Database lock ordering, bounded timeouts, and retry helpers (C02, C06)."""

from collections.abc import Callable
from random import uniform
from time import monotonic, sleep
from typing import TypeVar
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

T = TypeVar("T")

LOCK_TIMEOUT_MS = 400
STATEMENT_TIMEOUT_MS = 1500
MAX_RETRY_ATTEMPTS = 3
RETRYABLE_SQLSTATES = frozenset({"40P01", "40001", "55P03"})


def apply_tx_timeouts(db: Session) -> None:
    """Apply bounded lock and statement timeouts local to the current transaction (C06)."""
    db.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_MS}ms'"))
    db.execute(text(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'"))


def sort_uuids(ids: list[UUID]) -> list[UUID]:
    """Sort UUIDs deterministically by immutable byte representation (C02)."""
    return sorted(set(ids), key=lambda u: u.bytes)


def run_with_retry(
    db: Session,
    fn: Callable[[], T],
    *,
    budget_seconds: float = 5.0,
) -> T:
    """Execute a transactional callback with bounded retries on 40P01/40001/55P03 (C06)."""
    deadline = monotonic() + budget_seconds
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRY_ATTEMPTS):
        try:
            apply_tx_timeouts(db)
            return fn()
        except OperationalError as exc:
            db.rollback()
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            if sqlstate not in RETRYABLE_SQLSTATES or attempt == MAX_RETRY_ATTEMPTS - 1:
                raise
            last_exc = exc
            wait_s = uniform(0.025, 0.075) if attempt == 0 else uniform(0.075, 0.200)
            if monotonic() + wait_s >= deadline:
                raise
            sleep(wait_s)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Retry loop exited unexpectedly")
