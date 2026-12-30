"""Branch leave, scoped receipts, occurrence identity and shared request limits."""

from alembic import op

revision = "0008_m1_integrity"
down_revision = "0007_m1_patients"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE practitioner_leaves ADD COLUMN branch_id uuid,
        ADD FOREIGN KEY (branch_id,org_id) REFERENCES branches(id,org_id);
      ALTER TABLE dated_sessions ADD CONSTRAINT occurrence_template_fk FOREIGN KEY(template_id)
        REFERENCES schedule_templates(id),
        ADD CONSTRAINT occurrence_unique UNIQUE(template_id,template_revision,service_date);
      CREATE INDEX leave_windows ON practitioner_leaves(org_id,practitioner_id,starts_at);
      CREATE TABLE request_windows (
        actor uuid NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        action text NOT NULL, started timestamptz NOT NULL, used int NOT NULL,
        cursor_secret uuid NOT NULL DEFAULT gen_random_uuid(),
        PRIMARY KEY(actor,action));
      GRANT SELECT,INSERT,UPDATE ON request_windows TO clinic_app;
      ALTER TABLE request_windows ENABLE ROW LEVEL SECURITY;
      ALTER TABLE request_windows FORCE ROW LEVEL SECURITY;
      CREATE POLICY window_actor ON request_windows FOR ALL TO clinic_app
        USING (actor::text = current_setting('app.window_actor',true));
      ALTER TABLE operation_receipts DROP CONSTRAINT uq_operation_receipts_scope_key;
      UPDATE operation_receipts SET org_id=NULL, branch_id=NULL
        WHERE operation IN ('org.provision','invitation.accept');
      UPDATE operation_receipts SET response_json=jsonb_build_object(
          'patientId',response_json->'patientId') WHERE operation='patient.create';
      ALTER TABLE operation_receipts ADD CONSTRAINT uq_operation_receipts_scope_key
        UNIQUE NULLS NOT DISTINCT (actor_account_id,org_id,branch_id,api_version,
                                   operation,idempotency_key_digest);
      ALTER TABLE operation_receipts ENABLE ROW LEVEL SECURITY;
      ALTER TABLE operation_receipts FORCE ROW LEVEL SECURITY;
      CREATE POLICY receipt_admin ON operation_receipts TO clinic_migrator USING (true);
      CREATE POLICY receipt_scope ON operation_receipts TO clinic_app
        USING (actor_account_id::text=current_setting('app.receipt_actor',true)
          AND coalesce(org_id::text,'')=current_setting('app.receipt_org',true)
          AND coalesce(branch_id::text,'')=current_setting('app.receipt_branch',true));
      REVOKE UPDATE ON operation_receipts FROM clinic_app;
    """)
    # Disallow direct status changes through the runtime role. Suspension must
    # transfer ownership first. SELECT FOR SHARE still needs a column UPDATE grant.
    op.execute("""
      REVOKE UPDATE ON accounts FROM clinic_app;
      GRANT UPDATE(revocation_epoch) ON accounts TO clinic_app;
      CREATE POLICY owner_guard_memberships ON memberships FOR SELECT TO clinic_migrator
        USING (current_setting('app.owner_check', true)='on');
      CREATE POLICY owner_guard_grants ON branch_grants FOR SELECT TO clinic_migrator
        USING (current_setting('app.owner_check', true)='on');
      CREATE FUNCTION protect_last_owner() RETURNS trigger
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public
      AS $$
      DECLARE affected uuid; previous text:=current_setting('app.owner_check',true);
      BEGIN
        PERFORM set_config('app.owner_check','on',true);
        IF TG_TABLE_NAME='accounts' THEN
          FOR affected IN SELECT DISTINCT org_id FROM public.memberships
            WHERE account_id=OLD.id AND status='ACTIVE' ORDER BY org_id LOOP
            PERFORM public.check_owner(affected,OLD.id);
          END LOOP;
        ELSE
          IF TG_TABLE_NAME='branch_grants' THEN IF NEW.role <> OLD.role THEN
            RAISE EXCEPTION 'OWNER_TRANSFER_REQUIRED' USING ERRCODE='23514';
          END IF; END IF;
          PERFORM public.check_owner(OLD.org_id,NULL);
        END IF;
        PERFORM set_config('app.owner_check',coalesce(previous,''),true);
        RETURN NEW;
      END $$;
      CREATE FUNCTION check_owner(o uuid, disabled uuid) RETURNS void LANGUAGE plpgsql AS $$
      BEGIN
        PERFORM 1 FROM public.organizations WHERE id=o FOR UPDATE;
        IF EXISTS(SELECT 1 FROM public.branch_grants WHERE org_id=o AND role='OWNER')
          AND NOT EXISTS(
            SELECT 1 FROM public.branch_grants g
            JOIN public.memberships m ON m.id=g.membership_id AND m.org_id=g.org_id
            JOIN public.accounts a ON a.id=m.account_id
            JOIN public.branches b ON b.id=g.branch_id
            WHERE g.org_id=o AND g.role='OWNER' AND g.status='ACTIVE'
              AND m.status='ACTIVE' AND b.status='ACTIVE' AND a.status='ACTIVE'
              AND a.id IS DISTINCT FROM disabled)
        THEN RAISE EXCEPTION 'LAST_OWNER_PROTECTED' USING ERRCODE='23514'; END IF;
      END $$;
      REVOKE ALL ON FUNCTION check_owner(uuid,uuid),protect_last_owner() FROM PUBLIC;
      CREATE TRIGGER account_owner_guard AFTER UPDATE OF status ON accounts
        FOR EACH ROW WHEN (NEW.status='SUSPENDED') EXECUTE FUNCTION protect_last_owner();
      CREATE TRIGGER member_owner_guard AFTER UPDATE OF status ON memberships
        FOR EACH ROW WHEN (NEW.status='REVOKED') EXECUTE FUNCTION protect_last_owner();
      CREATE TRIGGER branch_owner_guard AFTER UPDATE OF status ON branches
        FOR EACH ROW WHEN (NEW.status='INACTIVE') EXECUTE FUNCTION protect_last_owner();
      CREATE TRIGGER grant_owner_guard AFTER UPDATE OF role,status ON branch_grants
        FOR EACH ROW WHEN (OLD.role='OWNER' AND OLD.status='ACTIVE' AND
          (NEW.role<>'OWNER' OR NEW.status<>'ACTIVE')) EXECUTE FUNCTION protect_last_owner();
    """)


def downgrade() -> None:
    # Fail rather than discard legitimate receipts whose keys span branches.
    op.execute("""
      DROP TRIGGER account_owner_guard ON accounts;
      DROP TRIGGER member_owner_guard ON memberships;
      DROP TRIGGER branch_owner_guard ON branches;
      DROP TRIGGER grant_owner_guard ON branch_grants;
      DROP FUNCTION protect_last_owner(),check_owner(uuid,uuid);
      DROP POLICY owner_guard_memberships ON memberships;
      DROP POLICY owner_guard_grants ON branch_grants;
      GRANT UPDATE ON accounts TO clinic_app;
      DROP TABLE request_windows;
      DROP INDEX leave_windows;
      ALTER TABLE dated_sessions DROP CONSTRAINT occurrence_unique,
        DROP CONSTRAINT occurrence_template_fk;
      ALTER TABLE practitioner_leaves DROP COLUMN branch_id;
      DROP POLICY receipt_admin ON operation_receipts;
      DROP POLICY receipt_scope ON operation_receipts;
      ALTER TABLE operation_receipts NO FORCE ROW LEVEL SECURITY;
      ALTER TABLE operation_receipts DISABLE ROW LEVEL SECURITY;
      ALTER TABLE operation_receipts DROP CONSTRAINT uq_operation_receipts_scope_key;
      ALTER TABLE operation_receipts ADD CONSTRAINT uq_operation_receipts_scope_key
        UNIQUE(actor_account_id,api_version,operation,idempotency_key_digest);
      GRANT UPDATE ON operation_receipts TO clinic_app;
    """)
