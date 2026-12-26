"""Intended-failing security & acceptance tests for M0-04.

These tests assert the required behavior from specs/002-identity.md,
specs/002-acceptance.md, A01, A02, and T09–T12. They are expected to fail
until:
  - M0-05 implements identity/tenancy migrations and FORCE RLS policies (T10).
  - M0-06 implements auth callbacks, sessions, revocation, and branch context
    (A01, A02, T09, T11, T12).
"""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app
from tests.fixtures.identity import (
    ACCT_EAST_MIX,
    ACCT_EAST_OWN_A,
    ACCT_EAST_REC,
    ACCT_OP_1,
    BR_EAST_1,
    BR_EAST_2,
    BR_WEST_1,
    ORG_EAST,
    ORG_WEST,
)


def _assert_error_envelope(response: object, expected_status: int, expected_code: str) -> None:
    """Assert MedNearby-compatible error envelope with no-store header."""
    from httpx import Response

    assert isinstance(response, Response)
    assert response.status_code == expected_status
    assert response.headers.get("Cache-Control") == "no-store"
    body = response.json()
    assert isinstance(body, dict) and "error" in body, f"Missing error envelope: {body}"
    assert body["error"]["code"] == expected_code
    assert body["error"]["requestId"].startswith("req_")


@pytest.mark.security
def test_a01_forged_branch_and_org_rejected_with_envelope() -> None:
    """A01 / IDN14: Forged headers or foreign branch/org select must fail closed."""
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/context/select",
        json={"orgId": ORG_WEST.org_id, "branchId": BR_WEST_1.branch_id},
        headers={
            "X-Organization-Id": ORG_WEST.org_id,
            "X-Branch-Id": BR_WEST_1.branch_id,
            "X-Role": "OWNER",
            "X-Test-Actor": ACCT_EAST_REC.account_id,
        },
    )
    _assert_error_envelope(response, 404, "NOT_FOUND")


@pytest.mark.security
def test_a02_realm_isolation_and_no_role_union() -> None:
    """A02 / IDN05 / IDN15: Platform/clinic realms stay isolated; roles never union."""
    client = TestClient(create_app())
    op_on_clinic = client.get(
        f"/api/v1/organizations/{ORG_EAST.org_id}/branches/{BR_EAST_1.branch_id}/desk",
        headers={"X-Test-Actor": ACCT_OP_1.account_id},
    )
    _assert_error_envelope(op_on_clinic, 403, "FORBIDDEN_REALM")

    mix_on_br2 = client.post(
        f"/api/v1/organizations/{ORG_EAST.org_id}/branches/{BR_EAST_2.branch_id}/invitations",
        json={
            "role": "RECEPTION",
            "branchIds": [BR_EAST_2.branch_id],
            "intendedRecipientHint": "synthetic-hint",
        },
        headers={"X-Test-Actor": ACCT_EAST_MIX.account_id},
    )
    _assert_error_envelope(mix_on_br2, 403, "FORBIDDEN_CAPABILITY")


@pytest.mark.security
def test_t09_cross_tenant_invite_denied_without_existence_leak() -> None:
    """T09 / IDN07: East owner cannot target West branch."""
    client = TestClient(create_app())
    response = client.post(
        f"/api/v1/organizations/{ORG_EAST.org_id}/branches/{BR_EAST_1.branch_id}/invitations",
        json={
            "role": "RECEPTION",
            "branchIds": [BR_WEST_1.branch_id],
            "intendedRecipientHint": "synthetic-hint",
        },
        headers={"X-Test-Actor": ACCT_EAST_OWN_A.account_id},
    )
    _assert_error_envelope(response, 404, "NOT_FOUND")


@pytest.mark.security
@pytest.mark.integration
def test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables() -> None:
    """T10 / IDN20 / S04: Core identity/tenancy tables must exist with FORCE RLS."""
    url = os.environ.get("TEST_DATABASE_URL")
    assert url, "TEST_DATABASE_URL must be set to verify PostgreSQL RLS."
    required_tables = ("memberships", "branch_grants", "invitations")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class "
                    "WHERE relname = ANY(:tables) AND relkind = 'r'"
                ),
                {"tables": list(required_tables)},
            ).fetchall()
    finally:
        engine.dispose()

    found = {r[0]: (bool(r[1]), bool(r[2])) for r in rows}
    assert set(found.keys()) == set(required_tables), (
        f"Missing required RLS tables (expected M0-05): {sorted(required_tables)}, "
        f"found: {sorted(found.keys())}"
    )
    for table, (rls_on, force_rls) in found.items():
        assert rls_on and force_rls, f"Table {table} must have ENABLE + FORCE ROW LEVEL SECURITY"


@pytest.mark.security
def test_t11_invalid_session_rejected_with_auth_required_envelope() -> None:
    """T11 / IDN16 / IDN17: Missing or invalid session returns 401 AUTH_REQUIRED."""
    client = TestClient(create_app())
    response = client.get(
        "/api/v1/context",
        cookies={"__Host-clinic_session": "invalid_synthetic_session_token"},
    )
    _assert_error_envelope(response, 401, "AUTH_REQUIRED")


@pytest.mark.security
def test_t12_invalid_oidc_callback_rejected_with_envelope() -> None:
    """T12 / IDN01 / IDN02: Replayed or mismatched OIDC callback returns 401."""
    client = TestClient(create_app())
    response = client.get(
        "/api/v1/auth/callback",
        params={"code": "synthetic_code", "state": "replayed_or_invalid_state"},
    )
    _assert_error_envelope(response, 401, "AUTH_CALLBACK_INVALID")
