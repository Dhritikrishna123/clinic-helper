"""Transaction-local branch discovery for the authenticated subject only."""
from alembic import op

revision = "0003_branch_discovery"
down_revision = "0002_auth_and_audit"


def upgrade() -> None:
    op.execute("""
    CREATE POLICY discover_own_memberships ON memberships FOR SELECT TO clinic_app
    USING (account_id::text = NULLIF(current_setting('app.discovery_account',true),'')
           AND status = 'ACTIVE')
    """)
    op.execute("""
    CREATE POLICY discover_own_grants ON branch_grants FOR SELECT TO clinic_app
    USING (status = 'ACTIVE' AND EXISTS (
        SELECT 1 FROM memberships m WHERE m.id = branch_grants.membership_id
        AND m.org_id = branch_grants.org_id AND m.status = 'ACTIVE'
        AND m.account_id::text = NULLIF(current_setting('app.discovery_account',true),'')
    ))
    """)


def downgrade() -> None:
    op.execute("DROP POLICY discover_own_grants ON branch_grants")
    op.execute("DROP POLICY discover_own_memberships ON memberships")
