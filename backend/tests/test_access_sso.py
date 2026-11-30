"""Verify Cloudflare Access SSO with real RS256 signatures and role controls."""
import base64
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.identity import Role, User
from app.services import cloudflare_access_sso as access


def b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, 'big')).rstrip(b'=').decode()


def test_access_sso_rejects_forgery_and_grants_only_preexisting_master(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(email="master@example.com", password_hash="not-needed",
                    is_active=True, roles=[Role(code="SUPER_ADMIN")])
        db.add(user)
        db.commit()
        uid = user.id

    def override_db():
        with Session(engine) as db:
            yield db

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = private.public_key().public_numbers()
    trusted = {"kty": "RSA", "kid": "key1", "alg": "RS256", "use": "sig",
               "n": b64(public.n), "e": b64(public.e)}
    monkeypatch.setattr(settings, "cloudflare_access_sso_enabled", True)
    monkeypatch.setattr(settings, "cloudflare_access_issuer", "https://team.cloudflareaccess.com")
    monkeypatch.setattr(settings, "cloudflare_access_audience", "configured-app-aud")
    monkeypatch.setattr(settings, "cloudflare_access_master_email", "master@example.com")
    monkeypatch.setattr(access, "_get_access_jwks", lambda force=False: [trusted])

    key = private.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    def make(**overrides):
        claims = {"iss": "https://team.cloudflareaccess.com", "aud": "configured-app-aud",
                  "email": "master@example.com", "sub": "cf-user-1",
                  "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
        claims.update(overrides)
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "key1"})

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            def signin(tok):
                return client.post("/api/v1/auth/access-sso",
                                  headers={"Cf-Access-Jwt-Assertion": tok})

            valid = signin(make())
            assert valid.status_code == 200
            me = client.get("/api/v1/auth/me",
                headers={"Authorization": "Bearer " + valid.json()["access_token"]})
            assert me.status_code == 200
            assert me.json()["roles"] == ["SUPER_ADMIN"]
            assert signin(make(aud="wrong-audience")).status_code == 401
            assert signin(make(iss="https://attacker.cloudflareaccess.com")).status_code == 401
            assert signin(make(email="other@example.com")).status_code == 401

            fake = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            fake_key = fake.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            forged = jwt.encode({"iss": "https://team.cloudflareaccess.com",
                                 "aud": "configured-app-aud", "email": "master@example.com",
                                 "sub": "attacker", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                                fake_key, algorithm="RS256", headers={"kid": "key1"})
            assert signin(forged).status_code == 401

            with Session(engine) as db:
                user = db.get(User, uid)
                user.is_active = False
                db.commit()
            assert signin(make()).status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
