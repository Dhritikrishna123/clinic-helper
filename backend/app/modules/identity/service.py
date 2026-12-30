"""Identity, session lifecycle, callback verification, and branch context service."""

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.keycloak import configured_client
from app.infrastructure.oidc import OidcProviderAdapter
from app.modules.identity.schemas import (
    BranchProjection,
    ContextResponse,
    MfaStrength,
    Realm,
    Role,
)
from app.modules.identity.security import (
    ABSOLUTE_TIMEOUT_HOURS,
    AUTH_ATTEMPT_TTL_SECONDS,
    IDLE_TIMEOUT_MINUTES,
    constant_time_equals,
    generate_opaque_token,
    make_pkce_challenge,
    sha256_hex,
)
from app.modules.operations.audit import record_audit_event


@dataclass(frozen=True)
class AuthenticatedContext:
    session_id: UUID
    account_id: UUID
    realm: Realm
    active_org_id: UUID | None
    active_branch_id: UUID | None
    scope_version: int
    mfa_strength: MfaStrength
    mfa_verified_at: datetime
    csrf_token_digest: str
    idle_expires_at: datetime
    absolute_expires_at: datetime


@dataclass(frozen=True)
class IssuedSession:
    raw_session_token: str
    raw_csrf_token: str
    context: AuthenticatedContext


def _parse_uuid_or_none(raw: str) -> UUID | None:
    try:
        return UUID(raw)
    except ValueError:
        return None


def _utcnow() -> datetime:
    return datetime.now(tz=UTC)


def csrf_for(token: str, version: int) -> str:
    return hmac.digest(token.encode(), f"csrf:{version}".encode(), "sha256").hex()


def require_owner_mfa(strength: str, role: str) -> None:
    if role == "OWNER" and strength != "phishing_resistant":
        raise AppError("MFA_STRENGTH_INSUFFICIENT", "authorization", 403)


def initiate_login(
    db: Session,
    *,
    realm: Realm,
    redirect_uri: str,
) -> tuple[str, str, str, str]:
    """Create a single-use OIDC PKCE login attempt and return (state, nonce, challenge, cookie)."""
    state = generate_opaque_token(32)
    nonce = generate_opaque_token(32)
    code_verifier = generate_opaque_token(48)
    auth_cookie = generate_opaque_token(32)
    challenge = make_pkce_challenge(code_verifier)
    expires_at = _utcnow() + timedelta(seconds=AUTH_ATTEMPT_TTL_SECONDS)

    db.execute(
        text(
            """
            INSERT INTO auth_attempts (
                id, state_digest, cookie_digest, nonce, code_verifier,
                realm, redirect_uri, expires_at
            ) VALUES (
                :id, :state_digest, :cookie_digest, :nonce, :code_verifier,
                :realm, :redirect_uri, :expires_at
            )
            """
        ),
        {
            "id": uuid4(),
            "state_digest": sha256_hex(state),
            "cookie_digest": sha256_hex(auth_cookie),
            "nonce": nonce,
            "code_verifier": code_verifier,
            "realm": realm,
            "redirect_uri": redirect_uri,
            "expires_at": expires_at,
        },
    )
    db.commit()
    return state, nonce, challenge, auth_cookie


def handle_oidc_callback(
    db: Session,
    *,
    code: str,
    state: str,
    auth_cookie: str | None,
    oidc_adapter: OidcProviderAdapter | None,
) -> IssuedSession:
    """Atomically consume state+cookie, verify ID token, check MFA, and issue server session."""
    if not code or not state or not auth_cookie:
        record_audit_event(
            db,
            action="auth.callback",
            outcome="DENIED",
            reason_code="AUTH_CALLBACK_INVALID",
        )
        db.commit()
        raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)

    state_digest = sha256_hex(state)
    cookie_digest = sha256_hex(auth_cookie)

    attempt = db.execute(
        text(
            """
            UPDATE auth_attempts
            SET used_at = clock_timestamp()
            WHERE state_digest = :state_digest AND cookie_digest = :cookie_digest
              AND used_at IS NULL
              AND expires_at > clock_timestamp()
            RETURNING id, cookie_digest, nonce, code_verifier, realm, redirect_uri
            """
        ),
        {"state_digest": state_digest, "cookie_digest": cookie_digest},
    ).fetchone()

    if attempt is None or not constant_time_equals(str(attempt.cookie_digest), cookie_digest):
        record_audit_event(
            db,
            action="auth.callback",
            outcome="DENIED",
            reason_code="AUTH_CALLBACK_INVALID",
        )
        db.commit()
        raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)

    realm = cast(Realm, attempt.realm)
    db.info["login_realm"] = realm
    db.commit()  # Release the one-time attempt lock before contacting the issuer.
    try:
        provider = oidc_adapter or configured_client(realm)
        verified = provider.exchange_and_verify(
            code=code,
            code_verifier=str(attempt.code_verifier),
            redirect_uri=str(attempt.redirect_uri),
            expected_nonce=str(attempt.nonce),
        )
    except AppError as exc:
        record_audit_event(
            db,
            action="auth.callback",
            outcome="DENIED",
            realm=realm,
            reason_code=exc.code,
        )
        db.commit()
        raise

    # S01: Platform operators strictly require phishing-resistant MFA.
    if realm == "platform" and verified.mfa_strength != "phishing_resistant":
        record_audit_event(
            db,
            action="auth.callback",
            outcome="DENIED",
            realm=realm,
            reason_code="MFA_STRENGTH_INSUFFICIENT",
        )
        db.commit()
        raise AppError("MFA_STRENGTH_INSUFFICIENT", "authorization", 403)

    # Strict (issuer, subject) identity lookup — never auto-link by email or phone (S01).
    acct = db.execute(
        text(
            """
            SELECT id, status, revocation_epoch
            FROM accounts
            WHERE issuer = :issuer AND subject = :subject
            """
        ),
        {"issuer": verified.issuer, "subject": verified.subject},
    ).fetchone()

    if acct is None:
        acct_id = uuid4()
        rev_epoch = 0
        db.execute(
            text(
                """
                INSERT INTO accounts (id, issuer, subject, status, revocation_epoch)
                VALUES (:id, :issuer, :subject, 'ACTIVE', 0)
                """
            ),
            {"id": acct_id, "issuer": verified.issuer, "subject": verified.subject},
        )
    else:
        if acct.status != "ACTIVE":
            record_audit_event(
                db,
                action="auth.callback",
                outcome="DENIED",
                actor_account_id=acct.id,
                realm=realm,
                reason_code="ACCOUNT_SUSPENDED",
            )
            db.commit()
            raise AppError("AUTH_REQUIRED", "authentication", 401)
        acct_id = acct.id
        rev_epoch = int(acct.revocation_epoch)

    if realm == "clinic" and verified.mfa_strength != "phishing_resistant":
        db.execute(
            text("SELECT set_config('app.discovery_account', :a, true)"), {"a": str(acct_id)}
        )
        owner = db.scalar(
            text("""
            SELECT 1 FROM memberships m JOIN branch_grants g
              ON g.membership_id=m.id AND g.org_id=m.org_id
            WHERE m.account_id=:a AND m.status='ACTIVE'
              AND g.status='ACTIVE' AND g.role='OWNER'
        """),
            {"a": acct_id},
        )
        db.execute(text("SELECT set_config('app.discovery_account', '', true)"))
        if owner:
            record_audit_event(
                db,
                action="auth.callback",
                outcome="DENIED",
                realm=realm,
                reason_code="MFA_STRENGTH_INSUFFICIENT",
            )
            db.commit()
            raise AppError("MFA_REQUIRED", "authentication", 401)

    now = _utcnow()
    raw_session_token = generate_opaque_token(32)
    raw_csrf_token = csrf_for(raw_session_token, 1)
    session_id = uuid4()
    idle_expires_at = now + timedelta(minutes=IDLE_TIMEOUT_MINUTES)
    absolute_expires_at = now + timedelta(hours=ABSOLUTE_TIMEOUT_HOURS)
    mfa_strength = cast(MfaStrength, verified.mfa_strength)

    db.execute(
        text(
            """
            INSERT INTO login_sessions (
                id, session_digest, account_id, realm,
                active_org_id, active_branch_id, scope_version,
                account_revocation_epoch, membership_revocation_epoch,
                mfa_strength, mfa_verified_at, csrf_token_digest,
                last_user_activity_at, idle_expires_at, absolute_expires_at
            ) VALUES (
                :id, :session_digest, :account_id, :realm,
                NULL, NULL, 1,
                :account_revocation_epoch, NULL,
                :mfa_strength, :mfa_verified_at, :csrf_token_digest,
                :now, :idle_expires_at, :absolute_expires_at
            )
            """
        ),
        {
            "id": session_id,
            "session_digest": sha256_hex(raw_session_token),
            "account_id": acct_id,
            "realm": realm,
            "account_revocation_epoch": rev_epoch,
            "mfa_strength": mfa_strength,
            "mfa_verified_at": verified.mfa_verified_at,
            "csrf_token_digest": sha256_hex(raw_csrf_token),
            "now": now,
            "idle_expires_at": idle_expires_at,
            "absolute_expires_at": absolute_expires_at,
        },
    )
    record_audit_event(
        db,
        action="session.created",
        outcome="ALLOWED",
        actor_account_id=acct_id,
        realm=realm,
        object_type="login_session",
        object_id=str(session_id),
    )
    db.commit()

    return IssuedSession(
        raw_session_token=raw_session_token,
        raw_csrf_token=raw_csrf_token,
        context=AuthenticatedContext(
            session_id=session_id,
            account_id=acct_id,
            realm=realm,
            active_org_id=None,
            active_branch_id=None,
            scope_version=1,
            mfa_strength=mfa_strength,
            mfa_verified_at=verified.mfa_verified_at,
            csrf_token_digest=sha256_hex(raw_csrf_token),
            idle_expires_at=idle_expires_at,
            absolute_expires_at=absolute_expires_at,
        ),
    )


def resolve_authenticated_session(
    db: Session,
    *,
    raw_session_token: str | None,
    touch_activity: bool = False,
) -> AuthenticatedContext:
    """Validate opaque server session on every request. Polling never extends idle time."""
    if not raw_session_token:
        raise AppError("AUTH_REQUIRED", "authentication", 401)

    digest = sha256_hex(raw_session_token)
    row = db.execute(
        text(
            """
            SELECT
                s.id, s.account_id, s.realm, s.active_org_id, s.active_branch_id,
                s.scope_version, s.account_revocation_epoch, s.membership_revocation_epoch,
                s.mfa_strength, s.mfa_verified_at, s.csrf_token_digest,
                s.idle_expires_at, s.absolute_expires_at, s.revoked_at,
                a.status AS account_status, a.revocation_epoch AS current_account_epoch
            FROM login_sessions s
            JOIN accounts a ON a.id = s.account_id
            WHERE s.session_digest = :digest
            """
        ),
        {"digest": digest},
    ).fetchone()

    if row is None:
        raise AppError("AUTH_REQUIRED", "authentication", 401)

    now = _utcnow()
    if (
        row.revoked_at is not None
        or row.account_status != "ACTIVE"
        or int(row.account_revocation_epoch) != int(row.current_account_epoch)
    ):
        raise AppError("SESSION_REVOKED", "authentication", 401)

    if row.idle_expires_at <= now or row.absolute_expires_at <= now:
        raise AppError("SESSION_EXPIRED", "authentication", 401)

    active_org_id: UUID | None = row.active_org_id
    active_branch_id: UUID | None = row.active_branch_id

    if active_org_id is not None:
        db.execute(
            text("SELECT set_config('app.org_id', :org_id, true)"),
            {"org_id": str(active_org_id)},
        )
        mem = db.execute(
            text(
                """
                SELECT b.status AS branch_status, bg.role, m.id, m.status, m.revocation_epoch,
                       bg.status AS grant_status
                FROM memberships m
                LEFT JOIN branch_grants bg
                  ON bg.membership_id = m.id
                 AND bg.org_id = m.org_id
                 AND bg.branch_id = :branch_id
                LEFT JOIN branches b ON b.id = bg.branch_id AND b.org_id = m.org_id
                WHERE m.org_id = :org_id
                  AND m.account_id = :account_id
                """
            ),
            {
                "org_id": active_org_id,
                "branch_id": active_branch_id,
                "account_id": row.account_id,
            },
        ).fetchone()
        if (
            mem is None
            or mem.status != "ACTIVE"
            or mem.grant_status != "ACTIVE"
            or mem.branch_status != "ACTIVE"
            or (
                row.membership_revocation_epoch is not None
                and int(row.membership_revocation_epoch) != int(mem.revocation_epoch)
            )
        ):
            raise AppError("SESSION_REVOKED", "authentication", 401)

        require_owner_mfa(row.mfa_strength, mem.role)

    idle_expires_at: datetime = row.idle_expires_at
    if touch_activity:
        idle_expires_at = min(
            now + timedelta(minutes=IDLE_TIMEOUT_MINUTES),
            row.absolute_expires_at,
        )
        db.execute(
            text(
                """
                UPDATE login_sessions
                SET last_user_activity_at = :now, idle_expires_at = :idle_expires_at
                WHERE id = :id
                """
            ),
            {"id": row.id, "now": now, "idle_expires_at": idle_expires_at},
        )
        db.commit()

    return AuthenticatedContext(
        session_id=row.id,
        account_id=row.account_id,
        realm=cast(Realm, row.realm),
        active_org_id=active_org_id,
        active_branch_id=active_branch_id,
        scope_version=int(row.scope_version),
        mfa_strength=cast(MfaStrength, row.mfa_strength),
        mfa_verified_at=row.mfa_verified_at,
        csrf_token_digest=str(row.csrf_token_digest),
        idle_expires_at=idle_expires_at,
        absolute_expires_at=row.absolute_expires_at,
    )


def verify_csrf(ctx: AuthenticatedContext, csrf_header: str | None) -> None:
    if not csrf_header or not constant_time_equals(ctx.csrf_token_digest, sha256_hex(csrf_header)):
        raise AppError("CSRF_INVALID", "authorization", 403)


def build_context_response(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    csrf_token_value: str = "",
) -> ContextResponse:
    branches: list[BranchProjection] = []
    if ctx.realm == "clinic":
        db.execute(
            text("SELECT set_config('app.discovery_account', :account, true)"),
            {"account": str(ctx.account_id)},
        )
        rows = db.execute(
            text(
                """
                SELECT bg.org_id, bg.branch_id, b.display_name, bg.role
                FROM branch_grants bg
                JOIN memberships m
                  ON m.id = bg.membership_id AND m.org_id = bg.org_id
                JOIN branches b
                  ON b.id = bg.branch_id AND b.org_id = bg.org_id
                WHERE m.account_id = :account_id
                  AND m.status = 'ACTIVE'
                  AND bg.status = 'ACTIVE'
                  AND b.status = 'ACTIVE'
                ORDER BY b.display_name
                """
            ),
            {"account_id": ctx.account_id},
        ).fetchall()
        db.execute(text("SELECT set_config('app.discovery_account', '', true)"))
        for r in rows:
            if r.role == "OWNER" and ctx.mfa_strength != "phishing_resistant":
                continue
            branches.append(
                BranchProjection(
                    orgId=str(r.org_id),
                    branchId=str(r.branch_id),
                    displayName=str(r.display_name),
                    role=cast(Role, r.role),
                )
            )
    recent = None
    if not ctx.active_branch_id and len(branches) > 1:
        last = db.scalar(
            text("""
            SELECT active_branch_id FROM login_sessions
            WHERE account_id=:a AND realm=:r AND active_branch_id IS NOT NULL
            ORDER BY last_user_activity_at DESC, created_at DESC LIMIT 1
        """),
            {"a": ctx.account_id, "r": ctx.realm},
        )
        recent = next((b.branchId for b in branches if b.branchId == str(last)), None)
    permissions: list[str] = []
    if ctx.realm == "platform" and ctx.mfa_strength == "phishing_resistant":
        permissions = list(
            db.scalars(
                text("""
            SELECT capability FROM platform_capabilities c JOIN platform_operators p
              ON p.account_id=c.account_id
            WHERE p.account_id=:a AND p.status='ACTIVE' ORDER BY capability
        """),
                {"a": ctx.account_id},
            )
        )
    return ContextResponse(
        platformCapabilities=permissions,
        recentBranchId=recent,
        accountId=str(ctx.account_id),
        realm=ctx.realm,
        activeOrgId=str(ctx.active_org_id) if ctx.active_org_id else None,
        activeBranchId=str(ctx.active_branch_id) if ctx.active_branch_id else None,
        scopeVersion=ctx.scope_version,
        availableBranches=branches,
        mfaStrength=ctx.mfa_strength,
        mfaVerifiedAt=ctx.mfa_verified_at,
        idleExpiresAt=ctx.idle_expires_at,
        absoluteExpiresAt=ctx.absolute_expires_at,
        csrfToken=csrf_token_value,
    )


def select_context(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    raw_session_token: str,
    branch_id_raw: str,
) -> tuple[ContextResponse, str | None]:
    """Select active (org, branch). Rotates session ID on org switch (D18, S02)."""
    if ctx.realm != "clinic":
        record_audit_event(
            db,
            action="context.select",
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="FORBIDDEN_REALM",
        )
        db.commit()
        raise AppError("FORBIDDEN_REALM", "authorization", 403)

    org_id = _parse_uuid_or_none(org_id_raw)
    branch_id = _parse_uuid_or_none(branch_id_raw)
    if org_id is None or branch_id is None:
        record_audit_event(
            db,
            action="context.select",
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="NOT_FOUND",
        )
        db.commit()
        raise AppError("NOT_FOUND", "not_found", 404)

    db.execute(text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": str(org_id)})
    grant = db.execute(
        text(
            """
            SELECT m.id AS membership_id, m.revocation_epoch, bg.role
            FROM memberships m
            JOIN branch_grants bg
              ON bg.membership_id = m.id AND bg.org_id = m.org_id
            JOIN branches b
              ON b.id = bg.branch_id AND b.org_id = bg.org_id
            WHERE m.org_id = :org_id
              AND m.account_id = :account_id
              AND m.status = 'ACTIVE'
              AND bg.branch_id = :branch_id
              AND bg.status = 'ACTIVE'
              AND b.status = 'ACTIVE'
            """
        ),
        {"org_id": org_id, "branch_id": branch_id, "account_id": ctx.account_id},
    ).fetchone()

    if grant is None:
        record_audit_event(
            db,
            action="context.select",
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            reason_code="NOT_FOUND",
        )
        db.commit()
        raise AppError("NOT_FOUND", "not_found", 404)

    require_owner_mfa(ctx.mfa_strength, grant.role)
    current = db.execute(
        text(
            "SELECT scope_version FROM login_sessions WHERE id = :id "
            "AND revoked_at IS NULL FOR UPDATE"
        ),
        {"id": ctx.session_id},
    ).scalar_one_or_none()
    if current != ctx.scope_version:
        raise AppError("SCOPE_CHANGED", "conflict", 409)
    new_scope_version = ctx.scope_version + 1
    org_changed = ctx.active_org_id != org_id
    new_raw_session: str | None = None

    if org_changed:
        new_raw_session = generate_opaque_token(32)
    new_csrf = csrf_for(new_raw_session or raw_session_token, new_scope_version)
    if org_changed:
        assert new_raw_session is not None
        # S02 / D18: Rotate session ID when switching organizations.
        new_session_id = uuid4()
        now = _utcnow()
        db.execute(
            text("UPDATE login_sessions SET revoked_at = clock_timestamp() WHERE id = :id"),
            {"id": ctx.session_id},
        )
        db.execute(
            text(
                """
                INSERT INTO login_sessions (
                    id, session_digest, account_id, realm,
                    active_org_id, active_branch_id, scope_version,
                    account_revocation_epoch, membership_revocation_epoch,
                    mfa_strength, mfa_verified_at, csrf_token_digest,
                    last_user_activity_at, idle_expires_at, absolute_expires_at
                ) SELECT
                    :new_id, :new_digest, account_id, realm,
                    :org_id, :branch_id, :scope_version,
                    account_revocation_epoch, :mem_epoch,
                    mfa_strength, mfa_verified_at, :csrf_digest,
                    :now, idle_expires_at, absolute_expires_at
                FROM login_sessions WHERE id = :old_id
                """
            ),
            {
                "new_id": new_session_id,
                "new_digest": sha256_hex(new_raw_session),
                "org_id": org_id,
                "branch_id": branch_id,
                "scope_version": new_scope_version,
                "mem_epoch": int(grant.revocation_epoch),
                "csrf_digest": sha256_hex(new_csrf),
                "now": now,
                "old_id": ctx.session_id,
            },
        )
        active_session_id = new_session_id
    else:
        db.execute(
            text(
                """
                UPDATE login_sessions
                SET active_branch_id = :branch_id,
                    scope_version = :scope_version,
                    membership_revocation_epoch = :mem_epoch,
                    csrf_token_digest = :csrf_digest,
                    last_user_activity_at = :now
                WHERE id = :id
                """
            ),
            {
                "id": ctx.session_id,
                "branch_id": branch_id,
                "scope_version": new_scope_version,
                "mem_epoch": int(grant.revocation_epoch),
                "csrf_digest": sha256_hex(new_csrf),
                "now": _utcnow(),
            },
        )
        active_session_id = ctx.session_id

    record_audit_event(
        db,
        action="context.switched",
        outcome="ALLOWED",
        actor_account_id=ctx.account_id,
        realm=ctx.realm,
        org_id=org_id,
        branch_id=branch_id,
        object_type="login_session",
        object_id=str(active_session_id),
    )
    db.commit()

    updated_ctx = AuthenticatedContext(
        session_id=active_session_id,
        account_id=ctx.account_id,
        realm=ctx.realm,
        active_org_id=org_id,
        active_branch_id=branch_id,
        scope_version=new_scope_version,
        mfa_strength=ctx.mfa_strength,
        mfa_verified_at=ctx.mfa_verified_at,
        csrf_token_digest=sha256_hex(new_csrf),
        idle_expires_at=ctx.idle_expires_at,
        absolute_expires_at=ctx.absolute_expires_at,
    )
    return build_context_response(db, updated_ctx, csrf_token_value=new_csrf), new_raw_session


def logout_session(db: Session, *, raw_session_token: str | None) -> None:
    """Revoke server session if present; idempotent by effect."""
    if not raw_session_token:
        return
    row = db.execute(
        text(
            """
            UPDATE login_sessions
            SET revoked_at = clock_timestamp()
            WHERE session_digest = :digest AND revoked_at IS NULL
            RETURNING id, account_id, realm
            """
        ),
        {"digest": sha256_hex(raw_session_token)},
    ).fetchone()
    if row is not None:
        record_audit_event(
            db,
            action="session.logged_out",
            outcome="ALLOWED",
            actor_account_id=row.account_id,
            realm=str(row.realm),
            object_type="login_session",
            object_id=str(row.id),
        )
    db.commit()


def require_branch_role(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    allowed_roles: tuple[Role, ...],
    action: str,
) -> tuple[UUID, UUID, Role]:
    """Enforce realm, scoped membership, branch grant, and no-role-union check (S03)."""
    if ctx.realm != "clinic":
        record_audit_event(
            db,
            action=action,
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="FORBIDDEN_REALM",
        )
        db.commit()
        raise AppError("FORBIDDEN_REALM", "authorization", 403)

    org_id = _parse_uuid_or_none(org_id_raw)
    branch_id = _parse_uuid_or_none(branch_id_raw)
    if org_id is None or branch_id is None:
        record_audit_event(
            db,
            action=action,
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="NOT_FOUND",
        )
        db.commit()
        raise AppError("NOT_FOUND", "not_found", 404)

    db.execute(text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": str(org_id)})
    grant = db.execute(
        text(
            """
            SELECT bg.role
            FROM memberships m
            JOIN branch_grants bg
              ON bg.membership_id = m.id AND bg.org_id = m.org_id
            JOIN branches b ON b.id = bg.branch_id AND b.org_id = m.org_id
            WHERE b.status = 'ACTIVE' AND m.org_id = :org_id
              AND m.account_id = :account_id
              AND m.status = 'ACTIVE'
              AND bg.branch_id = :branch_id
              AND bg.status = 'ACTIVE'
            """
        ),
        {"org_id": org_id, "branch_id": branch_id, "account_id": ctx.account_id},
    ).fetchone()

    if grant is None:
        record_audit_event(
            db,
            action=action,
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            reason_code="NOT_FOUND",
        )
        db.commit()
        raise AppError("NOT_FOUND", "not_found", 404)

    if not action.startswith(("member.", "invitation.")) and not db.scalar(
        text("SELECT appointments_enabled FROM organizations WHERE id=:o"), {"o": org_id}
    ):
        raise AppError("FEATURE_DISABLED", "authorization", 403)
    role = cast(Role, grant.role)
    require_owner_mfa(ctx.mfa_strength, role)
    if (
        action == "invitation.issue"
        and role == "OWNER"
        and (_utcnow() - ctx.mfa_verified_at > timedelta(minutes=5))
    ):
        raise AppError("STEP_UP_REQUIRED", "authorization", 403)
    if role not in allowed_roles:
        record_audit_event(
            db,
            action=action,
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            reason_code="FORBIDDEN_CAPABILITY",
        )
        db.commit()
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)

    return org_id, branch_id, role
