"""W02, W03, W07 on restricted PostgreSQL. Roll back all application writes."""

from collections.abc import Iterator
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME
from tests.security.test_m1_01_provisioning import ORIGIN, _db_urls, _make_session


def test_workspace_review_and_sessions() -> None:
    url, admin = _db_urls()
    setup = create_engine(admin)
    operator = uuid4()
    with setup.begin() as seed:
        seed.execute(
            text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'demo',:s)"),
            {"a": operator, "s": str(operator)},
        )
        seed.execute(
            text("INSERT INTO platform_operators(account_id,status) VALUES(:a,'ACTIVE')"),
            {"a": operator},
        )
    engine = create_engine(url)
    try:
        with engine.connect() as conn, conn.begin() as outer:
            clinic, other = uuid4(), uuid4()
            for aid in [clinic, other]:
                conn.execute(
                    text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'demo',:s)"),
                    {"a": aid, "s": str(aid)},
                )
            owner = _make_session(conn, acct_id=clinic, realm="clinic")
            second = _make_session(conn, acct_id=clinic, realm="clinic")
            outsider = _make_session(conn, acct_id=other, realm="clinic")
            admin_session = _make_session(conn, acct_id=operator, realm="platform")
            app = create_app()

            def override() -> Iterator[Session]:
                for field in (
                    "app.reviewer",
                    "app.applicant",
                    "app.org_id",
                    "app.discovery_account",
                ):
                    conn.execute(text("SELECT set_config(:field,'',true)"), {"field": field})
                with Session(conn, join_transaction_mode="create_savepoint") as session:
                    yield session

            app.dependency_overrides[get_db_session] = override
            client = TestClient(app, base_url="https://localhost:3000")

            def actor(s):  # type: ignore[no-untyped-def]
                client.cookies.clear()
                client.cookies.set(SESSION_COOKIE_NAME, s[1])
                client.headers.update(
                    {"Origin": ORIGIN, CSRF_HEADER_NAME: s[2], "Idempotency-Key": str(uuid4())}
                )

            actor(owner)
            base = "/api/v1/account"
            body = {
                "kind": "CLINIC",
                "name": "Test Clinic",
                "detail": "Test Branch",
                "reference": "Test User",
            }
            created = client.post(base + "/requests", json=body)
            assert created.status_code == 200, created.text
            data = client.get(base).json()
            assert len(data["sessions"]) == 2
            assert len(data["applications"]) == 1
            app_id = data["applications"][0]["id"]
            review = base + "/requests/" + app_id + "/review"
            actor(outsider)
            assert not client.get(base).json()["applications"]
            assert client.post(review, json={"decision": "APPROVE"}).status_code == 403
            path = base + f"/sessions/{second[0]}/revoke"
            assert client.post(path, json={}).status_code == 404
            actor(owner)
            assert client.post(path, json={}).status_code == 200
            actor(second)
            assert client.get(base).status_code == 401
            actor(admin_session)
            assert any(r["id"] == app_id for r in client.get(base).json()["applications"])
            result = client.post(review, json={"decision": "APPROVE"})
            assert result.status_code == 200, result.text
            token = result.json()["redeemUrl"].split("#token=")[-1]
            actor(outsider)
            assert (
                client.post(base + "/invitations/decline", json={"token": token}).status_code == 404
            )
            actor(owner)
            assert client.get(base).json()["applications"][0]["status"] == "APPROVED"
            assert (
                client.post(base + "/invitations/decline", json={"token": token}).status_code == 200
            )
            assert (
                client.post("/api/v1/invitations/accept", json={"token": token}).status_code == 404
            )
            actor(owner)
            body.update(kind="DOCTOR", reference=uuid4().hex)
            assert client.post(base + "/requests", json=body).status_code == 200
            doctor = client.get(base).json()["applications"][0]["id"]
            actor(admin_session)
            decision = client.post(
                base + "/requests/" + doctor + "/review", json={"decision": "APPROVE"}
            )
            assert decision.status_code == 200, decision.text
            actor(outsider)
            assert (
                client.post(
                    base + "/requests",
                    json={
                        "kind": "CLINIC",
                        "name": "Second clinic",
                        "detail": "Main",
                        "reference": "Owner",
                    },
                ).status_code
                == 200
            )
            next_id = client.get(base).json()["applications"][0]["id"]
            actor(admin_session)
            result = client.post(
                base + "/requests/" + next_id + "/review", json={"decision": "APPROVE"}
            )
            token = result.json()["redeemUrl"].split("#token=")[-1]
            actor(outsider)
            accepted = client.post("/api/v1/invitations/accept", json={"token": token})
            assert accepted.status_code == 200, accepted.text
            from uuid import UUID

            tenant = UUID(accepted.json()["organizationId"])
            branch = UUID(accepted.json()["branchIds"][0])
            active = _make_session(
                conn, acct_id=other, realm="clinic", org_id=tenant, branch_id=branch
            )
            actor(active)
            payload = {"name": "Second branch", "code": "NEW"}
            created = client.post(base + "/branches", json=payload)
            assert created.status_code == 200, created.text
            assert client.post(base + "/branches", json=payload).status_code == 200
            actor(active)
            assert client.post(base + "/branches", json=payload).status_code == 409
            actor(owner)
            assert client.post(base + "/branches", json=payload).status_code == 404
            actor(active)
            assert len(client.get("/api/v1/context").json()["availableBranches"]) == 2
            # PA01-05. Existing operator gets no elevated permissions by default.
            dashboard = "/api/v1/platform/overview"
            controls = "/api/v1/platform/controls/"
            assert client.get(dashboard).status_code == 403
            actor(admin_session)
            assert client.get(dashboard + "?view=security").status_code == 403
            listing = client.get(dashboard + "?q=Second%20clinic")
            assert listing.status_code == 200, listing.text
            assert listing.headers["cache-control"] == "no-store"
            org = next(r for r in listing.json()["items"] if r["id"] == str(tenant))
            pause = {"action": "pause", "expectedVersion": org["version"]}
            url = controls + str(tenant)
            assert client.post(url, json=pause).status_code == 403
            with setup.begin() as seed:
                seed.execute(
                    text("""
                    INSERT INTO platform_capabilities(account_id,capability)
                    VALUES (:a,'clinics.manage'),(:a,'audit.read'),(:a,'sessions.revoke')
                """),
                    {"a": operator},
                )
            actor(_make_session(conn, acct_id=operator, realm="platform", mfa_age_minutes=10))
            stale = client.post(url, json=pause)
            assert stale.status_code == 403 and stale.json()["error"]["code"] == "STEP_UP_REQUIRED"
            actor(admin_session)
            assert set(client.get("/api/v1/context").json()["platformCapabilities"]) == {
                "audit.read",
                "clinics.manage",
                "sessions.revoke",
            }
            directory = client.get(dashboard + "?view=doctors&q=Test%20Clinic")
            assert directory.status_code == 200 and directory.json()["items"]
            paused = client.post(url, json=pause)
            assert paused.status_code == 200, paused.text
            assert client.post(url, json=pause).json() == paused.json()
            restore = {"action": "restore", "expectedVersion": paused.json()["version"]}
            assert client.post(url, json=restore).status_code == 422
            actor(active)
            assert (
                client.post(
                    base + "/branches", json={"name": "Blocked", "code": "BLOCK"}
                ).status_code
                == 403
            )
            actor(admin_session)
            assert client.post(url, json=pause).status_code == 409
            actor(admin_session)
            assert client.post(url, json=restore).status_code == 200
            with setup.begin() as seed:
                seed.execute(
                    text("""
                    DELETE FROM platform_capabilities
                    WHERE account_id=:a AND capability='clinics.manage'
                """),
                    {"a": operator},
                )
            assert client.post(url, json=restore).status_code == 403
            actor(admin_session)
            security = client.get(dashboard + "?view=security")
            assert security.status_code == 200, security.text
            log = security.json()["activity"]
            assert any(x["action"] == "platform.restore" for x in log)
            assert all(set(x) == {"actor", "outcome", "time", "action"} for x in log)
            revoke = {"action": "revoke", "expectedVersion": 0}
            assert client.post(controls + str(operator), json=revoke).status_code == 404
            actor(admin_session)
            ended = client.post(controls + str(clinic), json=revoke)
            assert ended.status_code == 200 and ended.json()["affected"] >= 1, ended.text
            assert client.post(controls + str(clinic), json=revoke).json() == ended.json()
            actor(owner)
            assert client.get(base).status_code == 401
            outer.rollback()
    finally:
        with setup.begin() as seed:
            seed.execute(
                text("DELETE FROM platform_operators WHERE account_id=:a"), {"a": operator}
            )
            seed.execute(text("DELETE FROM accounts WHERE id=:a"), {"a": operator})
        engine.dispose()
        setup.dispose()
