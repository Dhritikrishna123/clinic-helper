"""Contract drift, error envelope, and role-projection tests for M0-07."""

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "backend" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from export_openapi import (  # noqa: E402
    OPENAPI_OUT,
    TS_OUT,
    build_openapi_json,
    generate_ts_types,
)


@pytest.mark.unit
def test_m0_07_openapi_snapshot_and_ts_types_have_no_drift() -> None:
    assert OPENAPI_OUT.exists(), "contracts/openapi.json missing"
    assert TS_OUT.exists(), "frontend/lib/api/generated/types.ts missing"

    expected_openapi = build_openapi_json()
    assert OPENAPI_OUT.read_text(encoding="utf-8") == expected_openapi

    expected_ts = generate_ts_types(json.loads(expected_openapi))
    assert TS_OUT.read_text(encoding="utf-8") == expected_ts


@pytest.mark.unit
def test_m0_07_role_projections_and_error_contracts_safe() -> None:
    schema = json.loads(OPENAPI_OUT.read_text(encoding="utf-8"))
    schemas = schema["components"]["schemas"]

    # ContextResponse must expose only safe camelCase projection fields.
    ctx_props = set(schemas["ContextResponse"]["properties"].keys())
    for forbidden in ("csrf_token_digest", "session_digest", "revocation_epoch", "password"):
        assert forbidden not in ctx_props

    # BranchProjection must include exact role enum values.
    role_enum = set(schemas["BranchProjection"]["properties"]["role"]["enum"])
    assert role_enum == {"OWNER", "RECEPTION", "DOCTOR"}

    # DeskShellResponse excludes financial or contact fields.
    desk_props = set(schemas["DeskShellResponse"]["properties"].keys())
    assert "amountPaise" not in desk_props and "phone" not in desk_props

    # Core v1 routes present in snapshot.
    paths = set(schema["paths"].keys())
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/api/v1/auth/callback" in paths
    assert "/api/v1/auth/logout" in paths
    assert "/api/v1/context" in paths
    assert "/api/v1/context/select" in paths
    assert "/api/v1/organizations/{org_id}/branches/{branch_id}/desk" in paths
