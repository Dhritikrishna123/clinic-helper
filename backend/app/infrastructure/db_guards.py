"""Database lock ordering, bounded timeouts, and retry helpers (C02, C06)."""

from collections.abc import Callable
from random import uniform
from time import monotonic, sleep
from typing import TypeVar
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.identity.service import AuthenticatedContext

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
    pool_reserve: float = 0.0,
) -> T:
    """Execute a transactional callback with bounded retries on 40P01/40001/55P03 (C06)."""
    deadline = monotonic() + budget_seconds
    for attempt in range(MAX_RETRY_ATTEMPTS):
        try:
            if pool_reserve:
                if deadline - monotonic() <= pool_reserve:
                    raise AppError("RESOURCE_BUSY", "unavailable", 503)
                db.info["attempt_started"] = monotonic()
            apply_tx_timeouts(db)
            return fn()
        except AppError:
            db.rollback()
            raise
        except DBAPIError as exc:
            sqlstate = getattr(exc.orig, "sqlstate", None)
            if exc.connection_invalidated or sqlstate is None or str(sqlstate).startswith("08"):
                # A transport failure may reach us after COMMIT. Never replay here.
                db.invalidate()
                raise AppError("OUTCOME_UNKNOWN", "unavailable", 503) from exc
            db.rollback()
            if sqlstate not in RETRYABLE_SQLSTATES and sqlstate != "57014":
                raise
            wait_s = uniform(0.025, 0.075) if attempt == 0 else uniform(0.075, 0.2)
            if (
                attempt + 1 == MAX_RETRY_ATTEMPTS
                or monotonic() + wait_s >= deadline
                or sqlstate == "57014"
            ):
                raise AppError("RESOURCE_BUSY", "unavailable", 503) from exc
            sleep(wait_s)
    raise AppError("RESOURCE_BUSY", "unavailable", 503)


def guard_write(
    db: Session,
    ctx: AuthenticatedContext,
    operation: str,
    org: UUID | None = None,
    branch: UUID | None = None,
    targets: list[UUID] | None = None,
    expected_role: str | None = None,
) -> None:
    """Re-read live grants on each retry, before touching receipts."""
    params = {
        "a": ctx.account_id,
        "s": ctx.session_id,
        "v": ctx.scope_version,
        "o": org,
        "realm": ctx.realm,
        "strength": ctx.mfa_strength,
    }
    db.execute(text("SELECT id FROM accounts WHERE id=:a FOR SHARE"), params)
    if operation == "invitation.accept":
        # This command rotates the session, so acquire the strongest mode once.
        db.execute(text("SELECT id FROM login_sessions WHERE id=:s FOR UPDATE"), params)
    live = db.execute(
        text("""
        SELECT s.mfa_verified_at,s.membership_revocation_epoch
        FROM login_sessions s JOIN accounts a ON a.id=s.account_id
        WHERE s.id=:s AND a.id=:a AND s.scope_version=:v AND s.realm=:realm
          AND s.mfa_strength=:strength AND a.status='ACTIVE' AND s.revoked_at IS NULL
          AND s.account_revocation_epoch=a.revocation_epoch
          AND least(s.idle_expires_at,s.absolute_expires_at)>clock_timestamp()
        FOR SHARE OF s
    """),
        params,
    ).fetchone()
    if not live:
        raise AppError("SESSION_REVOKED", "authentication", 401)
    if org is not None:
        db.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(org)})
        lock = (
            "UPDATE"
            if operation in {"member.revoke", "branch.create", "payment.settings"}
            else "SHARE"
        )
        enabled = db.execute(
            text("SELECT appointments_enabled FROM organizations " "WHERE id=:o FOR " + lock),
            params,
        ).scalar_one_or_none()
        if enabled is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        if not enabled and not operation.startswith(("invitation.", "member.")):
            raise AppError("FEATURE_DISABLED", "authorization", 403)
    if ctx.realm == "platform" and not db.scalar(
        text("SELECT 1 FROM platform_operators WHERE account_id=:a AND status='ACTIVE'"), params
    ):
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
    if (
        operation in {"invitation.issue", "invitation.revoke", "branch.create"}
        or operation
        in {
            "payment.settings",
            "payment.approve",
            "payment.reject",
            "payment.claim",
            "payment.reverse",
            "payment.uncertain",
            "payment.resume",
        }
        or ctx.realm == "platform"
    ) and not db.scalar(
        text("SELECT :stamp >= clock_timestamp()-interval '5 minutes'"),
        {"stamp": live.mfa_verified_at},
    ):
        raise AppError("STEP_UP_REQUIRED", "authorization", 403)
    if branch is None:
        return
    queue = operation in {"queue.read", "queue.action", "session.status"}
    desk_command = (
        queue
        or operation.startswith("payment.")
        or operation
        in {
            "patient.create",
            "patient.visits",
            "appointment.create",
            "appointment.cancel",
            "appointment.move",
        }
    )
    if desk_command:
        membership = db.execute(
            text("""
            SELECT revocation_epoch FROM memberships
            WHERE org_id=:o AND account_id=:a AND status='ACTIVE' FOR SHARE
        """),
            params,
        ).one_or_none()
        if membership is None or (
            live.membership_revocation_epoch is not None
            and live.membership_revocation_epoch != membership.revocation_epoch
        ):
            raise AppError("SESSION_REVOKED", "authentication", 401)
    for bid in sort_uuids([branch, *(targets or [])]):
        role = db.scalar(
            text("""
          SELECT g.role FROM memberships m
          JOIN branch_grants g ON g.membership_id=m.id AND g.org_id=m.org_id
          JOIN branches b ON b.id=g.branch_id AND b.org_id=g.org_id
          WHERE m.org_id=:o AND m.account_id=:a AND b.id=:b
            AND m.status='ACTIVE' AND b.status='ACTIVE' AND g.status='ACTIVE'
          FOR SHARE OF b,g,m
        """),
            {**params, "b": bid},
        )
        if desk_command and not db.scalar(
            text("""
            SELECT 1 FROM login_sessions WHERE id=:s AND active_org_id=:o
              AND active_branch_id=:b
              AND least(idle_expires_at,absolute_expires_at)>clock_timestamp()
        """),
            {**params, "b": bid},
        ):
            raise AppError("SESSION_REVOKED", "authentication", 401)
        if (
            queue or operation == "patient.visits" or operation.startswith("payment.")
        ) and role != expected_role:
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        if queue and role == "DOCTOR":
            continue
        if role == "OWNER" and ctx.mfa_strength == "phishing_resistant":
            continue
        if role == "RECEPTION" and desk_command:
            continue
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
