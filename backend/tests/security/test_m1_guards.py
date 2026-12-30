"""Deterministic fault injection and live PostgreSQL isolation checks."""

import os
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.db_guards import run_with_retry
from app.modules.operations.idempotency import acquire_idempotency_slot, save_operation_receipt


@pytest.mark.parametrize("code", ["40P01", "40001", "55P03"])
def test_mr06_retries_rollback_and_stop(code):
    db = Mock(spec=Session)
    failure = Exception()
    failure.sqlstate = code
    command = Mock(side_effect=OperationalError("synthetic", {}, failure))
    with patch("app.infrastructure.db_guards.sleep"), pytest.raises(AppError) as result:
        run_with_retry(db, command)
    assert (result.value.status_code, result.value.code) == (503, "RESOURCE_BUSY")
    assert command.call_count == db.rollback.call_count == 3


@pytest.mark.integration
def test_mr04_scope_and_null_key_uniqueness():
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    actor = uuid4()
    with Session(engine) as db:
        db.execute(
            text("INSERT INTO accounts(id,issuer,subject) VALUES (:a,'test',:s)"),
            {"a": actor, "s": str(actor)},
        )
        org = uuid4()
        branches = [None, uuid4(), uuid4()]
        for replay in [False, True]:
            for branch in branches:
                scope = dict(
                    actor_account_id=actor,
                    org_id=org if branch else None,
                    branch_id=branch,
                    operation="test",
                )
                receipt = acquire_idempotency_slot(
                    db, **scope, raw_key="same-fixture-key", request_fingerprint="fixture"
                )
                if replay:
                    assert receipt.replay_body == {"branch": str(branch)}
                else:
                    assert receipt.replay_status is None
                    save_operation_receipt(
                        db,
                        **scope,
                        slot=receipt,
                        status_code=201,
                        safe_response_body={"branch": str(branch)},
                    )
                assert db.scalar(text("SELECT count(*) FROM operation_receipts")) == 1
        db.rollback()
    engine.dispose()
