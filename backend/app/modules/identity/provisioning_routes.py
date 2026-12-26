"""HTTP routes for M1-01 operator provisioning, invitations, acceptance, and revocation."""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.modules.identity.provisioning_schemas import (
    AcceptInvitationRequest,
    AcceptInvitationResponse,
    InvitationIssuedResponse,
    ProvisionOrganizationRequest,
    ProvisionOrganizationResponse,
    RevokeInvitationRequest,
    RevokeInvitationResponse,
    RevokeMemberRequest,
    RevokeMemberResponse,
)
from app.modules.identity.provisioning_service import (
    accept_invitation,
    issue_invitation,
    provision_organization,
    revoke_invitation,
    revoke_member,
)
from app.modules.identity.schemas import InvitationIssueRequest
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    is_origin_allowed,
)
from app.modules.identity.service import resolve_authenticated_session, verify_csrf
from app.modules.operations.idempotency import IDEMPOTENCY_HEADER_NAME, require_idempotency_key

router = APIRouter(prefix="/api/v1", tags=["provisioning"])


def _enforce_origin(request: Request) -> None:
    if not is_origin_allowed(request.headers.get("Origin"), get_settings().allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


@router.post(
    "/platform/organizations",
    response_model=ProvisionOrganizationResponse,
    status_code=201,
)
def post_provision_organization(
    request: Request,
    body: ProvisionOrganizationRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    result = provision_organization(db, ctx, body=body, idempotency_key=idem_key)
    return JSONResponse(
        status_code=201,
        content=result.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/invitations",
    response_model=InvitationIssuedResponse,
    status_code=201,
)
def post_issue_invitation(
    org_id: str,
    branch_id: str,
    request: Request,
    body: InvitationIssueRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    result = issue_invitation(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        role=body.role,
        branch_ids_raw=body.branchIds,
        intended_recipient_hint=body.intendedRecipientHint,
        resend_of_invitation_id=body.resendOfInvitationId,
        idempotency_key=idem_key,
    )
    return JSONResponse(
        status_code=201,
        content=result.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/invitations/accept", response_model=AcceptInvitationResponse)
def post_accept_invitation(
    request: Request,
    body: AcceptInvitationRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    # S01 / IDN11: Reject invitation tokens in URL query string.
    if "token" in request.query_params:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    _enforce_origin(request)
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    ctx = resolve_authenticated_session(db, raw_session_token=raw_token, touch_activity=False)
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    assert raw_token is not None
    result, new_raw_session = accept_invitation(
        db, ctx, raw_token=body.token, raw_session_token=raw_token, idempotency_key=idem_key
    )
    resp = JSONResponse(
        status_code=200,
        content=result.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
    if new_raw_session != raw_token:
        _set_session_cookie(resp, new_raw_session)
    return resp


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/invitations/{invitation_id}/revoke",
    response_model=RevokeInvitationResponse,
)
def post_revoke_invitation(
    org_id: str,
    branch_id: str,
    invitation_id: str,
    request: Request,
    _body: RevokeInvitationRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    result = revoke_invitation(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        invitation_id_raw=invitation_id,
        idempotency_key=idem_key,
    )
    return JSONResponse(
        status_code=200,
        content=result.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/members/{membership_id}/revoke",
    response_model=RevokeMemberResponse,
)
def post_revoke_member(
    org_id: str,
    branch_id: str,
    membership_id: str,
    request: Request,
    body: RevokeMemberRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    result = revoke_member(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        membership_id_raw=membership_id,
        body=body,
        idempotency_key=idem_key,
    )
    return JSONResponse(
        status_code=200,
        content=result.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
