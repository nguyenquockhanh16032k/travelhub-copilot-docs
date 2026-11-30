"""User-owned account security, password recovery and session revocation."""
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from hashlib import sha256
import secrets
import smtplib
import ssl

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.models.identity import PasswordResetToken, RefreshToken, User


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def revoke_all_sessions(db: Session, user: User) -> None:
    user.auth_version = (user.auth_version or 0) + 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def change_password(db: Session, user: User, current_password: str, new_password: str) -> bool:
    if not verify_password(current_password, user.password_hash):
        return False
    if current_password == new_password:
        return False
    user.password_hash = hash_password(new_password)
    revoke_all_sessions(db, user)
    record_audit_event(db, actor_user_id=user.id, action="account.password_changed", resource_type="user", resource_id=user.id)
    db.commit()
    return True


def edit_profile(db: Session, user: User, display_name: str | None) -> User:
    user.display_name = display_name.strip() if display_name and display_name.strip() else None
    record_audit_event(db, actor_user_id=user.id, action="account.profile_updated", resource_type="user", resource_id=user.id)
    db.commit()
    db.refresh(user)
    return user


def list_sessions(db: Session, user: User) -> list[RefreshToken]:
    return list(db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user.id)
        .order_by(RefreshToken.created_at.desc()).limit(50)
    ))


def revoke_session(db: Session, user: User, session_id) -> bool:
    item = db.scalar(
        select(RefreshToken).where(
            RefreshToken.id == session_id, RefreshToken.user_id == user.id
        ).with_for_update()
    )
    if item is None:
        return False
    item.revoked_at = item.revoked_at or utcnow()
    record_audit_event(db, actor_user_id=user.id, action="account.session_revoked", resource_type="refresh_token", resource_id=item.id)
    db.commit()
    return True


def reset_email_enabled() -> bool:
    return bool(
        settings.smtp_host and settings.smtp_from_email and settings.password_reset_url
        and settings.password_reset_url.startswith("https://")
        and settings.smtp_username and settings.smtp_password
        and settings.smtp_starttls  # Never send SMTP credentials without TLS.
    )


def send_password_reset(email: str, token: str) -> None:
    # Fragment is never sent to the server in URL, avoiding referrer and web server logs.
    url = settings.password_reset_url.rstrip("/") + "#token=" + token
    message = EmailMessage()
    message["Subject"] = "TravelHub - Reset your password"
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message.set_content(
        "If you requested a password reset, open this one-time link within 20 minutes:\n"
        + url + "\n\nIf this wasn't you, ignore this message."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def request_password_reset(db: Session, email: str) -> None:
    # Generic response for missing/inactive accounts, unconfigured email and rate limits.
    if not reset_email_enabled():
        return
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active:
        return
    now = utcnow()
    recent = db.scalar(
        select(PasswordResetToken.id).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.created_at >= now - timedelta(minutes=2),
        ).limit(1)
    )
    if recent:
        return
    token = secrets.token_urlsafe(36)
    item = PasswordResetToken(
        user_id=user.id,
        token_hash=sha256(token.encode("utf-8")).hexdigest(),
        expires_at=now + timedelta(minutes=20),
    )
    db.add(item)
    db.commit()
    try:
        send_password_reset(user.email, token)
    except (OSError, smtplib.SMTPException):
        # No email address enumeration or SMTP configuration leaks.
        db.delete(item)
        db.commit()


def consume_password_reset(db: Session, token: str, new_password: str) -> bool:
    if not token or len(token) > 200:
        return False
    digest = sha256(token.encode("utf-8")).hexdigest()
    item = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == digest)
        .with_for_update()
    )
    now = utcnow()
    if item is None or item.consumed_at is not None or as_utc(item.expires_at) <= now:
        return False
    user = db.scalar(select(User).where(User.id == item.user_id).with_for_update())
    if user is None or not user.is_active:
        return False
    item.consumed_at = now
    user.password_hash = hash_password(new_password)
    revoke_all_sessions(db, user)
    record_audit_event(db, actor_user_id=user.id, action="account.password_reset", resource_type="user", resource_id=user.id)
    db.commit()
    return True
