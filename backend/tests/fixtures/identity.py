"""Synthetic two-tenant fixture matching specs/002-acceptance.md.

Contains zero real emails, phones, names, credentials, or patient records.
"""

from dataclasses import dataclass
from typing import Literal

Realm = Literal["platform", "clinic"]
Role = Literal["OWNER", "RECEPTION", "DOCTOR"]
MfaStrength = Literal["phishing_resistant", "standard"]

TEST_ISSUER = "https://idp.test.example"
TEST_TENANT_TZ = "Asia/Kolkata"


@dataclass(frozen=True)
class BranchFixture:
    branch_id: str
    org_id: str
    code: str
    display_name: str


@dataclass(frozen=True)
class OrgFixture:
    org_id: str
    display_name: str
    timezone: str
    appointments_enabled: bool


@dataclass(frozen=True)
class GrantFixture:
    org_id: str
    branch_id: str
    role: Role


@dataclass(frozen=True)
class AccountFixture:
    account_id: str
    issuer: str
    subject: str
    realm: Realm
    mfa_strength: MfaStrength
    grants: tuple[GrantFixture, ...]


ORG_EAST = OrgFixture(
    org_id="org_east",
    display_name="Synthetic East Clinic",
    timezone=TEST_TENANT_TZ,
    appointments_enabled=True,
)
ORG_WEST = OrgFixture(
    org_id="org_west",
    display_name="Synthetic West Clinic",
    timezone=TEST_TENANT_TZ,
    appointments_enabled=True,
)

BR_EAST_1 = BranchFixture("br_east_1", "org_east", "E1", "East Branch 1")
BR_EAST_2 = BranchFixture("br_east_2", "org_east", "E2", "East Branch 2")
BR_WEST_1 = BranchFixture("br_west_1", "org_west", "W1", "West Branch 1")

ACCT_OP_1 = AccountFixture(
    account_id="acct_op_1",
    issuer=TEST_ISSUER,
    subject="sub_op_1",
    realm="platform",
    mfa_strength="phishing_resistant",
    grants=(),
)
ACCT_EAST_OWN_A = AccountFixture(
    account_id="acct_east_own_a",
    issuer=TEST_ISSUER,
    subject="sub_east_own_a",
    realm="clinic",
    mfa_strength="phishing_resistant",
    grants=(
        GrantFixture("org_east", "br_east_1", "OWNER"),
        GrantFixture("org_east", "br_east_2", "OWNER"),
    ),
)
ACCT_EAST_OWN_B = AccountFixture(
    account_id="acct_east_own_b",
    issuer=TEST_ISSUER,
    subject="sub_east_own_b",
    realm="clinic",
    mfa_strength="phishing_resistant",
    grants=(
        GrantFixture("org_east", "br_east_1", "OWNER"),
        GrantFixture("org_east", "br_east_2", "OWNER"),
    ),
)
ACCT_EAST_MIX = AccountFixture(
    account_id="acct_east_mix",
    issuer=TEST_ISSUER,
    subject="sub_east_mix",
    realm="clinic",
    mfa_strength="phishing_resistant",
    grants=(
        GrantFixture("org_east", "br_east_1", "OWNER"),
        GrantFixture("org_east", "br_east_2", "RECEPTION"),
    ),
)
ACCT_EAST_REC = AccountFixture(
    account_id="acct_east_rec",
    issuer=TEST_ISSUER,
    subject="sub_east_rec",
    realm="clinic",
    mfa_strength="standard",
    grants=(GrantFixture("org_east", "br_east_1", "RECEPTION"),),
)
ACCT_EAST_DOC = AccountFixture(
    account_id="acct_east_doc",
    issuer=TEST_ISSUER,
    subject="sub_east_doc",
    realm="clinic",
    mfa_strength="standard",
    grants=(GrantFixture("org_east", "br_east_1", "DOCTOR"),),
)
ACCT_WEST_OWN = AccountFixture(
    account_id="acct_west_own",
    issuer=TEST_ISSUER,
    subject="sub_west_own",
    realm="clinic",
    mfa_strength="phishing_resistant",
    grants=(GrantFixture("org_west", "br_west_1", "OWNER"),),
)
ACCT_NEW_USER = AccountFixture(
    account_id="acct_new_user",
    issuer=TEST_ISSUER,
    subject="sub_new_user",
    realm="clinic",
    mfa_strength="standard",
    grants=(),
)
ACCT_OTHER = AccountFixture(
    account_id="acct_other",
    issuer=TEST_ISSUER,
    subject="sub_other",
    realm="clinic",
    mfa_strength="standard",
    grants=(),
)

ALL_ORGS = (ORG_EAST, ORG_WEST)
ALL_BRANCHES = (BR_EAST_1, BR_EAST_2, BR_WEST_1)
ALL_ACCOUNTS = (
    ACCT_OP_1,
    ACCT_EAST_OWN_A,
    ACCT_EAST_OWN_B,
    ACCT_EAST_MIX,
    ACCT_EAST_REC,
    ACCT_EAST_DOC,
    ACCT_WEST_OWN,
    ACCT_NEW_USER,
    ACCT_OTHER,
)
