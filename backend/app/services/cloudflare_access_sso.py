"""Cloudflare Access JWT verification. Quick Tunnel email OTP is NOT SSO.

The only accepted issuer and JWKS endpoint are configured server-side. Never
accept email headers or allow claims to provision/increase roles.
"""
from datetime import datetime, timezone
import json
import threading
import time
from urllib.request import Request, urlopen

from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.identity import Role, User
from app.services.auth_service import issue_existing_user_tokens

_LOCK = threading.Lock()
_JWKS = {"expires": 0.0, "keys": []}


class AccessSSOError(Exception):
    pass


def _get_access_jwks(force: bool = False) -> list[dict]:
    now = time.monotonic()
    with _LOCK:
        if not force and _JWKS["keys"] and now < _JWKS["expires"]:
            return _JWKS["keys"]
        issuer = settings.cloudflare_access_issuer.rstrip("/")
        # Pinned origin; JWT cannot select a domain or key server.
        if not issuer.startswith("https://") or not issuer.endswith(".cloudflareaccess.com"):
            raise AccessSSOError("Cloudflare Access configuration is invalid")
        url = issuer + "/cdn-cgi/access/certs"
        try:
            req = Request(url, headers={"User-Agent": "TravelHub-AccessSSO/1"})
            with urlopen(req, timeout=5) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError("JWKS too large")
            keys = json.loads(raw).get("keys", [])
            if not isinstance(keys, list) or not keys:
                raise ValueError("No Cloudflare Access public keys")
            keys = [key for key in keys if isinstance(key, dict) and key.get("kty") == "RSA"]
            if not keys:
                raise ValueError("No RSA keys")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise AccessSSOError("Cannot load Cloudflare Access verification keys") from exc
        _JWKS.update(expires=time.monotonic() + 300, keys=keys)
        return keys


def validate_cloudflare_access(token: str) -> str:
    if not settings.cloudflare_access_sso_enabled:
        raise AccessSSOError("Cloudflare Access SSO is disabled")
    if not token or len(token) > 8192:
        raise AccessSSOError("Cloudflare Access assertion missing")
    try:
        header = jwt.get_unverified_header(token)
    except JWTError as exc:
        raise AccessSSOError("Invalid Access JWT header") from exc
    if header.get("alg") != "RS256" or not header.get("kid"):
        raise AccessSSOError("Cloudflare Access JWT algorithm rejected")
    keys = _get_access_jwks()
    selected = next((key for key in keys if key.get("kid") == header["kid"]), None)
    if selected is None:
        keys = _get_access_jwks(force=True)
        selected = next((key for key in keys if key.get("kid") == header["kid"]), None)
    if selected is None:
        raise AccessSSOError("Unknown Access JWT signing key")
    try:
        claims = jwt.decode(
            token,
            selected,
            algorithms=["RS256"],
            issuer=settings.cloudflare_access_issuer.rstrip("/"),
            audience=settings.cloudflare_access_audience,
            options={
                "require_exp": True, "require_iss": True,
                "require_aud": True, "verify_exp": True,
            },
        )
    except JWTError as exc:
        raise AccessSSOError("Invalid Cloudflare Access assertion") from exc
    email = claims.get("email")
    if not isinstance(email, str) or "@" not in email or not claims.get("sub"):
        raise AccessSSOError("Access token has no verified user identity")
    return email.strip().lower()


def authenticate_master_access(db: Session, assertion: str):
    """Only an existing active SUPER_ADMIN matching the configured master."""
    email = validate_cloudflare_access(assertion)
    if email != settings.cloudflare_access_master_email.strip().lower():
        raise AccessSSOError("SSO identity is not authorized")
    user = db.scalar(
        select(User).where(User.email == email, User.is_active.is_(True))
    )
    if user is None or not any(role.code == "SUPER_ADMIN" for role in user.roles):
        raise AccessSSOError("Existing active SUPER_ADMIN account required")
    return issue_existing_user_tokens(db, user)
