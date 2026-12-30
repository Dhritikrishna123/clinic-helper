"""HTTP routes for OIDC callbacks, session lifecycle, context, and guarded boundaries."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.infrastructure.keycloak import configured_client
from app.infrastructure.oidc import OidcProviderAdapter
from app.modules.identity.schemas import (
    BranchTeam,
    ContextResponse,
    ContextSelectRequest,
    DeskSession,
    DeskShellResponse,
    InvitationSummary,
    LogoutResponse,
    MemberSummary,
    Realm,
)
from app.modules.identity.security import (
    AUTH_COOKIE_NAME,
    CSRF_HEADER_NAME,
    IDLE_TIMEOUT_MINUTES,
    MAX_JSON_PAYLOAD_BYTES,
    SESSION_COOKIE_NAME,
    is_origin_allowed,
)
from app.modules.identity.service import (
    build_context_response,
    csrf_for,
    handle_oidc_callback,
    initiate_login,
    logout_session,
    require_branch_role,
    resolve_authenticated_session,
    select_context,
    verify_csrf,
)

router = APIRouter(prefix="/api/v1", tags=["identity"])


def get_oidc_adapter() -> OidcProviderAdapter | None:
    # Tests may inject an adapter. Real callbacks resolve the realm from the consumed attempt.
    return None


@router.get("/auth/login", status_code=302, response_class=RedirectResponse)
def login(
    realm: Realm = "clinic",
    method: Literal[
        "password",
        "passkey",
        "otp",
        "setup",
        "register",
        "update",
        "change",
        "codes",
        "device",
        "continue",
    ] = "password",
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    if realm == "platform" and method in {
        "otp",
        "setup",
        "codes",
        "register",
        "continue",
        "update",
    }:
        raise AppError("LOGIN_METHOD_UNAVAILABLE", "authentication", 400)
    provider = configured_client(realm)
    state, nonce, challenge, cookie = initiate_login(
        db, realm=realm, redirect_uri=provider.callback
    )
    response = RedirectResponse(
        provider.authorize_url(state, nonce, challenge, method),
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    response.set_cookie(
        AUTH_COOKIE_NAME, cookie, secure=True, httponly=True, samesite="lax", max_age=300, path="/"
    )
    return response


def _enforce_origin(request: Request) -> None:
    settings = get_settings()
    if not is_origin_allowed(request.headers.get("Origin"), settings.allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)


def _enforce_payload_limit(request: Request) -> None:
    raw_len = request.headers.get("Content-Length")
    if raw_len is not None:
        try:
            if int(raw_len) > MAX_JSON_PAYLOAD_BYTES:
                raise AppError("PAYLOAD_TOO_LARGE", "validation", 413)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", "validation", 422) from exc


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


@router.get("/auth/callback", response_model=ContextResponse)
def auth_callback(
    request: Request,
    response: Response,
    code: str = Query(default=""),
    state: str = Query(default=""),
    db: Session = Depends(get_db_session),  # noqa: B008
    oidc_adapter: OidcProviderAdapter | None = Depends(get_oidc_adapter),  # noqa: B008
) -> Response:
    try:
        issued = handle_oidc_callback(
            db,
            code=code,
            state=state,
            auth_cookie=request.cookies.get(AUTH_COOKIE_NAME),
            oidc_adapter=oidc_adapter,
        )
    except AppError as exc:
        if (
            exc.code != "MFA_REQUIRED"
            or get_settings().environment != "development"
            or "text/html" not in request.headers.get("accept", "")
        ):
            raise
        back = "/en/admin" if db.info.get("login_realm") == "platform" else "/en"
        denied = HTMLResponse(
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>Verify your sign-in · Clinic Desk</title>"
            '<link rel="stylesheet" href="/verify.css"><main>'
            '<div class="scene" aria-hidden="true"></div><section>'
            '<strong><span aria-hidden="true">✚</span> Clinic Desk</strong>'
            "<h1>Verify your sign-in</h1>"
            "<p>If you just registered a passkey, use it to sign in. "
            "If you set up an authenticator app, sign in with your password "
            "and the next code.</p>"
            f'<a href="{back}">Return to sign in</a></section></main></html>',
            status_code=401,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
        denied.delete_cookie(AUTH_COOKIE_NAME, path="/", secure=True, httponly=True)
        return denied
    payload = build_context_response(db, issued.context, csrf_token_value=issued.raw_csrf_token)
    resp = JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    final: Response = resp
    if "text/html" in request.headers.get("accept", ""):
        final = RedirectResponse(
            "/en/admin" if issued.context.realm == "platform" else "/en",
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    _set_session_cookie(final, issued.raw_session_token)
    final.delete_cookie(key=AUTH_COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax")
    return final


@router.post("/auth/logout", response_model=LogoutResponse)
def auth_logout(
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        try:
            ctx = resolve_authenticated_session(db, raw_session_token=raw_token)
            verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
        except AppError as exc:
            if exc.code == "CSRF_INVALID":
                raise
            # Already revoked/expired session still clears cookie and returns 200.
    logout_session(db, raw_session_token=raw_token)
    resp = JSONResponse(
        status_code=200,
        content=LogoutResponse(loggedOut=True).model_dump(),
        headers={"Cache-Control": "no-store"},
    )
    _clear_session_cookie(resp)
    return resp


@router.get("/context", response_model=ContextResponse)
def get_context(
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    # Polling GET /context MUST NOT extend last_user_activity_at (S02, T13).
    ctx = resolve_authenticated_session(
        db,
        raw_session_token=request.cookies.get(SESSION_COOKIE_NAME),
        touch_activity=False,
    )
    proof = csrf_for(request.cookies[SESSION_COOKIE_NAME], ctx.scope_version)
    verify_csrf(ctx, proof)
    payload = build_context_response(db, ctx, csrf_token_value=proof)
    return JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/context/select", response_model=ContextResponse)
def context_select(
    request: Request,
    body: ContextSelectRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_payload_limit(request)
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db,
        raw_session_token=request.cookies.get(SESSION_COOKIE_NAME),
        touch_activity=False,
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    payload, new_raw_session = select_context(
        db,
        ctx,
        raw_session_token=request.cookies[SESSION_COOKIE_NAME],
        org_id_raw=body.orgId,
        branch_id_raw=body.branchId,
    )
    resp = JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    if new_raw_session is not None:
        _set_session_cookie(resp, new_raw_session)
    return resp


@router.get(
    "/organizations/{org_id}/branches/{branch_id}/desk",
    response_model=DeskShellResponse,
)
def get_desk_shell(
    org_id: str,
    branch_id: str,
    request: Request,
    day: date | None = None,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    ctx = resolve_authenticated_session(
        db,
        raw_session_token=request.cookies.get(SESSION_COOKIE_NAME),
        touch_activity=False,
    )
    resolved_org, resolved_branch, role = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        allowed_roles=("OWNER", "RECEPTION", "DOCTOR"),
        action="desk.read",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (resolved_org, resolved_branch):
        raise AppError("NOT_FOUND", "not_found", 404)
    db.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(resolved_branch)})
    rows = db.execute(
        text("""
        SELECT s.id,p.display_name,s.starts_at,s.ends_at,s.mode,s.capacity,s.status,s.delay_minutes,
          CASE WHEN s.status='OPEN' AND s.ends_at>statement_timestamp() THEN
          least(s.capacity-(SELECT count(*) FROM booking_claims c
             WHERE c.session_id=s.id AND c.state='CONFIRMED'),
            (SELECT count(*) FROM session_places sp WHERE sp.session_id=s.id
              AND (sp.slot_start IS NULL OR sp.slot_start>=statement_timestamp())
              AND NOT EXISTS(SELECT 1 FROM booking_claims c
                WHERE c.place_id=sp.id AND c.state='CONFIRMED')))
          ELSE 0 END AS remaining
        FROM dated_sessions s JOIN practitioners p ON p.id=s.practitioner_id
        JOIN organizations o ON o.id=s.org_id
        JOIN practitioner_engagements e ON e.id=s.engagement_id AND e.org_id=s.org_id
        JOIN engagement_branch_assignments a ON a.engagement_id=e.id AND a.branch_id=s.branch_id
        WHERE s.org_id=:o AND s.branch_id=:b
          AND s.service_date=coalesce(CAST(:day AS date),timezone(o.timezone,now())::date)
          AND e.status='ACTIVE' AND p.verification_status='VERIFIED'
          AND (:staff OR p.linked_account_id=:actor)
        ORDER BY s.starts_at,s.id LIMIT 500
    """),
        {
            "o": resolved_org,
            "b": resolved_branch,
            "day": day,
            "staff": role != "DOCTOR",
            "actor": ctx.account_id,
        },
    )
    desk_rows = rows.all()
    if any(row.remaining < 0 for row in desk_rows):
        raise AppError("INVENTORY_INCONSISTENT", "unavailable", 503)
    payload = DeskShellResponse(
        orgId=str(resolved_org),
        branchId=str(resolved_branch),
        role=role,
        sessions=[
            DeskSession(
                sessionId=str(r.id),
                practitioner=r.display_name,
                startsAt=r.starts_at,
                endsAt=r.ends_at,
                mode=r.mode,
                capacity=r.capacity,
                remainingCapacity=r.remaining,
                delayMinutes=r.delay_minutes,
                status=r.status,
            )
            for r in desk_rows
        ],
    )
    return JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/organizations/{org_id}/branches/{branch_id}/team", response_model=BranchTeam)
def get_team(
    org_id: str,
    branch_id: str,
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME)
    )
    org, branch, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        allowed_roles=("OWNER",),
        action="member.list",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org, branch):
        raise AppError("NOT_FOUND", "not_found", 404)
    params = {"o": org, "b": branch}
    members = db.execute(
        text("""
        SELECT m.id,m.account_id,g.role,m.version FROM memberships m
        JOIN branch_grants g ON g.membership_id=m.id AND g.org_id=m.org_id
        WHERE m.org_id=:o AND g.branch_id=:b AND m.status='ACTIVE' AND g.status='ACTIVE'
        ORDER BY g.role,m.id LIMIT 200
    """),
        params,
    ).all()
    invites = db.execute(
        text("""
        SELECT id,intended_recipient_hint,role,expires_at FROM invitations
        WHERE org_id=:o AND branch_id=:b AND status='PENDING' AND expires_at>clock_timestamp()
        ORDER BY expires_at LIMIT 200
    """),
        params,
    ).all()
    result = BranchTeam(
        members=[
            MemberSummary(
                membershipId=str(r.id), accountId=str(r.account_id), role=r.role, version=r.version
            )
            for r in members
        ],
        invitations=[
            InvitationSummary(
                invitationId=str(r.id),
                recipient=r.intended_recipient_hint or "",
                role=r.role,
                expiresAt=r.expires_at,
            )
            for r in invites
        ],
    )
    return JSONResponse(
        content=result.model_dump(mode="json"), headers={"Cache-Control": "no-store"}
    )


@router.post("/context/activity", status_code=204)
def staff_activity(
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_payload_limit(request)
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    # Serialize against logout, scope rotation and another tab. Check time after waiting.
    db.execute(
        text("SELECT id FROM login_sessions WHERE id=:id FOR UPDATE"), {"id": ctx.session_id}
    )
    result = db.execute(
        text("""
        UPDATE login_sessions
        SET last_user_activity_at=clock_timestamp(),
            idle_expires_at=least(absolute_expires_at,
                clock_timestamp() + :minutes * interval '1 minute')
        WHERE id=:id AND scope_version=:scope AND revoked_at IS NULL
          AND least(idle_expires_at, absolute_expires_at)>clock_timestamp()
          AND csrf_token_digest=:proof
          AND EXISTS (SELECT 1 FROM accounts a WHERE a.id=login_sessions.account_id
                      AND a.status='ACTIVE' AND a.revocation_epoch=account_revocation_epoch)
        RETURNING id
    """),
        {
            "id": ctx.session_id,
            "scope": ctx.scope_version,
            "minutes": IDLE_TIMEOUT_MINUTES,
            "proof": ctx.csrf_token_digest,
        },
    )
    if result.scalar_one_or_none() is None:
        raise AppError("SESSION_REVOKED", "authentication", 401)
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
