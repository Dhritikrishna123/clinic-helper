"""HTTP routes for OIDC callbacks, session lifecycle, context, and guarded boundaries."""

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.infrastructure.keycloak import configured_client
from app.infrastructure.oidc import OidcProviderAdapter
from app.modules.identity.schemas import (
    ContextResponse,
    ContextSelectRequest,
    DeskShellResponse,
    InvitationIssueRequest,
    LogoutResponse,
    Realm,
)
from app.modules.identity.security import (
    AUTH_COOKIE_NAME,
    CSRF_HEADER_NAME,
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
from app.modules.operations.audit import record_audit_event

router = APIRouter(prefix="/api/v1", tags=["identity"])


def get_oidc_adapter() -> OidcProviderAdapter | None:
    # Tests may inject an adapter. Real callbacks resolve the realm from the consumed attempt.
    return None


@router.get("/auth/login", status_code=302, response_class=RedirectResponse)
def login(realm: Realm = "clinic", db: Session = Depends(get_db_session)) -> Response:  # noqa: B008
    provider = configured_client(realm)
    state, nonce, challenge, cookie = initiate_login(
        db, realm=realm, redirect_uri=provider.callback
    )
    response = RedirectResponse(
        provider.authorize_url(state, nonce, challenge),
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
    issued = handle_oidc_callback(
        db,
        code=code,
        state=state,
        auth_cookie=request.cookies.get(AUTH_COOKIE_NAME),
        oidc_adapter=oidc_adapter,
    )
    payload = build_context_response(db, issued.context, csrf_token_value=issued.raw_csrf_token)
    resp = JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    final: Response = resp
    if "text/html" in request.headers.get("accept", ""):
        final = RedirectResponse(
            "/en",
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
    payload = DeskShellResponse(
        orgId=str(resolved_org),
        branchId=str(resolved_branch),
        role=role,
        sessions=[],
    )
    return JSONResponse(
        status_code=200,
        content=payload.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/organizations/{org_id}/branches/{branch_id}/invitations")
def issue_invitation_boundary(
    org_id: str,
    branch_id: str,
    request: Request,
    body: InvitationIssueRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    """Guarded owner boundary for invitations (full issuance implemented in M1-01)."""
    _enforce_payload_limit(request)
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db,
        raw_session_token=request.cookies.get(SESSION_COOKIE_NAME),
        touch_activity=False,
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    resolved_org, resolved_branch, _role = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        allowed_roles=("OWNER",),
        action="invitation.issue",
    )
    # Ensure every target branchId exists within resolved_org and is owned by actor (T09).
    for target_branch_raw in body.branchIds:
        require_branch_role(
            db,
            ctx,
            org_id_raw=str(resolved_org),
            branch_id_raw=target_branch_raw,
            allowed_roles=("OWNER",),
            action="invitation.issue",
        )
    # Keep full token minting for M1-01; record authorized check only.
    _ = db.execute(text("SELECT 1")).scalar_one()
    record_audit_event(
        db,
        action="invitation.boundary_checked",
        outcome="ALLOWED",
        actor_account_id=ctx.account_id,
        realm=ctx.realm,
        org_id=resolved_org,
        branch_id=resolved_branch,
    )
    db.commit()
    return JSONResponse(
        status_code=501,
        content={
            "error": {
                "code": "NOT_IMPLEMENTED",
                "kind": "server",
                "requestId": request.headers.get("X-Request-Id", "req_pending"),
            }
        },
        headers={"Cache-Control": "no-store"},
    )
