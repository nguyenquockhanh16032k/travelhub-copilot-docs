"""Account management, password recovery, and Access SSO regression tests."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.identity import PasswordResetToken, Role, User
from app.services import account_security_service as accounts


@pytest.fixture
def ctx():
    engine = create_engine("sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(email="alice@example.com", is_active=True,
                    password_hash=hash_password("initial-password"),
                    roles=[Role(code="CUSTOMER", description="Customer")])
        db.add(user)
        db.commit()
        user_id = user.id

    def db_override():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    with TestClient(app) as client:
        yield client, engine, user_id
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, email="alice@example.com", password="initial-password"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def authenticated(token):
    return {"Authorization": "Bearer " + token}


def test_profile_and_change_password_revoke_existing_access_and_refresh(ctx):
    client, _, _ = ctx
    response = login(client)
    assert response.status_code == 200
    tokens = response.json()
    headers = authenticated(tokens["access_token"])
    updated = client.patch("/api/v1/auth/profile", headers=headers,
                           json={"display_name": "Alice Traveler"})
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Alice Traveler"
    sessions = client.get("/api/v1/auth/sessions", headers=headers)
    assert sessions.status_code == 200
    assert len(sessions.json()) == 1
    wrong = client.post("/api/v1/auth/change-password", headers=headers,
                        json={"current_password": "bad-password", "new_password": "new-password-123"})
    assert wrong.status_code == 400
    changed = client.post("/api/v1/auth/change-password", headers=headers,
                          json={"current_password": "initial-password", "new_password": "new-password-123"})
    assert changed.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh",
                       json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="new-password-123").status_code == 200


def test_sessions_revoked_only_for_own_user(ctx):
    client, _, _ = ctx
    tokens = login(client).json()
    headers = authenticated(tokens["access_token"])
    existing = client.get("/api/v1/auth/sessions", headers=headers).json()[0]["id"]
    assert client.delete("/api/v1/auth/sessions/" + existing, headers=headers).status_code == 204
    assert client.post("/api/v1/auth/refresh",
                       json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert client.delete("/api/v1/auth/sessions/00000000-0000-0000-0000-000000000001",
                         headers=headers).status_code == 404
    assert client.post("/api/v1/auth/logout-all", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_reset_link_one_time_and_revoke_sessions(ctx, monkeypatch):
    client, engine, _ = ctx
    tokens = login(client).json()
    sent = []
    monkeypatch.setattr(accounts, "reset_email_enabled", lambda: True)
    monkeypatch.setattr(accounts, "send_password_reset", lambda email, token: sent.append((email, token)))
    assert client.post("/api/v1/auth/password/forgot",
                       json={"email": "missing@example.com"}).status_code == 202
    assert not sent
    assert client.post("/api/v1/auth/password/forgot",
                       json={"email": "alice@example.com"}).status_code == 202
    assert sent and sent[0][0] == "alice@example.com"
    token = sent[0][1]
    assert client.post("/api/v1/auth/password/forgot",
                       json={"email": "alice@example.com"}).status_code == 202
    assert len(sent) == 1  # Throttled per active account.
    assert client.post("/api/v1/auth/password/reset",
                       json={"token": token, "new_password": "very-new-pass123"}).status_code == 204
    assert client.post("/api/v1/auth/password/reset",
                       json={"token": token, "new_password": "another-password"}).status_code == 400
    assert client.get("/api/v1/auth/me",
                      headers=authenticated(tokens["access_token"])).status_code == 401
    assert login(client, password="very-new-pass123").status_code == 200
    with Session(engine) as db:
        reset = db.scalar(select(PasswordResetToken))
        assert reset.consumed_at is not None


def test_invalid_or_expired_reset_token_never_changes_password(ctx, monkeypatch):
    client, engine, _ = ctx
    monkeypatch.setattr(accounts, "reset_email_enabled", lambda: True)
    sent = []
    monkeypatch.setattr(accounts, "send_password_reset", lambda e, t: sent.append(t))
    client.post("/api/v1/auth/password/forgot", json={"email": "alice@example.com"})
    with Session(engine) as db:
        item = db.scalar(select(PasswordResetToken))
        item.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.post("/api/v1/auth/password/reset", json={
        "token": sent[0], "new_password": "new-password-123"}).status_code == 400
    assert login(client).status_code == 200


def test_sso_disabled_and_forged_access_headers_fail_closed(ctx):
    client, _, _ = ctx
    response = client.post("/api/v1/auth/access-sso",
                           headers={"Cf-Access-Jwt-Assertion": "not-signed",
                                    "Cf-Access-Authenticated-User-Email": "alice@example.com"})
    assert response.status_code == 404
